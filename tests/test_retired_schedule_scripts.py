"""The retired schedule helpers must never replace or delete the publisher's job.

Isolation: each test has a temporary HOME, and PATH holds only a stub launchctl and
symlinks to the few tools the scripts need. The system launchctl is not on that PATH,
so a broken stub fails the test instead of reaching the real launchd domain.
"""

from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="launchd helpers are macOS only"
)

ROOT = Path(__file__).resolve().parents[1]
LABEL = "com.notebooklm-mcp.refresh"
MODULE = "notebooklm_mcp.doc_refresh.publication_cli"
PUBLISHER = ["/usr/bin/python3", "-m", MODULE, "publish"]
RETIRED = ["/bin/zsh", "-lc", "/x/uv run notebooklm-sync --all --apply --changed-only"]
INSTALL, UNINSTALL = "install_refresh_schedule.sh", "uninstall_refresh_schedule.sh"
BOTH = pytest.mark.parametrize("script", [INSTALL, UNINSTALL])
NOT_LOADED = 113
TOOLS = ("cat", "dirname", "id", "mkdir", "mktemp", "plutil", "rm", "sed")

STUB = """#!/bin/sh
echo "$@" >> "{root}/calls"
if [ "$1" = print ]; then
  [ -f "{root}/loaded" ] && /bin/cat "{root}/loaded"
  exit "$(/bin/cat "{root}/print_status")"
fi
"""


class Host:
    def __init__(self, root):
        self.root, self.home, self.bin = root, root / "home", root / "bin"
        self.plist = self.home / f"Library/LaunchAgents/{LABEL}.plist"
        self.plist.parent.mkdir(parents=True)
        self.bin.mkdir()
        for tool in TOOLS:
            (self.bin / tool).symlink_to(shutil.which(tool, path="/usr/bin:/bin"))
        stub = self.bin / "launchctl"
        stub.write_text(STUB.format(root=root))
        stub.chmod(0o755)
        self.loaded(None)

    def loaded(self, arguments, status=0):
        (self.root / "print_status").write_text(
            str(NOT_LOADED if arguments is None else status)
        )
        if arguments is not None:
            body = "\n".join(f"\t\t{a}" for a in arguments)
            (self.root / "loaded").write_text(
                f"{LABEL} = {{\n\targuments = {{\n{body}\n\t}}\n}}\n"
            )

    def write(self, arguments, fmt=plistlib.FMT_XML):
        document = {"Label": LABEL, "ProgramArguments": arguments}
        self.plist.write_bytes(plistlib.dumps(document, fmt=fmt))

    def run(self, script):
        env = {"HOME": str(self.home), "PATH": str(self.bin), "TMPDIR": str(self.root)}
        command = ["/bin/bash", str(ROOT / "00_run" / script)]
        return subprocess.run(
            command, env=env, capture_output=True, text=True, timeout=30
        )

    def changes(self):
        """Every launchctl call that is not a read."""
        calls = self.root / "calls"
        lines = calls.read_text().splitlines() if calls.exists() else []
        return [line for line in lines if not line.startswith("print ")]

    def assert_refused(self, script):
        before = self.plist.read_bytes() if self.plist.exists() else None
        result = self.run(script)
        assert result.returncode == 1, result.stdout + result.stderr
        assert "PUBLISHER.md" in result.stderr
        assert (self.plist.read_bytes() if self.plist.exists() else None) == before
        assert self.changes() == []


@pytest.fixture
def host(tmp_path):
    return Host(tmp_path)


def _xml(argument, extra=""):
    return (
        '<?xml version="1.0" encoding="{enc}"?>\n<plist version="1.0">'
        f"{extra}<dict><key>ProgramArguments</key><array><string>-m</string>"
        f"<string>{argument}</string></array></dict></plist>"
    )


def test_the_real_launchctl_is_unreachable(host):
    assert shutil.which("launchctl", path=str(host.bin)) == str(host.bin / "launchctl")
    (host.bin / "launchctl").unlink()
    assert shutil.which("launchctl", path=str(host.bin)) is None


@BOTH
@pytest.mark.parametrize("fmt", [plistlib.FMT_XML, plistlib.FMT_BINARY])
def test_refuses_a_publisher_plist(host, script, fmt):
    host.write(PUBLISHER, fmt)
    host.assert_refused(script)


@BOTH
def test_refuses_encoded_publisher_plists(host, script):
    escaped = _xml(MODULE.replace(".", "&#46;")).format(enc="UTF-8")
    host.plist.write_text(escaped)
    host.assert_refused(script)
    host.plist.write_bytes(_xml(MODULE).format(enc="UTF-16").encode("utf-16"))
    host.assert_refused(script)


@BOTH
def test_refuses_a_malformed_plist(host, script):
    host.plist.write_text("<plist><dict>")
    host.assert_refused(script)


@BOTH
def test_refuses_an_unreadable_plist(host, script):
    host.write(PUBLISHER)
    host.plist.chmod(0)
    result = host.run(script)
    host.plist.chmod(0o600)
    assert result.returncode == 1 and "PUBLISHER.md" in result.stderr
    assert plistlib.loads(host.plist.read_bytes())["ProgramArguments"] == PUBLISHER
    assert host.changes() == []


@BOTH
@pytest.mark.parametrize("dangling", [False, True])
def test_refuses_a_symlink(host, script, dangling):
    target = host.root / "elsewhere.plist"
    if not dangling:
        target.write_bytes(plistlib.dumps({"ProgramArguments": RETIRED}))
    host.plist.symlink_to(target)
    result = host.run(script)
    assert result.returncode == 1 and "PUBLISHER.md" in result.stderr
    assert host.plist.is_symlink() and target.exists() is not dangling
    assert host.changes() == []


@BOTH
def test_refuses_a_loaded_publisher_without_its_plist(host, script):
    host.loaded(PUBLISHER)
    host.assert_refused(script)


@BOTH
def test_refuses_a_loaded_publisher_behind_a_stale_retired_plist(host, script):
    host.write(RETIRED)
    host.loaded(PUBLISHER)
    host.assert_refused(script)


@BOTH
def test_refuses_when_the_loaded_state_cannot_be_checked(host, script):
    host.loaded([], status=1)
    host.assert_refused(script)


def test_install_refuses_an_existing_retired_job(host):
    host.write(RETIRED)
    host.assert_refused(INSTALL)


def test_install_works_when_no_job_exists(host):
    result = host.run(INSTALL)
    assert result.returncode == 0, result.stderr
    arguments = plistlib.loads(host.plist.read_bytes())["ProgramArguments"]
    assert "notebooklm-sync --all --apply" in arguments[-1]
    assert host.changes() == [f"load {host.plist}"]


@pytest.mark.parametrize("is_loaded", [False, True])
def test_uninstall_removes_what_install_wrote(host, is_loaded):
    assert host.run(INSTALL).returncode == 0
    if is_loaded:
        host.loaded(plistlib.loads(host.plist.read_bytes())["ProgramArguments"])
    result = host.run(UNINSTALL)
    assert result.returncode == 0, result.stderr
    assert not host.plist.exists()
    assert host.changes()[-1] == f"unload {host.plist}"


def test_uninstall_ignores_the_publisher_name_in_a_comment(host):
    comment = f"<!-- replaced by {MODULE} -->"
    host.plist.write_text(_xml(RETIRED[-1], extra=comment).format(enc="UTF-8"))
    result = host.run(UNINSTALL)
    assert result.returncode == 0, result.stderr
    assert not host.plist.exists()


def test_uninstall_without_a_job_changes_nothing(host):
    result = host.run(UNINSTALL)
    assert result.returncode == 0 and "No launchd job found" in result.stdout
    assert host.changes() == []
