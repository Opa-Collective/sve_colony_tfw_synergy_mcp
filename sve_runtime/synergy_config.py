"""v1.1 authority, parser and sandbox policy validation. SVE License v6.0."""
import re
from urllib.parse import urlparse
from .config import ConfigError, url


def validate_synergy(cfg):
    for section in ('materials', 'wasm', 'sle', 'effects'):
        for k, v in cfg[section].items():
            if k in {'enabled', 'auto_dispatch', 'allow_http_loopback', 'enforce_effect_boundary'}:
                if type(v) is not bool:
                    raise ConfigError(f'{section}.{k} must be a YAML boolean')
            elif k not in {'signing_key_env', 'connectors'}:
                if type(v) is not int or v <= 0:
                    raise ConfigError(f'{section}.{k} must be a positive integer')
    bounds = {'materials': {'max_upload_bytes': 2*1024**3, 'max_unpacked_bytes': 8*1024**3,
                          'max_archive_files': 100000, 'max_pdf_pages': 100000, 'max_text_bytes': 256*1024**2,
                          'parse_timeout_seconds': 3600},
              'wasm': {'max_module_bytes': 16*1024**2, 'max_memory_bytes': 512*1024**2,
                       'fuel': 10**9, 'timeout_seconds': 60, 'max_input_bytes': 4*1024**2,
                       'max_output_bytes': 4*1024**2, 'max_concurrency': 8},
              'sle': {'max_outputs': 256, 'max_body_bytes': 64*1024**2},
              'effects': {'max_per_candidate': 64, 'max_payload_bytes': 1024**2}}
    for section, fields in bounds.items():
        for field, ceiling in fields.items():
            if cfg[section][field] > ceiling:
                raise ConfigError(f'{section}.{field} exceeds the implemented release ceiling')
    if not re.fullmatch('[A-Z][A-Z0-9_]*', cfg['sle']['signing_key_env']):
        raise ConfigError('Invalid SLE signing key environment name')
    if cfg['sle']['enabled'] and (not cfg['tfw']['enabled'] or not cfg['materials']['enabled']):
        raise ConfigError('SLE requires approved TFW traces and materials CAS')
    if cfg['wasm']['enabled'] and not cfg['sle']['enabled']:
        raise ConfigError('Wasm requires SLE authority/escrow')
    if cfg['effects']['enabled'] and not cfg['sle']['enabled']:
        raise ConfigError('Effects require SLE authority')
    if cfg['sle']['enabled'] and not cfg['sle']['enforce_effect_boundary']:
        raise ConfigError('v1.1 SLE requires the external-effect boundary')
    if cfg['sle']['enabled']:
        for i in cfg['hermes']['instances'].values():
            if i['mode'] != 'managed' or i['allow_internet'] or set(i['toolsets']) - {'terminal', 'file', 'todo'}:
                raise ConfigError('SLE effect boundary requires managed, offline Hermes with terminal/file/todo only')
        nodes = [n for n in cfg['deployment']['nodes'] if 'integration' in n['profiles']]
        if len(nodes) > 1:
            raise ConfigError('P0 supports one active integration cell; remote inference is allowed')
    connectors = cfg['effects']['connectors']
    if not isinstance(connectors, dict):
        raise ConfigError('effects.connectors must be a mapping')
    keys = {'enabled', 'endpoint', 'token_env', 'idempotency_supported', 'allow_private_data', 'timeout_seconds'}
    for name, c in connectors.items():
        if not re.fullmatch('[a-z][a-z0-9_-]*', name) or not isinstance(c, dict) or set(c) != keys:
            raise ConfigError('Invalid connector name/settings')
        if any(type(c[k]) is not bool for k in ('enabled', 'idempotency_supported', 'allow_private_data')):
            raise ConfigError('Connector policy flags must be boolean')
        if type(c['timeout_seconds']) is not int or not 1 <= c['timeout_seconds'] <= 60:
            raise ConfigError('Connector timeout must be 1..60 seconds')
        u = urlparse(url(c['endpoint'], 'connector.endpoint'))
        if u.scheme != 'https' and not (cfg['effects']['allow_http_loopback'] and u.hostname in {'localhost', '127.0.0.1', '::1'}):
            raise ConfigError('Connector needs HTTPS; HTTP loopback is an explicit local-test setting')
        if c['token_env'] and not re.fullmatch('[A-Z][A-Z0-9_]*', c['token_env']):
            raise ConfigError('Invalid connector token environment name')
