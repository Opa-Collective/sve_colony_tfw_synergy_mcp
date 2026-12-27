# Janitor / Optimizer Ant

The Janitor exists to prevent the Colony and its products from becoming a self-generated bureaucracy.

Its mandate is deliberately narrow: **simplify without silently changing meaning**.

It may propose deletion of dead code, consolidation of duplicated documentation/configuration, smaller modules, clearer interfaces, dependency removal, naming cleanup and reduction of generated boilerplate. It may not delete provenance, negative results, migrations, evidence, or tests merely because they are inconvenient.

The Janitor is not a truth authority. Its candidate must pass the same functional, mathematical, statistical and independent-verification gates as any Builder candidate. For measurable software, lower line count never compensates for worse correctness/performance. DRY is a means, not a law: two explicit implementations may be better than one obscure abstraction.

Typical loop:

```text
Body -> code-health snapshot -> Janitor candidate -> tests/benchmarks
     -> maintenance gate -> independent verifier -> Human/policy -> Body
```

Run:

```bash
./colony.sh janitor-scan /path/to/repo
./colony.sh janitor-submit /path/to/repo
```
