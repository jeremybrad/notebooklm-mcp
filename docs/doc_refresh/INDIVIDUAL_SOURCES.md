# Individual original Markdown publication

WOR-851 adds an explicit opt-in path alongside the existing five-repository
native Docs bundle publisher. It uses the accepted manifest selector and immutable
Git blobs, retains the original UTF-8 bytes (including CRLF), and identifies each
original by repository plus full relative Markdown path. Content gets no wrapper,
summary, time stamp or version bump. Provenance is separate in the existing map
and operational receipts. Agent guidance inside a source is reference text.

This library does not install, enroll or schedule anything. The existing
bundle map/configuration and 02:00 writer remain operationally unchanged. Both live
questions were answered on October 2, 2026: Drive refused a stale write with HTTP 412,
and three originals were imported and cited in NotebookLM. See the
[same-file proof](../../20_receipts/2026-10-02_existing_synthetic_file_proof.md) and the
[three-document pilot](../../20_receipts/2026-10-02_three_document_original_pilot.md).
The nightly command is described in [Nightly documents](NIGHTLY_DOCUMENTS.md). Full C010
coverage and untracked primer inputs remain outside this committed-document slice.

## Explicit offline plan

Use an inspected, narrow `c021.canonical_docs.v1` manifest selecting only approved
Markdown originals. The selector's exclusions do not replace human content/privacy
inspection. All selected originals must be Markdown; unsupported inputs refuse,
rather than disappearing from the output. Use the original canonical repo root
and a full fetched commit SHA. Dirty/untracked bytes are ignored.

```sh
PYTHONPATH=/absolute/reviewed/checkout/src python -m notebooklm_mcp.doc_refresh.publication_cli plan \
  --individual --repo /absolute/canonical/repo FULL_COMMIT_SHA \
  --manifest /explicit/inspected/sources.yaml \
  --map /explicit/existing/notebook-map.yaml \
  --receipts /explicit/existing/receipt-directory
```

Planning creates only a redacted terminal operational receipt, never a map or cloud
object. `status` is also offline. Neither is a fresh remote content observation.
Receipts use `c021.individual-publication-batch.v1` and the existing receipt sink.
All selected originals/bindings and pending inputs are checked before credential
access. A preflight failure may leave items not attempted; it is not partial success.

## Stable bindings and enrollment boundary

Per-path `drive_documents` entries reside inside the existing `notebooks` mapping.
Each has a version, stable file ID, verified hash/strong ETag/source provenance,
pending intent and optional separately observed notebook source attestation.
The existing native Docs entries remain separate within that same map. Whole-map
validation prevents a file being bound twice, including across both formats.

The batch implementation creates no Drive file or Notebook source and discovers no
folder membership. `bind_empty` is a library primitive
for explicit adoption of an inspected empty Markdown file, under the existing
map transaction. Calling it is a governed state write, not upload permission.
Live enrollment requires an exact reviewed account/parent/file/source scope.
Inspect existing individual sources before proposing new membership; titles alone
cannot identify them. A removed/renamed original or narrowed manifest that omits
an existing per-document binding refuses live preflight. No deletion or automatic
rename/move inference is implemented. Do not reset a pending map.

The existing explicit provider configuration is reusable with per-document keys:
SHA-256 of UTF-8 `repository + NUL + relative_path`, returned by `document_key`.
Each key pins the existing `document_id`/`parent_id` shape to that Markdown file.
This is configuration in the existing provider/map mechanism, not another registry.
Do not modify installed bundle config as a side effect of preparing a pilot.

## One-time creation of an empty managed original

`repo-doc-setup-original` is an **explicit setup action**, separate from the batch
publisher and scheduler. No file is uploaded by installing this command. Its only
cloud mutation is a metadata-only create of one empty `text/markdown` file. Its
local output is an isolated empty-file binding and file-pinned provider config for
ordinary conditional publication. It cannot grant access to a folder, change an ACL,
import a notebook source or start automatic updates. Do not use an existing Google
Doc (even with a `.md` title) as a substitute.

For each authorized original keep **one** stable, existing, owner-only setup directory
under `~/LocalWork/Codex`, outside any Git checkout and outside the production mirror. It must initially be empty (mode
0700); keep the manifest and input config outside it. Use a separately prepared
nonsecret provider config with the normal *same-app pinned account and client*, and
exactly one destination named `setup:<document_key>`: `document_id` identifies the
approved folder itself and `parent_id` its actual parent. This distinct key is for
setup only; regular individual publication still requires the actual file ID. Do
not change the installed config. Inspect the folder in Drive for collisions with
the managed title `[C021] REPO - RELATIVE_PATH` (separators become ` - `). API
search is limited to the app-visible inventory. Use a single operator and directory
for this original. Parallel unrelated writers are outside this guarantee.

```sh
repo-doc-setup-original create --repo "$REPO" --commit "$FULL_COMMIT" \
  --manifest "$MANIFEST" --path README.md --sha256 "$GIT_SHA256" \
  --notebook "$NOTEBOOK_ID" --folder "$FOLDER_ID" \
  --config "$SETUP_PROVIDER" --state "$PRIVATE_PILOT_DIR"
```

The command checks immutable bytes locally, account and folder ownership, full ACL,
add capability and collisions, reserves a Google file ID and persists `intent.json`
before the create request. Once intent exists, **do not start another create**. On
an uncertain outcome use `recover` with the identical inputs and directory: it
reads only that ID, never retries the POST and requires the exact operation marker,
name, private folder, file type, owner, empty bytes and coherent ETag. If the file
is missing, content has changed, the state is damaged, or binding has already been
saved, stop and inspect privately. Never clear the reservation or change directories
to retry. Privacy checks are point-in-time checks, not a lock on future ACL edits.

On success the pilot directory holds `publication-map.yaml` and `provider.json`.
Use the existing `repo-doc-publish publish --individual` workflow below with those
explicit paths, the same reviewed manifest/commit, a separate receipts directory
and the required real conditional-write qualification. The generated provider pins
the approved commit, blob and SHA-256 while the file is empty; later revisions
are allowed only against an established, independently verified nonempty base. Verify full remote bytes
against Git **before** importing the exact Drive file into the approved notebook.
Use `plan` for a later commit, not another setup. A green synthetic test is not
Google access or a live refresh receipt.

### Explicit admission of an existing nonempty original

`individual_publication.bind_existing_original(store, source, receipt, notebook_id,
file_id, transport, *, source_root, receipt_dir, expected_etag=None)` admits only
an exact committed **base** already present in an explicitly approved Drive file.
This is a separately released library operation, never automatic behavior of
`publish`, `reconcile`, CLI commands or a scheduler. `bind_empty` still refuses
nonempty files. Admission is a local map/receipt write and makes no upload,
NotebookLM import, query, selection change or credential change.

Build the base `SourceText` and receipt through the accepted inspected manifest
and `source_bundle.build_bundle` at a full immutable commit. Supply the actual
repository root and receipt directory outside that root. The primitive verifies
the base against that commit's regular Git blob, including exact UTF-8 bytes,
size/hash, blob identity and receipt provenance. Do not supply the desired later
revision as the base or replace unknown old provenance with a guessed commit.

Use the existing explicitly configured provider and `GoogleMarkdownTransport`.
Its fresh read enforces account, exact file/parent/MIME, editability, complete
owner-only permissions and coherent strong ETag/full bytes. An arbitrary injected
transport or a connector-readable snapshot does not establish these checks. The
admission API trusts that transport contract, as other state APIs do; synthetic
tests do not qualify a live account. `expected_etag`, if supplied, must be strong
and match the fresh read. Omit it only when the fresh coherent read itself is the
approved base observation; never use it to skip transport preflight.

Reserve an operational receipt before remote access. Under the existing map
transaction, reject existing/pending path bindings, notebook mismatch, duplicate
files across original/native-Docs records, manual remote drift and concurrent map
changes. Save only the exact verified base hash, fresh ETag and immutable source
provenance; leave `pending` and notebook attestation null. Independently verified
NotebookLM source identity/content/citation remains separate evidence. Unrelated
map records are preserved. No file is emptied, duplicated, renamed or adopted
through a forged empty-file observation.

The returned `c021.individual-admission.v1` terminal receipt contains source
metadata/hashes, outcome and `map_effect`, without content, cloud IDs, credentials
or arbitrary exception messages. Use a dedicated explicit admission-receipt
directory: these receipts are not publication-batch receipts and do not establish
publication age or NotebookLM freshness. Ordinary refusal returns `status: failed`.
Receipt reservation/persistence failure raises `ReceiptError`, never success;
`map_effect: save_outcome_unknown` means a failed save may already have changed
the map. A final receipt failure may likewise occur after a truthful binding was
saved. Stop and inspect the explicit map/evidence read-only before choosing
recovery; never retry admission blindly, overwrite an existing entry, roll it
back automatically or infer success from absent receipt evidence. Crash-complete
auditing is not claimed. After a separately approved successful admission, use
the existing conditional publication/readback and unchanged-repeat path.

## Live updates and recovery

The Markdown adapter reuses fixed `drive.file` OAuth leases, account, owner-only
permissions, parent and editability checks, time/size bounds and redacted failures.
Reads require a `text/markdown` file, complete media bytes and coherent strong ETags
before/after the read. Drive v2 supplies the file ETag; v3 supplies media readback.
There are no redirects, cookies, ambient credentials or automatic retries.

Changed publication records pending intent before one media PUT to the same
file ID, using the inspected ETag in `If-Match`, then verifies complete byte
readback before promoting state. A no-change run still checks remote bytes but
makes no upload or map update. Manual content edits refuse. Point-in-time
permission checks do not prevent a privileged party changing sharing afterward.

**Qualification before writes:** independently test a stale ETag against a
separately approved synthetic file and verify rejection plus intact bytes. Record
that evidence and have it assessed before real updates. Google's v2 ETag field and
media update method are documented, but those pages do not establish live
conditional enforcement on this account. `--conditional-write-evidence` names
that separately assessed evidence; it is an explicit trusted operator assertion,
not a file that this CLI reads or independently validates. Never substitute a unit
test or arbitrary string for live qualification. A missing reference refuses
individual publish before credentials. If enforcement is inadequate, stop and
assess faithful native Docs conversion instead of removing the guard.

Live mode additionally requires `--credentials-config`. The individual path accepts
explicit `--repo`/`--manifest`, not cohort scheduling or native Docs snapshots.
`reconcile` requires the original pinned commit, manifest, bytes and blob from the
pending operation. It reads the remote file, promotes an exact target or clears an
exact unchanged base; it never replays a write or adopts an unrelated edit.
When unchanged siblings make the whole selection ambiguous, use
[`--only-path`](PARTIAL_RECOVERY.md#recover-one-named-original) for the pending original.
A receipt persistence error remains failure even if cloud work completed. Abrupt
process death may leave pending map state without a terminal receipt.

Drive readback, actual Notebook source contents on normal opening, selected-source
answers, and generated artifacts remain separate evidence. This implementation
calls no model and creates no artifacts. A live proof should record actual format,
file/source IDs, latency and selected sources; manual Sync must be distinguished
from refresh on opening. Scheduling remains a separate explicit rollout after
manual acceptance; no second writer is supplied here.

References: [Drive uploads](https://developers.google.com/workspace/drive/api/guides/manage-uploads),
[v2 file ETag](https://developers.google.com/workspace/drive/api/reference/rest/v2/files),
[v2 update](https://developers.google.com/workspace/drive/api/reference/rest/v2/files/update),
[source behavior](https://support.google.com/gemininotebook/answer/16215270?hl=en).

The v2 media-update method is PUT, as specified by [files.update](https://developers.google.com/workspace/drive/api/reference/rest/v2/files/update). The October 1 synthetic PATCH attempt returned HTTP 404. The October 2 same-file test then confirmed that a stale write is refused with HTTP 412.
