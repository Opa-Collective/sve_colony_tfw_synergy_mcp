"""v1.2 digestion policy. SVE License v7.0."""
import re
from pathlib import Path
from .config import ConfigError, url


def initial_context_budget(policy):
    return policy['max_context_bytes'] // 2


def exact(value, fields, name):
    if not isinstance(value, dict) or set(value) != set(fields.split()):
        raise ConfigError('Unknown/missing digestion settings: ' + name)


def positive(value, ceiling, name):
    if type(value) is not int or not 1 <= value <= ceiling:
        raise ConfigError('Invalid digestion integer: ' + name)


def validate(cfg):
    d = cfg['digestion']
    exact(d, 'enabled role chunks mcp agent sync backup sources', 'digestion')
    if type(d['enabled']) is not bool or d['role'] not in {'primary', 'replica'}:
        raise ConfigError('Digestion requires enabled boolean and primary/replica role')
    if d['enabled'] and not (cfg['materials']['enabled'] and cfg['tfw']['enabled']):
        raise ConfigError('Digestion requires immutable materials and approved TFW plans')
    fields = {
        'chunks': {'max_bytes': 8192, 'max_per_material': 131072},
        'agent': {'initial_chunks': 16, 'max_tool_calls': 24, 'max_context_bytes': 98304},
        'sync': {'interval_seconds': 86400, 'max_objects': 10000, 'max_total_bytes': 64*1024**3,
                 'max_catalog_objects': 100000,
                 'min_free_bytes': 1024**4},
        'backup': {'interval_seconds': 604800, 'retain': 90, 'max_bytes': 1024**4,
                   'min_free_bytes': 1024**4, 'max_age_seconds': 604800}}
    for section, limits in fields.items():
        extra = {'directory'} if section == 'backup' else set()
        if not isinstance(d[section], dict) or set(d[section]) != set(limits) | extra:
            raise ConfigError('Unknown/missing digestion settings: ' + section)
        for k, ceiling in limits.items():
            positive(d[section][k], ceiling, section + '.' + k)
    if d['chunks']['max_bytes'] < 256:
        raise ConfigError('Digestion chunks must have at least 256 bytes')
    if d['sync']['max_catalog_objects'] < d['sync']['max_objects']:
        raise ConfigError('Source catalog capacity must cover one ingest batch')
    if not isinstance(d['backup']['directory'], str) or not d['backup']['directory']:
        raise ConfigError('Backup directory required')
    m = d['mcp']
    exact(m, 'host port allowed_hosts allowed_origins private_token_env external_token_env max_request_bytes max_response_bytes max_inflight max_calls_per_trace max_bytes_per_trace', 'mcp')
    if not isinstance(m['host'], str) or not m['host']:
        raise ConfigError('MCP host required')
    for k, ceiling in {'port': 65535, 'max_request_bytes': 262144, 'max_response_bytes': 262144,
                       'max_inflight': 64, 'max_calls_per_trace': 10000,
                       'max_bytes_per_trace': 64*1024**2}.items():
        positive(m[k], ceiling, 'mcp.' + k)
    if m['max_response_bytes'] < d['chunks']['max_bytes'] * 2 + 4096:
        raise ConfigError('MCP response limit too small for a complete chunk')
    for key in ('allowed_hosts', 'allowed_origins'):
        if not isinstance(m[key], list) or not m[key] or any(not isinstance(x, str) or not x or x == '*' for x in m[key]):
            raise ConfigError('Explicit MCP host/origin allowlist required')
    for key in ('private_token_env', 'external_token_env'):
        if not re.fullmatch('[A-Z][A-Z0-9_]*', m[key]):
            raise ConfigError('Invalid food MCP credential variable')
    if m['private_token_env'] == m['external_token_env']:
        raise ConfigError('Private and external MCP credentials must be distinct')
    if not isinstance(d['sources'], list) or len(d['sources']) > 32:
        raise ConfigError('At most 32 food sources')
    seen = set()
    for s in d['sources']:
        common = 'id kind enabled data_class include exclude'
        if not isinstance(s, dict) or s.get('kind') not in {'local', 's3'}:
            raise ConfigError('Food sources support local or S3-compatible object storage')
        exact(s, common + (' root' if s['kind'] == 'local' else ' endpoint region bucket prefix access_key_env secret_key_env'), 'source')
        if not re.fullmatch('[a-z][a-z0-9_-]{0,63}', s['id']) or s['id'] in seen:
            raise ConfigError('Invalid/duplicate source ID')
        seen.add(s['id'])
        if type(s['enabled']) is not bool or s['data_class'] not in {'private', 'external'}:
            raise ConfigError('Food source classification required')
        for key in ('include', 'exclude'):
            if not isinstance(s[key], list) or len(s[key]) > 32 or any(not isinstance(x, str) or not x for x in s[key]):
                raise ConfigError('Food source patterns must be bounded lists')
        if s['kind'] == 'local':
            if not isinstance(s['root'], str) or not s['root']:
                raise ConfigError('Local source root required')
        else:
            for key in ('endpoint', 'region', 'bucket', 'prefix', 'access_key_env', 'secret_key_env'):
                if not isinstance(s[key], str):
                    raise ConfigError('S3 source values must be text')
            for key in ('access_key_env', 'secret_key_env'):
                if not re.fullmatch('[A-Z][A-Z0-9_]*', s[key]):
                    raise ConfigError('Invalid S3 credential variable')
            if s['enabled']:
                if not url(s['endpoint'], 'digestion.source.endpoint').startswith('https://'):
                    raise ConfigError('S3 sources require HTTPS')
                if not s['region'] or not re.fullmatch('[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', s['bucket']):
                    raise ConfigError('S3 region and bucket required')
                if s['prefix'].startswith('/') or '..' in Path(s['prefix']).parts:
                    raise ConfigError('Unsafe S3 prefix')
