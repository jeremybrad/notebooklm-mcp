"""One real Git repository, no network or credential access."""

from notebooklm_mcp.doc_refresh import nightly_pair
from pathlib import Path
from dataclasses import replace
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


@pytest.fixture
def pair_job(pilot, monkeypatch):
    args, remote, calls, root, cohort, manifest = pilot
    data = yaml.safe_load(manifest.read_text())
    docs = data["repo_overrides"][root.name]["extra_docs"]
    docs.append(dict(docs[0], path="docs/product_map.md"))
    manifest.write_text(yaml.safe_dump(data))
    info = json.loads(cohort.read_text())
    info["manifest"]["sha256"] = sha(manifest)
    cohort.write_text(json.dumps(info))
    args[2] = sha(cohort)
    args.insert(7, "file_2")
    path = root / "docs/product_map.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("old map")
    git(root, "add", "docs/product_map.md")
    git(root, "commit", "-qm", "base map")
    bundle = build_bundle(root, "HEAD", manifest_path=manifest)
    source = next(s for s in bundle.documents if s.path == "docs/product_map.md")
    other = Remote()
    other.snapshot = replace(other.snapshot, file_id="file_2")
    store = MapStore(Path(args[3]))
    bind_empty(store, source, "notebook", other.snapshot)
    publish(store, source, bundle.receipt, other)
    path.write_text("new map")
    git(root, "add", "docs/product_map.md")
    git(root, "commit", "-qm", "map update")
    path.write_text("dirty")
    config = SimpleNamespace(
        destinations=dict(nightly.load_config(Path(args[8])).destinations)
    )
    monkeypatch.setattr(nightly, "load_config", lambda *a, **kw: config)
    config.destinations[document_key(source)] = SimpleNamespace(document_id="file_2")

    def factory(*a, **kw):
        def open_remote(job, fid):
            calls.append(fid)
            return nullcontext({"file_1": remote, "file_2": other}[fid])

        return open_remote

    monkeypatch.setattr(nightly, "transport_factory", factory)
    return args, remote, other, calls, root, config


def test_pair(pair_job):
    args, first, second, calls, *_ = pair_job
    assert nightly_pair.main(["plan", *args[1:]]) == 0 and not calls
    assert nightly.main(args[:7] + args[8:]) == 1 and not calls
    assert nightly_pair.main(args) == 0
    assert (
        first.snapshot.content == b"# Second\n"
        and second.snapshot.content == b"new map"
    )
    assert nightly_pair.main(args) == 0 and first.writes == second.writes == 2
    assert calls == ["file_1", "file_2"] * 2


@pytest.mark.parametrize(
    "case", ["duplicate", "swap", "provider", "missing", "rewind", "extra", "tip"]
)
def test_pair_closed(pair_job, case, monkeypatch):
    args, _, _, calls, root, config = pair_job
    if case == "duplicate":
        args[7] = args[6]
    if case == "swap":
        args[6], args[7] = args[7], args[6]
    if case == "provider":
        list(config.destinations.values())[-1].document_id = "wrong"
    if case == "extra":
        config.destinations["extra"] = SimpleNamespace(document_id="file_3")
    if case == "missing":
        git(root, "rm", "-f", "docs/product_map.md")
        git(root, "commit", "-qm", "gone")
    if case == "rewind":
        path = Path(args[3])
        data = yaml.safe_load(path.read_text())
        data["notebooks"][root.name][nightly.KEY]["docs/product_map.md"]["verified"][
            "source"
        ]["commit"] = git(root, "commit-tree", "HEAD^{tree}", "-m", "other")
        path.write_text(yaml.safe_dump(data))
    if case == "tip":
        prior = nightly.cohort._git
        monkeypatch.setattr(
            nightly.cohort,
            "_git",
            lambda root, *a: "wrong" if a[0] == "ls-remote" else prior(root, *a),
        )
    assert nightly_pair.main(args) == 1 and not calls


@pytest.mark.parametrize("index", [0, 1])
def test_pair_pending_stops_replay(pair_job, index):
    args, first, second, calls, *_ = pair_job
    (first, second)[index].lose_response = True
    assert nightly_pair.main(args) == 1
    assert nightly_pair.main(args) == 1
    assert calls == ["file_1", "file_2"][: index + 1]


def test_pending_sibling_at_lock(pair_job, monkeypatch):
    args, first, second, calls, root, _ = pair_job
    path = Path(args[3])
    original = nightly.ForwardStore.transaction

    def race(store):
        data = yaml.safe_load(path.read_text())
        entry = data["notebooks"][root.name][nightly.KEY]["docs/product_map.md"]
        current = entry["verified"]
        entry["pending"] = dict(
            operation_id="a" * 32,
            base_sha256=current["sha256"],
            base_etag=current["etag"],
            source=dict(current["source"]),
            target_sha256="b" * 64,
        )
        if not getattr(store, "injected", False):
            store.injected = True
            path.write_text(yaml.safe_dump(data))
        return original(store)

    monkeypatch.setattr(nightly.ForwardStore, "transaction", race)
    assert nightly_pair.main(args) == 1
    assert calls == ["file_1"] and first.writes == second.writes == 1


def test_unchanged_sibling_recovery(pair_job, capsys):
    from notebooklm_mcp.doc_refresh.publication_batch import Job

    args, first, second, calls, root, config = pair_job
    git(root, "checkout", "HEAD~3", "--", "README.md")
    git(root, "commit", "-qm", "restore original README bytes")
    second.lose_response = True
    assert nightly_pair.main(args) == 1
    batch = json.loads(capsys.readouterr().out)
    assert [i["status"] for i in batch["items"]] == ["success", "failed"]
    assert batch["items"][0]["action"] == "unchanged"
    store = MapStore(Path(args[3]))
    prior = store.read()
    entries = prior.data["notebooks"][root.name][nightly.KEY]
    assert entries["docs/product_map.md"]["pending"] and first.writes == 1
    result = nightly.execute(
        "reconcile",
        [Job(root, git(root, "rev-parse", "HEAD"))],
        store,
        Path(args[4]),
        manifest_path=Path(json.loads(Path(args[1]).read_text())["manifest"]["path"]),
        config=config,
        transport_factory=nightly.transport_factory(),
    )
    assert (
        result["error"] == "individual_preflight_failed"
        and prior.raw == store.read().raw
    )
    assert calls == ["file_1", "file_2"]
