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

# The exact job that install_refresh_schedule.sh writes. Only the path to uv may differ.
RETIRED_COMMAND='^/[A-Za-z0-9._/@+-]+/uv run notebooklm-sync --all --apply --changed-only$'

field() {
  plutil -extract "$1" raw -o - "$TARGET_PLIST" 2>/dev/null
}

plist_is_retired() {
  [[ "$(field Label)" == "$LABEL" ]] || return 1
  [[ "$(field ProgramArguments)" == 3 ]] || return 1
  [[ "$(field ProgramArguments.0)" == "/bin/zsh" ]] || return 1
  [[ "$(field ProgramArguments.1)" == "-lc" ]] || return 1
  [[ "$(field ProgramArguments.2)" =~ $RETIRED_COMMAND ]] || return 1
  ! field Program >/dev/null
}

# The loaded job must come from this plist and run exactly its arguments.
loaded_matches_plist() {
  local tab=$'\t' nl=$'\n' path arguments
  path="$nl${tab}path = $TARGET_PLIST$nl"
  arguments="$nl${tab}arguments = {$nl$tab$tab/bin/zsh$nl$tab$tab-lc$nl"
  arguments+="$tab$tab$(field ProgramArguments.2)$nl$tab}$nl"
  [[ "$1$nl" == *"$path"* && "$1$nl" == *"$arguments"* ]]
}

job_status() {
  local status=0
  launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null || status=$?
  return "$status"
}

loaded=0
job="$(job_status)" || loaded=$?

if [[ ! -e "$TARGET_PLIST" && ! -L "$TARGET_PLIST" && "$loaded" -eq "$NOT_LOADED" ]]; then
  echo "No launchd job found at: $TARGET_PLIST"
  exit 0
fi

# Remove only the retired job, identified on disk and, when it is loaded, in launchd too.
# Anything unreadable, unknown or merely similar is left alone.
if [[ -L "$TARGET_PLIST" || ! -f "$TARGET_PLIST" ]]; then
  refuse "$TARGET_PLIST is not a regular file."
fi
plist_is_retired || refuse "$TARGET_PLIST could not be read, or is not the retired schedule."
if [[ "$loaded" -ne "$NOT_LOADED" ]]; then
  if [[ "$loaded" -ne 0 ]] || ! loaded_matches_plist "$job"; then
    refuse "the loaded $LABEL is not the retired schedule, or could not be checked."
  fi
  launchctl unload "$TARGET_PLIST" >/dev/null 2>&1 || true
  # Keep the plist unless launchd confirms that the job is gone.
  for _ in 1 2 3 4 5; do
    loaded=0
    job_status >/dev/null || loaded=$?
    [[ "$loaded" -eq "$NOT_LOADED" ]] && break
    sleep 1
  done
  if [[ "$loaded" -ne "$NOT_LOADED" ]]; then
    echo "The retired $LABEL is still loaded, or could not be checked. $TARGET_PLIST was kept." >&2
    exit 1
  fi
fi

rm -f "$TARGET_PLIST"
echo "Removed launchd job: $TARGET_PLIST"
