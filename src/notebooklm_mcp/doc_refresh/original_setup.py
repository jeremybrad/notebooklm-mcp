"""Prepare one empty managed Markdown original; never publish bytes or schedule a job."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

from .google_docs_transport import _identifier, TransportError
from .individual_publication import bind_empty, digest, document_key, _target
from .publication_credentials import (
    load_config,
    read_json,
    setup_transport,
    ProviderError,
)
from .publication_state import MapStore
from .source_bundle import build_bundle


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _new_json(path, value):
    # Exclusive creation + fsync of file and directory BEFORE sending a create.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(json.dumps(value, sort_keys=True).encode() + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def run(mode, *, repo, commit, manifest, state, path, notebook, config, folder, sha256):
    require(mode in ("create", "recover"), "unknown mode")
    require(_identifier(notebook) and _identifier(folder), "invalid destination")
    require(
        re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", commit), "full commit required"
    )
    require(re.fullmatch(r"[a-f0-9]{64}", sha256), "full SHA-256 required")
    repo, state = Path(repo).absolute(), Path(state).absolute()
    require(
        state == state.resolve() and not state.is_relative_to(repo.resolve()),
        "unsafe state path",
    )
    work_root = Path.home() / "LocalWork" / "Codex"
    require(
        work_root in state.parents
        and not any(
            (p / ".git").exists()
            or ((p / "HEAD").exists() and (p / "objects").is_dir())
            for p in (state, *state.parents)
        ),
        "pilot state must be in local operations storage outside Git",
    )
    info = state.stat()
    require(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077,
        "private, existing pilot directory required",
    )
    # No operational config, source, or unrelated state may be the setup workspace.
    require(
        not any(
            Path(p).resolve().is_relative_to(state) for p in (repo, manifest, config)
        ),
        "inputs must be outside pilot state",
    )
    artifact = build_bundle(repo, commit, manifest_path=manifest)
    require(
        artifact.receipt["commit"] == commit and len(artifact.documents) == 1,
        "one pinned source required",
    )
    (source,) = artifact.documents
    require(source.path == path and source.repo == repo.name, "source mismatch")
    raw, provenance = _target(source, artifact.receipt)
    require(digest(raw) == sha256, "source hash mismatch")
    key = document_key(source)
    title = "[C021] " + source.repo + " - " + source.path.replace("/", " - ")
    require(
        len(title) <= 200 and re.fullmatch(r"\[C021\] [A-Za-z0-9_. /-]+\.md", title),
        "unsupported title",
    )
    cfg = load_config(config, live=True, setup=True)
    pin = "setup:" + key
    require(
        set(cfg.destinations) == {pin} and cfg.destinations[pin].document_id == folder,
        "exact setup-folder authorization required",
    )
    scope = dict(
        format="c021.original-setup.v1",
        repo=str(repo),
        source=path,
        commit=commit,
        blob=provenance["blob_oid"],
        sha256=sha256,
        manifest=artifact.receipt["manifest_hash_prefix"],
        notebook=notebook,
        folder=folder,
        parent=cfg.destinations[pin].parent_id,
        title=title,
        client=cfg.client_id,
        owner=cfg.permission_id,
        email=cfg.email,
        key=key,
    )
    intent_path = state / "intent.json"
    output = state / "provider.json"
    store = MapStore(state / "publication-map.yaml")
    # Serialize setup/recovery; bind_empty uses the map store's separate directory lock.
    lock = os.open(
        state / "setup.lock",
        os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
        0o600,
    )
    try:
        require(stat.S_ISREG(os.fstat(lock).st_mode), "invalid lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        allowed = (
            {"setup.lock"}
            if mode == "create"
            else {"setup.lock", "intent.json", "provider.json"}
        )
        require(
            all(p.name in allowed for p in state.iterdir()),
            "not a fresh or recoverable setup directory",
        )
        if mode == "recover":
            intent = read_json(intent_path, private=True)
            require(
                set(intent) == {"scope", "file_id", "nonce"}
                and intent["scope"] == scope
                and _identifier(intent["file_id"])
                and isinstance(intent["nonce"], str)
                and re.fullmatch(r"[a-f0-9]{32}", intent["nonce"]),
                "intent mismatch",
            )
            file_id, nonce = intent["file_id"], intent["nonce"]
        with setup_transport(cfg, key, folder) as remote:
            remote.check_folder(title, key, collision=mode == "create")
            if mode == "create":
                file_id, nonce = remote.reserve_id(), uuid.uuid4().hex
                require(
                    _identifier(file_id) and file_id not in (folder, scope["parent"]),
                    "invalid reserved ID",
                )
                _new_json(intent_path, dict(scope=scope, file_id=file_id, nonce=nonce))
                remote.create_empty(file_id, title, key, nonce)
            snapshot = remote.read_created(file_id, title, key, nonce)
            require(
                snapshot.file_id == file_id and snapshot.content == b"",
                "unexpected Drive original",
            )
        # Only isolated output files; never mutate the input provider or active writer.
        provider_data = dict(
            version=1,
            keychain_path=str(cfg.selection.path),
            client_id=cfg.client_id,
            email=cfg.email,
            permission_id=cfg.permission_id,
            initial_original=dict(
                commit=commit, blob=provenance["blob_oid"], sha256=sha256
            ),
            destinations={key: dict(document_id=file_id, parent_id=folder)},
        )
        if mode == "recover" and output.exists():
            require(
                read_json(output, private=True) == provider_data,
                "provider state mismatch",
            )
        else:
            _new_json(output, provider_data)
        bind_empty(store, source, notebook, snapshot)
        return {
            "status": "empty_original_verified_and_bound",
            "file_id": file_id,
            "title": title,
        }
    finally:
        os.close(lock)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["create", "recover"])
    for name in ("repo", "manifest", "state", "config"):
        p.add_argument("--" + name, type=Path, required=True)
    for name in ("commit", "path", "sha256", "notebook", "folder"):
        p.add_argument("--" + name, required=True)
    args = p.parse_args(argv)
    try:
        print(json.dumps(run(**vars(args)), sort_keys=True))
    except (OSError, ValueError, RuntimeError) as exc:
        code = (
            exc.code
            if isinstance(exc, (TransportError, ProviderError))
            else "setup_refused"
        )
        print(
            f"{code}: inspect pilot state; never retry an uncertain create",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
