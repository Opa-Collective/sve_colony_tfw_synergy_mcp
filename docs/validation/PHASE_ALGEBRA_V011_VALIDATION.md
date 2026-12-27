# Phase Algebra v0.11.0 validation

This report separates executable production authority from evidence that is
useful but not integrated into the E42 solver.

## Evidence map

| Scope | Tier | Result | Authority boundary |
| --- | --- | --- | --- |
| E42 release suite | authoritative | 88 passed, 1 optional C-MAPSS fixture ignored | current rectangular/streaming solver |
| E80 common corpus | authoritative differential | candidate 43/43; v0.44 adaptive 42/43 | same 43 cases and certificate/oracle |
| E80 timing | diagnostic | 7 runs: 487.033 vs 892.315 ms; ratio 0.543; candidate faster on 12/43 | serial, alternating order; not CPU-isolated and not uniform superiority |
| E80 layer counts | authoritative work trace | Pei-64 160; Parter-64 795; extreme-64 543; degenerate-64 774 | no pass markers; all four totals are polar layers |
| E81 | shadow | 7/7 local signed-rapidity and determinant-one receipt gates | not wired into E42 Beat 4 |
| E82 | shadow | 7/7 two-level proposal/certification gates | exact acceptance is quadratic/cubic, not production separation |
| E83 | types-only | 20/20 sign, carrier and D/O/W/F ledger gates | isolated crate; no end-to-end solver authority |
| E84 | derived parity | 4/4 E42-backed derived gates; archived v0.44 168/168 separately | BSS, Lorenz, JADE and MZI rows in this crate remain baseline-only |
| E85 | shadow facade | 5/5; exact Amari invariant plus six-cell BSS improvement and scale tradeoff | shared-axis rotor facade; heterogeneous local-axis JAD remains open |
| E86 | shadow facade/null result | 5/5 Lorenz/frame/MZI gates | no phase-only nonlinear-flow claim; MZI smoothness remains null |

## E80 accuracy and cost

The median candidate/v0.44 finite ratios are `0.2165` residual, `0.1400`
`orth_u`, `0.09392` `orth_v`, `0.6667` energy and `1.000` oracle. Lower is
better. The worst finite oracle ratio is `2.462` on degenerate-spectrum-64;
the old route still owns the smaller imposed-tail error on the two degenerate
profiles. v0.44's exactly zero subnormal orthogonality components accompany its
failed reconstruction and are not an end-to-end win.

The benchmark source archive is
`be04c720a9766c3056db419d289204e72f930ba110ec0999fc7c44bf04067a6b`;
the stable `four_beat.rs` digest is
`3fbbc9d781ee977af7df388a0b643812fb0b1f66a48918c69552155606ce4e43`.

## Remaining gates

- integrate a cost-bounded Beat-2 proposal/certification policy into the
  production route;
- derive, bind and replay Beat-4 rapidity and orientation end to end;
- extend JAD from the E85 shared-axis facade to heterogeneous local supports;
- add pass markers and reduce the hard-profile polar tail;
- establish per-case speed robustness; aggregate median speed is insufficient.

No complete superiority claim over v0.44 is authorized.

## Reproduce

```sh
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --release --locked --offline
cargo clippy --all-targets --all-features --locked --offline -- -D warnings
cd ../E80-v044-multirun-ratchet
python3 run.py --runs 7 --warmups 1
```

E80's committed `results/` is the release timing evidence; reruns replace it
and must be reviewed as a new measurement.
