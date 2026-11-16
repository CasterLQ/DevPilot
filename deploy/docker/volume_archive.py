"""Offline volume archive. Caller must stop all readers/writers before invocation."""
import argparse
import sys
import tarfile
from pathlib import Path, PurePosixPath

NAMES = ("app", "web", "cache")


def validate_members(members):
    for member in members:
        path = PurePosixPath(member.name)
        if (path.is_absolute() or ".." in path.parts or not path.parts
                or path.parts[0] not in NAMES or not (member.isdir() or member.isfile())):
            raise ValueError("Unsafe archive member")


def backup(root, output):
    for name in NAMES:
        volume = (root / name).resolve()
        for path in (root / name).rglob("*"):
            if path.is_symlink():
                target = path.resolve(strict=True)
                if not target.is_relative_to(volume) or not target.is_file():
                    raise ValueError("Symlink must target a regular file in the same volume")
    # HF model snapshots use internal file links. Store file bytes, never links.
    with tarfile.open(fileobj=output, mode="w|gz", dereference=True) as archive:
        def supported(member):
            validate_members([member])
            return member
        for name in NAMES:
            archive.add(root / name, arcname=name, filter=supported)


def restore(root, source):
    if any(any((root / name).iterdir()) for name in NAMES):
        raise ValueError("Restore requires three empty target volumes")
    # Seekable input is required to validate every path before any extraction.
    with tarfile.open(fileobj=source, mode="r:gz") as archive:
        members = archive.getmembers()
        validate_members(members)
        if not all(any(m.name == name and m.isdir() for m in members) for name in NAMES):
            raise ValueError("Incomplete volume archive")
        archive.extractall(root, members=members, filter="data")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("backup", "restore"))
    args = parser.parse_args()
    if args.action == "backup":
        backup(Path("/volumes"), sys.stdout.buffer)
    else:
        # stdin from Docker is a pipe; spool privately before validation/extraction.
        import shutil
        import tempfile
        with tempfile.TemporaryFile() as spool:
            shutil.copyfileobj(sys.stdin.buffer, spool)
            spool.seek(0)
            restore(Path("/volumes"), spool)


if __name__ == "__main__":
    main()
