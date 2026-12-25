"""The retired schedule helpers only print a notice. They never touch a launchd job.

Each run has a temporary HOME and an empty PATH, so no external tool can be found.
"""

from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LABEL = "com.notebooklm-mcp.refresh"
SCRIPTS = ["install_refresh_schedule.sh", "uninstall_refresh_schedule.sh"]
PLIST = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>Label</key>'
    f"<string>{LABEL}</string><key>ProgramArguments</key><array>"
    "<string>/bin/zsh</string><string>-lc</string><string>{command}</string>"
    "</array></dict></plist>\n"
)
PUBLISHER = "python -m notebooklm_mcp.doc_refresh.publication_cli publish"
RETIRED = "/x/uv run notebooklm-sync --all --apply --changed-only"


def _tree(root):
    return {
        p.relative_to(root): p.is_file() and p.read_bytes() for p in root.rglob("*")
    }


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("command", [None, PUBLISHER, RETIRED])
def test_only_prints_a_notice(tmp_path, script, command):
    home, empty = tmp_path / "home", tmp_path / "bin"
    agents = home / "Library/LaunchAgents"
    agents.mkdir(parents=True)
    empty.mkdir()
    if command:
        (agents / f"{LABEL}.plist").write_text(PLIST.format(command=command))
    before = _tree(home)
    result = subprocess.run(
        ["/bin/bash", str(ROOT / "00_run" / script)],
        env={"HOME": str(home), "PATH": str(empty)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 1
    assert "Nothing was changed" in result.stderr
    assert "PUBLISHER.md" in result.stderr
    assert "not found" not in result.stderr
    assert _tree(home) == before


@pytest.mark.parametrize("script", SCRIPTS)
def test_runs_no_external_command(script):
    lines = (ROOT / "00_run" / script).read_text().splitlines()
    code = [line for line in lines if line.strip() and not line.startswith("#")]
    assert all(line.startswith("echo ") or line == "exit 1" for line in code)
