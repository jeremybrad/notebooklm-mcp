"""Run explicitly named, independent nightly document sets in argument order."""
import argparse
import json
from pathlib import Path
import re
import sys

from .nightly_documents import pinned_originals
from .nightly_readme import _run
from .publication_state import _label


def _jobs(args):
    jobs = {}
    paths = set()
    notebooks = set()
    files = set()
    for name, cohort, digest, store, receipts, notebook, provider, evidence in args.set:
        _label(notebook)
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", name)
                or name in jobs or notebook in notebooks):
            raise ValueError("Expected distinct repositories and notebooks")
        notebooks.add(notebook)
        for path in map(Path, (cohort, store, receipts, provider)):
            if not path.is_absolute() or ".." in path.parts:
                raise ValueError("Expected absolute paths")
            key = str(path).casefold()
            if key in paths:
                raise ValueError("Shared state or configuration")
            paths.add(key)
        jobs[name] = argparse.Namespace(
            mode=args.mode, cohort=Path(cohort), sha256=digest, map_path=Path(store),
            receipts=Path(receipts), notebook=notebook, provider=Path(provider),
            evidence=evidence, original=[],
        )
    for name, path, file_id in args.original:
        if name not in jobs or file_id in files:
            raise ValueError("Unknown repository or repeated original")
        files.add(file_id)
        jobs[name].original.append((path, file_id))
    # Check the entire invocation for ambiguous ownership before the first run.
    return [(name, job, pinned_originals(job.original)) for name, job in jobs.items()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("plan", "publish"))
    parser.add_argument("--set", action="append", nargs=8, required=True,
                        metavar=("REPO", "COHORT", "SHA256", "MAP", "RECEIPTS",
                                 "NOTEBOOK", "PROVIDER", "EVIDENCE"))
    parser.add_argument("--original", action="append", nargs=3, required=True,
                        metavar=("REPO", "PATH", "FILE_ID"))
    args = parser.parse_args(argv)
    try:
        jobs = _jobs(args)
    except Exception as exc:
        print("Invalid nightly sets:", type(exc).__name__, file=sys.stderr)
        return 1

    failed = False
    for name, job, pins in jobs:
        try:
            result = _run(job, pins, expected_repo=name)
        except Exception as exc:
            result = dict(mode=args.mode, exit_code=1, status="failed",
                          error=type(exc).__name__)
        failed |= result["exit_code"] != 0
        print(json.dumps(dict(result, repo=name), sort_keys=True), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
