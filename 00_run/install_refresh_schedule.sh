#!/usr/bin/env bash
# Retired. This used to install the notebooklm-sync schedule. The documentation publisher
# now uses the same launchd label, so this only prints a notice.
echo "Retired: this no longer installs a schedule. Nothing was changed." >&2
echo "The nightly job com.notebooklm-mcp.refresh now runs the documentation publisher." >&2
echo "See docs/doc_refresh/PUBLISHER.md." >&2
exit 1
