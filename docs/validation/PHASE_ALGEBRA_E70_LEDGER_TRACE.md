# E70 — sector-ledger normalization and trace independence

E70 types the normalization that the archived `D/O/W/F/A` ledger previously
left easy to misread. The archive stores both entries of each antisymmetric
coefficient pair, so its exact identity is

```text
D + O + W + F + A = ||B||_F^2 = 2 ||input||_F^2.
```

The one-triangle exterior convention instead closes at `||input||_F^2`. E70
represents these as distinct normalization values; an untagged energy total is
not a valid receipt.

`A=0` is independent of conservation. Injecting an Absolute leg leaves the
ledger closed while producing nonzero `A`. Conversely, allowed orthogonal
actions preserve energy and zero leakage but may still be dropped, reordered
or direction-mutated. Exact controls show that a changed carrier can retain the
same complete sector totals, and an action followed by its inverse has the same
final carrier and ledger as an empty history.

An integrated Stage-C receipt must therefore cross-bind at least
`(normalization, sector ledger, ordered trace digest, epoch)`. Conservation
cannot replace E42's replayable action trace.

Reproduce:

```sh
python3 projects/phase_algebra_engine/experiments/E70-sector-ledger-trace-independence/verify.py
```

Result: 7/7 exact controls pass.
