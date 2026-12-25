# 00_run

Helpers for the retired `notebooklm-sync` schedule live here.

**Do not run them on a machine that runs the
[documentation publisher](../docs/doc_refresh/PUBLISHER.md).** They act on the same
launchd job, `com.notebooklm-mcp.refresh`. They refuse when the publisher owns that job,
because installing would replace it and uninstalling would delete it.

## Current Scripts

- `install_refresh_schedule.sh` installs the retired nightly `launchd` job and reloads it at once
- `uninstall_refresh_schedule.sh` removes that `launchd` job

## Scheduled Command

The retired schedule ran:

```bash
notebooklm-sync --all --apply --changed-only
```

## Evidence Paths

- `~/.config/notebooklm-mcp/refresh.log`
- `~/.config/notebooklm-mcp/sync_receipts/`

## Read-Only Smoke

For the routine non-mutating verification path, use the smoke ladder in
`docs/CLI.md`:

```bash
notebooklm-sync --list
```
