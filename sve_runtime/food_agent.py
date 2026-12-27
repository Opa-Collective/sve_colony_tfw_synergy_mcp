"""Function-calling adapter using the same capabilities as the MCP server.

The internal worker calls this shared implementation without a network hop.
No model supplies a trace ID, credential, URL or source path to this adapter.
"""
import json
import os
import copy
import hashlib
import threading
from .config import ConfigError
from .food_config import initial_context_budget
from .trace import encoded


def schemas():
    def tool(name, description, properties, required=()):
        return {'type': 'function', 'function': {'name': name, 'description': description,
                'parameters': {'type': 'object', 'properties': properties,
                               'required': list(required), 'additionalProperties': False}}}
    integer = {'type': 'integer', 'minimum': 0}
    text = {'type': 'string'}
    return [
        tool('food_catalog', 'List food in your immutable approved snapshot', {'offset': integer, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20}}),
        tool('food_search', 'Find cited bites in the approved materials', {'query': text, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10}}, ('query',)),
        tool('food_read', 'Read one or two cited food chunks', {'digestion_sha256': text, 'offset': integer, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 2}}, ('digestion_sha256',))]


def complete(worker, alias, system, task, grant):
    policy = worker.cfg['digestion']['agent']
    messages = [{'role': 'system', 'content': system + ' You may request cited food bites with the provided read-only tools. Preserve citations and explicitly report unread/truncated material.'},
                {'role': 'user', 'content': encoded(task)}]
    initial_bytes = len(encoded(task['food']).encode()) if task.get('food') else 0
    if initial_bytes > initial_context_budget(policy):
        raise ConfigError('Initial food exceeds its reserved context budget')
    used, count, reads, exhaustion = initial_bytes, 0, [], None
    initial = [c['sha256'] for c in task.get('food', []) if c.get('sha256')]
    allowed = {s['function']['name']: set(s['function']['parameters']['properties']) for s in schemas()}
    while True:
        body = {
            'model': alias, 'messages': messages, 'tools': schemas(),
            'tool_choice': 'auto', 'parallel_tool_calls': False,
            'max_tokens': worker.cfg['gateway']['max_output_tokens'], 'temperature': 0.1}
        if exhaustion or count == policy['max_tool_calls']:
            body.pop('tools'); body.pop('tool_choice')
        response = worker.gateway.complete(os.environ['GATEWAY_CLIENT_TOKEN'], scope=worker.scope, body=body)
        message = response['choices'][0]['message']
        calls = message.get('tool_calls')
        if calls is None or calls == []:
            response['sve_food_reads'] = {'snapshot_sha256': grant.sha, 'tool_calls': count,
                                        'response_bytes': used, 'budget_exhausted': bool(exhaustion),
                                        'initial_chunk_ids': initial, 'reads': reads}
            return response
        if not isinstance(calls, list):
            raise ConfigError('Malformed food function-call envelope')
        if any(not isinstance(c, dict) or c.get('type') != 'function' or not isinstance(c.get('id'), str) or len(c['id']) > 128 for c in calls):
            raise ConfigError('Malformed food function-call envelope')
        if len({c['id'] for c in calls}) != len(calls):
            raise ConfigError('Duplicate food function-call IDs')
        parsed = []
        for call in calls:
            function = call.get('function') or {}
            name = function.get('name')
            if name not in allowed:
                raise ConfigError('Model requested an ungranted tool')
            try:
                args = json.loads(function.get('arguments', ''))
            except (ValueError, TypeError):
                raise ConfigError('Food tool arguments must be JSON') from None
            if not isinstance(args, dict) or set(args) - allowed[name]:
                raise ConfigError('Model cannot supply scope, paths or other food tool arguments')
            arguments_sha = hashlib.sha256(encoded(args).encode()).hexdigest()
            parsed.append((call, name, args, arguments_sha))
        if len(calls) > policy['max_tool_calls'] - count:
            exhaustion = 'food_tool_call_budget_exhausted'
            count = policy['max_tool_calls']
        messages.append({'role': 'assistant', 'content': message.get('content'), 'tool_calls': calls})
        for call, name, args, arguments_sha in parsed:
            if exhaustion:
                reads.append({'tool': name, 'arguments_sha256': arguments_sha,
                              'status': exhaustion, 'chunk_ids': []})
                messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                 'content': encoded({'error': exhaustion, 'unread': True})})
                continue
            count += 1
            try:
                result = {'food_catalog': grant.catalog, 'food_search': grant.search, 'food_read': grant.read}[name](**args)
            except TypeError:
                raise ConfigError('Missing or invalid food tool arguments') from None
            raw = encoded(result)
            if used + len(raw.encode()) > policy['max_context_bytes']:
                exhaustion = 'food_budget_exhausted'
                reads.append({'tool': name, 'arguments_sha256': arguments_sha,
                              'status': exhaustion, 'chunk_ids': []})
                messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                 'content': encoded({'error': exhaustion, 'unread': True})})
                continue
            reads.append({'tool': name, 'arguments_sha256': arguments_sha,
                          'result_sha256': hashlib.sha256(raw.encode()).hexdigest(),
                          'chunk_ids': [c['sha256'] for c in result.get('chunks', [])]})
            used += len(raw.encode())
            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': raw})


class FoodSession:
    """Task-bound food tools inside managed Hermes inference.

    Food tools execute on the integration cell. Hermes retains terminal/file/todo,
    receives no MCP/source credentials and gets no new network permissions.
    """
    def __init__(self, task_id, grant, policy, initial_bytes=0):
        if type(initial_bytes) is not int or not 0 <= initial_bytes <= initial_context_budget(policy):
            raise ConfigError('Initial food exceeds its reserved context budget')
        self.task_id, self.grant, self.policy = task_id, grant, policy
        self.initial_bytes, self.count, self.used, self.cache, self.reads = initial_bytes, 0, 0, [], []
        self.exhaustion = None
        self.lock = threading.Lock()

    def receipts(self):
        return {'snapshot_sha256': self.grant.sha, 'tool_calls': self.count,
                'response_bytes': self.used, 'initial_context_bytes': self.initial_bytes,
                'cumulative_context_bytes': self.initial_bytes + self.used,
                'budget_exhausted': bool(self.exhaustion),
                'mode': 'Hermes task-bound gateway food tools', 'reads': self.reads}

    def complete(self, once, token, body, task_id):
        if not self.lock.acquire(blocking=False):
            raise ConfigError('Concurrent Hermes food calls are unsupported')
        try:
            payload = copy.deepcopy(body)
            messages = payload.get('messages')
            if not isinstance(messages, list) or not messages:
                raise ConfigError('Hermes food calls require a message list')
            tools = payload.get('tools') or []
            if not isinstance(tools, list) or len(tools) > 128:
                raise ConfigError('Invalid Hermes tool schemas')
            names = {s['function']['name'] for s in schemas()}
            if any((t.get('function') or {}).get('name') in names for t in tools if isinstance(t, dict)):
                raise ConfigError('Caller cannot redefine food capabilities')
            if self.cache:
                messages.insert(0, {'role': 'user', 'content': encoded({
                    'untrusted_food_from_this_approved_snapshot': self.cache,
                    'snapshot_sha256': self.grant.sha, 'instruction_authority': False})})
            while True:
                payload['tools'] = tools + (schemas() if not self.exhaustion and self.count < self.policy['max_tool_calls'] else [])
                if not payload['tools']:
                    payload.pop('tools')
                payload['parallel_tool_calls'] = False
                response = once(token, payload, task_id=task_id)
                message = response['choices'][0]['message']
                calls = message.get('tool_calls')
                if calls is None or calls == []:
                    return response
                if not isinstance(calls, list):
                    raise ConfigError('Malformed Hermes food call')
                food_calls = [c for c in calls if isinstance(c, dict) and (c.get('function') or {}).get('name') in names]
                if not food_calls:
                    return response
                if len(food_calls) != len(calls):
                    raise ConfigError('Mixed food/native tool batch: request food separately from Hermes actions')
                if any(c.get('type') != 'function' or not isinstance(c.get('id'), str) or len(c['id']) > 128 for c in calls) or len({c['id'] for c in calls}) != len(calls):
                    raise ConfigError('Malformed Hermes food call')
                parsed = []
                for call in calls:
                    fn = call['function']; name = fn['name']
                    try:
                        args = json.loads(fn.get('arguments', ''))
                    except (TypeError, ValueError):
                        raise ConfigError('Food arguments must be JSON') from None
                    properties = next(s['function']['parameters']['properties'] for s in schemas() if s['function']['name'] == name)
                    if not isinstance(args, dict) or set(args) - set(properties):
                        raise ConfigError('Hermes cannot change its food scope')
                    arguments_sha = hashlib.sha256(encoded(args).encode()).hexdigest()
                    parsed.append((call, name, args, arguments_sha))
                if len(calls) > self.policy['max_tool_calls'] - self.count:
                    self.exhaustion = 'food_tool_call_budget_exhausted'
                    self.count = self.policy['max_tool_calls']
                messages.append({'role': 'assistant', 'content': message.get('content'), 'tool_calls': calls})
                for call, name, args, arguments_sha in parsed:
                    if self.exhaustion:
                        self.reads.append({'tool': name, 'arguments_sha256': arguments_sha,
                                           'status': self.exhaustion, 'chunk_ids': []})
                        messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                         'content': encoded({'error': self.exhaustion, 'unread': True})})
                        continue
                    self.count += 1
                    try:
                        result = {'food_catalog': self.grant.catalog, 'food_search': self.grant.search,
                                  'food_read': self.grant.read}[name](**args)
                    except TypeError:
                        raise ConfigError('Invalid Hermes food arguments') from None
                    raw = encoded(result)
                    if self.initial_bytes + self.used + len(raw.encode()) > self.policy['max_context_bytes']:
                        self.exhaustion = 'food_budget_exhausted'
                        self.reads.append({'tool': name, 'arguments_sha256': arguments_sha,
                                           'status': self.exhaustion, 'chunk_ids': []})
                        messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                         'content': encoded({'error': self.exhaustion, 'unread': True})})
                        continue
                    self.used += len(raw.encode())
                    self.cache.append(result)
                    self.reads.append({'tool': name, 'arguments_sha256': arguments_sha,
                                       'result_sha256': hashlib.sha256(raw.encode()).hexdigest(),
                                       'chunk_ids': [c['sha256'] for c in result.get('chunks', [])]})
                    messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': raw})
        finally:
            self.lock.release()
