"""Separate bounded processes for Wasm and untrusted document parsing.

No WASI, imports, sockets, clocks, files or credentials are exposed to a guest.
The process environment is reduced; Linux CPU/address-space limits complement
Wasmtime linear-memory/fuel limits and a parent wall deadline.
SVE License v6.0; Wasmtime is Apache-2.0 WITH LLVM-exception.
"""
import base64
import io
import json
import os
import subprocess
import sys
from .config import ConfigError


def isolated(mode, data, policy):
    env = {k: v for k, v in os.environ.items() if k in {'PATH', 'SYSTEMROOT', 'WINDIR'}}
    env['PYTHONPATH'] = str(__import__('pathlib').Path(__file__).resolve().parent.parent)
    body = json.dumps({'data': data, 'policy': policy}, allow_nan=False).encode()
    try:
        p = subprocess.run([sys.executable, '-m', 'sve_runtime.sandbox', mode], input=body,
                           capture_output=True, env=env, timeout=policy.get('timeout_seconds', policy.get('parse_timeout_seconds', 20)))
    except subprocess.TimeoutExpired:
        raise ConfigError('Sandbox wall deadline exceeded; candidate not released') from None
    if p.returncode or len(p.stdout) > 96 * 1024**2 + 2 * (policy.get('max_unpacked_bytes', 0) + policy.get('max_text_bytes', 0)):
        raise ConfigError('Sandbox process failed; candidate not released')
    try:
        result = json.loads(p.stdout)
    except (ValueError, UnicodeDecodeError):
        raise ConfigError('Invalid sandbox response') from None
    if 'error' in result:
        raise ConfigError('Sandbox refused input: ' + result['error'])
    return result


def wasm(data, policy):
    import wasmtime as w
    from importlib.metadata import version
    runtime_version = version('wasmtime')
    if runtime_version != '49.0.0':
        raise ValueError('Install the release-pinned Wasmtime before executing a captured plan')
    raw = base64.b64decode(data['module'], validate=True)
    if not raw.startswith(b'\x00asm\x01\x00\x00\x00') or len(raw) > policy['max_module_bytes']:
        raise ValueError('Only bounded binary Core Wasm modules are accepted')
    input_ = base64.b64decode(data['input'], validate=True)
    if len(input_) > policy['max_input_bytes']:
        raise ValueError('Wasm input exceeds the approved policy')
    cfg = w.Config()
    cfg.consume_fuel = True
    cfg.cranelift_nan_canonicalization = True
    cfg.parallel_compilation = False
    cfg.max_wasm_stack = 512 * 1024
    for option in ('wasm_threads', 'wasm_memory64', 'wasm_multi_memory', 'wasm_component_model',
                   'wasm_gc', 'wasm_function_references', 'wasm_exceptions', 'wasm_tail_call',
                   'wasm_stack_switching', 'wasm_relaxed_simd', 'wasm_simd', 'wasm_custom_page_sizes',
                   'wasm_wide_arithmetic'):
        setattr(cfg, option, False)
    engine = w.Engine(cfg)
    module = w.Module(engine, raw)
    if module.imports:
        raise ValueError('Guest imports are forbidden, including WASI and network/file/effect imports')
    store = w.Store(engine)
    store.set_limits(memory_size=policy['max_memory_bytes'], table_elements=4096,
                     instances=1, memories=1, tables=1)
    store.set_fuel(policy['fuel'])
    instance = w.Instance(store, module, [])
    exports = instance.exports(store)
    memory, alloc, run = exports.get('memory'), exports.get('alloc'), exports.get('run')
    if not isinstance(memory, w.Memory) or not isinstance(alloc, w.Func) or not isinstance(run, w.Func):
        raise ValueError('ABI requires memory, alloc(i32)->i32 and run(i32,i32)->i64')
    if ([str(t) for t in alloc.type(store).params], [str(t) for t in alloc.type(store).results]) != (['i32'], ['i32']):
        raise ValueError('Invalid alloc signature')
    if ([str(t) for t in run.type(store).params], [str(t) for t in run.type(store).results]) != (['i32', 'i32'], ['i64']):
        raise ValueError('Invalid run signature')
    ptr = alloc(store, len(input_))
    if ptr < 0 or ptr + len(input_) > memory.data_len(store):
        raise ValueError('Guest input pointer out of bounds')
    memory.write(store, input_, ptr)
    packed = run(store, ptr, len(input_)) & ((1 << 64) - 1)
    ptr, size = packed >> 32, packed & ((1 << 32) - 1)
    if not size or size > policy['max_output_bytes'] or ptr + size > memory.data_len(store):
        raise ValueError('Guest result pointer/size out of bounds')
    result = bytes(memory.read(store, ptr, ptr + size))
    # Reject non-finite numbers and duplicate object keys, not just malformed JSON.
    def unique(items):
        value = {}
        for k, v in items:
            if k in value:
                raise ValueError('Duplicate guest JSON key')
            value[k] = v
        return value
    obj = json.loads(result, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite guest JSON')))
    if not isinstance(obj, dict):
        raise ValueError('Guest output must be a JSON object')
    return {'output': obj, 'fuel_used': policy['fuel'] - store.get_fuel(), 'runtime': 'wasmtime-' + runtime_version}


def parse(data, policy):
    import zipfile
    import stat
    from pathlib import PurePosixPath
    raw = base64.b64decode(data['raw'], validate=True)
    kind = data['kind']
    if len(raw) > policy['max_upload_bytes']:
        raise ValueError('Upload size exceeded')
    children, text, notes, segments = [], '', [], []
    used = 0
    def add_segment(part, locator):
        nonlocal text, used
        remaining = max(0, policy['max_text_bytes'] - used)
        full = part.encode('utf-8')
        limited = full[:remaining].decode('utf-8', errors='ignore')
        if limited:
            segments.append({'text': limited, 'locator': locator})
            text += limited
            used += len(limited.encode())
        if len(full) > remaining:
            notes.append('Text excerpt truncated by policy; original preserved')
    if kind == 'pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw), strict=True)
        if reader.is_encrypted:
            raise ValueError('Encrypted PDF requires a separately supplied readable copy')
        if len(reader.pages) > policy['max_pdf_pages']:
            raise ValueError('PDF page limit exceeded')
        # Parser process has a separate address-space, CPU and wall deadline.
        empty_pages = []
        for i, page in enumerate(reader.pages, 1):
            part = page.extract_text() or ''
            if not part.strip():
                empty_pages.append(i)
            add_segment(part, {'page': i})
            if used >= policy['max_text_bytes']:
                if i < len(reader.pages):
                    notes.append('Text excerpt truncated by policy; original PDF preserved')
                break
        if empty_pages or not text.strip():
            notes.append('No OCR performed; image-only pages need an explicit OCR workflow')
    elif kind == 'software':
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > policy['max_archive_files']:
                raise ValueError('Archive member limit exceeded')
            total, seen = 0, set()
            for member in infos:
                name = member.filename
                p = PurePosixPath(name)
                mode = member.external_attr >> 16
                if not name or name.startswith('/') or '\\' in name or ':' in name or any(x in {'.', '..', ''} for x in name.rstrip('/').split('/')) or '\x00' in name:
                    raise ValueError('Unsafe archive path')
                if name in seen or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode))):
                    raise ValueError('Duplicate, link or special archive member')
                seen.add(name)
                if member.flag_bits & 1:
                    raise ValueError('Encrypted ZIP member')
                if member.is_dir():
                    continue
                total += member.file_size
                if total > policy['max_unpacked_bytes']:
                    raise ValueError('Archive expanded size exceeded')
                with archive.open(member) as f:
                    content = f.read(min(policy['max_unpacked_bytes'], member.file_size) + 1)
                if len(content) != member.file_size:
                    raise ValueError('Archive member size mismatch')
                children.append({'name': str(p), 'raw': base64.b64encode(content).decode()})
                try:
                    excerpt = content.decode('utf-8')
                    if '\x00' in excerpt:
                        raise UnicodeDecodeError('utf-8', b'\x00', 0, 1, 'binary content')
                    add_segment(excerpt, {'path': name})
                except UnicodeDecodeError:
                    notes.append('Opaque binary member: ' + name)
            notes.append('ZIP preserved and inspected; no installer, build or code was executed')
    elif kind in {'dialogue', 'text'}:
        add_segment(raw.decode('utf-8'), {'path': data.get('name', 'original')})
    elif kind not in {'binary', 'wasm'}:
        raise ValueError('Unsupported material kind')
    else:
        notes.append('Opaque material; original retained, no executable/semantic interpretation performed')
    text = '\n'.join(s['text'] for s in segments)
    encoded = text.encode()
    if len(encoded) > policy['max_text_bytes']:
        text = encoded[:policy['max_text_bytes']].decode('utf-8', errors='ignore')
        notes.append('Text excerpt truncated by policy; original preserved')
    return {'text': text, 'children': children, 'segments': segments, 'notes': list(dict.fromkeys(notes))}


def main():
    mode = sys.argv[1]
    message = json.loads(sys.stdin.buffer.read())
    policy = message['policy']
    if sys.platform.startswith('linux'):
        import resource
        deadline = policy.get('timeout_seconds', policy.get('parse_timeout_seconds', 20))
        resource.setrlimit(resource.RLIMIT_CPU, (deadline + 1, deadline + 2))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        # Wasmtime reserves a large virtual linear-memory guard; this is not RSS.
        limit = 8 * 1024**3 if mode == 'wasm' else max(1024**3, 6 * policy['max_upload_bytes'] + 2 * policy['max_unpacked_bytes'])
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    try:
        result = (wasm if mode == 'wasm' else parse)(message['data'], policy)
    except Exception as e:
        # Never include raw PDF, prompts, guest data or credentials in errors.
        result = {'error': type(e).__name__}
    sys.stdout.write(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    main()
