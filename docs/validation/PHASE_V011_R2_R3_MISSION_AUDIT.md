# Phase v0.11 R2/R3 mission audit

## Decision

R3 stage 0 passed the machine protocol quorum (9/9 envelopes) but failed the content audit (8/9 usable envelopes). H8 is `invalid_by_content`: its sealed JSON says the task body was lost and only a malformed, truncated `food_read` fragment reached the repair call. Cross-family synthesis and final verification were not launched.

H3's `budget_exhausted: true` is `BUDGET_UNRESOLVED`, not an automatic failure: the hypothesis was under-investigated because the typed Food cap stopped the required reads. The result records unread sources, unchecked work, and uncertainty; it is not evidence that H3 is weak or false.

## Mission and cost ledger

| Mission | ID | State | Attributable cost |
| --- | --- | --- | ---: |
| R2 | `a818ce7f-5695-4e4d-8fdb-c390c2a9d7ce` | blocked in stage 0 | USD 1.1906057157 |
| R3 | `2ac8d7e0-f5d0-425a-a1e2-6f78dd53e423` | stage 0 complete; stage 1 pending; no synthesis launched | USD 0.70283552 |

R2 cost: USD 0.365942091 originals plus USD 0.8246636247 successors. R3 had zero reserved cost at sealing. Global monthly charged cost moved from USD 4.1718027407 to USD 4.9942959839 during R3; USD 0.1196577232 occurred on unrelated aliases and is not attributed to R3.

R3 route deltas: GLM USD 0.04912272 (7 calls), Kimi USD 0.34843949 (14), router DeepSeek USD 0.03156582 (3), direct DeepSeek USD 0.04510885 (4), Qwen Max USD 0.225662 (4), router-code USD 0.00293664 (1).

## Infrastructure fixes and remaining defect

1. The first R2 draft parsed colon-bearing constraints as mappings. It was preserved unstarted; schema validation and quoting were fixed.
2. The full Food bundle exceeded the byte cap because wrapper/digest bytes were omitted. Runtime now budgets exact serialized context, preflights reads, and returns typed `budget_exhausted`.
3. R2 exposed an independent Food tool-call cap and malformed repairs; these are infrastructure evidence, not mathematical falsifications.
4. R3 attached only compact Food `295bdb47b08523c8f1b19e39d218e15c653233a0af5970def12eb815e395de0f`; full `f817038d7ec4ba8857833caee0d96ef3bbd42b23d02a02745c82ba6bbcea818f` remained provenance text.
5. R3 recovered eight content-usable envelopes. H8 exposes a repair-context defect: structural JSON validation does not prove that the requested hypothesis was analyzed.

## Prior H4/H5/H9 evidence retained

- H4 artifact `926491554d8448f98fe48e0cb6679b4a634a4122fc86713ed6d62ecacd8b0c7d`, claim `be26cae7-c3be-4c23-8376-a357353124ff`: shadow-only; fixed guards/weights/tolerance, deterministic arbitration, typed unobserved pairs, exact registry/epoch receipts, and an explicit H5 boundary remain required.
- H5 artifact `b3ee98f9e3b34668ecc0a4c34005b88d3545b2d4d5f70af62f6164afa88b62e0`: narrow exact/rational facade; E36 lift and E40 wedge/depth are evidence, while graph-family comparisons, per-basis closure, and edge-fiber cost transfer remain OPEN/UNRESOLVED.
- H9 artifact `14d53d308b41fe0f30daaf4c938b719107d1738c4d66cbc0863899b85be514c6`: protocol-valid with no executable checks; all targets UNVERIFIED.

## R3 stage-0 verdicts

| H | Route / family | Food bytes/calls/exhausted | Verdict |
| --- | --- | --- | --- |
| H1 | router-glm-flash / z-ai | 30,841 / 5 / false | Conditional design only |
| H2 | router-kimi-long / moonshot | 22,352 / 2 / false | Shadow/types-only target |
| H3 | router-deepseek-pro / deepseek | 13,230 / 6 / true | BUDGET_UNRESOLVED; typed exhaustion |
| H4 | router-kimi-long / moonshot | 38,380 / 5 / false | Shadow facade only |
| H5 | router-glm-flash / z-ai | 30,917 / 5 / false | Narrow facade; closure OPEN |
| H6 | deepseek-pro / deepseek | 31,583 / 5 / false | UNVERIFIED; missing sources/tests |
| H7 | router-qwen-max / qwen | 21,370 / 5 / false | UNRESOLVED; missing sources/dependencies |
| H8 | router-kimi-long / moonshot | 33,468 / 6 / false | INVALID_BY_CONTENT |
| H9 | router-code / qwen | 13,230 / 0 / false | UNVERIFIED; zero checks |

The JSON evidence file preserves every full protocol, task/claim/trace ID, route, artifact SHA-256, usage object, and Food receipt.

## Next safe transition

H8 permits one isolated recovery on one different transport model, never an open-ended model search. The recovery objective must be byte-identical to the original 967-byte objective and bind SHA-256 `92d4b8f986f435f00afd7ba3211b438548d8e6a27b964195a0f5bdeeb02477a2`; provenance belongs in recovery metadata, not in the objective. Artifact `b1b4509e00ddc06ff062ebabbd40b3409afa3e45a997e3e3f1980f6d3f41234e` remains immutable negative delivery evidence. A structured content receipt must cover every registered H8 section. If that one recovery is content-invalid, H8 becomes `OPEN_CONTENT`; no third model is permitted.

H3 permits at most one isolated same-model recovery after a targeted immutable Food preflight proves that the named sources fit into no more than six sequential reads of one or two chunks. Its objective and digest remain unchanged. If preflight cannot fit or the recovery again exhausts the cap, H3 remains `BUDGET_UNRESOLVED`; no model substitution or third attempt is permitted.

Synthesis may consume a nine-item stage only after the applicable delivery contracts pass. Acceptance, promotion, and deployment remain unauthorized.

## R3b H8 recovery and incomplete synthesis

Mission `7d190054-a999-481f-a781-b3a20dfa905d` delivered an advisory H8-R protocol after one quarantined transient HTTP 500. It was not a contract-valid strict recovery: the original H8 objective was 967 bytes with SHA-256 `92d4b8f9…`, while R3b used a rewritten 1303-byte objective with SHA-256 `12085462…`; no machine-checked H8 content receipt was present. The successful successor (`b292d711-e615-40d3-ade4-834133caa14a`, trace `334b9863-1db2-41a3-aaa6-efdf866ef417`, claim `33c876ea-1f9a-43fa-9bf6-70774f5f072c`) used `router-glm-flash` / `z-ai` and sealed artifact `b0955fe6cef0c500f0234d74947630e53df4041e16cc0cc49e27962798cb43df` with no wrapper error. It remains useful conditional `UNRESOLVED` advisory material: it specifies the per-component `(sign, mantissa, binary exponent, outward error)` carrier, operations, exact-zero receipt, cancellation-scoped double-double path, kill controls and mutants, while explicitly recording that nothing was executed and the E73/Phase Algebra IV anchors were unavailable. It does not supersede `b1b4509e…`, and it does not close H8.

The four synthesis envelopes are preserved but classified `invalid_for_integral_synthesis`. Hybrid `b916728304af3e9ebac57edbba83331855955d5eb25619406046b75784296816` was recursively expanded correctly into evidence `a715c665…`, audit `e2e0dd1a…` and summary `afec0af7…`; absence of the parent hybrid from the three-item catalog is expected. The actual defect is bounded partial reading: every synthesis receipt has `budget_exhausted: true`, the same snapshot `62d534722ca1de3034370f43111da1117129286d3d0154e6188060eef3bccbab`, and nine initial chunks, but none consumed the complete recovery evidence.

| Route | Claim | Artifact | Food bytes / successful reads / exhausted attempts | Trace usage cost | Status |
| --- | --- | --- | ---: | ---: | --- |
| `deepseek-pro` / deepseek | `641e9e0d-2c3b-4f7c-bafe-acbacce1c119` | `bae7da331c34c2015bec2d1564e8a14bd2b4b7fe55dc3554c3f50cb6fae55853` | 56,876 / 4 / 12 | not reported by direct-provider usage | incomplete |
| `router-kimi-long` / moonshot | `7a0d674f-a60d-4d50-a8db-43442d9dad06` | `18016cde647e7b721b8a113e92ecbb3bf59f09e5e1d92c755baa9af28d0baa50` | 70,424 / 4 / 5 | USD 0.1199151 | incomplete |
| `router-glm-flash` / z-ai | `c2a07b00-b9e5-4149-99af-1d1c60d6fd32` | `768839c31edb5eaabe161de7cae8088e7a216fd9d13df58ff764be626a1d639e` | 45,947 / 0 / 14 | USD 0.00723105 | incomplete |
| `router-qwen-max` / qwen | `eb4da09d-35cd-4e7b-9bca-e5c4deb34ec6` | `edd9a35f543af6b819f2737d5adf5e634449b3f4ef50fe1c7604bfba3e131a7b` | 77,009 / 5 / 4 | USD 0.135598 | incomplete |

R3b operator-accounting delta from its pre-create snapshot is USD 0.71194332: DeepSeek USD 0.0913672, Kimi USD 0.21891081, GLM USD 0.06617331 and Qwen USD 0.335492. This coefficient-based ledger is not an invoice. Reservations are zero. Mission revision 17 has H8 and synthesis sealed complete; the OpenAI and Gemini verifier tasks remain pending with null trace, claim and result. No final verification, acceptance, promotion or deployment ran.


