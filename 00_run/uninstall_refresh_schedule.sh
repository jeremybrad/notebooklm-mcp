#!/usr/bin/env bash
set -euo pipefail

TARGET_PLIST="$HOME/Library/LaunchAgents/com.notebooklm-mcp.refresh.plist"

# The publisher now owns this job. These helpers belong to the retired notebooklm-sync schedule.
if [[ -f "$TARGET_PLIST" ]] && grep -aq "notebooklm_mcp.doc_refresh.publication_cli" "$TARGET_PLIST"; then
  echo "Refusing: $TARGET_PLIST runs the documentation publisher, not this retired schedule." >&2
  echo "See docs/doc_refresh/PUBLISHER.md. Nothing was changed." >&2
  exit 1
fi

if [[ -f "$TARGET_PLIST" ]]; then
  launchctl unload "$TARGET_PLIST" >/dev/null 2>&1 || true
  rm -f "$TARGET_PLIST"
  echo "Removed launchd job: $TARGET_PLIST"
else
  echo "No launchd job found at: $TARGET_PLIST"
fi
