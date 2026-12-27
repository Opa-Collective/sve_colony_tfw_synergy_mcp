#!/usr/bin/env python3
"""Validate every complete YAML and its generated secret scopes without Docker/network.

All credentials and operational outputs are created only in disposable directories.
--write-compose-templates copies public manifests, never generated secret files.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import yaml
from sve_runtime.config import load, load_env
from sve_runtime.render import init


def validate(write_templates=False):
    reports = []
    for source in sorted((ROOT / 'config').glob('colony*.example.yaml')):
        cfg = load(source)
        with tempfile.TemporaryDirectory(prefix='sve-v12-config-') as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            shutil.copytree(ROOT / 'config', root / 'config')
            shutil.copytree(ROOT / 'deploy', root / 'deploy')
            shutil.copyfile(source, root / 'config/colony.yaml')
            if cfg['digestion']['role'] == 'replica':
                values = {'TFW_HUMAN_TOKEN_SHA256': 'a' * 64}
            else:
                values = {p['api_key_env']: 'disposable-validation-fixture-key' for p in cfg['providers'].values()
                          if p['enabled'] and p.get('api_key_env')}
            (root / '.env').write_text(''.join(k + '=' + v + '\n' for k, v in values.items()))
            init(root)
            load(root / 'config/colony.yaml', secrets=True)
            public = (root / 'docker-compose.yml').read_text()
            compose = yaml.safe_load(public)
            secrets = load_env(root / '.env')
            for value in secrets.values():
                if len(value) >= 20:
                    assert value not in public, 'Secret in public Compose'
            services = compose['services']
            selected = {name for name, s in services.items()
                        if not s.get('profiles') or set(s['profiles']) & set(cfg['deployment']['profiles'])}
            for name in selected:
                assert set(services[name].get('depends_on', {})) <= selected, 'Inactive dependency: ' + name
            food = services['food-mcp']
            assert food['user'] == f'{os.getuid()}:{os.getgid()}'
            assert cfg['deployment']['state_dir'] + ':/state:ro' in food['volumes']
            mcp_env = load_env(root / 'runtime/food-mcp.env')
            expected = {cfg['digestion']['mcp'][k] for k in ('private_token_env', 'external_token_env')}
            assert set(mcp_env) == expected | {'TFW_HUMAN_TOKEN_SHA256'}
            if cfg['digestion']['role'] == 'replica':
                assert set(services) == {'food-mcp'}
                assert set(secrets) == set(mcp_env)
            else:
                for name in ('integration', 'food-sync', 'food-backup'):
                    assert services[name]['user'] == food['user']
                assert (root / cfg['digestion']['backup']['directory']).is_dir()
                assert (root / 'data/food-usage').is_dir()
                source_env = load_env(root / 'runtime/food-sources.env')
                source_names = {s[k] for s in cfg['digestion']['sources'] if s['enabled'] and s['kind'] == 's3'
                                for k in ('access_key_env', 'secret_key_env')}
                assert set(source_env) == source_names
                integration_env = load_env(root / 'runtime/integration.env')
                assert not source_names & set(integration_env)
                assert not expected & set(integration_env)
                assert 'COLONY_HUMAN_TOKEN' not in integration_env
            if write_templates:
                target = (ROOT / 'docker-compose.yml' if source.name == 'colony.example.yaml' else
                          ROOT / 'deploy/compose.food-replica.example.yaml' if cfg['digestion']['role'] == 'replica' else None)
                if target:
                    target.write_text(public)
                    target.chmod(0o644)
            reports.append({'preset': source.name, 'role': cfg['digestion']['role'],
                            'profiles': cfg['deployment']['profiles'], 'selected_services': sorted(selected),
                            'strict_yaml': True, 'clean_init_render': True, 'secret_scopes': True,
                            'physical_state_mount_readonly': True, 'runtime_user_matches_renderer': True,
                            'docker_boot': False})
    return {'release': '1.2.0', 'ok': True, 'presets': reports,
            'scope': 'Strict YAML and generated service/dependency/mount/credential contracts; no Docker execution'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--write-compose-templates', action='store_true')
    args = parser.parse_args()
    print(json.dumps(validate(args.write_compose_templates), indent=2))
