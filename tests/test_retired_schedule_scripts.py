"""The retired schedule helpers must not replace or delete the publisher's job.

Every test runs in a temporary HOME with a stub launchctl first on PATH, so the
real LaunchAgent is never read, written or reloaded.
"""

import os
from pathlib import Path
import plistlib
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LABEL = "com.notebooklm-mcp.refresh"
PUBLISHER = [
    "/usr/bin/python3",
    "-m",
    "notebooklm_mcp.doc_refresh.publication_cli",
    "publish",
]
RETIRED = ["/bin/zsh", "-lc", "uv run notebooklm-sync --all --apply --changed-only"]


@pytest.fixture
def host(tmp_path):
    home, stubs, calls = tmp_path / "home", tmp_path / "bin", tmp_path / "calls"
    (home / "Library/LaunchAgents").mkdir(parents=True)
    stubs.mkdir()
    stub = stubs / "launchctl"
    stub.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    stub.chmod(0o755)
    plist = home / f"Library/LaunchAgents/{LABEL}.plist"

    def run(script):
        env = {"HOME": str(home), "PATH": f"{stubs}{os.pathsep}/usr/bin:/bin"}
        return subprocess.run(
            ["/bin/bash", str(ROOT / "00_run" / script)],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    return plist, calls, run


def _write(plist, arguments, fmt=plistlib.FMT_XML):
    plist.write_bytes(
        plistlib.dumps({"Label": LABEL, "ProgramArguments": arguments}, fmt=fmt)
    )
    return plist.read_bytes()


@pytest.mark.parametrize("fmt", [plistlib.FMT_XML, plistlib.FMT_BINARY])
@pytest.mark.parametrize(
    "script", ["install_refresh_schedule.sh", "uninstall_refresh_schedule.sh"]
)
def test_refuses_when_the_publisher_owns_the_job(host, script, fmt):
    plist, calls, run = host
    before = _write(plist, PUBLISHER, fmt)
    result = run(script)
    assert result.returncode == 1
    assert "PUBLISHER.md" in result.stderr
    assert plist.read_bytes() == before
    assert not calls.exists()


def test_install_still_works_without_a_publisher_job(host):
    plist, calls, run = host
    result = run("install_refresh_schedule.sh")
    assert result.returncode == 0, result.stderr
    assert "notebooklm-sync" in plist.read_text()
    assert calls.exists()


def test_uninstall_still_removes_the_retired_job(host):
    plist, _, run = host
    _write(plist, RETIRED)
    result = run("uninstall_refresh_schedule.sh")
    assert result.returncode == 0, result.stderr
    assert not plist.exists()
