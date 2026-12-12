"""Run one explicitly pinned README job. No installation or enrollment."""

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

    def __init__(self, path, job, notebook, file_id, *, planning):
        self.planning = planning
        super().__init__(path)
        self.job = job
        self.notebook = notebook
        self.file_id = file_id

    def read(self):
        snapshot = super().read()
        notebooks = snapshot.data["notebooks"]
        record = notebooks[self.job.repo.name]
        originals = record[KEY]
        entry = originals["README.md"]
        if (
            len(notebooks) != 1
            or set(record) != {"notebook_id", KEY}
            or (self.planning and entry["pending"] is not None)
            or record["notebook_id"] != self.notebook
            or len(originals) != 1
            or entry["file_id"] != self.file_id
        ):
            raise StateError("Invalid nightly binding")
        base = entry["verified"]["source"]["commit"]
        cohort._git(
            self.job.repo, "merge-base", "--is-ancestor", base, self.job.revision
        )
        return snapshot


def run(args):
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
            (source,) = bundle.documents
            if source.path != "README.md" or source.repo != job.repo.name:
                raise StateError("Expected one README")
            store = ForwardStore(
                args.map_path,
                job,
                args.notebook,
                args.file_id,
                planning=args.mode == "plan",
            )
            # Transactional save also reads its own pending intent. Reject
            # pre-existing intent here; publish repeats the guard under lock.
            entry = store.read().data["notebooks"][job.repo.name][KEY]["README.md"]
            if entry["pending"] is not None:
                raise StateError("Pending reconciliation required")
            config = load_config(args.provider, live=True)
            destination = config.destinations[document_key(source)]
            if len(config.destinations) != 1 or destination.document_id != args.file_id:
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
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("plan", "publish"))
    parser.add_argument("cohort", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("map_path", type=Path)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("notebook")
    parser.add_argument("file_id")
    parser.add_argument("provider", type=Path)
    parser.add_argument("evidence")
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except Exception as exc:
        # Never expose provider inputs or Git output to scheduler logs.
        print("Nightly README failed:", type(exc).__name__, file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
