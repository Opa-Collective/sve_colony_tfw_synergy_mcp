#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
py(){ if [[ -x .venv/bin/python ]]; then .venv/bin/python "$@"; else python3 "$@"; fi; }
cmd="${1:-help}"; shift || true
case "$cmd" in
  runtime-install)
    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements-runtime.txt
    ;;
  tools-install)
    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements-runtime.txt -r requirements-tools.txt
    ;;
  help)
    cat <<'TXT'
SVE × TFW Synergy v1.2.0
  ./colony.sh init                    generate separate secrets and runtime configs
  ./colony.sh runtime-install         pinned runtime + test/demo dependencies
  ./colony.sh tools-install           optional Food/S3 tooling
  ./colony.sh render                  regenerate from config/colony.yaml
  ./colony.sh doctor [--live]         check Docker/configs; --live probes running services
  ./colony.sh up                      fetch pinned source and start configured profiles
  ./colony.sh status|logs|down
  ./colony.sh models-pull             pull local chat + embedding models
  ./colony.sh paperclip-provision [--dry-run]
  ./colony.sh goal examples/goals/phase_svd.yaml
  ./colony.sh hive create MISSION.yaml | list | status|step MISSION_ID
  ./colony.sh tfw list | status TRACE_ID
  ./colony.sh tfw approve-plan TRACE_ID
  ./colony.sh tfw evidence|review TRACE_ID FILE.yaml
  ./colony.sh tfw accept TRACE_ID RATIONALE
  ./colony.sh tfw export TRACE_ID DIRECTORY
  ./colony.sh material add FILE --kind dialogue|pdf|software|text|binary|wasm
  ./colony.sh material hybrid NAME HASH...
  ./colony.sh sle head PROJECT | candidate HASH | replay HASH
  ./colony.sh sle effects | dispatch EFFECT_ID | audit
  ./colony.sh sle export-candidate CANDIDATE_ID NEW_DIRECTORY
  ./colony.sh sle export-body PROJECT NEW_DIRECTORY
  ./colony.sh operations              budget ledger and job summary
  ./colony.sh food sync|status        synchronize configured sources / show index counts
  ./colony.sh food digest HASH        turn an immutable material into cited bites
  ./colony.sh food mcp                start authenticated MCP + human originals viewer
  ./colony.sh food backup             create verified read-only food snapshot
  ./colony.sh food restore SNAPSHOT NEW_DIRECTORY
  ./colony.sh legacy food PATH [TAG]  previous optional Qdrant pipeline
  ./colony.sh digest QUESTION | cycle QUESTION
  ./colony.sh janitor-scan [PATH] | janitor-submit [PATH]
  ./colony.sh evidence-submit TASK_ID FILE.yaml
  ./colony.sh resolve TASK_ID approve|quarantine|reject [RATIONALE]
  ./colony.sh validate | test
  ./colony.sh backup | restore-test BACKUP_DIRECTORY
  ./colony.sh deploy                  local release → Linux nodes through Ansible
Read START_HERE_RU.md before the first VPS start.
TXT
    ;;
  deploy)
    command -v ansible-playbook >/dev/null || { echo 'Install ansible-core and ansible.posix first' >&2; exit 1; }
    inventory="runtime/inventory.yaml"
    [[ -f ansible/inventory.yml ]] && inventory="ansible/inventory.yml"
    ansible-playbook -i "$inventory" ansible/site.yml "$@"
    ;;
  digest|cycle|janitor-scan|janitor-submit|self-feed)
    exec "$(py -c 'import sys;print(sys.executable)')" -m sve_runtime.cli legacy "$cmd" "$@"
    ;;
  *)
    if ! py -c 'import yaml' >/dev/null 2>&1; then
      python3 -m venv .venv
      .venv/bin/python -m pip install -r requirements-runtime.txt
    fi
    [[ "$cmd" == minimal-up || "$cmd" == full-up ]] && cmd=up
    exec "$(py -c 'import sys;print(sys.executable)')" -m sve_runtime.cli "$cmd" "$@"
    ;;
esac
