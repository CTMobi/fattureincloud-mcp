"""The fork presents itself as CTMobi and keeps Mediaform's MIT notice."""

# These tests also catch a merge from upstream that brings Mediaform
# branding back into the files CTMobi maintains.

import ast
import json
import re
import shutil
import subprocess  # nosec B404 - runs git with fixed arguments
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_license_keeps_mediaform_and_adds_ctmobi():
    lines = (ROOT / "LICENSE").read_text().splitlines()
    i = lines.index("Copyright (c) 2025 Mediaform s.c.r.l.")
    assert lines[i + 1] == "Copyright (c) 2026 CTMobi s.r.l."


def test_pyproject_identity():
    text = (ROOT / "pyproject.toml").read_text()
    assert 'name = "ctmobi-fattureincloud-mcp"' in text
    assert '{name = "CTMobi s.r.l.", email = "info@ctmobi.it"}' in text
    assert 'Repository = "https://github.com/CTMobi/fattureincloud-mcp"' in text


CONSOLE_SCRIPT = "fattureincloud-mcp"


def test_console_script_unchanged():
    # Anchored: "ctmobi-fattureincloud-mcp = ..." must not satisfy it.
    text = (ROOT / "pyproject.toml").read_text()
    assert re.search(
        rf'^\[project\.scripts\]\n{CONSOLE_SCRIPT} = "server:run"$', text, re.M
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
        "email": "info@ctmobi.it",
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


def _checked_texts():
    """Yield (path, text) for tracked text files outside the allowed places."""
    git = shutil.which("git")
    assert git, "git is needed to list the tracked files"
    files = subprocess.run(  # nosec B603 - fixed arguments, no user input
        [git, "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\0")
    credits_section = _readme_section("Credits")
    for path in files:
        if not path or path in ALLOWED_FILES or path.startswith(ALLOWED_PREFIXES):
            continue
        try:
            text = (ROOT / path).read_text()
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        if path == "README.md":
            text = text.replace(credits_section, "")
        yield path, text


def _offending_lines() -> list[str]:
    out = []
    for path, text in _checked_texts():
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
    credits_section = _readme_section("Credits")
    assert "https://github.com/aringad/fattureincloud-mcp" in credits_section
    assert "Mediaform s.c.r.l." in credits_section
    assert "MIT" in credits_section


def test_readme_install_uses_new_pypi_name():
    assert "pip install ctmobi-fattureincloud-mcp" in (ROOT / "README.md").read_text()


def test_privacy_names_ctmobi():
    text = (ROOT / "docs/PRIVACY.md").read_text()
    for s in (
        "CTMobi s.r.l.",
        "05039070874",
        "Via Giovan Filippo Ingrassia 22, 95123 Catania",
        "info@ctmobi.it",
    ):
        assert s in text


def test_no_upstream_branding_outside_allowed_places():
    assert _offending_lines() == []


def test_package_name_is_also_a_command():
    # uvx and registry clients run the command named like the package.
    text = (ROOT / "pyproject.toml").read_text()
    assert re.search(r'^ctmobi-fattureincloud-mcp = "server:run"$', text, re.M)


def test_readme_privacy_link_is_absolute():
    # The README is PyPI's long_description, where relative links break.
    url = json.loads((ROOT / "manifest.json").read_text())["privacy_policies"][0]
    assert f"- Full Privacy Policy: [`docs/PRIVACY.md`]({url})." in (ROOT / "README.md").read_text()


def test_console_scripts_target_a_sync_function():
    # A console script calls its target without awaiting it: an async target
    # returns a coroutine and the command exits without starting the server.
    targets = re.findall(r'^[\w-]+ = "server:(\w+)"$', (ROOT / "pyproject.toml").read_text(), re.M)
    assert len(targets) == 2
    tree = ast.parse((ROOT / "server.py").read_text())
    funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name in targets:
        assert isinstance(funcs[name], ast.FunctionDef), f"server:{name} is async"


def test_server_json_version_matches_package():
    # The registry looks up this exact version of the PyPI package.
    version = re.search(r'^version = "([^"]+)"$', (ROOT / "pyproject.toml").read_text(), re.M)[1]
    data = json.loads((ROOT / "server.json").read_text())
    assert data["version"] == version
    assert data["packages"][0]["version"] == version


def test_contacts_split_security_from_support():
    # Vulnerabilities go to security@, everything else to info@.
    assert "`security@ctmobi.it`" in (ROOT / "SECURITY.md").read_text()
    assert "- Email: <info@ctmobi.it>" in _readme_section("Author / Support")


def test_security_address_only_in_security_md():
    found = [path for path, text in _checked_texts() if "security@ctmobi.it" in text]
    assert found == ["SECURITY.md"]
