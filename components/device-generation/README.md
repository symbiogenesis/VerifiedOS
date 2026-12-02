# On-device generation coordinator

[device_gen.c](src/device_gen.c) implements M6.10-i's bounded C17 coordinator
for composition-mode entry, generation authorization, closure provenance,
checked-package reuse and A/B state transitions. Its fixed-size records model
the decisions described in [DeviceGeneration.v](../../proofs/DeviceGeneration.v).
M6.10-ii owns the live target joins for toolchain output, trusted consent and
key custody, checker execution, authenticated installation and boot.
[Fixed-packages contract](../../docs/implementation/contracts/fixed-packages.md)
· [Production admission](../../docs/implementation/contracts/production-admission.md)

[The public header](include/vos_device_gen.h) defines the input records, limits,
status codes and entry points. The coordinator uses
[shared software primitives](../storage/src/crypto_core.c) for SHA-256 and
HMAC-SHA-256.

## Coordinator decisions

- **Generation authorization (R-13-027b).** `vos_dgen_core_export_key` always
  refuses export. `vos_dgen_trusted_path_mint` checks the enrollment and
  modeled privilege fields, the supplied consent and credential flags, and
  the prompt's roster hash and generation root. It consumes the nonce and
  returns an HMAC over the bound values. The prompt record is the input to
  this check. M6.10-ii supplies the trusted display and credential binding.
- **Composition mode (R-11-018).** `vos_dgen_mode_enter` requires a normal-mode
  state and supplied certificate, guard, dwell and recovery decisions.
  `vos_dgen_mode_exit` returns the coordinator to normal mode with its
  composition privilege flag cleared.
- **Offline closure provenance (R-13-023b and R-13-027).**
  `vos_dgen_audit_offline_package` checks metadata without making network
  requests. Locally authored items must omit publisher identity. Fetched
  members must carry logged-checkpoint, consistency and inclusion verdicts,
  including when the outer package is locally composed.
- **Composition and reuse (R-13-028, R-13-026 and R-06-015a).**
  `vos_dgen_compose_and_admit` verifies the prior checked-set HMAC, rehashes
  supplied code bytes and checks artifact and base-image digests. It counts
  a reuse when the package and checking context match a recorded verdict.
  A miss requires supplied proof-success metadata and charges the reported
  steps and workset against the limits. Every request must carry fresh
  concrete-layout TAL, wiring and global-resource verdicts. Success
  installs the modeled successor in the inactive slot, makes that slot live
  and replaces the in-memory checked set.
- **Health and rollback.** `vos_dgen_health_check` accepts a supplied health
  verdict or switches back to a retained slot whose version meets the floor.

## Validation

Run `python tools/run.py test --only test_device_generation` on Windows or
`python3 tools/run.py test --only test_device_generation` on Linux. Both run
the independent Python oracle and inspect the C and Gallina source surfaces.
Linux also compiles and runs the C harness under strict C17 and ASan/UBSan,
with compiled mutation controls.
[Test driver](../../tools/tests/test_device_generation.py)
