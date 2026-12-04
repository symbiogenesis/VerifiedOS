# DMA Ring Service

GC-free ISO C17 implementation of the `ring_dma` world declared in
[ring-reference.json](../../interfaces/ring-reference.json) and specified in
[RingContract.v](../../proofs/RingContract.v) (`RingDma`) and
[CopyRingService.v](../../proofs/CopyRingService.v).

## Files

- [vos_dma_service.h](include/vos_dma_service.h): public types and entry
  points using explicit caller-owned slots, segment buffers, session table,
  and configuration descriptor with no heap allocation or recursion.
- [dma_service.c](src/dma_service.c): direction-permission authorization,
  pre-transfer whole-extent and per-segment validation without reinterpretation,
  commit-point cancellation (`VOS_DMA_CANCELED` vs `VOS_DMA_TOO_LATE`),
  terminal capability release, quiescence-bound fail-stop enforcement, session
  reset across all lifecycle states, and stale-generation refusal.
- [test_dma_service.c](test/test_dma_service.c): host C17 control suite
  consuming build-lane `dma_service_config.h` emitted dynamically from
  [ring-reference.json](../../interfaces/ring-reference.json), executed under
  ASan/UBSan and compiled mutation controls via
  `python3 tools/run.py test --only test_dma_service`.

## Typed reply replay

The [typed DMA pilot contract](../../docs/implementation/contracts/service-authoring.md#typed-dma-reply-pilot)
uses a generated `stream_to_device` binding and the service's existing ring
slots. The [reaction fixture](test/replay_dma_reactions.c) sends the same
synthetic event sequence to two builds under the DMA native controls. It
checks the decision, terminal reply, slot state, held capability count and
occupancy at each step. It covers a full ring, cancellation before and at
commit, duplicate completion, same-generation reuse of both a request ID and
its slot, reset with live work, and accept-time invalidation of a submitted
request's session entry.

Generate the pilot's C header with `python tools/run.py ring dma-header PATH`,
using `vos_dma_stream_to_device.h` as the filename in the build include directory.
Compile [the adapter](src/dma_reaction.c) alongside the DMA service.

The [campaign](../../tools/tests/test_dma_service.py) builds the reference and
a candidate with the submission-identity guard removed. It requires the first
differing observation to be the late completion after same-generation slot
reuse. The fixture runs under strict host C17 and ASan/UBSan. It supplies
component-level evidence for the pilot's explicit device events.

## Scope and boundaries

- **Single-owner configuration (`K-68`)**: neither the C headers/sources nor
  the test runner duplicate `ring_dma` bounds by hand. `test_dma_service.py`
  parses [ring-reference.json](../../interfaces/ring-reference.json) with
  `unique_object` and emits `dma_service_config.h` into the build lane.
- **Pre-transfer validation without reinterpretation (`R-12-100`)**:
  `vos_dma_submit` checks generation, ring capacity, duplicate live request
  IDs, direction permissions (`to_server -> load`, `to_client -> store`),
  per-segment ceilings and capability bounds, and total extent length, then
  snapshots the validated descriptor and segment array into the private slot.
  Subsequent `accept`, `complete`, and `reclaim` stages read only that
  snapshot.
- **Cancellation, terminal release, and reset (`R-12-097`, `R-12-099`, `R-12-100`)**:
  cancellation before `commit_index` transitions to `VOS_DMA_TERMINAL` and
  releases capabilities immediately (`VOS_DMA_CANCELED`); at or past
  `commit_index` returns `VOS_DMA_TOO_LATE`. Normal completion releases held
  capabilities at `VOS_DMA_TERMINAL` before reclamation. Session reset checks
  quiescence across every lifecycle state, fail-stops on missing or expired
  quiescence, advances the session generation on success, and refuses stale
  generations.
