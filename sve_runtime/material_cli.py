"""Authenticated materials and accepted body CLI. SVE License v6.0."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
from .config import ConfigError
from .http import request
from .materials import safe_path


def run(cfg, args):
    p = argparse.ArgumentParser(prog='./colony.sh material')
    commands = p.add_subparsers(dest='action', required=True)
    add = commands.add_parser('add'); add.add_argument('file', nargs='+'); add.add_argument('--kind', choices=['dialogue','pdf','software','text','binary','wasm'], required=True)
    add.add_argument('--data-class', choices=['private','external'], default='private'); add.add_argument('--source')
    hybrid = commands.add_parser('hybrid'); hybrid.add_argument('name'); hybrid.add_argument('refs', nargs='+')
    show = commands.add_parser('show'); show.add_argument('hash')
    a = p.parse_args(args)
    api, token = cfg['gateway']['host_url'].rstrip('/'), os.environ['COLONY_HUMAN_TOKEN']
    if a.action == 'show':
        return request(api + '/v1/materials/' + a.hash, token)
    if a.action == 'hybrid':
        return request(api + '/v1/materials/hybrid', token, {'name': a.name, 'refs': a.refs}, method='POST')
    files = [Path(f) for f in a.file]
    if any(f.is_symlink() or not f.is_file() or f.stat().st_size > cfg['materials']['max_upload_bytes'] for f in files):
        raise ConfigError('Material file missing, linked or exceeds configured upload size')
    out = [request(api + '/v1/materials/ingest', token,
                   {'name': safe_path(f.name), 'kind': a.kind, 'data_class': a.data_class,
                    'source': a.source, 'base64': base64.b64encode(f.read_bytes()).decode()}, method='POST',
                   timeout=cfg['materials']['parse_timeout_seconds'] + 10) for f in files]
    return out[0] if len(out) == 1 else out


def sle(cfg, args):
    p = argparse.ArgumentParser(prog='./colony.sh sle')
    commands = p.add_subparsers(dest='action', required=True)
    for action in ('head', 'candidate', 'certificate', 'replay'):
        sub = commands.add_parser(action); sub.add_argument('id')
    for action in ('effects', 'audit'):
        commands.add_parser(action)
    dispatch = commands.add_parser('dispatch'); dispatch.add_argument('id')
    reconcile = commands.add_parser('reconcile'); reconcile.add_argument('id'); reconcile.add_argument('disposition', choices=['delivered','retry','cancel']); reconcile.add_argument('rationale')
    export = commands.add_parser('export-body'); export.add_argument('project'); export.add_argument('directory')
    shadow = commands.add_parser('export-candidate'); shadow.add_argument('id'); shadow.add_argument('directory')
    a = p.parse_args(args)
    api, token = cfg['gateway']['host_url'].rstrip('/'), os.environ['COLONY_HUMAN_TOKEN']
    actor = cfg['tfw']['default_owner']
    if a.action in {'head','candidate','certificate'}:
        return request(api + '/v1/sle/' + a.action + '/' + a.id, token)
    if a.action in {'effects','audit'}:
        return request(api + '/v1/sle/' + a.action, token)
    if a.action == 'replay':
        return request(api + '/v1/sle/replay/' + a.id, token, {}, method='POST', timeout=cfg['wasm']['timeout_seconds'] + 10)
    if a.action in {'dispatch','reconcile'}:
        body = {'actor': actor}
        if a.action == 'reconcile': body.update(disposition=a.disposition, rationale=a.rationale)
        return request(api + '/v1/sle/effects/' + a.id + '/' + a.action, token, body, method='POST', timeout=70)
    if a.action == 'export-candidate':
        candidate = request(api + '/v1/sle/candidate/' + a.id, token)
        head = {'project':candidate['project'], 'head':candidate['body_sha256'], 'generation':None,
                'candidate_id':a.id, 'authority':'shadow-candidate',
                'body':request(api + '/v1/sle/body/' + candidate['body_sha256'], token)}
    else:
        head = request(api + '/v1/sle/head/' + a.project, token)
        if not head['generation']:
            raise ConfigError('Project has no accepted body')
    dest = Path(a.directory)
    if dest.exists(): raise ConfigError('Body export destination must be new')
    dest.mkdir(parents=True, mode=0o700)
    for artifact in head['body']['outputs']:
        target = dest / safe_path(artifact['path'])
        raw = base64.b64decode(request(api + '/v1/materials/' + artifact['sha256'] + '/blob', token)['base64'], validate=True)
        if hashlib.sha256(raw).hexdigest() != artifact['sha256'] or len(raw) != artifact['size_bytes']:
            raise ConfigError('Body export content checksum/size mismatch')
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with target.open('xb') as f: f.write(raw)
        target.chmod(0o600)
    manifest = dest / 'SVE_BODY_MANIFEST.json'
    if manifest.exists(): raise ConfigError('Body artifact collides with export manifest')
    manifest.write_text(json.dumps(head, ensure_ascii=False, indent=2) + '\n'); manifest.chmod(0o600)
    return {'export': str(dest.resolve()), 'head': head['head'], 'generation': head['generation'], 'authority': 'read-only ' + ('shadow candidate' if a.action == 'export-candidate' else 'accepted body')}
