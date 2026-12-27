#!/usr/bin/env python3
import json, pathlib, tomllib
try: import yaml
except Exception: yaml=None
root=pathlib.Path(__file__).resolve().parents[1]
for p in root.rglob('*.toml'):
    with p.open('rb') as f: tomllib.load(f)
for p in root.rglob('*.json'):
    json.loads(p.read_text())
if yaml:
    for p in list(root.rglob('*.yaml'))+list(root.rglob('*.yml')):
        yaml.safe_load(p.read_text())
print('repository config syntax: OK')
