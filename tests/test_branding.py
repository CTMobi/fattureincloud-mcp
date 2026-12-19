"""The fork presents itself as CTMobi and keeps Mediaform's MIT notice.

These tests also catch a merge from upstream that brings Mediaform
branding back into the files CTMobi maintains.
"""

import json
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


def test_console_script_unchanged():
    assert 'fattureincloud-mcp = "server:main"' in (ROOT / "pyproject.toml").read_text()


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
