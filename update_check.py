"""Tells the user when a newer release of this server is published."""

# GitHub's answer is untrusted: only `tag_name` is read, and only when it is a
# plain vX.Y.Z; the URL shown to the user is built here. Nothing waits on the
# network: callers get the last known value, a daemon thread refreshes it. Never
# writes to stdout (the MCP stdio channel). Opt out with FIC_UPDATE_CHECK=0.

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.request

import cache

__version__ = "2.5.0"

REPO = "CTMobi/fattureincloud-mcp"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
CACHE_RESOURCE = "latest_release"
CACHE_SCOPE = "_global"
TAG_RE = re.compile(r"v([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})")  # ASCII only, bounded

CHECK_EVERY = 24 * 3600  # seconds, like the default TTL of cache.get

_latest: str | None = None
_thread: threading.Thread | None = None
_last_attempt = 0.0


def parse_tag(tag: object) -> tuple[int, int, int] | None:
    if not isinstance(tag, str):
        return None
    m = TAG_RE.fullmatch(tag)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def enabled() -> bool:
    return os.environ.get("FIC_UPDATE_CHECK", "1").strip().lower() not in ("0", "false")


def cached_latest() -> str | None:
    try:
        value = cache.get(CACHE_RESOURCE, CACHE_SCOPE)
    except (OSError, ValueError):  # unreadable cache: never block startup
        return None
    return value if parse_tag(value) else None


def fetch_latest(timeout: float = 5.0) -> str | None:
    """The latest release tag from GitHub; None (and nothing cached) on any failure."""
    req = urllib.request.Request(
        LATEST_URL,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": f"fattureincloud-mcp/{__version__}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310 - fixed https URL
            tag = json.loads(resp.read()).get("tag_name")
    except Exception as e:  # network, HTTP, timeout, bad JSON, not an object
        print(f"update check: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    if not parse_tag(tag):
        print("update check: unexpected tag_name in the GitHub response", file=sys.stderr)
        return None
    try:
        cache.put(CACHE_RESOURCE, CACHE_SCOPE, tag)
    except OSError as e:
        print(f"update check: cannot write the cache: {e}", file=sys.stderr)
    return tag


def _refresh() -> None:
    global _latest
    tag = fetch_latest()
    if tag:
        _latest = tag


def start_background_refresh() -> None:
    """Refresh the known release in a thread, at most one call a day per process."""
    global _latest, _thread, _last_attempt
    if not enabled():
        return
    cached = cached_latest()
    if cached:
        _latest = cached  # kept in memory: it outlives the cache entry
        return
    now = time.time()
    if now - _last_attempt < CHECK_EVERY:
        return  # no usable cache, or a failed or still running call: do not insist
    _last_attempt = now
    _thread = threading.Thread(target=_refresh, name="update-check", daemon=True)
    _thread.start()


def current_latest() -> str | None:
    """The last known release. In a long session it also starts the daily refresh."""
    start_background_refresh()
    return _latest


def notice(latest: str | None, current: str = __version__) -> dict | None:
    available = parse_tag(latest)
    installed = parse_tag(f"v{current}")
    if not available or not installed or available <= installed:
        return None
    version = latest[1:]
    return {
        "versione_installata": current,
        "versione_disponibile": version,
        "url": f"https://github.com/{REPO}/releases/tag/v{version}",
    }


def instructions_text(n: dict) -> str:
    return (
        f"È disponibile una nuova versione del connettore FattureInCloud: "
        f"{n['versione_disponibile']} (installata: {n['versione_installata']}). "
        f"Quando è utile, informa l'utente che può scaricarla da {n['url']} "
        f"e installarla sopra quella attuale."
    )
