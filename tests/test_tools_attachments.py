"""Mock-only tests for attachments on received documents. No real FIC API calls."""

import asyncio
import importlib
import json
import os
import sys
import threading
from pathlib import Path

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.exceptions import ApiException
from fattureincloud_python_sdk.models.received_document import ReceivedDocument

PDF = b"%PDF-1.4 prova"
URL = "https://example.invalid/a.pdf"
UPLOADED = "tok"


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
    api.upload_received_document_attachment.return_value.data.attachment_token = UPLOADED
    with patch.object(server_module, "received_api", api):
        yield api


def _call(server, tool, **arguments):
    return json.loads(asyncio.run(server.call_tool(tool, arguments))[0].text)


@pytest.mark.parametrize("tool, arguments, write", [
    ("create_received_document", {"supplier_name": "Acme Ltd", "amount_net": 10}, "create_received_document"),
    ("update_received_document", {"document_id": 99}, "modify_received_document"),
])
def test_a_call_cancelled_during_the_upload_writes_nothing(server_module, fic, tool, arguments, write):
    """A client that gives up on a slow upload tries again: the first call must not go on."""
    fic.get_received_document.return_value = MagicMock(data=_doc())
    uploaded = fic.upload_received_document_attachment.return_value

    async def scenario():
        loop, over = asyncio.get_running_loop(), threading.Event()
        call = asyncio.create_task(server_module.call_tool(tool, {**arguments, "attachment_path": "a.pdf"}))
        call.add_done_callback(lambda _: over.set())

        def slow_upload(**_):
            loop.call_soon_threadsafe(call.cancel)
            over.wait(1)
            return uploaded

        fic.upload_received_document_attachment.side_effect = slow_upload
        await asyncio.wait([call])
        return call.cancelled()

    assert asyncio.run(scenario()) and not getattr(fic, write).called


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


def test_dots_after_a_link_start_from_where_it_leads(monkeypatch, server_module, folder, tmp_path):
    """Read as text, `alias/..` is another folder: another invoice would be attached."""
    (folder / "2026" / "12").mkdir(parents=True)
    (folder / "2026" / "a.pdf").write_bytes(PDF + b" 2026")
    (folder / "alias").symlink_to("2026/12")
    assert server_module._read_attachment("alias/../a.pdf")[0] == ("a.pdf", PDF + b" 2026")
    server = _load(monkeypatch, tmp_path, f"{folder}/alias/..")
    assert server._read_attachment("a.pdf")[0] == ("a.pdf", PDF + b" 2026")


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


def test_outside_the_folder_nothing_is_looked_up(server_module, folder, tmp_path, monkeypatch):
    """On Windows, resolving a network path is enough to log in to that host."""
    seen, resolve = [], Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, **kw: seen.append(self) or resolve(self, **kw))
    for path in ("//host/share/a.pdf", str(tmp_path / "Altro" / "a.pdf"), "../Altro/a.pdf"):
        assert "fuori dalla cartella" in server_module._read_attachment(path)[1]
    assert set(seen) == {folder}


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


def test_upload_sends_name_and_content(server_module):
    """Through the real SDK method: the content alone would travel without an extension."""
    client = server_module.received_api.api_client
    with patch.object(client, "call_api", side_effect=ApiException(status=422, reason="No")) as call:
        token, error = server_module._upload_attachment(("a.pdf", PDF))
    assert token is None and "422" in error
    assert call.call_args.args[4] == [("filename", "a.pdf"), ("attachment", ("a.pdf", PDF, "application/pdf"))]
    assert call.call_args.kwargs["_request_timeout"] == 60


# --- create_received_document

NEW = {"supplier_name": "Acme Ltd", "amount_net": 10, "date": "2026-01-10"}
RATE = {"id": 3, "amount": 10.0, "due_date": "2026-01-10", "status": "not_paid"}


def _doc(**over):
    return ReceivedDocument.from_dict({
        "id": 99, "type": "expense", "invoice_number": "N-1", "e_invoice": False,
        "amount_net": 10.0, "amount_vat": 0.0, "entity": {"id": 7, "name": "Acme Ltd"},
        "payments_list": [RATE], **over})


def _create(server, fic, created=None, stored=None, **arguments):
    fic.create_received_document.side_effect = [created or MagicMock(data=_doc())]
    fic.get_received_document.side_effect = [stored or MagicMock(data=_doc(attachment_url=URL))]
    return _call(server, "create_received_document", **{**NEW, "attachment_path": "a.pdf", **arguments})


def _created_body(fic):
    return fic.create_received_document.call_args.kwargs["create_received_document_request"]["data"]


def test_create_attaches_the_file(server_module, fic):
    out = _create(server_module, fic)
    assert out["success"] and out["attachment"] is True and out["attachment_name"] == "a.pdf"
    assert "warning" not in out and URL not in json.dumps(out)
    upload = fic.upload_received_document_attachment
    assert upload.call_args.kwargs["attachment"] == ("a.pdf", PDF) and upload.call_count == 1
    assert _created_body(fic)["attachment_token"] == UPLOADED


def test_create_does_not_wait_forever_for_the_check(server_module, fic):
    """The expense exists by then: a client that gives up would register it again."""
    _create(server_module, fic)
    assert fic.get_received_document.call_args.kwargs["_request_timeout"] == 5


def test_create_without_a_file_is_unchanged(server_module, fic):
    out = _create(server_module, fic, attachment_path=None)
    assert out["success"] and "attachment" not in out and "attachment_name" not in out
    assert "attachment_token" not in _created_body(fic)
    assert [c[0] for c in fic.method_calls] == ["create_received_document"]


def test_create_checks_the_file_before_any_call(server_module, fic):
    with patch.object(server_module, "fetch_cost_centers") as centers, \
         patch.object(server_module, "resolve_payment_account") as account:
        out = _create(server_module, fic, attachment_path="assente.pdf", cost_center="X",
                      paid_date="2026-01-10", payment_account=1)
    assert out["success"] is False
    assert not (centers.called or account.called or fic.method_calls)


@pytest.mark.parametrize("failure", [ApiException(status=422, reason="Extension not valid"), None])
def test_create_stops_when_the_upload_fails(server_module, fic, failure):
    fic.upload_received_document_attachment.side_effect = failure
    fic.upload_received_document_attachment.return_value.data.attachment_token = None
    out = _create(server_module, fic)
    assert out["success"] is False and "La spesa non è stata creata" in out["error"]
    assert not fic.create_received_document.called


@pytest.mark.parametrize("failure, doubtful", [
    (ApiException(status=422, reason="No"), False),
    (ApiException(status=502, reason="Bad Gateway"), True),
    (ConnectionResetError("/percorso/locale"), True),
])
def test_create_that_fails_after_the_upload(server_module, fic, failure, doubtful):
    out = _create(server_module, fic, created=failure)
    assert out["success"] is False and fic.create_received_document.call_count == 1
    assert ("list_received_documents" in out["error"]) is doubtful
    assert "/percorso" not in out["error"]


@pytest.mark.parametrize("stored, value, text", [
    (MagicMock(data=_doc()), False, "update_received_document"),
    (RuntimeError("boom"), None, "verificare"),
])
def test_create_without_a_confirmed_attachment(server_module, fic, stored, value, text):
    # the installment stored differs too: its warning must survive
    created = MagicMock(data=_doc(payments_list=[{**RATE, "amount": 5.0}]))
    out = _create(server_module, fic, created=created, stored=stored)
    assert out["success"] is True and out["attachment"] is value
    assert "La rata salvata differisce" in out["warning"] and text in out["warning"]
    assert "non registrarla di nuovo" in out["warning"]


# --- update_received_document

def _update(server, fic, before, after=None, put_error=None, meanwhile=None, **arguments):
    """`before` is read twice, around the upload: `meanwhile` is what the second read finds."""
    fic.get_received_document.side_effect = [
        r if isinstance(r, Exception) else MagicMock(data=r)
        for r in (before, meanwhile or before, after or before)]
    fic.modify_received_document.side_effect = put_error
    fic.list_received_documents.return_value = MagicMock(data=[], last_page=1)
    return _call(server, "update_received_document",
                 **{"document_id": 99, "attachment_path": "a.pdf", **arguments})


def _sent(fic):
    return fic.modify_received_document.call_args.kwargs["modify_received_document_request"]["data"]


def test_update_attaches_the_file_alone(server_module, fic):
    out = _update(server_module, fic, _doc(), _doc(attachment_url=URL))
    assert out["success"] and out["changes"] == {} and "warning" not in out
    assert out["attachment"] is True and out["attachment_name"] == "a.pdf"
    sent = _sent(fic)
    assert sent["attachment_token"] == UPLOADED and sent["entity"]["id"] == 7
    assert sent["payments_list"][0]["id"] == 3
    assert "invoice_number" not in sent and "items_list" not in sent
    # bounded from the upload on, and no search for duplicates of a number nobody changed
    reads = [c.kwargs.get("_request_timeout") for c in fic.get_received_document.call_args_list]
    assert reads == [None, 5, 5]
    assert not fic.list_received_documents.called


@pytest.mark.parametrize("before, meanwhile", [
    ({}, {"attachment_url": URL}),
    ({}, {"payments_list": [{**RATE, "status": "paid", "paid_date": "2026-01-12"}]}),
    # another file in place of the one there: only the date of the last change tells
    ({"attachment_url": URL, "updated_at": "2026-01-12 10:00:00"},
     {"attachment_url": f"{URL}?v=2", "updated_at": "2026-01-12 10:00:30"}),
])
def test_update_refuses_a_document_changed_during_the_upload(server_module, fic, before, meanwhile):
    out = _update(server_module, fic, _doc(**before), meanwhile=_doc(**meanwhile), replace_attachment=True)
    assert out["success"] is False and "durante il caricamento" in out["error"]
    assert not fic.modify_received_document.called


def test_update_accepts_a_temporary_address_that_changes_by_itself(server_module, fic):
    out = _update(server_module, fic, _doc(attachment_url=URL), meanwhile=_doc(attachment_url=f"{URL}?v=2"),
                  replace_attachment=True)
    assert out["success"] is True and fic.modify_received_document.call_count == 1


def test_update_attaches_the_file_with_a_number(server_module, fic):
    out = _update(server_module, fic, _doc(), _doc(attachment_url=URL, invoice_number="N-2"),
                  invoice_number="N-2")
    assert out["changes"] == {"invoice_number": {"old": "N-1", "new": "N-2"}} and out["attachment"] is True
    assert _sent(fic)["invoice_number"] == "N-2" and _sent(fic)["attachment_token"] == UPLOADED
    # the search for duplicates runs after the write: it must not hold the answer back
    assert fic.list_received_documents.call_args.kwargs["_request_timeout"] == 5


@pytest.mark.parametrize("before, arguments, expected", [
    ({"attachment_url": URL}, {}, "replace_attachment"),
    ({"attachment_url": URL}, {"replace_attachment": "false"}, "replace_attachment"),
    ({"e_invoice": True}, {"replace_attachment": True}, "SDI"),
    ({"e_invoice": None}, {"replace_attachment": True}, "e_invoice"),
])
def test_update_refuses_without_uploading(server_module, fic, before, arguments, expected):
    out = _update(server_module, fic, _doc(**before), **arguments)
    assert out["success"] is False and expected in out["error"]
    assert not fic.upload_received_document_attachment.called and not fic.modify_received_document.called


@pytest.mark.parametrize("arguments, expected", [
    ({"attachment_path": "assente.pdf"}, "non c'è"),
    ({"attachment_path": None, "replace_attachment": True, "invoice_number": "N-2"}, "attachment_path"),
    ({"attachment_path": None}, "attachment_path"),
])
def test_update_refuses_before_any_call(server_module, fic, arguments, expected):
    out = _update(server_module, fic, _doc(), **arguments)
    assert out["success"] is False and expected in out["error"] and not fic.method_calls


@pytest.mark.parametrize("before, after, warned", [
    (URL, "https://example.invalid/b.pdf", False),
    (URL, URL, True),
    (None, URL, False),
])
def test_update_replaces_the_attachment(server_module, fic, before, after, warned):
    out = _update(server_module, fic, _doc(attachment_url=before), _doc(attachment_url=after),
                  replace_attachment=True)
    assert out["attachment"] is True and ("rimasto quello di prima" in out.get("warning", "")) is warned


@pytest.mark.parametrize("after, value", [(_doc(), False), (RuntimeError("boom"), None)])
def test_update_without_a_confirmed_attachment(server_module, fic, after, value):
    out = _update(server_module, fic, _doc(), after)
    assert out["success"] is True and out["attachment"] is value and out["warning"]


def test_update_stops_when_the_upload_fails(server_module, fic):
    fic.upload_received_document_attachment.side_effect = ApiException(status=500, reason="Boom")
    out = _update(server_module, fic, _doc(), invoice_number="N-2")
    assert out["success"] is False and "non è stato modificato" in out["error"]
    assert not fic.modify_received_document.called


def test_update_stops_when_the_document_cannot_be_read_again(server_module, fic):
    out = _update(server_module, fic, _doc(), meanwhile=TimeoutError("/home/someone"))
    assert out["success"] is False and "non è stato modificato" in out["error"]
    assert "someone" not in out["error"] and not fic.modify_received_document.called


def test_update_that_fails_after_the_upload(server_module, fic):
    out = _update(server_module, fic, _doc(), put_error=ApiException(status=422, reason="No"))
    assert out["success"] is False and fic.modify_received_document.call_count == 1
    assert fic.get_received_document.call_count == 2
