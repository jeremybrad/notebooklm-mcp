# 00_run

The scripts here belonged to the retired `notebooklm-sync` schedule. Its launchd job,
`com.notebooklm-mcp.refresh`, now runs the
[documentation publisher](../docs/doc_refresh/PUBLISHER.md).

## Current Scripts

- `install_refresh_schedule.sh` and `uninstall_refresh_schedule.sh` print a notice, exit
  with an error and change nothing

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
