# Same-session Wasm application host

[wasm_host.c](src/wasm_host.c) implements Q34f-i's bounded C17 lifecycle model
for a same-session Wasm host. It checks digests and policy, tracks activation
and import metadata, and exercises retirement over fixed C storage.
[WasmAppHost.v](../../proofs/WasmAppHost.v) defines the reference transitions.
Q34f-ii owns the live interpreter and producer integration, native yields,
adapter refinement and composed target measurements.
[Application-host contract](../../docs/implementation/contracts/application-host.md)

[The public header](include/vos_wasm_host.h) defines capacities, lifecycle
phases, status codes and entry points. The C component uses
[shared software primitives](../storage/src/crypto_core.c) for SHA-256 closure and bundle
digests and HMAC-SHA-256 semantic checkpoint authentication.

## Lifecycle operations

- **Prepare (`vos_whost_prepare`, R-14-013e, R-14-013g and R-14-013h).** Recomputes closure and bundle
  digests, checks the caller's Core 3.0 and descriptor validation flags, and
  checks the ABI, filesystem-path authority flag and memory, table and stack
  limits before modifying a free or reusable slot.
- **Launch (`vos_whost_launch`, R-14-013e, R-14-013f and R-08-047b).** Binds consent to the
  exact bundle digest and checks initial grants before recording activation in
  a distinct group with a new activation ID. The slot's epoch increases on
  success, and an exhausted epoch retires that slot's handle namespace. The
  `start_executed` field records whether the bundle declares a start function.
- **Check import (`vos_whost_invoke_import`, R-14-013f and R-08-047c).** Checks
  active state, scope and the handle's activation, epoch and group. The
  request must name an active grant, describe tag-free transport and carry
  bounded-yield metadata. Pool-capability export and an epoch-mismatched
  reply cause refusal. A successful check returns the requesting epoch.
- **Replace (`vos_whost_replace`, R-14-013f).** Checks the candidate, consent,
  grants, reservations and commit authorization before changing the active
  binding. The post-commit failure control leaves the slot sanitized and
  retains the candidate's acknowledged durable-state digest.
- **Cancel and reuse (R-08-046 and R-08-047b).** The C transition sequence is
  `Active -> Cancelling -> Sweeping -> Sanitized -> Reusable`.
  It records stopped execution and ingress, clears the modeled pending-import
  count and wipes the local bundle buffers and arena canary. Reuse requires
  completed sweep and zeroization flags and an empty pending-import count.
- **Restore (`vos_whost_restore`, R-14-013f).** Authenticates the checkpoint
  with HMAC-SHA-256 and checks bundle digest, ABI, profile, schema and
  generation. The new activation takes current grants and a session key
  from the caller. The restored durable record contains the authenticated
  state digest.

## Validation

Run `python tools/run.py test --only test_wasm_host` on Windows or
`python3 tools/run.py test --only test_wasm_host` on Linux. Both run the
independent Python oracle and inspect the C and Gallina source surfaces.
Linux also compiles and runs the C harness under strict C17 and ASan/UBSan,
with compiled mutation controls. [Test driver](../../tools/tests/test_wasm_host.py)
