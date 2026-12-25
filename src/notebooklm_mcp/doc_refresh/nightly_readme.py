"""Run one explicitly pinned README job. No installation or enrollment."""

from contextlib import contextmanager
import argparse
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from . import publication_cohort as cohort
from .google_markdown_transport import valid_conditional_evidence
from .individual_batch import execute
from .individual_publication import KEY, document_key
from .publication_credentials import load_config, transport_factory
from .publication_state import MapStore, StateError
from .source_bundle import build_bundle


class ForwardStore(MapStore):
    """Repeat identity and ancestry checks inside the publisher transaction."""

    def __init__(self, path, job, notebook, pins, *, planning):
        self.planning = planning
        super().__init__(path)
        self.job = job
        self.notebook = notebook
        self.pins = pins

    @contextmanager
    def transaction(self):
        with super().transaction() as transaction:
            # Before any intent of our own, check all siblings under the lock.
            entries = self.read().data["notebooks"][self.job.repo.name][KEY]
            if any(entry["pending"] is not None for entry in entries.values()):
                raise StateError("Pending reconciliation required")
            yield transaction

    def read(self):
        snapshot = super().read()
        notebooks = snapshot.data["notebooks"]
        record = notebooks[self.job.repo.name]
        originals = record[KEY]
        if (
            len(notebooks) != 1
            or set(record) != {"notebook_id", KEY}
            or record["notebook_id"] != self.notebook
            or set(originals) != set(self.pins)
        ):
            raise StateError("Invalid nightly binding")
        for path, entry in originals.items():
            if entry["file_id"] != self.pins[path] or (
                self.planning and entry["pending"] is not None
            ):
                raise StateError("Invalid nightly original")
            base = entry["verified"]["source"]["commit"]
            cohort._git(
                self.job.repo, "merge-base", "--is-ancestor", base, self.job.revision
            )
        return snapshot


def run(args):
    return _run(args, {"README.md": args.file_id})


def _run(args, pins, *, expected_repo=None):
    raw = cohort._read(args.cohort, 256 * 1024)
    if hashlib.sha256(raw).hexdigest() != args.sha256:
        raise ValueError("Unapproved cohort")
    (repo,) = json.loads(raw, object_pairs_hook=cohort._pairs)["repositories"]
    if repo["branch"] != "refs/heads/main" or not valid_conditional_evidence(
        args.evidence
    ):
        raise ValueError("Expected main and conditional evidence")
    with TemporaryDirectory() as directory:
        frozen = Path(directory).resolve() / "cohort.json"
        frozen.write_bytes(raw)
        with cohort.prepare(frozen, fetch=True) as prepared:
            (job,) = prepared.jobs
            if expected_repo is not None and job.repo.name != expected_repo:
                raise StateError("Unexpected repository")
            # A concurrent fetch may have replaced the local tracking ref.
            tip = cohort._git(
                job.repo,
                "ls-remote",
                "--exit-code",
                "--refs",
                "--",
                repo["origin"],
                repo["branch"],
            )
            if tip != job.revision + "\trefs/heads/main":
                raise StateError("Remote tip changed during preparation")
            bundle = build_bundle(
                job.repo, job.revision, manifest_path=prepared.manifest
            )
            sources = {source.path: source for source in bundle.documents}
            if (
                len(sources) != len(bundle.documents)
                or set(sources) != set(pins)
                or any(source.repo != job.repo.name for source in bundle.documents)
            ):
                raise StateError("Unexpected nightly selection")
            store = ForwardStore(
                args.map_path, job, args.notebook, pins, planning=args.mode == "plan"
            )
            entries = store.read().data["notebooks"][job.repo.name][KEY]
            if any(entry["pending"] is not None for entry in entries.values()):
                raise StateError("Pending reconciliation required")
            config = load_config(args.provider, live=True)
            expected = {document_key(sources[path]): fid for path, fid in pins.items()}
            if {k: v.document_id for k, v in config.destinations.items()} != expected:
                raise StateError("Unexpected destination")
            factory = None
            if args.mode == "publish":
                factory = transport_factory(
                    config, individual=True, conditional_write_evidence=args.evidence
                )
            return execute(
                args.mode,
                prepared.jobs,
                store,
                args.receipts,
                manifest_path=prepared.manifest,
                config=config,
                transport_factory=factory,
            )


def main(argv=None):
    return _main(argv, __doc__, run, pair=False)


def _main(argv, description, runner, *, pair):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("mode", choices=("plan", "publish"))
    parser.add_argument("cohort", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("map_path", type=Path)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("notebook")
    parser.add_argument("file_id")
    if pair:
        parser.add_argument("product_map_id")
    parser.add_argument("provider", type=Path)
    parser.add_argument("evidence")
    args = parser.parse_args(argv)
    try:
        result = runner(args)
    except Exception as exc:
        # Never expose provider inputs or Git output to scheduler logs.
        print(
            "Nightly pair failed:" if pair else "Nightly README failed:",
            type(exc).__name__,
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
