# 00_run

Helpers for the retired `notebooklm-sync` schedule live here.

**Do not run them on a machine that runs the
[documentation publisher](../docs/doc_refresh/PUBLISHER.md).** They act on the same
launchd job, `com.notebooklm-mcp.refresh`. As a safeguard, installing refuses if any job
with that name exists or its state cannot be checked. Uninstalling removes only a job that
exactly matches what the installer writes, on disk and, when loaded, in launchd. It keeps
the file if launchd does not confirm that the job is gone.

## Current Scripts

- `install_refresh_schedule.sh` installs and loads the retired nightly `launchd` job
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
