"""Offline fixtures for the configurable nightly runner and body comparisons."""
import hashlib
from pathlib import Path

import pytest

from tests.test_individual_status import inputs, NOW
from tests.test_nightly_readme import pilot, pair_job  # noqa: F401


def arguments(args):
    return [*args[:6], *args[8:], "--original", "README.md", "file_1",
            "--original", "docs/product_map.md", "file_2"]


def test_explicit_set(pair_job):
    from notebooklm_mcp.doc_refresh import nightly_documents
    args, first, second, calls, *_ = pair_job
    argv = arguments(args)
    assert nightly_documents.main(["plan", *argv[1:]]) == 0
    assert not calls
    assert nightly_documents.main(argv) == 0
    assert first.snapshot.content == b"# Second\n"
    assert second.snapshot.content == b"new map"
    assert nightly_documents.main(argv) == 0
    assert first.writes == second.writes == 2


@pytest.mark.parametrize("change", ["duplicate", "alias", "extra", "missing", "wrong", "traversal"])
def test_fail_before_provider(pair_job, change):
    from notebooklm_mcp.doc_refresh import nightly_documents
    args, _, _, calls, *_ = pair_job
    argv = arguments(args)
    if change == "duplicate":
        argv += argv[-3:]
    elif change == "alias":
        argv[-1] = "file_1"
    elif change == "extra":
        argv += ["--original", "extra.md", "file_3"]
    elif change == "missing":
        argv = argv[:-3]
    elif change == "wrong":
        argv[-1] = "file_3"
    else:
        argv[-2] = "../map.md"
    assert nightly_documents.main(argv) == 1
    assert not calls


def test_observation(tmp_path):
    from notebooklm_mcp.doc_refresh.individual_status import compare_bodies, reduce_status
    selected, notebooks = inputs()
    entry = notebooks["C099"]["drive_documents"]["a.md"]
    raw = b"sample\r\n"
    body = tmp_path / "body"
    body.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    selected[0]["sha256"] = entry["verified"]["sha256"] = sha
    capture = ["C099", "a.md", "fictional_notebook", "fictional_file", "row", NOW, str(body)]

    def compare(*captures):
        result = reduce_status(selected, notebooks, [], now=NOW)
        compare_bodies(result, captures)
        return result["items"][0]

    assert compare(capture)["body_comparison"] == "source_unbound"
    entry["notebook"] = {"source_id": "row", "sha256": sha, "evidence": "fixture"}
    row = compare(capture)
    assert row["body_comparison"] == "exact_match"
    assert "receipt_missing" in row["problems"]
    assert row["observation_evidence_at"] is None
    assert "sample" not in str(row)
    body.write_bytes(b"sample\n")
    assert compare(capture)["body_comparison"] == "body_differs"
    for index in range(6):
        bad = capture.copy()
        bad[index] = "other" if index < 5 else "2099-01-01T00:00:00Z"
        with pytest.raises(ValueError):
            compare(bad)
    with pytest.raises(ValueError):
        compare(capture, capture)


def test_five_originals_and_pending_sibling(pair_job, monkeypatch):
    from contextlib import nullcontext
    from dataclasses import replace
    import json
    from types import SimpleNamespace
    import yaml

    from notebooklm_mcp.doc_refresh import nightly_documents, nightly_readme
    from notebooklm_mcp.doc_refresh.individual_publication import bind_empty, document_key, publish
    from notebooklm_mcp.doc_refresh.publication_state import MapStore
    from notebooklm_mcp.doc_refresh.source_bundle import build_bundle
    from tests.test_individual_publication import git, Remote
    from tests.test_nightly_readme import sha

    args, first, second, calls, root, config = pair_job
    argv = arguments(args)
    cohort = Path(args[1])
    info = json.loads(cohort.read_text())
    manifest = Path(info["manifest"]["path"])
    data = yaml.safe_load(manifest.read_text())
    docs = data["repo_overrides"][root.name]["extra_docs"]
    remotes = {"file_1": first, "file_2": second}
    extra = {"docs/guide.md": "file_3", "docs/nested/guide.md": "file_4", "other.md": "file_5"}
    for path, fid in extra.items():
        docs.append(dict(docs[0], path=path))
        (root / path).parent.mkdir(exist_ok=True, parents=True)
        (root / path).write_text("base")
        argv.extend(["--original", path, fid])
    manifest.write_text(yaml.safe_dump(data))
    info["manifest"]["sha256"] = sha(manifest)
    cohort.write_text(json.dumps(info))
    argv[2] = sha(cohort)
    git(root, "add", *extra)
    git(root, "commit", "-qm", "three new originals")
    store = MapStore(Path(args[3]))
    bundle = build_bundle(root, "HEAD", manifest_path=manifest)
    for src in bundle.documents:
        if src.path in extra:
            fid = extra[src.path]
            remote = remotes[fid] = Remote()
            remote.snapshot = replace(remote.snapshot, file_id=fid)
            bind_empty(store, src, "notebook", remote.snapshot)
            publish(store, src, bundle.receipt, remote)
            config.destinations[document_key(src)] = SimpleNamespace(document_id=fid)
            (root / src.path).write_text("updated " + src.path)
    git(root, "add", *extra)
    git(root, "commit", "-qm", "update all three")

    def transport(job, fid):
        calls.append(fid)
        return nullcontext(remotes[fid])

    monkeypatch.setattr(nightly_readme, "transport_factory", lambda *a, **kw: transport)
    assert nightly_documents.main(["plan", *argv[1:]]) == 0 and not calls
    assert nightly_documents.main(argv) == 0
    assert sorted(calls) == sorted(remotes)
    for path, fid in extra.items():
        assert remotes[fid].snapshot.content == ("updated " + path).encode()
    remotes["file_4"].lose_response = True
    (root / "docs/nested/guide.md").write_text("third")
    git(root, "add", "docs/nested/guide.md")
    git(root, "commit", "-qm", "uncertain remote result")
    assert nightly_documents.main(argv) == 1
    calls.clear()
    assert nightly_documents.main(argv) == 1 and not calls
