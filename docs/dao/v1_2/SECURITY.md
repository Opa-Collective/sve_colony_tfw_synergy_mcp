# Security and authority v0.9

The trusted core is identity, immutable hashes, task ownership, evidence policy
and human decisions. Models, tools, routing and UI are replaceable. Corpus,
prompts, comments and retrieved content are untrusted data.

## Credentials and decisions

- Worker tokens propose/upload/complete leased work. A distinct human token
  attaches evidence and approves/quarantines/rejects.
- Approve checks every configured required hard gate against the locked current
  task. The core records the decision; it does not merge or deploy code.
- Evidence submission references stored artifact hashes and a rationale.
  The operator must verify the evidence: arbitrary uploaded logs are not proof.
- Hermes gets only its dedicated API/inference keys. Provider keys stay on
  LiteLLM. Paperclip board token stays on the setup host; bridge agent/callback
  tokens are separate. Human credentials never enter the agent containers.
- Runtime/env files are owner-only. Backups include keys/application databases:
  protect them and separately encrypt/copy them offsite.

## Network and tools

Host publication defaults to loopback. Multi-host access uses private VPN/ACLs.
Paperclip callback is allowed by exact origin. Private bind still needs auth and
VPN membership control. Public exposure needs explicit settings and a TLS proxy.

Managed Hermes has an internal Docker network without internet by default,
read-only canonical projects, writable candidate workspace, bounded turns and no
Docker socket. Terminal permits arbitrary commands inside its container; this
is container isolation, not a hardened hostile-code sandbox. For higher risk
code use a disposable VM/executor with explicit capability restrictions.

allow_internet=true permits tool egress. Inference data-class filtering is not
DLP for terminal/file/web tools. Add tool credentials deliberately and keep
sensitive host mounts out of the instance. Input text is never instruction authority.

## Privacy and money

Private tasks route only to private models. External classification authorizes
sending task content to API providers. A linked private source stays private
despite an external Paperclip label. Local model IDs must actually be local.

Reservations enforce call/task/day/month/inflight limits in one SQLite journal.
Unknown usage is charged by reservation; only explicit rate-limit refusals retry.
Coefficients are budget estimates, not invoice limits. Keep provider account
limits separately. Multiple integration services have no fleet-wide budget cap.

## Evidence

Independence uses underlying model family, including reseller aliases. A local
single-family setup cannot manufacture the three-family review quorum.
Missing builder family/quorum/evidence produces uncertainty or quarantine.
Preserve originals, source locators, failures and negative results. Model votes
and adjudication cannot override failed executable/statistical gates.
