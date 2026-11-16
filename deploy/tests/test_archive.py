"""Small offline checks for destructive restore boundaries; no Docker needed."""
import importlib.util
import io
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

spec = importlib.util.spec_from_file_location("volume_archive", Path(__file__).parents[1] / "docker/volume_archive.py")
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)


class ArchiveTest(unittest.TestCase):
    def test_backup_flattens_only_internal_regular_file_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in archive.NAMES:
                (root / name).mkdir()
            (root / "cache/model.bin").write_bytes(b"model-weights")
            link = root / "cache/snapshot.bin"
            try:
                link.symlink_to("model.bin")
            except OSError:
                self.skipTest("Host does not permit symlinks")
            output = io.BytesIO()
            archive.backup(root, output)
            output.seek(0)
            with tarfile.open(fileobj=output) as result:
                self.assertTrue(result.getmember("cache/snapshot.bin").isfile())
                self.assertEqual(result.extractfile("cache/snapshot.bin").read(), b"model-weights")
            link.unlink()
            outside = root / "outside-secret"
            outside.write_bytes(b"private")
            link.symlink_to(outside)
            with self.assertRaises(ValueError):
                archive.backup(root, io.BytesIO())

    def test_round_trip_and_nonempty_restore_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for side in ("source", "target"):
                for name in archive.NAMES:
                    (root / side / name).mkdir(parents=True)
            (root / "source/app/database.db").write_bytes(b"test-database")
            (root / "source/web/session.db").write_bytes(b"encrypted-test-session")
            stream = io.BytesIO()
            archive.backup(root / "source", stream)
            stream.seek(0)
            archive.restore(root / "target", stream)
            self.assertEqual((root / "target/app/database.db").read_bytes(), b"test-database")
            stream.seek(0)
            with self.assertRaisesRegex(ValueError, "empty"):
                archive.restore(root / "target", stream)

    def test_rejects_traversal_absolute_paths_and_links(self):
        for name, kind in (("app/../../outside", tarfile.REGTYPE), ("/app/escape", tarfile.REGTYPE), ("app/link", tarfile.SYMTYPE), ("app/device", tarfile.CHRTYPE)):
            member = tarfile.TarInfo(name)
            member.type = kind
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive.validate_members([member])

    def test_backup_rejects_special_files_before_claiming_a_restorable_archive(self):
        # Reproduce tarfile's Unix FIFO classification without creating a Windows pipe.
        original = tarfile.TarFile.gettarinfo
        def classify(handle, name=None, *args, **kwargs):
            member = original(handle, name, *args, **kwargs)
            if str(name).endswith("namedpipe"):
                member.type = tarfile.FIFOTYPE
            return member
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in archive.NAMES:
                (root / name).mkdir()
            (root / "app/namedpipe").touch()
            with patch.object(tarfile.TarFile, "gettarinfo", classify):
                with self.assertRaisesRegex(ValueError, "Unsafe"):
                    archive.backup(root, io.BytesIO())


if __name__ == "__main__":
    unittest.main()
