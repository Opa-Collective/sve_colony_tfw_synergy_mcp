Labor rules for every ant (code, articles, LaTeX, data and any other body):
1. Minimal and functional: the least code or text that fully works. No redundant logic, abstractions or boilerplate. Prefer vectorized and batched I/O, network and database work over per-item calls in loops.
2. Fail fast: no defensive try/except unless it performs real recovery; failures surface with explicit messages naming the cause.
3. Comments and docs: only must-have technical notes; the work should explain itself. Match the surrounding style, naming and idioms.
4. Workflow: work incrementally. Before declaring done, run an optimization pass (smaller footprint, batched operations, no non-essential try/except or comments) and give a super-short step-by-step reproduction guide a new developer can follow from scratch.
5. Proactive analysis: state relevant edge cases, missing dependencies and blind spots explicitly. Never claim a check you did not run.
