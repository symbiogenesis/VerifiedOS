# Checker reproductions

These standalone Rocq sources reproduce kernel-checker behavior observed in
upstream libraries. Each original reproduction models the relevant module shape
and includes a trigger, single-construct controls and expected outcomes. Run
`run.sh` with a named opam switch to compile and check each file using `rocq c`
and `rocqchk -silent -o`. The script exits 1 if any outcome differs.

These files sit outside the shipped proof set: `run.py proofs` and the proof citation,
ledger, header and instrument rules (K-103, K-105, K-109, K-117) scan only `proofs/` and
registered instruments. Each `.v` file carries the `Apache-2.0` license header required
by K-52. Running a reproduction is a read-only probe in an existing switch.

| Directory | Behaviour | Record |
| --- | --- | --- |
| [resolver-roots/](resolver-roots/README.md) | `rocqchk` aborts with the anomaly "Incompatible resolver roots" on a functor whose body opaquely ascribes a module holding a submodule, once the functor is applied; VST 2.17's `floyd/SeparationLogicAsLogicSoundness.v` has that shape. The locked Rocq 9.3.0 checker predates the fix in [#22556](https://github.com/rocq-prover/rocq/pull/22556) | [checker-resolver-anomaly.md](../../docs/assurance/checker-resolver-anomaly.md) |
