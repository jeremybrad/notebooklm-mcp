"""One metadata-only Drive create. No permission changes or content upload."""

from .google_docs_transport import (
    DestinationExpectation,
    TransportError,
    _identifier,
    _json_bytes,
)
from .google_markdown_transport import GoogleMarkdownTransport
from .individual_publication import Snapshot

FILES = "https://www.googleapis.com/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"


class PinnedInitialPublication:
    """Keep setup's immutable first-upload instruction until nonempty content exists.

    The normal publisher verifies the observed base against its local map and the
    underlying transport still enforces If-Match. No stale read authorizes a write.
    """

    def __init__(self, active, job, pin):
        from .individual_publication import digest

        self._active = active
        self._source_hash = digest(job.source.text.encode("utf-8"))
        self._approved = (
            job.revision,
            job.source.source_revision,
            self._source_hash,
        ) == pin
        self._base = None

    def read(self, file_id):
        self._base = None
        snap = self._active.read(file_id)
        if snap.file_id != file_id or (not snap.content and not self._approved):
            raise TransportError("planner_guard")
        self._base = (file_id, snap.etag)
        return snap

    def write(self, file_id, content, etag):
        from .individual_publication import digest

        previous, self._base = self._base, None
        if previous != (file_id, etag) or digest(content) != self._source_hash:
            raise TransportError("planner_guard")
        return self._active.write(file_id, content, etag)


class GoogleOriginalSetupTransport(GoogleMarkdownTransport):
    def verify_folder(self):
        """Read only: check pinned account, folder, parent, add ability and sole owner."""
        self._preflight_target(self._destination, FOLDER, "canAddChildren")

    def check_folder(self, title, key, *, collision):
        folder = self._destination.document_id
        self.verify_folder()
        if collision:
            # title/key are validated/restricted by setup. Escape Drive query literals too.
            escaped = title.replace(chr(92), chr(92) * 2).replace("'", chr(92) + "'")
            query = (
                f"'{folder}' in parents and trashed = false and "
                f"(name = '{escaped}' or appProperties has {{key='c021Source' and value='{key}'}})"
            )
            result = self._request(
                "GET",
                FILES,
                params={
                    "q": query,
                    "spaces": "drive",
                    "fields": "nextPageToken,incompleteSearch,files(id)",
                    "pageSize": 1,
                },
            )
            if (
                result.get("files") != []
                or "nextPageToken" in result
                or result.get("incompleteSearch", False) is not False
            ):
                raise TransportError("destination_rejected")

    def reserve_id(self):
        result = self._request(
            "GET",
            FILES + "/generateIds",
            params={"count": 1, "space": "drive", "type": "files"},
        )
        ids = result.get("ids")
        if not isinstance(ids, list) or len(ids) != 1 or not _identifier(ids[0]):
            raise TransportError("response_invalid")
        return ids[0]

    def create_empty(self, file_id, title, key, nonce):
        self.check_folder(title, key, collision=True)
        value = {
            "id": file_id,
            "name": title,
            "mimeType": self.MIME_TYPE,
            "parents": [self._destination.document_id],
            "appProperties": {"c021Source": key, "c021Setup": nonce},
        }
        response = self._request(
            "POST", FILES, params={"fields": "id"}, content=_json_bytes(value)
        )
        if response.get("id") != file_id:
            raise TransportError("response_invalid")

    def read_created(self, file_id, title, key, nonce):
        target = DestinationExpectation(file_id, self._destination.document_id)
        before = self._file_etag(file_id)
        self._preflight_target(target, self.MIME_TYPE, "canEdit")
        meta = self._request(
            "GET", FILES + "/" + file_id, params={"fields": "id,name,appProperties"}
        )
        if (
            meta.get("id") != file_id
            or meta.get("name") != title
            or meta.get("appProperties") != {"c021Source": key, "c021Setup": nonce}
        ):
            raise TransportError("destination_rejected")
        raw = self._media("GET", FILES + "/" + file_id, params={"alt": "media"})
        if self._file_etag(file_id) != before or raw != b"":
            raise TransportError("planner_guard")
        return Snapshot(file_id, before, raw)
