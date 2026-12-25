"""Synthetic repositories only. Never load live publisher credentials."""
import json

import pytest

from notebooklm_mcp.doc_refresh import nightly_sets as sets


def group(root, name):
    return ["--set", name, str(root / (name + ".json")), "a" * 64,
            str(root / (name + ".map")), str(root / (name + ".receipts")),
            "book_" + name, str(root / (name + ".provider")), "proof",
            "--original", name, "README.md", "file_" + name]


@pytest.mark.parametrize("failure", ["exception", "receipt", None])
@pytest.mark.parametrize("mode", ["plan", "publish"])
def test_sequence(tmp_path, monkeypatch, capsys, failure, mode):
    calls = []

    def fake(args, pins, *, expected_repo):
        calls.append((expected_repo, args.mode, pins, args.map_path, args.receipts))
        if len(calls) == 1 and failure == "exception":
            raise RuntimeError("private detail")
        code = int(len(calls) == 1 and failure == "receipt")
        return dict(exit_code=code, run_id=expected_repo, status="failed" if code else "success")

    monkeypatch.setattr(sets, "_run", fake)
    assert sets.main([mode, *group(tmp_path, "C017"), *group(tmp_path, "C014")]) == int(bool(failure))
    assert calls == [(name, mode, {"README.md": "file_" + name},
                      tmp_path / (name + ".map"), tmp_path / (name + ".receipts"))
                     for name in ("C017", "C014")]
    out = capsys.readouterr()
    assert "private detail" not in out.out + out.err
    rows = [json.loads(line) for line in out.out.splitlines()]
    assert [row["repo"] for row in rows] == ["C017", "C014"]
    assert rows[1]["run_id"] == "C014"
    assert rows[0]["exit_code"] == int(bool(failure))


@pytest.mark.parametrize("index", [1, 2, 4, 5, 6, 7, 10, 12])
def test_overlap_or_missing_pins_before_execution(tmp_path, monkeypatch, index):
    first, second = group(tmp_path, "C017"), group(tmp_path, "C014")
    second[index] = first[index]
    monkeypatch.setattr(sets, "_run", lambda *a, **kw: pytest.fail("unexpected run"))
    assert sets.main(["publish", *first, *second]) == 1

from tests.test_nightly_readme import pilot  # noqa: F401


def test_bound_repository_after_failed_set(pilot, tmp_path, capsys, monkeypatch):
    args, remote, calls, root, *_ = pilot
    # The first set fails before preparation. The second uses a real local
    # Git repository, temporary map and receipt, and simulated Drive.
    valid = ["--set", root.name, *args[1:6], *args[7:],
             "--original", root.name, "README.md", args[6]]
    assert sets.main(["publish", *group(tmp_path, "C014"), *valid]) == 1
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows[0]["status"] == "failed"
    assert rows[1]["status"] == "success"
    assert remote.snapshot.content == b"# Second\n"
    calls.clear()
    from notebooklm_mcp.doc_refresh import publication_cohort
    original_git = publication_cohort._git

    def refuse_fetch(repo, *command):
        if command[0] == "fetch":
            pytest.fail("wrong repository fetched")
        return original_git(repo, *command)

    monkeypatch.setattr(publication_cohort, "_git", refuse_fetch)
    wrong = ["wrong" if token == root.name else token for token in valid]
    assert sets.main(["publish", *wrong]) == 1
    assert not calls
