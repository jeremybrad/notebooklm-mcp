"""Publish one explicit set of pre-bound Markdown originals from one main tip."""
import argparse
import json
from pathlib import Path, PurePosixPath
import sys

from .individual_publication import _path
from .nightly_readme import _run
from .publication_state import _label


def pinned_originals(original):
    pins = {}
    for path, file_id in original:
        _path(path)
        _label(file_id)
        relative = PurePosixPath(path)
        if (relative.is_absolute() or ".." in relative.parts or str(relative) != path
                or path in pins or file_id in pins.values()):
            raise ValueError("Expected unique relative paths and distinct file IDs")
        pins[path] = file_id
    if not pins:
        raise ValueError("Explicit pins required")
    return pins


def run(args):
    return _run(args, pinned_originals(args.original))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("plan", "publish"))
    parser.add_argument("cohort", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("map_path", type=Path)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("notebook")
    parser.add_argument("provider", type=Path)
    parser.add_argument("evidence")
    parser.add_argument("--original", nargs=2, action="append", required=True,
                        metavar=("REPO_PATH", "FILE_ID"))
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except Exception as exc:
        print("Nightly documents failed:", type(exc).__name__, file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
