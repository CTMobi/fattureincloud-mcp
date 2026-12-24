"""Mock-only tests for attachments on received documents. No real FIC API calls."""

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.exceptions import ApiException
from fattureincloud_python_sdk.models.received_document import ReceivedDocument

PDF = b"%PDF-1.4 prova"
URL = "https://example.invalid/a.pdf"


def _load(monkeypatch, tmp_path, folder):
    monkeypatch.setenv("FIC_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FIC_ACCESS_TOKEN", "test_token")
    monkeypatch.setenv("FIC_COMPANY_ID", "100")
    monkeypatch.setenv("FIC_ATTACHMENTS_DIR", str(folder))
    for mod in ("server", "cache"):
        sys.modules.pop(mod, None)
    return importlib.import_module("server")


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "Fatture"
    (path / "sub").mkdir(parents=True)
    (path / "a.pdf").write_bytes(PDF)
    return path


@pytest.fixture
def server_module(tmp_path, monkeypatch, folder):
    return _load(monkeypatch, tmp_path, folder)


@pytest.fixture
def fic(server_module):
    """Every received-documents call, mocked: a test that expects none asserts on `method_calls`."""
    api = MagicMock()
    api.upload_received_document_attachment.return_value.data.attachment_token = "tok"
    with patch.object(server_module, "received_api", api):
        yield api


def _call(server, tool, **arguments):
    return json.loads(asyncio.run(server.call_tool(tool, arguments))[0].text)


def test_reads_a_file_by_name_or_by_path(server_module, folder):
    (folder / "sub" / "Fattura nº 1 – è.PDF").write_bytes(b"\xef\xbb\xbf" + PDF)
    read = server_module._read_attachment
    assert read("a.pdf") == (("a.pdf", PDF), None)
    assert read(str(folder / "a.pdf")) == (("a.pdf", PDF), None)
    assert read("sub/../a.pdf") == (("a.pdf", PDF), None)
    assert read("sub/Fattura nº 1 – è.PDF")[0][0] == "Fattura nº 1 – è.PDF"


def test_the_name_sent_is_the_one_of_the_resolved_file(server_module, folder):
    (folder / "link.pdf").symlink_to("a.pdf")
    assert server_module._read_attachment("link.pdf")[0][0] == "a.pdf"


@pytest.mark.parametrize("value", ["", "Fatture", "${user_config.attachments_dir}"])
def test_off_without_an_absolute_folder(tmp_path, monkeypatch, value):
    server = _load(monkeypatch, tmp_path, value)
    file, error = server._read_attachment("a.pdf")
    assert file is None and "FIC_ATTACHMENTS_DIR" in error


def test_folder_from_home_symlinked_or_missing(tmp_path, monkeypatch, folder):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "Link").symlink_to(folder)
    for value in ("~/Fatture", tmp_path / "Link"):
        server = _load(monkeypatch, tmp_path, value)
        assert server._read_attachment("a.pdf") == (("a.pdf", PDF), None)
        assert server._read_attachment("~/Fatture/a.pdf") == (("a.pdf", PDF), None)
    error = _load(monkeypatch, tmp_path, tmp_path / "Assente")._read_attachment("a.pdf")[1]
    assert "non esiste" in error and str(tmp_path) not in error


def test_outside_the_folder_the_answer_never_changes(server_module, folder, tmp_path):
    near = tmp_path / "Fatture-old"
    near.mkdir()
    (near / "a.pdf").write_bytes(PDF)
    (folder / "out.pdf").symlink_to(near / "a.pdf")
    (folder / "loop.pdf").symlink_to("loop.pdf")
    paths = ["../Fatture-old/a.pdf", "../Fatture-old/assente.pdf", str(near / "a.pdf"),
             str(near / "a.txt"), "out.pdf", "a\0.pdf"]
    errors = {server_module._read_attachment(p)[1] for p in paths}
    assert len(errors) == 1 and "fuori dalla cartella" in errors.pop()
    assert server_module._read_attachment("loop.pdf")[0] is None


@pytest.mark.parametrize("name, content, expected", [
    ("assente.pdf", None, "non c'è"),
    ("sub.pdf", "dir", "non c'è"),
    ("vuoto.pdf", b"", "vuoto"),
    ("nota.txt", b"x", ".pdf"),
    ("foto.jpeg", b"x", ".jpg"),
    ("finto.pdf", b"MZ" + b"x" * 2000 + b"%PDF", "non è un PDF"),
    ("grande.zip", b"x" * 11, "supera"),
    ("", None, "attachment_path"),
    (5, None, "attachment_path"),
])
def test_refused_files(server_module, folder, monkeypatch, name, content, expected):
    if name == "grande.zip":
        monkeypatch.setattr(server_module, "MAX_ATTACHMENT_BYTES", 10)
    if content == "dir":
        (folder / name).mkdir()
    elif content is not None:
        (folder / name).write_bytes(content)
    file, error = server_module._read_attachment(name)
    assert file is None and expected in error and str(folder) not in error


def test_link_to_another_type_and_pipe_are_refused(server_module, folder):
    (folder / "nota.txt").write_bytes(b"x")
    (folder / "link.pdf").symlink_to("nota.txt")
    assert "Tipo di file" in server_module._read_attachment("link.pdf")[1]
    if hasattr(os, "mkfifo"):
        os.mkfifo(folder / "pipe.pdf")
        assert "non c'è" in server_module._read_attachment("pipe.pdf")[1]


def test_unreadable_file_keeps_the_path_on_stderr(server_module, folder, capsys):
    denied = PermissionError(13, "Permission denied", str(folder / "a.pdf"))
    with patch.object(Path, "open", side_effect=denied):
        error = server_module._read_attachment("a.pdf")[1]
    assert "log del server" in error and str(folder) not in error
    assert "a.pdf" in capsys.readouterr().err


def test_manifest_passes_one_optional_folder():
    manifest = json.loads((Path(__file__).parent.parent / "manifest.json").read_text(encoding="utf-8"))
    option = manifest["user_config"]["attachments_dir"]
    assert option["type"] == "directory" and option["required"] is False
    assert not option.get("multiple"), "Claude Desktop does not expand a list inside env"
    assert (manifest["server"]["mcp_config"]["env"]["FIC_ATTACHMENTS_DIR"]
            == "${user_config.attachments_dir}")
