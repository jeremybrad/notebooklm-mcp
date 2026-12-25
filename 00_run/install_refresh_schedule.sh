#!/usr/bin/env bash
# Retired: installs the old notebooklm-sync schedule. The documentation publisher
# (docs/doc_refresh/PUBLISHER.md) now uses the same launchd label.
set -euo pipefail

LABEL="com.notebooklm-mcp.refresh"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SOURCE_PLIST="$REPO_ROOT/30_config/$LABEL.plist"
TARGET_DIR="$HOME/Library/LaunchAgents"
TARGET_PLIST="$TARGET_DIR/$LABEL.plist"
LOG_DIR="$HOME/.config/notebooklm-mcp"
NOT_LOADED=113 # launchctl print: "Could not find service"

refuse() {
  echo "Refusing: $1" >&2
  echo "On a publisher machine this job is the documentation publisher. See docs/doc_refresh/PUBLISHER.md." >&2
  echo "The installed job was not changed." >&2
  exit 1
}

# Never replace a job. Only a definite "not loaded" and no file at all may proceed.
loaded=0
launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1 || loaded=$?
if [[ "$loaded" -ne "$NOT_LOADED" ]]; then
  refuse "$LABEL is already loaded, or its state could not be checked."
fi
if [[ -e "$TARGET_PLIST" || -L "$TARGET_PLIST" ]]; then
  refuse "$TARGET_PLIST already exists."
fi

if [[ ! -f "$SOURCE_PLIST" ]]; then
  echo "Missing plist template: $SOURCE_PLIST" >&2
  exit 1
fi

mkdir -p "$TARGET_DIR" "$LOG_DIR"

# Write the whole file first, then give it its real name in one step. ln fails if anything
# has taken that name, so a failed or concurrent install never leaves a partial job file.
TMP_PLIST="$(mktemp "$TARGET_DIR/.$LABEL.XXXXXX")"
trap 'rm -f "$TMP_PLIST"' EXIT
sed \
  -e "s|__HOME__|$HOME|g" \
  -e "s|__REPO_ROOT__|$REPO_ROOT|g" \
  "$SOURCE_PLIST" > "$TMP_PLIST"
ln -n "$TMP_PLIST" "$TARGET_PLIST" 2>/dev/null ||
  refuse "$TARGET_PLIST could not be created as a new file."

launchctl load "$TARGET_PLIST"

echo "Installed launchd job: $TARGET_PLIST"
echo "Log path: $LOG_DIR/refresh.log"
echo "Scheduled: nightly at 02:00 local time"
