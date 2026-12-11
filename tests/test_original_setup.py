"""Only local Git fixtures, a simulated Drive and nonsecret configuration."""

import json
from contextlib import contextmanager

import pytest
import yaml

from notebooklm_mcp.doc_refresh import original_setup as setup
from notebooklm_mcp.doc_refresh import publication_credentials as provider
from notebooklm_mcp.doc_refresh.individual_publication import Snapshot, document_key
from notebooklm_mcp.doc_refresh.source_bundle import build_bundle
from tests.test_individual_publication import selected as selected_fixture, git
from tests.test_publication_credentials import configuration


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    root, manifest = selected_fixture.__wrapped__(tmp_path)
    data = yaml.safe_load(manifest.read_text())
    docs = data["repo_overrides"][root.name]["extra_docs"]
    docs.pop()
    manifest.write_text(yaml.safe_dump(data))
    commit = git(root, "rev-parse", "HEAD")
    (source,) = build_bundle(root, commit, manifest_path=manifest).documents
    key = document_key(source)
    config = configuration(tmp_path, "setup:" + key)
    state = tmp_path / "LocalWork" / "Codex" / "one-original" / "state"
    state.mkdir(mode=0o700, parents=True)
    return dict(
        repo=root,
        commit=commit,
        manifest=manifest,
        state=state,
        path=source.path,
        notebook="notebook_1",
        config=config,
        folder="synthetic-doc",
        sha256=setup.digest(source.text.encode()),
    ), key


class Remote:
    def __init__(self):
        self.creates = 0
        self.lost = False
        self.content = b""
        self.enabled = True

    def check_folder(self, title, key, *, collision):
        assert title.endswith(".md") and len(key) == 64
        if not self.enabled:
            raise ValueError("destination rejected")

    def reserve_id(self):
        return "new_file"

    def create_empty(self, file_id, title, key, nonce):
        assert file_id == "new_file"
        self.creates += 1
        if self.lost:
            raise ValueError("ambiguous outcome")

    def read_created(self, file_id, title, key, nonce):
        return Snapshot(file_id, '"first"', self.content)


def wire(monkeypatch, remote):
    @contextmanager
    def factory(*args):
        yield remote

    monkeypatch.setattr(setup, "setup_transport", factory)


def test_create_verifies_and_binds_empty(pilot, monkeypatch):
    args, key = pilot
    remote = Remote()
    wire(monkeypatch, remote)
    setup.run("create", **args)
    output = provider.load_config(args["state"] / "provider.json", live=True)
    assert set(output.destinations) == {key}
    assert output.destinations[key].document_id == "new_file"
    assert output.destinations[key].parent_id == args["folder"]
    bindings = yaml.safe_load((args["state"] / "publication-map.yaml").read_text())[
        "notebooks"
    ]
    assert (
        bindings[args["repo"].name]["drive_documents"][args["path"]]["file_id"]
        == "new_file"
    )
    with pytest.raises(ValueError):
        setup.run("create", **args)
    assert remote.creates == 1


def test_lost_create_recovery_is_read_only(pilot, monkeypatch):
    args, _ = pilot
    remote = Remote()
    wire(monkeypatch, remote)
    remote.lost = True
    with pytest.raises(ValueError):
        setup.run("create", **args)
    assert (args["state"] / "intent.json").is_file()
    assert not (args["state"] / "publication-map.yaml").exists()
    with pytest.raises(ValueError):
        setup.run("create", **args)
    setup.run("recover", **args)
    assert remote.creates == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("folder", "wrong"),
        ("sha256", "0" * 64),
        ("path", "wrong.md"),
        ("commit", "HEAD"),
    ],
)
def test_scope_refuses_before_transport(pilot, monkeypatch, field, value):
    args, _ = pilot
    args[field] = value
    monkeypatch.setattr(
        setup, "setup_transport", lambda *a: pytest.fail("unexpected credential access")
    )
    with pytest.raises(ValueError):
        setup.run("create", **args)


def test_bad_folder_or_child_is_never_bound(pilot, monkeypatch):
    args, _ = pilot
    remote = Remote()
    wire(monkeypatch, remote)
    remote.enabled = False
    with pytest.raises(ValueError):
        setup.run("create", **args)
    assert remote.creates == 0
    remote.enabled = True
    remote.content = b"unexpected"
    with pytest.raises(ValueError):
        setup.run("create", **args)
    assert remote.creates == 1 and not (args["state"] / "publication-map.yaml").exists()


@pytest.mark.parametrize(
    "fault,ok",
    [
        (None, True),
        ("wrong_account", False),
        ("parent_acl", False),
        ("folder_moved", False),
        ("cannot_add", False),
        ("collision", False),
        ("incomplete", False),
        ("wrong_type", False),
        ("child_acl", False),
        ("wrong_child", False),
        ("content_changed", False),
        ("etag_changed", False),
    ],
)
def test_cli_fixed_http_contract(pilot, monkeypatch, fault, ok):
    from datetime import datetime, timedelta, timezone
    import httpx
    from notebooklm_mcp.doc_refresh.google_docs_transport import (
        AccountExpectation,
        CredentialLease,
        DRIVE_FILE_SCOPE,
    )
    from notebooklm_mcp.doc_refresh.original_setup_transport import (
        GoogleOriginalSetupTransport,
    )

    args, key = pilot
    account = AccountExpectation("owner", "fixture@example.invalid")
    user = {
        "permissionId": account.permission_id,
        "emailAddress": account.email_address,
    }
    owner = {
        "id": "owner",
        "emailAddress": account.email_address,
        "role": "owner",
        "type": "user",
        "deleted": False,
    }
    posts = []
    observed = []

    def handle(req):
        p = req.url.path
        observed.append((req.method, p))
        assert req.url.host == "www.googleapis.com"
        assert "cookie" not in req.headers

        def resp(data):
            return httpx.Response(200, json=data)

        if p.endswith("/about"):
            return resp({"user": {} if fault == "wrong_account" else user})
        if p.endswith("/permissions"):
            if fault in ("parent_acl", "child_acl") and ("synthetic-doc" in p) == (
                fault == "parent_acl"
            ):
                return resp({"permissions": [owner, {"type": "anyone"}]})
            return resp({"permissions": [owner]})
        if p.endswith("/synthetic-doc"):
            return resp(
                dict(
                    id="synthetic-doc",
                    mimeType="application/vnd.google-apps.folder",
                    trashed=False,
                    parents=[
                        "moved" if fault == "folder_moved" else "fictional-parent"
                    ],
                    owners=[user],
                    capabilities={"canAddChildren": fault != "cannot_add"},
                )
            )
        if p.endswith("/generateIds"):
            return resp({"ids": ["new_file"]})
        if p.endswith("/files") and req.method == "GET":
            assert "'synthetic-doc' in parents" in req.url.params["q"]
            return resp(
                {
                    "files": [{"id": "old"}] if fault == "collision" else [],
                    "incompleteSearch": fault == "incomplete",
                }
            )
        if p.endswith("/files") and req.method == "POST":
            assert (args["state"] / "intent.json").exists()
            data = json.loads(req.content)
            posts.append(data)
            assert (
                data["parents"] == ["synthetic-doc"]
                and data["mimeType"] == "text/markdown"
                and data["id"] == "new_file"
            )
            return resp({"id": "new_file"})
        assert p.endswith("/new_file") and req.method == "GET"
        if "/v2/" in p:
            reread = observed.count(("GET", "/drive/v2/files/new_file")) > 1
            etag = '"changed"' if fault == "etag_changed" and reread else '"stable"'
            return resp({"id": "new_file", "etag": etag})
        if req.url.params.get("alt") == "media":
            return httpx.Response(
                200, content=b"oops" if fault == "content_changed" else b""
            )
        item = dict(
            posts[0], trashed=False, owners=[user], capabilities={"canEdit": True}
        )
        if fault == "wrong_type":
            item["mimeType"] = "application/vnd.google-apps.document"
        if fault == "wrong_child":
            item["appProperties"] = {}
        return resp(item)

    @contextmanager
    def factory(cfg, key, folder):
        lease = CredentialLease(
            "fictional",
            datetime.now(timezone.utc) + timedelta(hours=1),
            frozenset({DRIVE_FILE_SCOPE}),
            "fixture",
            "test",
        )
        with GoogleOriginalSetupTransport(
            lease,
            account,
            cfg.destinations["setup:" + key],
            http_transport=httpx.MockTransport(handle),
        ) as t:
            yield t

    monkeypatch.setattr(setup, "setup_transport", factory)
    argv = ["create"]
    for k, v in args.items():
        argv += ["--" + k, str(v)]
    assert setup.main(argv) == (0 if ok else 1)
    assert len(posts) == (
        1
        if fault
        in (
            None,
            "wrong_type",
            "child_acl",
            "wrong_child",
            "content_changed",
            "etag_changed",
        )
        else 0
    )
    assert (args["state"] / "publication-map.yaml").exists() == ok
    assert all(method in ("GET", "POST") for method, _ in observed)
    if ok:
        # Checking ownership before the first ETag would admit a move in that gap.
        assert observed.index(("GET", "/drive/v2/files/new_file")) < observed.index(
            ("GET", "/drive/v3/files/new_file/permissions")
        )


@pytest.mark.parametrize(
    "key,folder", [("0" * 64, "wrong_folder"), ("1" * 64, "synthetic-doc")]
)
def test_provider_refuses_wrong_setup_pin_before_store(pilot, monkeypatch, key, folder):
    args, _ = pilot
    cfg = provider.load_config(args["config"], live=True, setup=True)
    monkeypatch.setattr(
        provider,
        "_verified_credential",
        lambda c: pytest.fail("unexpected credential read"),
    )
    with (
        pytest.raises(provider.ProviderError),
        provider.setup_transport(cfg, key, folder),
    ):
        pytest.fail("unexpected transport")


def test_setup_map_hands_off_to_existing_conditional_publisher(pilot, monkeypatch):
    from notebooklm_mcp.doc_refresh.individual_publication import publish
    from notebooklm_mcp.doc_refresh.publication_state import MapStore

    args, _ = pilot
    remote = Remote()
    wire(monkeypatch, remote)
    setup.run("create", **args)
    artifact = build_bundle(
        args["repo"], args["commit"], manifest_path=args["manifest"]
    )
    (source,) = artifact.documents

    class Media:
        def __init__(self):
            self.content = b""
            self.writes = 0

        def read(self, ident):
            assert ident == "new_file"
            return Snapshot(
                ident, '"second"' if self.writes else '"first"', self.content
            )

        def write(self, ident, content, etag):
            assert ident == "new_file" and etag == '"first"' and self.writes == 0
            self.content = content
            self.writes += 1

    media = Media()
    store = MapStore(args["state"] / "publication-map.yaml")
    publish(store, source, artifact.receipt, media)
    assert media.content == source.text.encode() and media.writes == 1
    assert (
        publish(store, source, artifact.receipt, media) == "unchanged"
        and media.writes == 1
    )


@pytest.mark.parametrize("placement", ["another_repo", "outside_localwork"])
def test_rejects_unapproved_state_before_any_side_effect(
    pilot, tmp_path, monkeypatch, placement
):
    args, _ = pilot
    parent = (
        args["state"].parent if placement == "another_repo" else tmp_path / "mirror"
    )
    parent.mkdir(exist_ok=True)
    if placement == "another_repo":
        git(parent, "init", "-q")
    bad = parent / "bad"
    bad.mkdir(mode=0o700)
    args["state"] = bad
    remote = Remote()
    wire(monkeypatch, remote)
    with pytest.raises(ValueError):
        setup.run("create", **args)
    assert not list(bad.iterdir()) and remote.creates == 0


def test_native_destination_name_is_not_reserved(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from pathlib import Path

    name = "setup-" + "1" * 64
    cfg = provider.load_config(configuration(tmp_path, name), live=True)

    class Reached(Exception):
        pass

    def native(c):
        raise Reached()

    monkeypatch.setattr(provider, "_verified_credential", native)
    with (
        pytest.raises(Reached),
        provider.transport_factory(cfg)(
            SimpleNamespace(repo=Path(name)), "synthetic-doc"
        ),
    ):
        pass


@pytest.mark.parametrize("mismatch", ["commit", "blob", "sha256"])
def test_first_publication_pin_survives_provider_handoff(pilot, monkeypatch, mismatch):
    from types import SimpleNamespace
    from dataclasses import replace
    from notebooklm_mcp.doc_refresh import google_markdown_transport as markdown

    args, key = pilot
    wire(monkeypatch, Remote())
    setup.run("create", **args)
    cfg = provider.load_config(args["state"] / "provider.json", live=True)
    artifact = build_bundle(
        args["repo"], args["commit"], manifest_path=args["manifest"]
    )
    (source,) = artifact.documents

    class Media:
        def __init__(self):
            self.content = b""
            self.writes = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def read(self, ident):
            return Snapshot(ident, f'"rev{self.writes}"', self.content)

        def write(self, ident, data, etag):
            assert etag == self.read(ident).etag
            self.writes += 1
            self.content = data

    media = Media()
    monkeypatch.setattr(provider, "_verified_credential", lambda c: (None, None))
    monkeypatch.setattr(markdown, "GoogleMarkdownTransport", lambda *a, **k: media)
    factory = provider.transport_factory(
        cfg, individual=True, conditional_write_evidence="fixture only"
    )
    from notebooklm_mcp.doc_refresh.individual_publication import publish
    from notebooklm_mcp.doc_refresh.publication_state import MapStore, StateError

    store = MapStore(args["state"] / "publication-map.yaml")
    original = SimpleNamespace(revision=args["commit"], source=source)
    mismatched = {
        "commit": SimpleNamespace(revision="0" * 40, source=source),
        "blob": SimpleNamespace(
            revision=args["commit"], source=replace(source, source_revision="0" * 40)
        ),
        "sha256": SimpleNamespace(
            revision=args["commit"], source=replace(source, text="# Different bytes")
        ),
    }[mismatch]
    with factory(mismatched, "new_file") as t:
        with pytest.raises(ValueError, match="planner_guard"):
            t.read("new_file")
    assert media.writes == 0
    with factory(original, "new_file") as t:
        assert publish(store, source, artifact.receipt, t) == "replace_bytes"
    assert media.content == source.text.encode() and media.writes == 1
    # Once established, exercise a genuine next fixture revision through the normal
    # map/ETag publisher, including refusal of a nonempty, manually changed base.
    (args["repo"] / source.path).write_bytes(b"# Next fixture revision\r\n")
    git(args["repo"], "commit", "-qam", "new fixture revision")
    rev = git(args["repo"], "rev-parse", "HEAD")
    updated = build_bundle(args["repo"], rev, manifest_path=args["manifest"])
    (new_source,) = updated.documents
    nextjob = SimpleNamespace(revision=rev, source=new_source)
    media.content = b"# drift"
    with (
        factory(nextjob, "new_file") as t,
        pytest.raises(StateError, match="Remote manual edit"),
    ):
        publish(store, new_source, updated.receipt, t)
    assert media.writes == 1
    media.content = source.text.encode()
    with factory(nextjob, "new_file") as t:
        assert publish(store, new_source, updated.receipt, t) == "replace_bytes"
    assert media.writes == 2 and media.content == new_source.text.encode()
