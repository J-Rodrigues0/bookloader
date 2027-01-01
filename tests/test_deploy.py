import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
}


class DeployTests(unittest.TestCase):
    """Run deploy.sh for real, with a stand-in for systemctl restart."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.source = self.folder / "source"
        self.root = self.folder / "root"
        self.pid = self.folder / "pid"
        self.addCleanup(self.stop_app)

        self.source.mkdir()
        self.git("init", "-q", "-b", "main")
        for name in ("app.py", "catalog.py", "sources.py", "visits.py", "style.css", "kobo.js"):
            shutil.copy(REPO / name, self.source)
        self.good = self.commit("First version")
        self.root.mkdir()
        self.git("clone", "-q", "--bare", ".", str(self.root / "repo.git"))

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        # The dead proxy keeps the app from downloading the book list in each test.
        restart = self.folder / "restart.sh"
        restart.write_text(
            f'[ -f {self.pid} ] && kill "$(cat {self.pid})" 2>/dev/null\n'
            f"https_proxy=http://127.0.0.1:9 PORT={port} python3 -B {self.root}/current/app.py >/dev/null 2>&1 &\n"
            f"echo $! > {self.pid}\n"
        )
        self.env = {
            **os.environ, **GIT_ENV,
            "BOOKLOADER_ROOT": str(self.root),
            "BOOKLOADER_RESTART": f"bash {restart}",
            "BOOKLOADER_HEALTH_URL": f"http://127.0.0.1:{port}/health",
            "BOOKLOADER_HEALTH_TRIES": "4",
        }

    def stop_app(self):
        if self.pid.exists():
            subprocess.run(["kill", self.pid.read_text().strip()], stderr=subprocess.DEVNULL)

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.source, env={**os.environ, **GIT_ENV},
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "--short=12", "HEAD")

    def deploy(self, *args):
        return subprocess.run(
            [REPO / "deploy" / "deploy.sh", *args], env=self.env, capture_output=True, text=True,
        )

    def current(self):
        return (self.root / "current" / "VERSION").read_text().strip()

    def test_deploys_updates_and_repeats(self):
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.current(), self.good)

        self.assertIn("Already running", self.deploy().stdout)

        newer = self.commit("Second version")
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.current(), newer)

    def test_ignores_other_branches(self):
        self.git("checkout", "-q", "-b", "unreviewed")
        self.commit("Not merged")
        self.assertEqual(self.deploy().returncode, 0)
        self.assertEqual(self.current(), self.good)

    def test_rolls_back_a_broken_version(self):
        self.assertEqual(self.deploy().returncode, 0)
        (self.source / "app.py").write_text("raise SystemExit('broken')\n")
        self.commit("Broken version")
        result = self.deploy()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"Rolled back to {self.good}", result.stderr)
        self.assertEqual(self.current(), self.good)

        # A restarted watcher must not keep interrupting the app with the same version.
        running = self.pid.read_text()
        self.assertIn("Skipping", self.deploy().stderr)
        self.assertEqual(self.pid.read_text(), running)
        self.assertIn("Rolled back", self.deploy("--retry").stderr)

        shutil.copy(REPO / "app.py", self.source)
        fixed = self.commit("Fixed version")
        self.assertEqual(self.deploy().returncode, 0)
        self.assertEqual(self.current(), fixed)

    def test_reports_a_broken_first_version(self):
        (self.source / "app.py").write_text("raise SystemExit('broken')\n")
        self.commit("Broken version")
        self.assertEqual(self.deploy().returncode, 2)

    def test_watcher_deploys_each_merge(self):
        log = (self.folder / "watch.log").open("w+")
        self.addCleanup(log.close)
        watcher = subprocess.Popen(
            [REPO / "deploy" / "watch.sh"], stdout=log, stderr=log,
            env={**self.env, "BOOKLOADER_DEPLOY": str(REPO / "deploy" / "deploy.sh")},
        )
        self.addCleanup(watcher.wait)
        self.addCleanup(watcher.terminate)

        def wait_for(version):
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                log.seek(0)
                if f"Running {version}." in log.read():
                    return
                time.sleep(0.1)
            self.fail(f"{version} was not deployed")

        wait_for(self.good)
        wait_for(self.commit("Second version"))
        log.seek(0)
        self.assertEqual(log.read().count("Deploying"), 2)

    def test_watcher_rejects_a_bad_interval(self):
        result = subprocess.run(
            [REPO / "deploy" / "watch.sh"], env={**self.env, "BOOKLOADER_INTERVAL": "0"},
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("whole number", result.stderr)


if __name__ == "__main__":
    unittest.main()
