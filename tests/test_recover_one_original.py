"""One named interrupted original; synthetic Git and transports, no provider access."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest
import yaml

from notebooklm_mcp.doc_refresh import nightly_pair, publication_cli
from notebooklm_mcp.doc_refresh import nightly_readme as nightly
from notebooklm_mcp.doc_refresh.publication_batch import Job
from notebooklm_mcp.doc_refresh.publication_state import MapStore, StateError
from tests.test_individual_publication import git
from tests.test_nightly_readme import pair_job, pilot  # noqa: F401 (fixtures)

README, PRODUCT_MAP = "README.md", "docs/product_map.md"


@pytest.fixture
def interrupted(pair_job, capsys):  # noqa: F811
    """The live shape: an unchanged sibling keeps older provenance, one write is pending."""
    args, first, second, calls, root, config = pair_job
    git(root, "checkout", "HEAD~3", "--", README)
    git(root, "commit", "-qm", "restore original README bytes")
    second.lose_response = True
    assert nightly_pair.main(args) == 1
    capsys.readouterr()
    second.lose_response = False
    calls.clear()
    store = MapStore(Path(args[3]))
    manifest = Path(json.loads(Path(args[1]).read_text())["manifest"]["path"])

    def recover(path=PRODUCT_MAP, mode="reconcile", commit=None, jobs=None):
        return nightly.execute(
            mode,
            jobs or [Job(root, commit or git(root, "rev-parse", "HEAD"))],
            store,
            Path(args[4]),
            manifest_path=manifest,
            config=config,
            transport_factory=nightly.transport_factory(),
            only_path=path,
        )

    def entries():
        return deepcopy(store.read().data["notebooks"][root.name][nightly.KEY])

    return args, first, second, calls, root, manifest, store, recover, entries


def test_one_original_recovers_where_the_whole_set_refuses(interrupted):
    args, first, second, calls, root, _, store, recover, entries = interrupted
    before, writes = entries(), (first.writes, second.writes)
    assert recover(path=None)["error"] == "individual_preflight_failed"
    result = recover()
    assert (result["status"], result["exit_code"]) == ("success", 0)
    assert [(i["path"], i["action"], i["verification"]) for i in result["items"]] == [
        (PRODUCT_MAP, "verified_target", "remote")
    ]
    after = entries()
    assert after[README] == before[README]
    assert after[PRODUCT_MAP]["pending"] is None
    assert after[PRODUCT_MAP]["verified"]["source"] == before[PRODUCT_MAP]["pending"]["source"]
    assert calls == ["file_2"] and (first.writes, second.writes) == writes
    assert nightly_pair.main(args) == 0  # the nightly job is no longer blocked


def test_write_that_never_landed_is_cleared_and_left_for_the_next_run(interrupted):
    args, _, second, _, _, _, _, recover, entries = interrupted
    before = entries()[PRODUCT_MAP]
    second.snapshot = replace(second.snapshot, content=b"old map")
    writes = second.writes
    result = recover()
    assert [i["action"] for i in result["items"]] == ["verified_base"]
    after = entries()[PRODUCT_MAP]
    assert after["pending"] is None and after["verified"] == before["verified"]
    assert second.writes == writes and second.snapshot.content == b"old map"
    assert nightly_pair.main(args) == 0
    assert second.snapshot.content == b"new map" and second.writes == writes + 1


def test_unrelated_remote_edit_keeps_the_pending_record(interrupted):
    _, _, second, calls, _, _, store, recover, _ = interrupted
    second.snapshot = replace(second.snapshot, content=b"someone edited this")
    before, writes = store.read().raw, second.writes
    result = recover()
    assert (result["exit_code"], result["items"][0]["status"]) == (1, "failed")
    assert store.read().raw == before and second.writes == writes
    assert calls == ["file_2"]


@pytest.mark.parametrize(
    "case", ["not_pending", "unknown", "not_canonical", "commit", "manifest"]
)
def test_refuses_before_any_remote_access(interrupted, case):
    _, _, _, calls, root, manifest, store, recover, _ = interrupted
    options = {}
    if case == "not_pending":
        options["path"] = README
    if case == "unknown":
        options["path"] = "docs/absent.md"
    if case == "not_canonical":
        options["path"] = "./" + PRODUCT_MAP
    if case == "commit":  # same bytes, but not the commit the pending record names
        options["commit"] = git(root, "rev-parse", "HEAD~1")
    if case == "manifest":
        data = yaml.safe_load(manifest.read_text())
        data["repo_overrides"][root.name]["extra_docs"][1]["purpose"] = "edited"
        manifest.write_text(yaml.safe_dump(data))
    before = store.read().raw
    result = recover(**options)
    assert result["error"] == "individual_preflight_failed" and result["exit_code"] == 1
    assert not calls and store.read().raw == before


def test_sibling_published_in_the_same_run_is_not_a_recovery_target(pair_job, capsys):  # noqa: F811
    """Its exact provenance passes the whole-set sibling check, so only the pending check refuses."""
    args, _, second, calls, root, config = pair_job
    second.lose_response = True
    assert nightly_pair.main(args) == 1
    batch = json.loads(capsys.readouterr().out)
    assert batch["items"][0]["action"] == "replace_bytes"
    calls.clear()
    store = MapStore(Path(args[3]))
    before = store.read().raw
    result = nightly.execute(
        "reconcile",
        [Job(root, git(root, "rev-parse", "HEAD"))],
        store,
        Path(args[4]),
        manifest_path=Path(json.loads(Path(args[1]).read_text())["manifest"]["path"]),
        config=config,
        transport_factory=nightly.transport_factory(),
        only_path=README,
    )
    assert result["error"] == "individual_preflight_failed"
    assert not calls and store.read().raw == before


def test_sibling_bound_after_the_original_selection_still_refuses(interrupted):
    """Naming one original does not relax the selection completeness check."""
    _, _, _, calls, root, _, store, recover, _ = interrupted
    data = store.read().data
    documents = data["notebooks"][root.name][nightly.KEY]
    documents["docs/bound_later.md"] = dict(deepcopy(documents[README]), file_id="file_3")
    store.path.write_text(yaml.safe_dump(data, sort_keys=False))
    before = store.read().raw
    result = recover()
    assert result["error"] == "individual_preflight_failed" and result["exit_code"] == 1
    assert not calls and store.read().raw == before


def test_other_pending_original_stays_pending(interrupted):
    args, _, _, calls, root, _, store, recover, entries = interrupted
    data = store.read().data
    entry = data["notebooks"][root.name][nightly.KEY][README]
    entry["pending"] = dict(
        operation_id="a" * 32,
        base_sha256=entry["verified"]["sha256"],
        base_etag=entry["verified"]["etag"],
        source=dict(entry["verified"]["source"]),
        target_sha256="b" * 64,
    )
    store.path.write_text(yaml.safe_dump(data, sort_keys=False))
    before = entries()[README]
    assert recover()["exit_code"] == 0
    assert entries()[README] == before and calls == ["file_2"]
    assert nightly_pair.main(args) == 1  # still blocked, on the other original


@pytest.mark.parametrize("mode", ["plan", "status", "publish"])
def test_one_original_is_only_for_reconcile(interrupted, mode):
    _, _, _, calls, _, _, store, recover, _ = interrupted
    before = store.read().raw
    with pytest.raises(StateError):
        recover(mode=mode)
    assert not calls and store.read().raw == before


def test_one_original_needs_exactly_one_repository(interrupted, tmp_path):
    _, _, _, calls, root, _, store, recover, _ = interrupted
    commit, before = git(root, "rev-parse", "HEAD"), store.read().raw
    with pytest.raises(StateError):
        recover(jobs=[Job(root, commit), Job(tmp_path / "other", commit)])
    assert not calls and store.read().raw == before


def cli_arguments(args, root, manifest, *extra):
    return [
        "reconcile", "--individual", "--repo", str(root), git(root, "rev-parse", "HEAD"),
        "--manifest", str(manifest), "--map", args[3], "--receipts", args[4],
        "--credentials-config", args[8], *extra,
    ]


def test_command_recovers_one_original_without_write_evidence(
    interrupted, monkeypatch, capsys
):
    args, first, second, calls, root, manifest, _, _, entries = interrupted
    evidence = []

    def factory(config, *, individual=False, conditional_write_evidence=None):
        evidence.append((individual, conditional_write_evidence))
        return nightly.transport_factory()

    monkeypatch.setattr(publication_cli, "load_config", nightly.load_config)
    monkeypatch.setattr(publication_cli, "transport_factory", factory)
    writes = (first.writes, second.writes)
    assert publication_cli.main(
        cli_arguments(args, root, manifest, "--only-path", PRODUCT_MAP)
    ) == 0
    result = json.loads(capsys.readouterr().out)
    assert [i["path"] for i in result["items"]] == [PRODUCT_MAP]
    assert entries()[PRODUCT_MAP]["pending"] is None
    # The Drive adapter refuses every write when it is given no reviewed evidence.
    assert evidence == [(True, None)]
    assert calls == ["file_2"] and (first.writes, second.writes) == writes


@pytest.mark.parametrize("case", ["publish", "bundle", "two_repositories"])
def test_command_refuses_unsupported_uses(interrupted, monkeypatch, case, capsys):
    args, _, _, calls, root, manifest, *_ = interrupted
    monkeypatch.setattr(
        publication_cli, "load_config", lambda *a, **k: pytest.fail("no configuration access")
    )
    command = cli_arguments(args, root, manifest, "--only-path", PRODUCT_MAP)
    if case == "publish":
        command[0] = "publish"
        command += ["--conditional-write-evidence", "qualified-fixture"]
    if case == "bundle":
        command.remove("--individual")
    if case == "two_repositories":
        command += ["--repo", str(root.parent / "other"), "a" * 40]
    with pytest.raises(SystemExit) as stopped:
        publication_cli.main(command)
    assert stopped.value.code == 2 and not calls
    assert "--only-path requires" in capsys.readouterr().err
