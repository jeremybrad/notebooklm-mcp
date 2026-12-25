#!/usr/bin/env bash
# Retired. This used to remove the notebooklm-sync schedule. The documentation publisher
# now uses the same launchd label, so this only prints a notice.
echo "Retired: this no longer removes a schedule. Nothing was changed." >&2
echo "The nightly job com.notebooklm-mcp.refresh now runs the documentation publisher." >&2
echo "See docs/doc_refresh/PUBLISHER.md. To remove an old job by hand, see 00_run/README.md." >&2
exit 1
