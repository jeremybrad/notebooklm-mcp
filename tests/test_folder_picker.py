"""One pinned folder, simulated consent/Drive and an in-memory credential store."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from notebooklm_mcp.doc_refresh import (
    google_oauth_setup as setup,
    oauth_loopback as loop,
)
from notebooklm_mcp.doc_refresh.google_docs_transport import (
    CredentialLease,
    DRIVE_FILE_SCOPE,
)
from notebooklm_mcp.doc_refresh.original_setup_transport import (
    GoogleOriginalSetupTransport,
    FOLDER,
)
from tests.test_google_oauth_setup import picker_setup
from tests.test_oauth_loopback import picker_receiver, CLIENT, CODE, details

ID = "fictional_folder"
PARENT = "fictional_parent"
KEY = "setup:" + ("a" * 64)


@pytest.mark.parametrize("selection", [ID, "another_folder", "one,two", ""])
def test_folder_callback_and_url(monkeypatch, selection):
    listener, opener, _ = picker_receiver.__wrapped__(monkeypatch)
    open_ui = opener([[("picked_file_ids", selection)], [("picked_file_ids", ID)]])
    if selection == ID:
        assert (
            loop.get_folder_authorization_code(
                CLIENT, folder_id=ID, opener=open_ui, timeout=2
            )[0]
            == CODE
        )
    else:
        with pytest.raises(loop.LoopbackError, match="loopback_selection_refused"):
            loop.get_folder_authorization_code(
                CLIENT, folder_id=ID, opener=open_ui, timeout=2
            )
    query, _ = details(listener.urls[0])
    assert listener.closed and listener.accepted == 1
    assert query["file_ids"] == [ID] and query["allow_multiple"] == ["false"]
    assert query["allow_folder_selection"] == ["true"] and query["mimetypes"] == [
        FOLDER
    ]
    assert query["scope"] == [DRIVE_FILE_SCOPE] and query["code_challenge_method"] == [
        "S256"
    ]


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    real_send = httpx.Client.send
    oldargs, state, events, previous, updated = picker_setup.__wrapped__(
        tmp_path, monkeypatch
    )
    cfg = Path(oldargs[2])
    value = json.loads(cfg.read_text())
    value["destinations"] = {KEY: {"document_id": ID, "parent_id": PARENT}}
    cfg.write_text(json.dumps(value))
    args = ["select-folder", "--config", str(cfg), "--folder-id", ID]

    def select(client, *, folder_id):
        assert client == previous.client and folder_id == ID
        events.append("folder-picker")
        return ("fictional-code", "uri", "verifier")

    monkeypatch.setattr(setup, "get_folder_authorization_code", select, raising=False)

    def refresh(self, grant):
        assert grant == updated
        events.append("refresh")
        return CredentialLease(
            "fictional",
            datetime.now(timezone.utc) + timedelta(hours=1),
            frozenset([DRIVE_FILE_SCOPE]),
            grant.client.client_id,
            "fixture",
        )

    monkeypatch.setattr(setup.OAuthClient, "refresh", refresh, raising=False)

    def folder(lease, account, dest):
        assert (
            account == updated.account
            and dest.document_id == ID
            and dest.parent_id == PARENT
        )
        user = {
            "permissionId": account.permission_id,
            "emailAddress": account.email_address,
        }

        def response(req):
            assert req.method == "GET" and req.url.host == "www.googleapis.com"
            p = req.url.path
            if p.endswith("/about"):
                body = {"user": user}
            elif p.endswith("/" + ID):
                events.append("folder-metadata")
                body = {
                    "id": ID,
                    "parents": [PARENT],
                    "trashed": False,
                    "owners": [user],
                    "mimeType": FOLDER,
                    "capabilities": {"canAddChildren": True},
                }
                body.update(state.get("metadata", {}))
            elif p.endswith("/" + ID + "/permissions"):
                events.append("folder-permissions")
                body = {
                    "permissions": [
                        {
                            "id": user["permissionId"],
                            "emailAddress": user["emailAddress"],
                            "role": "owner",
                            "type": "user",
                            "deleted": False,
                        }
                    ]
                    + state.get("extra_acl", [])
                }
            else:
                pytest.fail("unexpected request")
            return httpx.Response(200, json=body)

        client = GoogleOriginalSetupTransport(
            lease, account, dest, http_transport=httpx.MockTransport(response)
        )
        # Reuse httpx.MockTransport despite the fixture's prohibition on native I/O.
        client._client.send = real_send.__get__(client._client)
        return client

    monkeypatch.setattr(setup, "GoogleOriginalSetupTransport", folder, raising=False)
    monkeypatch.setattr(
        "builtins.input", lambda _: previous.account.email_address + " " + ID
    )
    return args, state, events, previous, updated


def test_exact_folder_verified_before_one_confirmed_store(pilot, capsys):
    args, state, events, previous, updated = pilot
    assert setup.main(args) == 0
    assert events == [
        "read",
        "folder-picker",
        "exchange",
        "refresh",
        "folder-metadata",
        "folder-permissions",
        "update",
        "read",
    ]
    assert (
        state["bytes"] == updated.serialize()
        and "folder_selection_grant_stored" in capsys.readouterr().out
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"parents": ["other"]},
        {"mimeType": "text/markdown"},
        {"capabilities": {"canAddChildren": False}},
        {"id": "other"},
        {"trashed": True},
        {"owners": []},
    ],
)
def test_mismatched_folder_is_not_stored(pilot, monkeypatch, bad):
    args, state, events, previous, _ = pilot
    state["metadata"] = bad
    monkeypatch.setattr(
        "builtins.input", lambda _: pytest.fail("unexpected confirmation")
    )
    assert (
        setup.main(args) == 1
        and "update" not in events
        and state["bytes"] == previous.serialize()
    )


@pytest.mark.parametrize(
    "fault",
    [
        "shared",
        "declined",
        "different_pin",
        "ordinary_config",
        "two_pins",
        "no_permission_pin",
        "wrong_grant",
        "concurrent",
        "unknown_write",
    ],
)
def test_folder_refusal_fences(pilot, monkeypatch, capsys, fault):
    from dataclasses import replace

    args, state, events, previous, updated = pilot
    cfg = Path(args[2])
    data = json.loads(cfg.read_text())
    if fault == "shared":
        state["extra_acl"] = [{"type": "anyone"}]
    if fault == "declined":
        monkeypatch.setattr(
            "builtins.input", lambda _: previous.account.email_address + " other"
        )
    if fault == "different_pin":
        args[-1] = "other"
    if fault == "ordinary_config":
        data["destinations"] = {"repo": data["destinations"][KEY]}
    if fault == "two_pins":
        data["destinations"]["setup:" + "b" * 64] = data["destinations"][KEY]
    if fault == "no_permission_pin":
        data["permission_id"] = None
    if fault == "wrong_grant":
        state["returned"] = replace(
            updated, account=replace(updated.account, permission_id="wrong")
        )
    if fault == "concurrent":

        def confirm(_):
            state["bytes"] = replace(
                previous, refresh_token="concurrent-fixture"
            ).serialize()
            return previous.account.email_address + " " + ID

        monkeypatch.setattr("builtins.input", confirm)
    if fault == "unknown_write":
        state["mode"] = "readback_fail"
    cfg.write_text(json.dumps(data))
    assert setup.main(args) == 1
    if fault in ("different_pin", "ordinary_config", "two_pins", "no_permission_pin"):
        assert events == []
    if fault == "wrong_grant":
        assert "refresh" not in events
    if fault not in ("concurrent", "unknown_write"):
        assert "update" not in events and state["bytes"] == previous.serialize()
    out = capsys.readouterr()
    assert "folder_selection_grant_stored" not in out.out
    if fault == "unknown_write":
        assert "credential_persistence_unknown" in out.err
    if fault == "concurrent":
        assert "keychain_conflict" in out.err
    assert all(
        secret not in out.out + out.err
        for secret in (
            "fictional-code",
            "new-fictional-refresh",
            "fictional-client-secret",
        )
    )


@pytest.mark.parametrize(
    "args",
    [
        ["select-folder"],
        ["select-folder", "--file-id", ID],
        ["select-folder", "--folder-id", ID, "--file-id", ID],
        ["select-folder", "--folder-id", ID, "--client-config", "unused"],
        ["select-file", "--file-id", ID, "--folder-id", ID],
        ["enroll", "--folder-id", ID],
        ["renew", "--folder-id", ID],
        ["diagnose", "--folder-id", ID],
    ],
)
def test_mixed_selection_or_legacy_modes_fail_before_store(pilot, args):
    _, _, events, _, _ = pilot
    with pytest.raises(SystemExit) as error:
        setup.main([*args, "--config", "unused"])
    assert error.value.code == 2 and events == []


def test_unavailable_folder_does_not_store_or_retry(pilot, monkeypatch, capsys):
    args, state, events, previous, _ = pilot

    class Unavailable:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def verify_folder(self):
            events.append("unavailable")
            raise setup.TransportError("http_rejected")

    monkeypatch.setattr(setup, "GoogleOriginalSetupTransport", Unavailable)
    assert setup.main(args) == 1 and state["bytes"] == previous.serialize()
    assert events == ["read", "folder-picker", "exchange", "refresh", "unavailable"]
    assert "folder_verification_http_rejected" in capsys.readouterr().err


@pytest.mark.parametrize(
    "first,last", [(ID, ID), ("other_folder", ID), (ID, "other_folder")]
)
def test_repeated_folder_arguments_refused_before_access(pilot, first, last):
    args, _, events, _, _ = pilot
    with pytest.raises(SystemExit) as error:
        setup.main([*args[:-2], "--folder-id=" + first, "--folder-id", last])
    assert error.value.code == 2 and events == []
