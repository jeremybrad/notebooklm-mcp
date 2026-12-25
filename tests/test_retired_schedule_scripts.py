"""The retired schedule helpers only print a notice. They never touch a launchd job.

The source is checked first: fixed messages to stderr and a final exit 1, with nothing for
the shell to expand. A script is run only after it passes that check, so a regression
cannot reach the real launchd from here.
"""

from pathlib import Path
import re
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


NOTICE = re.compile(r"""echo "[^"$`\\\\!]*" >&2""")


def assert_only_a_notice(source):
    code = [x for x in source.splitlines() if x.strip() and not x.startswith("#")]
    assert code[-1] == "exit 1"
    assert all(NOTICE.fullmatch(line) for line in code[:-1]), code


def _tree(root):
    return {
        p.relative_to(root): p.is_file() and p.read_bytes() for p in root.rglob("*")
    }


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("command", [None, PUBLISHER, RETIRED])
def test_only_prints_a_notice(tmp_path, script, command):
    path = ROOT / "00_run" / script
    assert_only_a_notice(path.read_text())
    home, empty = tmp_path / "home", tmp_path / "bin"
    agents = home / "Library/LaunchAgents"
    agents.mkdir(parents=True)
    empty.mkdir()
    if command:
        (agents / f"{LABEL}.plist").write_text(PLIST.format(command=command))
    before = _tree(home)
    result = subprocess.run(
        ["/bin/bash", str(path)],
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


@pytest.mark.parametrize(
    "line",
    [
        'echo "$(/bin/launchctl list)" >&2',
        'echo "`/bin/launchctl list`" >&2',
        'echo "x" >&2; /bin/launchctl list',
        "/bin/launchctl list",
        'echo "x" > "$HOME/file"',
    ],
)
def test_the_source_check_rejects_anything_else(line):
    assert_only_a_notice('echo "x" >&2\nexit 1\n')
    with pytest.raises(AssertionError):
        assert_only_a_notice(f"{line}\nexit 1\n")
