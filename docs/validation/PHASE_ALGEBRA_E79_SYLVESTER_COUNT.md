# E79 — shifted-dilation Sylvester count witness

E79 closes one evidential gap without relabelling a dense oracle as production
Beat 2. For a finite rational `m x n` matrix `A` and exact `tau > 0`, it checks
the congruence

```text
In(D_A - tau I)
  = In(-tau I_m) + In((A^T A - tau^2 I_n) / tau).
```

If inertia is ordered `(positive, negative, zero)`, `q=min(m,n)`,
`g=#{sigma>tau}` and `e=#{sigma=tau}`, then

```text
In(D_A-tau I) = (g, m+n-g-e, e),
#{sigma<tau}  = q-g-e.
```

The negative inertia is not the number of small singular values. Structural
zeros of the dilation shift into its negative sector, while left and right
kernels remain separate receipt fields. Shifted inertia alone also cannot
distinguish a structural zero from a positive singular value below `tau`.

Eight exact `Fraction` controls cover tall, wide, rank-deficient and exact
threshold cases; the E69 hidden complement; rejection of `tau=0`; and the
`2 x 2` pivot killer

```text
A = [[1,3/5],[0,4/5]], tau=1,
A^T A-I = [[0,3/5],[3/5,0]].
```

The last matrix has inertia `(1,1,0)` although a scalar no-pivot LDL route
stalls immediately. Exact symmetric permutations and `2 x 2` blocks are part
of the witness, not an optional numerical repair.

The E69 pair `(5,2,1)` and `(5,2,4)` remains identical to the partial observer,
which must return `UNRESOLVED`; the full-information oracle returns respectively
one and two singular values above `tau=3`. The oracle may use the smaller Schur
complement outside the hot loop and must charge materialization, factorization,
storage and exact-arithmetic bit growth. No Gram matrix or dense dilation is
therefore admitted into the production proposal layer.

Three composition controls add an independent probe-span receipt and a closed
`Beat2Certified | Beat2Unresolved` result. Only exact rank `m+n` enables
adaptive exact count isolation; a hidden complement refuses before oracle
evaluation. Positive singular values are returned as exact threshold hits or
rational bands with certified multiplicity, while structural zero is typed by
independent exact rank. E79 now has 11/11 Python gates.

Candidate v0.10.0 exposes the same acceptance seam in Rust. Every finite `f64`
coefficient and threshold is decoded exactly to a dyadic `BigRational`; exact
symmetric inertia includes the mandatory `2 x 2` pivot. The lane is explicit
and quadratic, never called by the SVD hot path. It certifies the stored input,
not an unknown pre-rounded real number.

The float proposal layer is explicitly separate. A threshold within
`c*eps*||A||_F` of an estimated singular value returns a typed refusal instead
of borrowing exact-dyadic certainty. Certified open intervals use two shifted
counts and report hits on both boundaries. A dense matrix formed by two exact
dyadic orthogonal frames prevents diagonal-only evidence, and every certificate
charges probe-rank, matrix-rank, Gram materialization/multiply-adds, inertia
calls and exact stored scalars.

## Reproduce

```sh
python3 projects/phase_algebra_engine/experiments/E79-sylvester-count-witness/verify.py
cd projects/phase_algebra_engine/experiments/E42-rectangular-streaming
cargo test --locked --test beat2
```
