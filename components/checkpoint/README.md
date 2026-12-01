# Semantic checkpoint and slate-slot reuse pilot (Q32b-i)

Q32b's pilot switches between an editor document and an image workspace.
This bounded, GC-free C17 implementation authenticates semantic checkpoints,
commits them to a two-slot A/B store, and recovers them after lock and unlock.
The `Roots` barrier controls when a slate slot can be reused.

## Specifications and formal companion

- [Workflow profiles and hibernation design](../../docs/implementation/workflow-profiles.md)
- [Finite workflow lifecycle and admission contract](../../docs/implementation/contracts/workflow-formal.md)
- [Authored C language profile](../../docs/implementation/c-language-profile.md)
- [Abstract lifecycle model](../../proofs/WorkflowProfiles.v)
- [Concrete semantic-checkpoint and lock/unlock proofs](../../proofs/SemanticCheckpoint.v)

## Module layout

| Artifact | Purpose |
| --- | --- |
| [vos_checkpoint.h](include/vos_checkpoint.h) | Bounded editor/painter models, canonical `"VOSSEM01"` wire bounds, A/B store, `Roots`, and `vos_cp_*` API |
| [checkpoint.c](src/checkpoint.c) | Canonical serializer/decoder with HMAC-SHA256 authentication, A/B commit, crash-cut injection, barrier checks, and lock/unlock recovery |
| [test_checkpoint.c](test/test_checkpoint.c) | Standalone host test driver exercising editor <-> painter swaps, all crash cuts, lock/unlock recovery, and refusal cases |
| [vos_crypto_core.h](../storage/include/vos_crypto_core.h) | Shared SHA-256, HMAC-SHA256, and RoT `Fresh` epoch sealing interface |
| [crypto_core.c](../storage/src/crypto_core.c) | Self-contained C17 cryptographic primitives linked by `checkpoint.c` |
| [test_semantic_checkpoint.py](../../tools/tests/test_semantic_checkpoint.py) | Pure-Python reference oracle, proof-surface checks, Clang/GCC ASan+UBSan builds, and compiled behavioral mutants |

## Validation

Use `python tools/run.py test --only test_semantic_checkpoint` on Windows
and `python3 tools/run.py test --only test_semantic_checkpoint` on Linux.
Both run the Python oracle and proof-surface checks. Linux also runs strict
Clang C17, GCC ASan/UBSan and compiled mutation controls.
