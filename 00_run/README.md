# 00_run

The scripts here belonged to the retired `notebooklm-sync` schedule. Its launchd job,
`com.notebooklm-mcp.refresh`, now runs the
[documentation publisher](../docs/doc_refresh/PUBLISHER.md).

## Current Scripts

- `install_refresh_schedule.sh` and `uninstall_refresh_schedule.sh` print a notice, exit
  with an error and change nothing

## Removing an old job by hand

Look at what the job runs before you touch it:

```bash
launchctl print "gui/$(id -u)/com.notebooklm-mcp.refresh"
```

If its arguments name `publication_cli`, it is the publisher. Leave it alone. If they name
`notebooklm-sync`, it is the retired job. Unload it with `launchctl bootout` and the same
`gui/...` name, then delete its file from `~/Library/LaunchAgents`.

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
