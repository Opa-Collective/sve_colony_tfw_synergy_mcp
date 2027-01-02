#!/usr/bin/env python3
"""Package reviewed source and synthetic examples; exclude operational state/secrets.

This checks archive integrity, not a substitute for the documented runtime tests.
"""
import argparse
import hashlib
import json
import stat
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = 'SVE_TFW_Synergy_v1_2_0'
GENERATED_CONFIGS = {'colony.yaml', 'models.yaml', 'gates.yaml', 'agents.yaml', 'consortium.yaml',
                     'litellm.yaml', 'food_pipeline.yaml', 'autonomy.yaml', 'maintenance.yaml', 'projects.yaml'}
PRIVATE_ROOTS = {'.git', '.venv', '.vendor', 'runtime', 'data', 'state', 'backups', 'projects',
                 'target', 'food_inbox', 'upload', 'node_modules'}


def included(path):
    rel = path.relative_to(ROOT)
    if rel.parts[0] in PRIVATE_ROOTS or any(x in {'__pycache__', 'node_modules'} for x in rel.parts):
        return False
    if path.name == '.env' or (path.name.startswith('.env.') and path.name != '.env.example'):
        return False
    if path.suffix in {'.pyc', '.pyo', '.agekey', '.vault'} or path.name.endswith(('-wal', '-shm', '-journal')):
        return False
    if path.name in {'cell-signing.key', '.food-replica-pull.lock'} or path.suffix == '.zip' and rel.parts[0] != 'examples':
        return False
    if rel.parts[0] == 'config' and path.name in GENERATED_CONFIGS | {'ants.yaml'}:
        return False
    if str(rel) in {'ansible/inventory.yml', 'ansible/group_vars/all.yml', 'deploy/food_replication.yaml', 'SHA256SUMS'}:
        return False
    if path.suffix in {'.sqlite3', '.db'} and rel.parts[0] != 'examples':
        return False
    return True


def build(output):
    output = Path(output).absolute()
    if output.is_relative_to(ROOT):
        raise ValueError('Write the release outside the source tree')
    paths = []
    for p in sorted(ROOT.rglob('*')):
        if included(p):
            if p.is_symlink():
                raise ValueError('Release source contains a symlink: ' + str(p.relative_to(ROOT)))
            if p.is_file():
                paths.append(p)
    license_hash = hashlib.sha256((ROOT / 'LICENSE').read_bytes()).hexdigest()
    if license_hash != 'fbce58a10c745b0205400863645a8c9e2042e6de3043db6bb5df084958a5b1a8':
        raise ValueError('Preserve the required exact SVE License v7.0 with project/copyright fields filled')
    manifest = ROOT / 'SHA256SUMS'
    manifest.write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.relative_to(ROOT).as_posix() + '\n' for p in paths))
    manifest.chmod(0o644)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + '.tmp')
    try:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in sorted(paths + [manifest]):
                rel = p.relative_to(ROOT).as_posix()
                entry = zipfile.ZipInfo(NAME + '/' + rel, date_time=(2026, 10, 10, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | (0o755 if p.suffix == '.sh' else 0o644)) << 16
                entry.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(entry, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(temporary) as z:
            if z.testzip() is not None:
                raise ValueError('ZIP CRC verification failed')
            lines = z.read(NAME + '/SHA256SUMS').decode().splitlines()
            listed = set()
            for line in lines:
                sha, name = line.split('  ', 1)
                if name in listed or hashlib.sha256(z.read(NAME + '/' + name)).hexdigest() != sha:
                    raise ValueError('Duplicate or mismatched archive checksum')
                listed.add(name)
            if {n[len(NAME)+1:] for n in z.namelist()} != listed | {'SHA256SUMS'}:
                raise ValueError('Unlisted archive entry')
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {'release': '1.2.0', 'path': str(output), 'files': len(paths) + 1,
            'bytes': output.stat().st_size, 'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
            'crc_verified': True, 'manifest_complete': True, 'shell_entrypoints_executable': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output')
    args = parser.parse_args()
    print(json.dumps(build(args.output), indent=2))
