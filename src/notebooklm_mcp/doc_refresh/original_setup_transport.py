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


class GoogleOriginalSetupTransport(GoogleMarkdownTransport):
    def check_folder(self, title, key, *, collision):
        folder = self._destination.document_id
        self._preflight_target(self._destination, FOLDER, "canAddChildren")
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
        self._preflight_target(target, self.MIME_TYPE, "canEdit")
        before = self._file_etag(file_id)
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
