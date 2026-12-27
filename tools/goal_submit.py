#!/usr/bin/env python3
"""Human-friendly Goal YAML -> bounded architect work packet.

The architect may spawn a small child task set when policy permits; this is not canonical promotion.
"""
import argparse, json, os, pathlib, urllib.request, yaml


def post(url, token, obj):
    b = json.dumps(obj).encode()
    r = urllib.request.Request(url, data=b, headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(r, timeout=90) as x:
        return json.loads(x.read())


def main():
    a = argparse.ArgumentParser()
    a.add_argument('goal')
    a.add_argument('--api', default=os.getenv('COLONY_API_URL', 'http://127.0.0.1:8080'))
    a.add_argument('--token', default=os.getenv('COLONY_API_TOKEN'))
    x = a.parse_args()
    if not x.token:
        raise SystemExit('COLONY_API_TOKEN required')
    g = yaml.safe_load(pathlib.Path(x.goal).read_text())
    payload = {
        'goal_name': g.get('name'),
        'project': g.get('project'),
        'food_queries': g.get('food_queries', []),
        'constraints': g.get('constraints', []),
        'acceptance': g.get('acceptance', []),
        'workflow': g.get('workflow', ['scout', 'architect', 'builder', 'verifier', 'janitor']),
        'human_gate': g.get('human_gate', 'before_canonical_promotion'),
        'repo_relpath': g.get('repo_relpath'),
        'budget': g.get('budget', {}),
        'notes': g.get('notes'),
        'allow_task_spawn': True,
        'spawn_depth': 0,
        'max_spawn_depth': int(g.get('max_spawn_depth', 2)),
        'max_generated_tasks': int(g.get('max_generated_tasks', 6)),
        'child_max_cost_usd': float((g.get('budget') or {}).get('child_usd', 5.0)),
    }
    wp = {
        'kind': 'goal-planning',
        'role': 'architect',
        'objective': g['objective'],
        'complexity': g.get('complexity', 'high'),
        'risk': g.get('risk', 'medium'),
        'priority': int(g.get('priority', 10)),
        'payload': payload,
        'max_cost_usd': float((g.get('budget') or {}).get('planning_usd', 5.0)),
    }
    print(json.dumps(post(x.api.rstrip('/') + '/v1/tasks', x.token, wp), indent=2))


if __name__ == '__main__':
    main()
