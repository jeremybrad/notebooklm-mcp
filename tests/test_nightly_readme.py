"""One real Git repository, no network or credential access."""

from contextlib import nullcontext
import hashlib
import json
from types import SimpleNamespace

import pytest
import yaml

from notebooklm_mcp.doc_refresh import nightly_readme as nightly
from notebooklm_mcp.doc_refresh.individual_publication import (
    bind_empty,
    document_key,
    publish,
)
from notebooklm_mcp.doc_refresh.publication_state import MapStore
from notebooklm_mcp.doc_refresh.source_bundle import build_bundle
from tests.test_individual_publication import selected, Remote, git


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    root, manifest = selected.__wrapped__(tmp_path)
    data = yaml.safe_load(manifest.read_text())
    docs = data["repo_overrides"][root.name]["extra_docs"]
    docs[:] = [dict(docs[0], path="README.md")]
    manifest.write_text(yaml.safe_dump(data))
    (root / "README.md").write_text("# First\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "first")
    origin = "https://github.com/example/fixture.git"
    git(root, "remote", "add", "origin", origin)
    bundle = build_bundle(root, "HEAD", manifest_path=manifest)
    (source,) = bundle.documents
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    store = MapStore(state / "map.yaml")
    remote = Remote()
    bind_empty(store, source, "notebook", remote.snapshot)
    publish(store, source, bundle.receipt, remote)
    (root / "README.md").write_text("# Second\n")
    git(root, "commit", "-qam", "second")
    (root / "README.md").write_text("uncommitted")
    receipts = tmp_path / "receipts"
    receipts.mkdir(mode=0o700)
    cohort = tmp_path / "cohort.json"
    cohort.write_text(
        json.dumps(
            dict(
                version=1,
                manifest=dict(path=str(manifest), sha256=sha(manifest)),
                repositories=[
                    dict(
                        root=str(root),
                        origin=origin,
                        branch="refs/heads/main",
                        name=root.name,
                    )
                ],
            )
        )
    )
    args = [
        "publish",
        str(cohort),
        sha(cohort),
        str(store.path),
        str(receipts),
        "notebook",
        "file_1",
        str(state / "provider.json"),
        "qualified-fixture",
    ]
    config = SimpleNamespace(
        destinations={document_key(source): SimpleNamespace(document_id="file_1")}
    )
    calls = []
    monkeypatch.setattr(nightly, "load_config", lambda *a, **kw: config)

    def factory(*a, **kw):
        def open_remote(job, fid):
            calls.append(fid)
            return nullcontext(remote)

        return open_remote

    monkeypatch.setattr(nightly, "transport_factory", factory)
    original = nightly.cohort._git

    def fake(root, *args):
        if args[0] == "ls-remote":
            return git(root, "rev-parse", "HEAD") + "\trefs/heads/main"
        if args[0] == "fetch":
            assert args[-1] == "refs/heads/main:refs/remotes/origin/main"
            return git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
        return original(root, *args)

    monkeypatch.setattr(nightly.cohort, "_git", fake)
    return args, remote, calls, root, cohort, manifest


def test_dry_changed_then_unchanged(pilot):
    args, remote, calls, *_ = pilot
    assert nightly.main(["plan", *args[1:]]) == 0
    assert not calls
    assert nightly.main(args) == 0
    assert remote.snapshot.content == b"# Second\n"
    assert nightly.main(args) == 0
    assert remote.writes == 2  # first fixture seed + second revision


@pytest.mark.parametrize(
    "case",
    [
        "pin",
        "manifest",
        "branch",
        "extra",
        "origin",
        "file",
        "notebook",
        "rewind",
        "missing",
    ],
)
def test_closed(pilot, case):
    args, remote, calls, root, cohort, manifest = pilot
    if case == "pin":
        args[2] = "0" * 64
    if case == "manifest":
        manifest.write_text("changed")
    if case == "origin":
        git(root, "remote", "set-url", "origin", "https://github.com/other/fixture.git")
    if case == "file":
        args[6] = "other"
    if case == "notebook":
        args[5] = "other"
    if case == "rewind":
        git(
            root,
            "checkout",
            "-fq",
            git(root, "commit-tree", "HEAD^{tree}", "-m", "unrelated"),
        )
    if case == "missing":
        git(root, "rm", "-f", "README.md")
        git(root, "commit", "-qm", "gone")
    if case in {"extra", "branch"}:
        data = json.loads(cohort.read_text())
        if case == "extra":
            data["repositories"] *= 2
        else:
            data["repositories"][0]["branch"] = "refs/heads/dev"
        cohort.write_text(json.dumps(data))
        args[2] = sha(cohort)
    assert nightly.main(args) != 0
    assert not calls


@pytest.mark.parametrize("failure", ["fetch", "ls-remote"])
def test_no_stale_fallback(pilot, monkeypatch, failure):
    args, _, calls, root, *_ = pilot
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    prior = nightly.cohort._git

    def fail(repo, *command):
        if command[0] == failure:
            if failure == "fetch":
                raise nightly.cohort.CohortError("fixture")
            return "0" * 40 + "\trefs/heads/main"
        return prior(repo, *command)

    monkeypatch.setattr(nightly.cohort, "_git", fail)
    assert nightly.main(args) != 0
    assert not calls


def test_external_edit(pilot):
    args, remote, *_ = pilot
    remote.snapshot = nightly_snapshot = type(remote.snapshot)(
        "file_1", '"external"', b"edit"
    )
    assert nightly.main(args) != 0
    assert remote.snapshot == nightly_snapshot and remote.writes == 1


def test_lost_response_never_replayed(pilot):
    args, remote, calls, *_ = pilot
    remote.lose_response = True
    assert nightly.main(args) != 0
    assert nightly.main(args) != 0
    assert calls == ["file_1"] and remote.writes == 2


@pytest.mark.parametrize("evidence", [" ", "bad\nref", "x" * 1025])
@pytest.mark.parametrize("mode", ["plan", "publish"])
def test_invalid_evidence(pilot, evidence, mode):
    args, _, calls, *_ = pilot
    assert nightly.main([mode, *args[1:-1], evidence]) != 0
    assert not calls


def test_mixed_map(pilot):
    from pathlib import Path
    from notebooklm_mcp.doc_refresh.publication_state import bind_empty as bind_doc
    from tests.test_drive_publication import document

    args, _, calls, root, *_ = pilot
    bind_doc(MapStore(Path(args[3])), root.name, "notebook", document())
    assert nightly.main(args) != 0
    assert not calls


def test_pending_between_plan_reads(pilot, monkeypatch):
    from pathlib import Path

    args, remote, calls, *_ = pilot
    path = Path(args[3])
    before = path.read_bytes()
    remote.lose_response = True
    assert nightly.main(args) != 0
    pending = path.read_bytes()
    assert pending != before
    path.write_bytes(before)
    original = nightly.execute

    def concurrent(*a, **kw):
        path.write_bytes(pending)
        return original(*a, **kw)

    monkeypatch.setattr(nightly, "execute", concurrent)
    assert nightly.main(["plan", *args[1:]]) != 0
    assert calls == ["file_1"]
