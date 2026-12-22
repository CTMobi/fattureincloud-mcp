#!/usr/bin/env python3
"""
Version rules of the release automation.

The PR title (Conventional Commits) sets the release level; the version a PR
must carry is always bump(base), where base is the version in pyproject.toml
at the tip of main-ctmobi. Stdlib only: it runs in CI before any install.

    release_tools.py [--root DIR] current
    release_tools.py [--root DIR] bump {patch,minor,major} --base-ref REF
    release_tools.py [--root DIR] check-pr --title TITLE --base-ref REF
    release_tools.py [--root DIR] needs-release --before SHA
    release_tools.py [--root DIR] notes VERSION
    release_tools.py [--root DIR] verify-bundle BUNDLE --ref SHA [--out FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import re
import subprocess  # nosec B404 - runs git with fixed arguments
import sys
import zipfile
from pathlib import Path

TITLE_RE = re.compile(
    r"^(feat|fix|perf|docs|test|ci|chore|refactor|style|build)"
    r"(\([a-z0-9./_-]+\))?(!)?: \S"
)
LEVELS = {"feat": "minor", "fix": "patch", "perf": "patch"}
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
PYPROJECT_RE = re.compile(r'^version = "([^"]*)"', re.M)
UPDATE_CHECK_RE = re.compile(r'^__version__ = "([^"]*)"', re.M)
CHANGELOG_TOP_RE = re.compile(r"^## v(\S+)\s*$", re.M)


def parse_version(s: str) -> tuple[int, int, int]:
    m = VERSION_RE.match(s)
    if not m:
        raise ValueError(f"not a X.Y.Z version: {s!r}")
    return int(m[1]), int(m[2]), int(m[3])


def bump_version(v: str, level: str) -> str:
    major, minor, patch = parse_version(v)
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    if level == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"unknown level: {level!r}")


def release_level(title: str) -> str | None:
    """'major' | 'minor' | 'patch', or None for a type that releases nothing."""
    m = TITLE_RE.match(title)
    if not m:
        raise ValueError(
            f"PR title is not a Conventional Commit (e.g. 'feat: ...', 'fix(scope)!: ...'): {title!r}"
        )
    if m[3]:
        return "major"
    return LEVELS.get(m[1])


def _one(regex: re.Pattern, text: str, where: str) -> str:
    m = regex.search(text)
    if not m:
        raise ValueError(f"no version found in {where}")
    return m[1]


def read_versions(root: Path) -> dict[str, str]:
    manifest = json.loads((root / "manifest.json").read_text())
    server_json = json.loads((root / "server.json").read_text())
    return {
        "pyproject": _one(PYPROJECT_RE, (root / "pyproject.toml").read_text(), "pyproject.toml"),
        "manifest": manifest["version"],
        "server_json": server_json["version"],
        "server_json_package": server_json["packages"][0]["version"],
        "update_check": _one(UPDATE_CHECK_RE, (root / "update_check.py").read_text(), "update_check.py"),
        "changelog": _one(CHANGELOG_TOP_RE, (root / "CHANGELOG.md").read_text(), "CHANGELOG.md (top '## vX.Y.Z')"),
    }


def _replace_one(path: Path, regex: re.Pattern, new: str, count: int = 1) -> None:
    text = path.read_text()
    out, n = regex.subn(new, text, count=count)
    if n != count:
        raise ValueError(f"{path.name}: expected {count} version line(s), found {n}")
    path.write_text(out)


def write_version(root: Path, version: str) -> None:
    parse_version(version)
    _replace_one(root / "pyproject.toml", PYPROJECT_RE, f'version = "{version}"')
    _replace_one(root / "update_check.py", UPDATE_CHECK_RE, f'__version__ = "{version}"')
    # JSON: rewrite only the version lines, so the files keep their layout.
    json_version = re.compile(r'^(\s*"version": )"[^"]*"', re.M)
    _replace_one(root / "manifest.json", json_version, rf'\1"{version}"')
    _replace_one(root / "server.json", json_version, rf'\1"{version}"', count=2)

    changelog = root / "CHANGELOG.md"
    text = changelog.read_text()
    heading = f"## v{version}"
    if re.search(rf"^{re.escape(heading)}[ \t]*$", text, re.M):
        return
    text, n = re.subn(r"^## Unreleased[ \t]*$", heading, text, count=1, flags=re.M)
    if not n:
        text, n = re.subn(r"^# Changelog[ \t]*\n+", f"# Changelog\n\n{heading}\n\n", text, count=1, flags=re.M)
        if not n:
            raise ValueError("CHANGELOG.md: no '# Changelog' title to insert the version under")
    changelog.write_text(text)


def changelog_section(text: str, version: str) -> str:
    m = re.search(rf"^## v{re.escape(version)}\s*$", text, re.M)
    if not m:
        raise ValueError(f"CHANGELOG.md has no '## v{version}' section")
    nxt = re.search(r"^## ", text[m.end():], re.M)
    body = text[m.end(): m.end() + nxt.start() if nxt else len(text)].strip()
    if not body:
        raise ValueError(f"CHANGELOG.md section '## v{version}' is empty")
    return body


def _requirement_set(lines) -> set[str]:
    return {re.sub(r"\s+", "", line) for line in lines
            if line.strip() and not line.strip().startswith("#")}


def check_deps(root: Path) -> list[str]:
    pyproject = (root / "pyproject.toml").read_text()
    m = re.search(r"^dependencies = \[(.*?)^\]", pyproject, re.M | re.S)
    if not m:
        return ["pyproject.toml: no [project] dependencies list"]
    declared = _requirement_set(re.findall(r'"([^"]+)"', m[1]))
    required = _requirement_set((root / "requirements.txt").read_text().splitlines())
    if declared != required:
        return [
            "requirements.txt and pyproject.toml dependencies differ: "
            f"only in requirements.txt {sorted(required - declared)}, "
            f"only in pyproject.toml {sorted(declared - required)}"
        ]
    return []


def check_pr(root: Path, title: str, base_version: str, tags: set[str]) -> list[str]:
    """Error messages for a PR; an empty list means the check passes."""
    errors = check_deps(root)
    try:
        level = release_level(title)
    except ValueError as e:
        return errors + [str(e)]
    try:
        versions = read_versions(root)
    except (ValueError, KeyError, IndexError, json.JSONDecodeError) as e:
        return errors + [f"cannot read the version points: {e}"]

    current = versions["pyproject"]
    for name, value in versions.items():
        if value != current:
            errors.append(f"version mismatch: {name} is {value}, pyproject is {current}")

    expected = base_version if level is None else bump_version(base_version, level)
    if current != expected:
        if level is None:
            errors.append(
                f"'{title.split(':')[0]}' releases nothing, so the version must stay {base_version} (found {current})"
            )
        else:
            errors.append(
                f"a {level} release from {base_version} must carry {expected} (found {current}): "
                f"run ./scripts/bump.sh {level}"
            )
    if level is not None:
        errors += _release_errors(root, expected, tags)
    return errors


def _release_errors(root: Path, version: str, tags: set[str]) -> list[str]:
    errors = [f"tag v{version} already exists"] if f"v{version}" in tags else []
    try:
        changelog_section((root / "CHANGELOG.md").read_text(), version)
    except ValueError as e:
        errors.append(str(e))
    return errors


REQUIRED_IN_BUNDLE = ("server.py", "cache.py", "update_check.py", "manifest.json", "pyproject.toml", "uv.lock")


def _file_entries(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    return [i for i in z.infolist() if not i.is_dir()]


def _entry_error(root: Path, ref: str, z: zipfile.ZipFile, info: zipfile.ZipInfo) -> str | None:
    name = info.filename
    ftype = stat.S_IFMT(info.external_attr >> 16)  # 0 when only permissions are set
    if ftype and ftype != stat.S_IFREG:
        return f"{name} is not a regular file in the bundle"
    if name.startswith("/") or "\\" in name or ".." in Path(name).parts:
        return f"unsafe path in the bundle: {name}"
    expected = _blob(root, ref, name)
    if expected is None:
        return f"{name} is not a file of the repo at {ref}"
    if z.read(info) != expected:
        return f"{name} differs from the repo at {ref}"
    return None


def verify_bundle(root: Path, bundle: Path, ref: str) -> list[str]:
    """
    Every file in the bundle must be byte-identical to the repo at `ref`.

    The bundle is built in a job that runs third-party packages; this check
    runs where the release is published, so a tampered build cannot ship.
    """
    errors = []
    with zipfile.ZipFile(bundle) as z:
        infos = _file_entries(z)
        names = [i.filename for i in infos]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            errors.append(f"duplicate entries in the bundle: {dupes}")
        errors.extend(filter(None, (_entry_error(root, ref, z, i) for i in infos)))
    for name in REQUIRED_IN_BUNDLE:
        if name not in names and (root / name).exists():
            errors.append(f"{name} is missing from the bundle")
    return errors


def _blob(root: Path, ref: str, name: str) -> bytes | None:
    try:
        return subprocess.run(  # nosec B603 B607 - fixed git subcommand
            ["git", "show", f"{ref}:{name}"], cwd=root, capture_output=True, check=True
        ).stdout
    except subprocess.CalledProcessError:
        return None


def rebuild_bundle(root: Path, names: list[str], ref: str, out: Path) -> None:
    """
    A clean zip of the repo files at `ref`: what gets published.

    Even a verified archive could hide a second reading (extra local headers,
    data between entries); publishing a rebuild leaves nothing of it.
    """
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(names):
            data = _blob(root, ref, name)
            if data is None:
                raise ValueError(f"{name} is not a file of the repo at {ref}")
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(  # nosec B603 B607 - fixed git subcommands
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


def _version_at(root: Path, ref: str) -> str:
    return _one(PYPROJECT_RE, _git(root, "show", f"{ref}:pyproject.toml"), f"{ref}:pyproject.toml")


def _agreed_version(root: Path) -> str:
    versions = read_versions(root)
    if len(set(versions.values())) != 1:
        raise ValueError(f"version points disagree: {versions}")
    return versions["pyproject"]


def _cmd_current(a: argparse.Namespace) -> int:
    print(_agreed_version(a.root))
    return 0


def _cmd_bump(a: argparse.Namespace) -> int:
    _agreed_version(a.root)
    new = bump_version(_version_at(a.root, a.base_ref), a.level)
    write_version(a.root, new)
    print(new)
    return 0


def _cmd_check_pr(a: argparse.Namespace) -> int:
    tags = set(_git(a.root, "tag", "-l", "v*").split())
    errors = check_pr(a.root, a.title, _version_at(a.root, a.base_ref), tags)
    for e in errors:
        print(f"::error::{e}" if "GITHUB_ACTIONS" in os.environ else e, file=sys.stderr)
    if errors:
        return 1
    print("version check OK")
    return 0


def _cmd_needs_release(a: argparse.Namespace) -> int:
    now = read_versions(a.root)["pyproject"]
    try:
        before = _version_at(a.root, a.before)
    except subprocess.CalledProcessError:
        before = None  # first push or unknown 'before': release if valid
    if now != before:
        print(now)
    return 0


def _cmd_notes(a: argparse.Namespace) -> int:
    print(changelog_section((a.root / "CHANGELOG.md").read_text(), a.version))
    return 0


def _cmd_verify_bundle(a: argparse.Namespace) -> int:
    errors = verify_bundle(a.root, a.bundle, a.ref)
    for e in errors:
        print(e, file=sys.stderr)
    if errors:
        return 1
    if a.out:
        with zipfile.ZipFile(a.bundle) as z:
            names = [i.filename for i in _file_entries(z)]
        rebuild_bundle(a.root, names, a.ref, a.out)
    print("bundle matches the repo")
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("current").set_defaults(run=_cmd_current)
    b = sub.add_parser("bump")
    b.add_argument("level", choices=["patch", "minor", "major"])
    b.add_argument("--base-ref", required=True)
    b.set_defaults(run=_cmd_bump)
    c = sub.add_parser("check-pr")
    c.add_argument("--title", required=True)
    c.add_argument("--base-ref", required=True)
    c.set_defaults(run=_cmd_check_pr)
    n = sub.add_parser("needs-release")
    n.add_argument("--before", required=True)
    n.set_defaults(run=_cmd_needs_release)
    t = sub.add_parser("notes")
    t.add_argument("version")
    t.set_defaults(run=_cmd_notes)
    v = sub.add_parser("verify-bundle")
    v.add_argument("bundle", type=Path)
    v.add_argument("--ref", required=True)
    v.add_argument("--out", type=Path, help="write a clean rebuild of the verified bundle here")
    v.set_defaults(run=_cmd_verify_bundle)
    return p


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    try:
        return a.run(a)
    except (ValueError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
