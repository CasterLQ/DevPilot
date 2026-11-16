"""Docker Certbot webroot workflow and checked certificate deployment, run as root."""
import argparse
import hashlib
import os
import subprocess
from pathlib import Path


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("staging", "issue", "renew", "dry-run", "install"))
    parser.add_argument("--shared-root", type=Path, required=True)
    parser.add_argument("--release-root", type=Path, required=True)
    parser.add_argument("--domain", required=True)
    parser.add_argument("--webroot", type=Path, required=True)
    parser.add_argument("--image", default="certbot/certbot:v5.9.0")
    args = parser.parse_args()
    shared = args.shared_root.resolve()
    image_file = shared / "evidence/certbot-image.txt"
    if not image_file.exists():
        run(["docker", "pull", "--quiet", args.image])
        image_file.write_text(run(["docker", "image", "inspect", "--format", "{{index .RepoDigests 0}}", args.image], capture_output=True, text=True).stdout.strip())
    image = image_file.read_text().strip()
    staging = args.action == "staging"
    prefix = shared / "certbot" / "staging" if staging else shared / "certbot"
    docker = ["docker", "run", "--rm"]
    for name, target in (("conf", "/etc/letsencrypt"), ("work", "/var/lib/letsencrypt"), ("logs", "/var/log/letsencrypt")):
        path = prefix / name
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        docker += ["--volume", f"{path}:{target}"]
    docker += ["--volume", f"{args.webroot.resolve()}:/var/www/acme", image]
    if args.action in {"staging", "issue"}:
        command = ["certonly", "--webroot", "-w", "/var/www/acme", "--non-interactive", "--agree-tos", "--register-unsafely-without-email", "--cert-name", args.domain, "-d", args.domain]
        if staging:
            command += ["--staging"]
        run(docker + command)
    elif args.action in {"renew", "dry-run"}:
        run(docker + ["renew", "--non-interactive", "--cert-name", args.domain] + (["--dry-run"] if args.action == "dry-run" else []))
    if args.action in {"staging", "dry-run"}:
        return
    source = shared / "certbot/conf/live" / args.domain
    cert = source / "fullchain.pem"
    key = source / "privkey.pem"
    run(["openssl", "x509", "-in", str(cert), "-noout", "-checkhost", args.domain])
    run(["openssl", "x509", "-in", str(cert), "-noout", "-checkend", "3600"])
    cert_pub = run(["openssl", "x509", "-in", str(cert), "-pubkey", "-noout"], capture_output=True).stdout
    cert_der = run(["openssl", "pkey", "-pubin", "-outform", "DER"], input=cert_pub, capture_output=True).stdout
    key_der = run(["openssl", "pkey", "-in", str(key), "-pubout", "-outform", "DER"], capture_output=True).stdout
    if cert_der != key_der:
        raise SystemExit("Certificate and key do not match")
    target = shared / "tls"
    target.mkdir(mode=0o700, exist_ok=True)
    old = {}
    for name in ("fullchain.pem", "privkey.pem"):
        path = target / name
        old[name] = path.read_bytes() if path.exists() else None
    changed = old["fullchain.pem"] != cert.read_bytes() or old["privkey.pem"] != key.read_bytes()
    if changed:
        for name, origin in (("fullchain.pem", cert), ("privkey.pem", key)):
            path = target / (name + ".new")
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(origin.read_bytes())
            os.replace(path, target / name)
    root = args.release_root.resolve()
    compose = ["docker", "compose", "--project-directory", str(root), "-f", str(root / "docker-compose.yml"), "-f", str(root / "deploy/compose.server.yml"), "--env-file", str(root / "deploy/.env")]
    running = run(compose + ["ps", "--status", "running", "--services"], capture_output=True, text=True).stdout.splitlines()
    # A previous invocation can have installed files but failed before reload.
    # Reconcile the running server even when the files now match.
    if "edge" in running:
        try:
            run(compose + ["exec", "-T", "edge", "nginx", "-t"])
            run(compose + ["exec", "-T", "edge", "nginx", "-s", "reload"])
        except subprocess.CalledProcessError:
            for name, data in old.items():
                if data is not None:
                    (target / name).write_bytes(data)
            raise
    print("Certificate deployed; sha256=" + hashlib.sha256(cert.read_bytes()).hexdigest())
    run(["openssl", "x509", "-in", str(cert), "-noout", "-dates"])


if __name__ == "__main__":
    main()
