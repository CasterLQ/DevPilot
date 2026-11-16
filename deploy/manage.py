"""Single-host deployment operations. Never reads or prints credential values."""
import argparse
import hashlib
import os
import secrets
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
SERVICES = {"edge", "frontend", "backend", "worker"}


def compose_command(compose_files: list[Path], env_files: list[Path], project_name: str | None = None):
    command = ["docker", "compose", "--project-directory", str(ROOT)]
    for filename in compose_files or [ROOT / "docker-compose.yml"]:
        command += ["--file", str(filename.resolve())]
    for filename in env_files or [DEPLOY / ".env"]:
        command += ["--env-file", str(filename.resolve())]
    if project_name:
        command += ["--project-name", project_name]
    return command


COMPOSE = compose_command([], [])


def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def initialize():
    env = DEPLOY / ".env"
    if not env.exists():
        shutil.copyfile(DEPLOY / ".env.example", env)
    directory = DEPLOY / "secrets"
    directory.mkdir(mode=0o700, exist_ok=True)
    for name in ("auth_secret", "model_api_key", "github_token", "github_write_token"):
        path = directory / name
        if not path.exists():
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(secrets.token_hex(32) + "\n" if name == "auth_secret" else "")
            path.chmod(0o600)
            # Compose file secrets retain host ownership; runtime containers use UID 1000.
            if os.name == "posix" and os.geteuid() == 0:
                os.chown(path, 1000, 1000)
    (DEPLOY / "tls").mkdir(mode=0o700, exist_ok=True)
    print("Initialized without overwriting existing files. Configure deploy/.env, secrets and TLS.")


def running():
    result = run(COMPOSE + ["--profile", "worker", "ps", "--status", "running", "--services"], capture_output=True, text=True)
    return sorted(set(result.stdout.splitlines()) & SERVICES)


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup():
    directory = DEPLOY / "backups"
    directory.mkdir(mode=0o700, exist_ok=True)
    archive = directory / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3) + ".tar.gz")
    previous = running()
    try:
        # Include stopped containers too, then capture all volumes while no service can write.
        run(COMPOSE + ["--profile", "worker", "stop", "-t", "60", *sorted(SERVICES)])
        with archive.open("xb") as output:
            archive.chmod(0o600)
            run(COMPOSE + ["--profile", "tools", "run", "--rm", "--no-deps", "-T", "ops", "backup"], stdout=output)
        archive.with_suffix(".sha256").write_text(checksum(archive) + "\n", encoding="ascii")
        print("Created verified archive:", archive)
    except BaseException:
        archive.unlink(missing_ok=True)
        raise
    finally:
        if previous:
            run(COMPOSE + ["--profile", "worker", "start", *previous])


def restore(filename):
    archive = Path(filename).resolve(strict=True)
    expected = archive.with_suffix(".sha256").read_text(encoding="ascii").strip()
    if checksum(archive) != expected:
        raise ValueError("Backup checksum mismatch")
    if running():
        raise ValueError("Stop all application services before restore; use a fresh Compose project")
    with archive.open("rb") as source:
        run(COMPOSE + ["--profile", "tools", "run", "--rm", "--no-deps", "-T", "ops", "restore"], stdin=source)
    print("Restored to empty volumes. Inspect state before enabling the recovery worker.")


def main(argv=None):
    global COMPOSE
    parser = argparse.ArgumentParser()
    parser.add_argument("--compose-file", "-f", type=Path, action="append", default=[])
    parser.add_argument("--env-file", type=Path, action="append", default=[])
    parser.add_argument("--project-name")
    parser.add_argument("action", choices=("init", "check", "backup", "restore"))
    parser.add_argument("archive", nargs="?")
    args = parser.parse_args(argv)
    COMPOSE = compose_command(args.compose_file, args.env_file, args.project_name)
    if args.action == "init":
        initialize()
    elif args.action == "check":
        run(COMPOSE + ["--profile", "worker", "--profile", "tools", "config", "--quiet"])
        print("Compose configuration valid; this does not build or start containers.")
    elif args.action == "backup":
        backup()
    elif args.archive:
        restore(args.archive)
    else:
        parser.error("restore requires an archive path")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None
