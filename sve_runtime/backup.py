"""Consistent local backups, scoped database restore test and checksums."""
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import tarfile
import uuid
from pathlib import Path
from .config import ConfigError


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def docker(root, args, **kwargs):
    return subprocess.run(["docker", "compose", "--project-directory", str(root), "--profile", "*"] + args, cwd=root, check=True, **kwargs)


def backup(cfg, root):
    root = Path(root)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    base = root / cfg["maintenance"]["backup_dir"]
    dest = base / stamp
    dest.mkdir(parents=True, mode=0o700)
    running = docker(root, ["ps", "--services", "--status", "running"], capture_output=True, text=True).stdout.splitlines()
    if "postgres" not in running:
        raise ConfigError("Core PostgreSQL must be running for backup")
    pause = [s for s in running if s != "postgres"]
    try:
        if pause:
            docker(root, ["stop", "--timeout", "60"] + pause)
        with (dest / "colony.dump").open("wb") as file:
            docker(root, ["exec", "-T", "postgres", "pg_dump", "-U", "colony", "-Fc", "colony"], stdout=file)
        with (dest / "artifacts.tgz").open("wb") as file:
            docker(root, ["run", "--rm", "--no-deps", "--entrypoint", "tar", "colony-api", "-C", "/var/lib/colony/artifacts", "-czf", "-", "."], stdout=file)
        with tarfile.open(dest / "state.tgz", "w:gz") as tar:
            paths = [".env", "config", "runtime", "data/paperclip", "data/hermes", cfg["deployment"]["state_dir"], "docker-compose.yml", "Cargo.lock"]
            seen = set()
            for rel in paths:
                p = (root / rel).resolve()
                if p in seen or not p.exists():
                    continue
                if not p.is_relative_to(root.resolve()):
                    raise ConfigError("Backup paths must be inside release directory")
                seen.add(p)
                tar.add(p, arcname=str(p.relative_to(root.resolve())), recursive=True)
        manifest = {"version": "1.2.0", "timestamp": stamp, "quiesced_services": pause, "offsite_required": cfg["maintenance"]["require_offsite_copy"], "offsite_confirmed": False, "secret_material_included": True}
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))
        names = ["colony.dump", "artifacts.tgz", "state.tgz", "manifest.json"]
        (dest / "SHA256SUMS").write_text("".join(sha256_file(dest / name) + "  " + name + "\n" for name in names))
        (dest / ".sve_backup_v10").write_text("1.2.0\n")
    finally:
        if pause:
            docker(root, ["start"] + pause)
    completed = sorted(p for p in base.iterdir() if p.is_dir() and (p / ".sve_backup_v10").exists())
    for old in completed[:-cfg["maintenance"]["retain_backups"]]:
        shutil.rmtree(old)
    return {"backup": str(dest), "offsite_copy_required": cfg["maintenance"]["require_offsite_copy"]}


def restore_test(root, backup_dir):
    dest = Path(backup_dir)
    required = {"colony.dump", "artifacts.tgz", "state.tgz", "manifest.json"}
    checked = set()
    for line in (dest / "SHA256SUMS").read_text().splitlines():
        sha, name = line.split("  ", 1)
        if name not in required or name in checked:
            raise ConfigError("Unexpected backup member")
        if sha256_file(dest / name) != sha:
            raise ConfigError("Backup checksum mismatch: " + name)
        checked.add(name)
    if checked != required:
        raise ConfigError("Backup checksum manifest is incomplete")
    for name in ("artifacts.tgz", "state.tgz"):
        with tarfile.open(dest / name) as tar:
            for member in tar:
                p = Path(member.name)
                if p.is_absolute() or ".." in p.parts or member.issym() or member.islnk():
                    raise ConfigError("Unsafe backup member")
                if member.isfile():
                    with tar.extractfile(member) as file:
                        while file.read(1024 * 1024):
                            pass
    db = "colony_restore_test_" + uuid.uuid4().hex[:12]
    docker(root, ["exec", "-T", "postgres", "createdb", "-U", "colony", db])
    try:
        with (dest / "colony.dump").open("rb") as file:
            docker(root, ["exec", "-T", "postgres", "pg_restore", "-U", "colony", "--no-owner", "--exit-on-error", "-d", db], stdin=file)
        count = docker(root, ["exec", "-T", "postgres", "psql", "-U", "colony", "-d", db, "-Atc", "SELECT count(*) FROM events"], capture_output=True, text=True).stdout.strip()
    finally:
        docker(root, ["exec", "-T", "postgres", "dropdb", "-U", "colony", db])
    return {"ok": True, "events_restored": int(count), "scope": "SVE PostgreSQL restore + archive checksums/readability; Paperclip/Hermes application recovery needs a separate staged boot"}
