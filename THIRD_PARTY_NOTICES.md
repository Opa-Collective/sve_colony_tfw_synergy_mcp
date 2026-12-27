# Third-party notices

## Trace-First Workflow (TFW)

- Author: **Sanzhar Aubakirov**.
- Copyright: **Copyright (c) 2024-2026 Sanzhar Aubakirov**.
- Upstream: https://github.com/saubakirov/trace-first-starter.
- License: **MIT**, full unmodified notice in `third_party/trace-first-starter-master/LICENSE`.
- Included version: **3.8.1**, from the user-supplied `trace-first-starter-master.zip`.
- Archive SHA-256: `0369c010b119907cc80eeb85ddb501959d5d88875497f766decaa058689c6ff9`.
- 139 supplied source files are retained unchanged, including philosophy, conventions, workflows, templates, adapters and editions.

SVE's new runtime adapter applies TFW's selected trace, purpose/value, bounded delegation, frozen specification, result/review, Gate-versus-Evidence, human authority, continuity and proportional assurance concepts. It uses new SVE-specific SQLite/HTTP/CLI code and compressed export artifacts. It does not silently replace native TFW status authority or claim native Full schema compliance. See `docs/dao/v1_2/SVE_TFW_INTEGRATION_v1.md`.

The supplied archive is identified by its own checksum and embedded version; no unverified Git commit is asserted for it. It is a starter distribution, not an assertion that every file of the current public GitHub repository is present. This integration is independent; the name does not imply upstream endorsement.

## Runtime dependencies

Paperclip: https://github.com/paperclipai/paperclip; Hermes: https://github.com/NousResearch/hermes-agent. They are fetched from pinned upstream commits by the operator. Original licenses/notices remain in those checkouts. Rust/Python/container/model dependencies retain their own licenses. This source archive does not relicense those external projects or their models under SVE. Sources and pins: `docs/dao/v1_2/UPSTREAM_SOURCES.md`, YAML profiles and `Cargo.lock`.

The combined release and new SVE-specific work use SVE License v6.0. The original MIT grant for TFW portions remains available, with its copyright, permission notice and warranty disclaimer intact.

## v1.1 Python runtime additions

Pinned distributions and retained license copies are listed in `RUNTIME_DEPENDENCIES.json` and `third_party/runtime-licenses/`. Wasmtime 49.0.0 (Bytecode Alliance): Apache-2.0 WITH LLVM-exception, https://github.com/bytecodealliance/wasmtime-py. cryptography 50.0.2 (Python Cryptographic Authority and contributors): Apache-2.0 OR BSD-3-Clause, https://github.com/pyca/cryptography. pypdf 6.19.0: BSD-3-Clause, https://github.com/py-pdf/pypdf. PyYAML 6.0.3: MIT; cffi 2.1.1: MIT-0; pycparser 3.0: BSD-3-Clause. These libraries are installed from their distributions; their own notices and included native dependencies remain installed with them. No upstream license is replaced by SVE.

## v1.2 digestion / MCP dependencies

Model Context Protocol Python SDK and mcp-types 2.3.0: https://github.com/modelcontextprotocol/python-sdk (MIT; original notices retained). boto3/botocore/s3transfer by Amazon Web Services and contributors: https://github.com/boto/boto3 (Apache-2.0; notices retained). These are installed distributions, not copied or relicensed framework implementations. All 38 pinned distributions and retained license files are enumerated in RUNTIME_DEPENDENCIES.json; LICENSE/NOTICE files reside under third_party/runtime-licenses/. Their original rights and native library notices remain applicable.

The food schema/original storage does not relicense ingested documents or software. The immutable TFW source tree remains exactly the supplied MIT starter by Sanzhar Aubakirov, https://github.com/saubakirov/trace-first-starter. New integration work is under the root SVE License v6.0; no upstream endorsement/coauthorship is asserted.
