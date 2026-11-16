import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

DEPLOY = Path(__file__).parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, DEPLOY / (name + ".py"))
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class ServerDeployTest(unittest.TestCase):
    def test_certificate_retry_reloads_when_previous_install_failed_after_writing_files(self):
        certificates = module("certificates")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evidence").mkdir()
            (root / "evidence/certbot-image.txt").write_text("certbot/certbot@sha256:test")
            source = root / "certbot/conf/live/test.example"
            source.mkdir(parents=True)
            (source / "fullchain.pem").write_bytes(b"certificate")
            (source / "privkey.pem").write_bytes(b"private-test-key")
            commands = []
            fail = [True]
            def fake(command, **kwargs):
                commands.append(command)
                if "ps" in command and fail[0]:
                    fail[0] = False
                    raise subprocess.CalledProcessError(1, command)
                output = "edge\n" if "ps" in command else b"public"
                return subprocess.CompletedProcess(command, 0, stdout=output, stderr=b"")
            args = ["certificates", "install", "--shared-root", str(root), "--release-root", str(root), "--domain", "test.example", "--webroot", str(root)]
            with patch("sys.argv", args), patch.object(certificates, "run", fake):
                with self.assertRaises(subprocess.CalledProcessError):
                    certificates.main()
                self.assertTrue((root / "tls/fullchain.pem").exists())
                certificates.main()
            self.assertTrue(any(command[-3:] == ["nginx", "-s", "reload"] for command in commands))

    def test_compose_files_and_env_files_reach_all_operations(self):
        manage = module("manage")
        prefix = manage.compose_command([Path("base.yml"), Path("server.yml")], [Path("server.env")], "devpilot-test")
        self.assertEqual(prefix.count("--file"), 2)
        self.assertIn("--env-file", prefix)
        self.assertEqual(prefix[-2:], ["--project-name", "devpilot-test"])
        calls = []
        def fake(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as directory, patch.object(manage, "DEPLOY", Path(directory)), patch.object(manage, "COMPOSE", prefix), patch.object(manage, "run", fake):
            manage.running()
            manage.backup()
            archive = next((Path(directory) / "backups").glob("*.tar.gz"))
            manage.restore(str(archive))
        self.assertTrue(calls)
        self.assertTrue(all(command[:len(prefix)] == prefix for command in calls))

    def test_release_includes_untracked_source_but_excludes_credentials(self):
        release = module("release")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            for name, data in {"frontend/Dockerfile": "new untracked file", "frontend/src/app.ts": "source", "frontend/.env.local": "private", "backend/data/devpilot.db": "private", "deploy/secrets/auth_secret": "private", "serverInfo.txt": "private"}.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data, encoding="utf-8")
            output = Path(directory) / "release.tar.gz"
            result = release.build_release_archive(root, output, "test-release")
            with tarfile.open(output) as archive:
                names = archive.getnames()
                self.assertIn("frontend/Dockerfile", names)
                self.assertIn("frontend/src/app.ts", names)
                self.assertFalse(any(".env.local" in name or ".db" in name or "secrets/" in name or "serverInfo" in name for name in names))
                manifest = json.load(archive.extractfile("RELEASE_MANIFEST.json"))
            self.assertEqual(result["release_id"], "test-release")
            self.assertIn("frontend/Dockerfile", manifest["files"])

    def test_release_rejects_symlink_escape(self):
        release = module("release")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            (root / "frontend/src").mkdir(parents=True)
            target = Path(directory) / "private.txt"
            target.write_text("private", encoding="utf-8")
            try:
                (root / "frontend/src/linked.ts").symlink_to(target)
            except OSError:
                self.skipTest("Host does not permit symlinks")
            with self.assertRaisesRegex(ValueError, "[Ss]ymlink"):
                release.build_release_archive(root, Path(directory) / "out.tar.gz", "test")


if __name__ == "__main__":
    unittest.main()
