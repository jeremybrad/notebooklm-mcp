#!/usr/bin/env bash
# Retired: removes the old notebooklm-sync schedule, and nothing else. The documentation
# publisher (docs/doc_refresh/PUBLISHER.md) now uses the same launchd label.
set -euo pipefail

LABEL="com.notebooklm-mcp.refresh"
TARGET_PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
NOT_LOADED=113 # launchctl print: "Could not find service"

refuse() {
  echo "Refusing: $1" >&2
  echo "On a publisher machine this job is the documentation publisher. See docs/doc_refresh/PUBLISHER.md." >&2
  echo "The installed job was not changed." >&2
  exit 1
}

is_retired() {
  [[ "$1" == *"notebooklm-sync --all --apply"* && "$1" != *"publication_cli"* ]]
}

loaded=0
job="$(launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null)" || loaded=$?

if [[ ! -e "$TARGET_PLIST" && ! -L "$TARGET_PLIST" && "$loaded" -eq "$NOT_LOADED" ]]; then
  echo "No launchd job found at: $TARGET_PLIST"
  exit 0
fi

# Remove only a job that is positively identified as the retired one, on disk and,
# when it is loaded, in launchd too. Anything unreadable or unknown is left alone.
if [[ -L "$TARGET_PLIST" || ! -f "$TARGET_PLIST" ]]; then
  refuse "$TARGET_PLIST is not a regular file."
fi
arguments="$(plutil -extract ProgramArguments json -o - "$TARGET_PLIST" 2>/dev/null)" ||
  refuse "$TARGET_PLIST could not be read."
is_retired "$arguments" || refuse "$TARGET_PLIST does not run the retired schedule."
if [[ "$loaded" -ne "$NOT_LOADED" ]]; then
  [[ "$loaded" -eq 0 ]] && is_retired "$job" ||
    refuse "the loaded $LABEL is not the retired schedule, or could not be checked."
fi

launchctl unload "$TARGET_PLIST" >/dev/null 2>&1 || true
rm -f "$TARGET_PLIST"
echo "Removed launchd job: $TARGET_PLIST"
