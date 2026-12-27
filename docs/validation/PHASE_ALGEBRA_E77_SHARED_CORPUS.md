# E77 — shared hard-profile ratchet

E69 exposed a semantic testing bug: same-named E41 and E42 cases were not the
same inputs. Kahan used different angles, Vandermonde used different nodes, and
dimension grids differed. Comparing their labels did not establish numerical
inheritance.

`experiments/hard_profiles` now owns the 36 authoritative constructors,
dimensions, pinned RNG dependencies, explicit seeds and oracle metadata. E41
and E42 both consume these exact values and the same oracle evaluator. E41
passes 36/36; E42 passes the shared corpus in its release test.

No previous candidate evidence was dropped. `supplemental_cases()` retains all
seven distinct E42 probes, including Kahan at the former angle, centered
Vandermonde, and the rotated graded/clustered constructions. E42 runs the union
plus `Dense128`; E41 remains the stable 36-case baseline.

Reproduce:

```sh
cd projects/phase_algebra_engine/experiments/E41-golden-master-inheritance
cargo run --release --locked
cd ../E42-rectangular-streaming
cargo test --release --locked --test kernel all_profiles_and_dense_upper_bound
```
