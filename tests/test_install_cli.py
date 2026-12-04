"""Installation errors through the real Copier CLI; uv is a deterministic probe."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

from tests.test_update_contract import fixture_git, snapshot

SOURCE = Path(__file__).resolve().parents[1]


def bounded_cli(arguments: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    process = subprocess.Popen([sys.executable, "-m", "copier", *arguments], cwd=cwd,
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, start_new_session=True)
    try:
        output, _ = process.communicate(timeout=90)
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=10)
    return subprocess.CompletedProcess(process.args, process.returncode, output)


def copy_arguments(source: Path, destination: Path, install: str | None = "true") -> list[str]:
    args = ["copy", "--trust", "--defaults", "--vcs-ref=HEAD", "-d", "project_license=MIT",
            "-d", "use_http_api=true", "-d", "use_mcp=false", "-d", "database=none",
            "-d", "settings_backend=getenv", "-d", "use_magutils=false", "-d", "use_http_client=false"]
    if install is not None:
        args += ["-d", "install_dependencies=" + install]
    return args + [str(source), str(destination)]


def probe_environment(root: Path, mode: str) -> tuple[dict[str, str], Path]:
    binary = root / "bin"
    binary.mkdir()
    git = shutil.which("git")
    if git is None:
        raise AssertionError("git is required for CLI contract tests")
    # Git's public CLI invokes standard utilities; isolate only uv, not its tools.
    for directory in os.defpath.split(os.pathsep):
        for executable in Path(directory).iterdir():
            target = binary / executable.name
            if executable.name != "uv" and executable.is_file() and not target.exists():
                target.symlink_to(executable)
    if not (binary / "git").exists():
        (binary / "git").symlink_to(git)
    calls = root / "calls.json"
    if mode != "missing":
        uv = binary / "uv"
        uv.write_text("#!" + sys.executable + '\nimport json,os,sys\nfrom pathlib import Path\nPath(os.environ["UV_PROBE"]).write_text(json.dumps([os.getcwd(),sys.argv[1:]]))\nprint("UV_PROBE_DIAGNOSTIC", file=sys.stderr)\nraise SystemExit(' + ("7" if mode == "failure" else "0") + ')\n')
        uv.chmod(0o644 if mode == "unlaunchable" else 0o755)
    return os.environ | {"PATH": str(binary), "UV_PROBE": str(calls), "NO_COLOR": "1"}, calls


class InstallCliContract(unittest.TestCase):
    def test_success_and_non_install_modes(self) -> None:
        for mode in ("yes", "default", "no", "skip", "pretend"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="cli spaces ; $() ") as tmp:
                root = Path(tmp)
                env, calls = probe_environment(root, "success")
                destination = root / "project with spaces"
                args = copy_arguments(SOURCE, destination, None if mode == "default" else "false" if mode == "no" else "true")
                if mode in ("skip", "pretend"):
                    args.insert(1, "--skip-tasks" if mode == "skip" else "--pretend")
                result = bounded_cli(args, env, root)
                self.assertEqual(result.returncode, 0, "Copier success/non-install exit")
                self.assertNotIn("Traceback (most recent call last)", result.stdout)
                self.assertEqual(calls.exists(), mode == "yes")
                if calls.exists():
                    self.assertEqual(json.loads(calls.read_text()), [str(destination), ["sync"]])
                self.assertEqual((destination / "main.py").exists(), mode != "pretend")
                self.assertFalse((destination / ".git").exists())

    def test_failure_messages_and_cleanup(self) -> None:
        for failure in ("failure", "missing", "unlaunchable"):
            for policy in ("cleanup", "no-cleanup", "existing"):
                with self.subTest(failure=failure, policy=policy), tempfile.TemporaryDirectory(prefix="cli errors space ") as tmp:
                    root = Path(tmp)
                    env, calls = probe_environment(root, failure)
                    destination = root / "project with spaces"
                    marker = destination / "personal.txt"
                    if policy == "existing":
                        destination.mkdir()
                        marker.write_text("user data must survive")
                    args = copy_arguments(SOURCE, destination)
                    if policy == "no-cleanup":
                        args.insert(1, "--no-cleanup")
                    result = bounded_cli(args, env, root)
                    self.assertNotEqual(result.returncode, 0)
                    # Assertions intentionally never emit CLI tracebacks or product source.
                    output = result.stdout.lower()
                    self.assertFalse("traceback (most recent call last)" in output)
                    self.assertFalse("jinja2.exceptions" in output)
                    self.assertTrue(bool(re.search("[а-я]", output)), "Russian error text required")
                    self.assertTrue("uv sync" in output)
                    self.assertTrue("--no-cleanup" in output)
                    self.assertFalse(bool(re.search(r"успеш|successfully|installation complete", output)))
                    self.assertEqual(calls.exists(), failure == "failure")
                    if failure == "failure":
                        self.assertTrue("uv_probe_diagnostic" in output)
                        self.assertEqual(json.loads(calls.read_text()), [str(destination), ["sync"]])
                    self.assertEqual(destination.exists(), policy != "cleanup")
                    if policy != "cleanup":
                        self.assertTrue((destination / "main.py").exists())
                    if policy == "existing":
                        self.assertEqual(marker.read_text(), "user data must survive")

    def test_cli_update_never_installs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cli-update-") as tmp:
            root = Path(tmp)
            source = root / "fixture"
            snapshot(SOURCE, source)
            env, calls = probe_environment(root, "success")
            destination = root / "project spaces"
            args = copy_arguments(source, destination)
            args[args.index("--vcs-ref=HEAD")] = "--vcs-ref=v1.0.0"
            self.assertEqual(bounded_cli(args, env, root).returncode, 0)
            self.assertTrue(calls.exists())
            calls.unlink()
            fixture_git(destination, "init")
            fixture_git(destination, "add", ".")
            fixture_git(destination, "commit", "-m", "Synthetic CLI destination")
            result = bounded_cli(["update", "--trust", "--defaults", "--vcs-ref=v2.0.0", str(destination)], env, root)
            self.assertEqual(result.returncode, 0, "CLI update exit")
            self.assertFalse(calls.exists())
            self.assertEqual((destination / "README_UPDATE_MARKER.txt").read_text(), "contract update v2\n")
