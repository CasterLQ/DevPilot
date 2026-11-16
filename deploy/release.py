"""Allow-listed workspace snapshot, including untracked product/deployment files."""
import argparse
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

DIRECTORIES = ("backend/src", "frontend/src", "frontend/public", "deploy/docker", "deploy/nginx", "deploy/systemd", "deploy/tests")
FILES = (
    "docker-compose.yml", ".dockerignore", "README.md", "backend/pyproject.toml", "backend/uv.lock", "backend/README.md", "backend/data/workspace/repo.json",
    "frontend/package.json", "frontend/pnpm-lock.yaml", "frontend/pnpm-workspace.yaml", "frontend/Dockerfile", "frontend/.dockerignore", "frontend/next.config.ts", "frontend/next-env.d.ts", "frontend/tsconfig.json", "frontend/postcss.config.mjs", "frontend/components.json", "frontend/eslint.config.mjs", "frontend/README.md",
    "deploy/manage.py", "deploy/release.py", "deploy/certificates.py", "deploy/compose.server.yml", "deploy/.env.example", "deploy/server.env.example", "deploy/README.md", "docs/CLOUD_DEPLOYMENT_PLAN.md", "docs/USER_GUIDE.md", "docs/PROJECT_OVERVIEW.md",
)


def build_release_archive(repo_root: Path, output: Path, release_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", release_id):
        raise ValueError("Invalid release id")
    root = repo_root.resolve()
    candidates = [root / name for name in FILES if (root / name).exists()]
    for name in DIRECTORIES:
        directory = root / name
        if directory.is_symlink():
            raise ValueError("Symlink release input")
        if directory.exists():
            candidates.extend(directory.rglob("*"))
    selected = []
    for path in candidates:
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError("Symlink or escaped release input")
        relative = path.relative_to(root)
        if not path.is_file() or any(part in {"__pycache__", ".data", "secrets", "node_modules", ".git"} for part in relative.parts):
            continue
        if (path.name.startswith(".env") and path.name != ".env.example") or path.suffix.lower() in {".pyc", ".pyo", ".pem", ".key", ".db", ".sqlite", ".sqlite3"} or ".db-" in path.name:
            continue
        selected.append((relative.as_posix(), path.read_bytes()))
    manifest = {"release_id": release_id, "files": {name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)} for name, data in sorted(selected)}}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as handle:
        with tarfile.open(fileobj=handle, mode="w:gz") as archive:
            for name, data in sorted(selected) + [("RELEASE_MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode())]:
                item = tarfile.TarInfo(name)
                item.size = len(data)
                item.mode = 0o644
                archive.addfile(item, io.BytesIO(data))
    result = {**manifest, "archive_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}
    output.with_suffix(".manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build_release_archive(Path(__file__).resolve().parent.parent, args.output, args.release_id)
    print(json.dumps({"release_id": result["release_id"], "file_count": len(result["files"]), "archive_sha256": result["archive_sha256"]}))
