"""The fork presents itself as CTMobi and keeps Mediaform's MIT notice.

These tests also catch a merge from upstream that brings Mediaform
branding back into the files CTMobi maintains.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_license_keeps_mediaform_and_adds_ctmobi():
    lines = (ROOT / "LICENSE").read_text().splitlines()
    i = lines.index("Copyright (c) 2025 Mediaform s.c.r.l.")
    assert lines[i + 1] == "Copyright (c) 2026 CTMobi s.r.l."


def test_pyproject_identity():
    text = (ROOT / "pyproject.toml").read_text()
    assert 'name = "ctmobi-fattureincloud-mcp"' in text
    assert '{name = "CTMobi s.r.l.", email = "security@ctmobi.it"}' in text
    assert 'Repository = "https://github.com/CTMobi/fattureincloud-mcp"' in text


CONSOLE_SCRIPT = "fattureincloud-mcp"


def test_console_script_unchanged():
    # Anchored: "ctmobi-fattureincloud-mcp = ..." must not satisfy it.
    text = (ROOT / "pyproject.toml").read_text()
    assert re.search(
        rf'^\[project\.scripts\]\n{CONSOLE_SCRIPT} = "server:main"$', text, re.M
    )


def test_readme_manual_config_runs_console_script():
    text = (ROOT / "README.md").read_text()
    assert f'"command": "{CONSOLE_SCRIPT}"' in text
    assert "fattureincloud_mcp" not in text  # no such module: py-modules are server, cache


def test_server_json_identity():
    data = json.loads((ROOT / "server.json").read_text())
    assert data["name"] == "io.github.ctmobi/fattureincloud-mcp"
    assert data["repository"]["url"] == "https://github.com/CTMobi/fattureincloud-mcp"
    assert data["packages"][0]["identifier"] == "ctmobi-fattureincloud-mcp"


def test_manifest_identity():
    data = json.loads((ROOT / "manifest.json").read_text())
    assert data["author"] == {
        "name": "CTMobi s.r.l.",
        "email": "security@ctmobi.it",
        "url": "https://www.ctmobi.it",
    }
    assert data["homepage"] == "https://github.com/CTMobi/fattureincloud-mcp"
    assert data["repository"]["url"] == "https://github.com/CTMobi/fattureincloud-mcp.git"
    assert data["privacy_policies"] == [
        "https://github.com/CTMobi/fattureincloud-mcp/blob/main-ctmobi/docs/PRIVACY.md"
    ]
    assert data["name"] == "fattureincloud"


# --- docs: README, SECURITY, PRIVACY, KNOWN_ISSUES ---------------------------

UPSTREAM = re.compile(r"mediaform|media-form|aringad", re.I)
# Files where Mediaform is named on purpose: the MIT notice, history, design docs, this file.
ALLOWED_FILES = {"LICENSE", "CHANGELOG.md", "AUDIT_REPORT.md", "tests/test_branding.py"}
ALLOWED_PREFIXES = ("docs/superpowers/",)
SERVER_CREDIT = "fork of fattureincloud-mcp by Mediaform"


def _readme_section(title: str) -> str:
    text = (ROOT / "README.md").read_text()
    start = text.index(f"\n## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _offending_lines() -> list[str]:
    files = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    credits = _readme_section("Credits")
    out = []
    for path in files:
        if path in ALLOWED_FILES or path.startswith(ALLOWED_PREFIXES):
            continue
        try:
            text = (ROOT / path).read_text()
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        if path == "README.md":
            text = text.replace(credits, "")
        for n, line in enumerate(text.splitlines(), 1):
            if path == "server.py" and SERVER_CREDIT in line:
                continue
            if UPSTREAM.search(line):
                out.append(f"{path}:{n}: {line.strip()}")
    return out


def test_readme_mcp_name_matches_server_json():
    name = json.loads((ROOT / "server.json").read_text())["name"]
    assert f"<!-- mcp-name: {name} -->" in (ROOT / "README.md").read_text()


def test_readme_credits_upstream():
    credits = _readme_section("Credits")
    assert "https://github.com/aringad/fattureincloud-mcp" in credits
    assert "Mediaform s.c.r.l." in credits
    assert "MIT" in credits


def test_readme_install_uses_new_pypi_name():
    assert "pip install ctmobi-fattureincloud-mcp" in (ROOT / "README.md").read_text()


def test_privacy_names_ctmobi():
    text = (ROOT / "docs/PRIVACY.md").read_text()
    for s in (
        "CTMobi s.r.l.",
        "05039070874",
        "Via Giovan Filippo Ingrassia 22, 95123 Catania",
        "security@ctmobi.it",
    ):
        assert s in text


def test_no_upstream_branding_outside_allowed_places():
    assert _offending_lines() == []
