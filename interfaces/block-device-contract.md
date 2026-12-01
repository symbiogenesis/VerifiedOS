# Modeled block-device contract

This is M5.3's reviewed composition interface for an executable storage image and
an R1c-ii simulation wrapper. The integrator accepts the bounded PIO abstraction,
write-through durable success, complete-access refusals and reset ordering after
independent review of commits `7c35a98` and `4396c77`. These are composition choices
for implementation under the [M5.3 acceptance predicate](../PLAN.md),
not new architectural requirements. The Sail implementation and host image
adapter below are partial progress against them; they supply no target acceptance. Recovery policy
receives a separate review. Neither M5.3 nor R1c-ii lands with this document.

## Boundary and authority of the choices

The modeled slave presents logical blocks at the availability-service boundary of
R-10-021. It is a bounded emulator device for executing the storage stack. The
production path in R-12-025 is raw NAND, an ONFI PHY and fixed-function ECC with a
host-side FTL; R-12-026, R-12-027, R-12-029 and R-12-030 add device-code and scrub
obligations. A logical-block model implements none of those mechanisms. R1c-ii may
use this interface for a simulation wrapper within the reviewed scope; a
production flash interface still needs its own reviewed commands and FTL binding.

### Physical NAND refinement boundary

The logical block length, backing capacity, single pending command and PIO data
window are finite test-interface parameters. They prescribe neither NAND program
granules nor the number of physical operations in flight. The production FTL may
pack several logical blocks into an append-only physical page and pipeline
independent die/plane operations; it must preserve this interface's addressed
bytes, ordered durability answers and reset/refusal behavior at the logical
boundary. A logical 128-byte update never authorizes a 128-byte physical NAND
program operation.

Before a production controller/FTL implementation, R-12-025 through R-12-030's
owner must land the selected part's page/erase geometry, supported plane/die
concurrency, bounded queue descriptors and DMA authority, ECC/parity placement,
program/erase rules, cancellation and barrier semantics, and the scheduled
worst-case service bound. No generic NAND page size or measured throughput is
inferred from this fixture. The refinement campaign must cover sub-page update
packing, queue exhaustion, independent-plane completion order, reset with every
queue position in flight, physical bad-block/ECC outcomes, and acknowledged-byte
preservation through reopen. DMA uses the existing capability/revocation checks.
M5.3d and R1c-ii retain their logical-device predicates; physical NAND acceptance
is an additional production join for the safe-Rust availability workstream and
M5.3, not a reason to silently replace the
reviewed single-command model or to claim its throughput for production.

| Choice or constraint | Owner and present disposition |
| --- | --- |
| Dense placement and attestation of an aperture; device memory cannot execute | R-15-002b and R-15-002d in the [register](../docs/requirements-register.md), with their [map rationale](../docs/spec.md#r-15-002b). Placement is already declared by `platform.blkdev` in the [composition](../model/config/verifiedos.json); it does not specify a device. |
| A modeled device for the two storage instances; shared semantics with the RTL lane | The M5.3 and R1c-ii checklist cells. These plan obligations authorize a proposal, but no register entry currently fixes this slave's command set. |
| PIO, one outstanding command, widths, encodings, geometry, service steps, completion and reset rules below | Reviewed composition choices owned by this contract; they are not deductions from the address map. Changes require renewed device review and affected evidence. |
| Raw NAND, fixed-function code and host FTL on the production path | R-12-025 through R-12-030 and the [storage lower half](../docs/spec.md#r-12-025). Mapping this logical abstraction to that path remains owed; accepting this contract does not authorize a firmware-bearing controller. |
| Storage can return corrupted or misplaced bytes; integrity is checked above it | R-10-021, R-10-001, R-10-022 and R-10-022a and their [read-path rationale](../docs/spec.md#r-10-022a). Device success never authenticates an extent or advances a trusted root. |
| Authority derives from the composed capability distribution | R-08-001 and R-08-034 and the [manifest rule](../docs/spec.md#r-08-034). The composed storage service owns the slave; a block number is data, not authority. |
| Multi-block commit and recovery | R-10-036 and R-16-003 own the obligation; [JournalIndex.v](../proofs/JournalIndex.v) leaves the recovery discipline and commit representation as parameters. This contract selects neither. |

The [MMIO dispatch](../model/model/sys/platform.sail) claims every overlapping
access to the enabled block window. The [memory path](../model/model/sys/mem.sail)
checks its complete width, alignment and kind before splitting or a RAM effect,
including the write-effective-address path. The model disables MMIO dispatch
under `get_config_rvfi()`. Device acceptance requires an execution mode which
actually dispatches the device; RVFI-only runs with that bypass cannot supply
the evidence.

## Composition input

This interface is active only when `platform.blkdev.supported=true`; a disabled
composition supplies no device evidence and is outside this interface's acceptance
run. The accepted composition supplies `base` and `size` from `platform.blkdev`, a
logical block length `B`, a block count `N`, and positive integer service bounds
`read_steps`, `write_steps` and `flush_steps`. The model records these inputs with
the image identity and input-event trace. The Sail keys `block_bytes`,
`block_count`, `read_steps`, `write_steps`, `flush_steps` and `backing` supply these
quantities beside `base`, `size` and `supported`. Geometry and service steps are
published in the attested device tree; backing bytes belong to the fixture and
are not register data. The current composed fixture has two 64-byte blocks with
bytes 0 through 127 in order. These are bounded bring-up choices, not NAND
geometry or production latency claims.

`base` is aligned to eight bytes; `B` is positive, a multiple of eight and at most
`size - 0x100`; `N` is positive. `B`, `N` and every register result fit an unsigned
64-bit integer. The composition rejects any overflow in `base + size` or `N * B`,
any aperture outside the physical address space or its permitted IO region, and
any geometry exceeding the statically allocated model backing. These computations
use mathematical integers before narrowing. A fixture's block length does not
select the NAND page size or the main-memory CBO block size.

The backing medium is an explicitly supplied byte array of exactly `N * B`
bytes. There is no implicit blank disk, host file discovery or truncation to fit a
geometry. Missing backing and a mismatched length are startup refusals. A supplied
all-zero fixture is valid and identifiable as that fixture. Host paths are harness
inputs and are never guest-visible register data.

## Bus access and authority

Every declared byte of the aperture is claimed in both directions, including
reserved offsets and registers whose direction forbids the access. The claim
routes an access to a decision; it does not make the access succeed. Any access
overlapping the aperture but not wholly contained in it is refused before RAM
fallback. An access wholly outside it remains the map owner's decision. This does
not settle R1c-ii's policy for unrelated, unclaimed IO addresses.

The slave accepts aligned, ordinary eight-byte loads and stores only. The complete
access, including width and kind, is validated before any effect; narrower, wider,
misaligned, fetch, atomic and split accesses cannot become accepted sub-accesses.
Capability and PMA checks precede the slave. The existing write-dispatch signature
does not carry the access kind, so the implementation must preserve the decision
at the memory boundary or extend the internal interface; a check only in a handler
that never sees the kind is insufficient.

All successful reads return bytes with a cleared capability tag. Stored tags do
not enter the staging buffer or persistent medium; capability-shaped bytes remain
data. No register names a RAM pointer, DMA descriptor, interrupt destination or
domain selector. The slave initiates no fabric access and raises no interrupt.
The service polls at its admitted points. Sharing its raw control capability with
several independent clients would share staging and status; the composition gives
the control interface to one serialized service, and clients use that service's
bounded, separately authorized interface. The device does not establish
system/user-volume separation or authenticate a caller's block number.

An invalid bus access raises the existing load/store access fault for its kind,
with no device-state or medium change and no successful data response. A CHERI or
PMA fault or architectural alignment refusal may occur earlier and takes
precedence. Fetch refusal is already owned
by the non-executable device PMA. A malformed request at the RTL slave boundary
returns an error response; the core adapter maps it to the architectural fault.

## Register layout

Offsets are relative to `base`; register values and data-window doublewords use
little-endian byte order. `RO`, `WO` and `RW` describe direction; a forbidden
direction faults. Every offset outside the generated layout faults.
[Modeled MMIO declarations](device-registers.json)

<!-- block-register-layout:start -->
| Offset | Name | Access |
| --- | --- | --- |
| `0x00` | `VERSION` | RO |
| `0x08` | `BLOCK_BYTES` | RO |
| `0x10` | `BLOCK_COUNT` | RO |
| `0x18` | `STATUS` | RO |
| `0x20` | `RESULT` | RO |
| `0x28` | `BLOCK` | RW |
| `0x30` | `COMMAND` | WO |
| `0x38` | `ACK` | WO |
| `0x100 + 8*i`, `0 <= i < B/8` | `DATA[i]` | RW |
<!-- block-register-layout:end -->

The registers have the following values and effects.

- `VERSION` returns `1`, identifying this ABI. `BLOCK_BYTES` returns `B`
  and `BLOCK_COUNT` returns `N`.
- `STATUS` returns `0=IDLE`, `1=BUSY`, `2=DONE` or `3=ERROR`, with all
  other bits zero.
- `RESULT` returns `0=OK`, `1=BAD_COMMAND`, `2=RANGE`, `3=INCOMPLETE`
  or `4=IO`, with all other bits zero. It is meaningful as an error code
  only in `ERROR`.
- `BLOCK` holds an unsigned logical block number and is writable only in
  `IDLE`. Any 64-bit value may be staged. Command acceptance checks the range.
- `COMMAND` accepts `1=READ`, `2=WRITE` or `3=FLUSH` in `IDLE`. The
  remaining encodings produce `BAD_COMMAND`.
- An `ACK` of exactly `1` retires `DONE` or `ERROR` to `IDLE`. All other
  values or states fault.
- `DATA[i]` is a staging doubleword. It is writable only in `IDLE` and
  readable only in `DONE` following a successful `READ`.

State holds `B` staging bytes and a written-doubleword bitmap, the staged block
number, and at most one pending command with its latched block, data and remaining
steps. `STATUS` and `RESULT` loads have no effect. Geometry registers and `BLOCK`
remain readable in every state; `BLOCK` shows the staged number and does not change
while a command is active. There is no read-to-clear bit, command queue or hidden
retry. Writes to `BLOCK` clear staging and its bitmap even when the value is
unchanged, making selection of a block a new preparation boundary.

## Command, completion and error transitions

At reset and after `ACK`, state is `IDLE`, `RESULT=OK`, `BLOCK=0`, staging is zero,
the bitmap is empty, and there is no pending command. Zeroing is observable only
through a subsequent authorized read transaction: an `IDLE` data-window load
faults. Rewriting a staging doubleword replaces it and marks that word written.

A `COMMAND` store in `IDLE` consumes that preparation. Validation precedence is
unknown opcode, then block range for `READ` or `WRITE`, then complete staging for
`WRITE`. The selected validation failure retires the MMIO store successfully and
publishes `ERROR` with the corresponding result, clears staging and its bitmap,
and changes no persistent byte. `FLUSH` ignores `BLOCK` and staging. There is no
partial command acceptance on a validation failure.

A valid command latches its inputs, sets `BUSY` and `RESULT=OK`, clears the
CPU-facing staging buffer and its bitmap, and schedules one backend operation.
`WRITE` retains its latched private payload. A control or data write while busy
faults without replacing the pending request. The command remains busy for its
composition-declared number of device steps. A device step is an external model
progress event, independent of status loads; the executor must deliver these
events even when software does not poll. The harness records their order relative
to bus accesses and reset. These steps are functional sequencing inputs, not a
measured NAND latency or an admitted WCET.

A nonfinal progress event only decrements the pending step count and never
changes the persistent medium. Each trace orders media-fault events, progress
events and bus accesses explicitly; only the reset/final-step tie below has a
priority rule. A normal final `READ` samples the medium then, and a normal final
`WRITE` replaces the selected block then, even if a separate earlier media-fault
event changed it while the command was busy.

At the final step, exactly one terminal outcome occurs:

| Command | `DONE`, `RESULT=OK` | `ERROR`, `RESULT=IO` |
| --- | --- | --- |
| `READ` | Snapshot the selected persistent block into staging and allow repeated data reads, with no medium mutation. | Clear staging; no data read succeeds and no medium byte changes. |
| `WRITE` | The latched bytes are durable at the selected block before `DONE` is observable. Other blocks are unchanged. Data-window reads remain forbidden. | The selected block may contain a torn combination of old and new bits as defined below. Other blocks are unchanged absent a separately recorded media fault. No success is reported. |
| `FLUSH` | Complete a durability barrier over preceding successful writes. This contract is write-through, so there is no acknowledged volatile write backlog. | Report the backend's barrier failure. Do not convert the failure into success or undo a preceding successful write. |

A terminal outcome remains latched until `ACK` or reset. Repeated reads never
re-execute a command. A new command while `DONE` or `ERROR` faults. Invalid `ACK`
faults without clearing a completion. No completion cookie is needed for the
single-outstanding protocol; reset must cancel the backend association so an old
response cannot be mistaken for a later command.

## Persistence, faults and reset

Successful command completion is a device result, not an L0 commit record or a
`Fresh`-region acknowledgement: R-10-013c reserves that acknowledgement until the
freshness epoch is sealed. A
write-through success makes the durable boundary explicit before
the storage lowering relies on it. The host adapter cannot equate a buffered host
write with that boundary: its success path must establish persistence in the
backing image used for restart, and an adapter that cannot do so reports `IO`.
The harness's modeled crash is an explicit input event; killing a host process
without that event is not evidence of the model's crash transition.

Reset and power loss use the same conservative volatile-state transition here.
They clear every control/staging/pending field, invalidate the old backend
response, and preserve the persistent medium except for a write in flight. A
pending write may leave any bitwise mixture of its previous block `old` and
latched block `new`: for a harness-supplied mask `m` of `8*B` bits, the resulting
block is `(old & ~m) | (new & m)`. Both endpoints and non-prefix tears are allowed;
no sector, word or multi-block atomicity is assumed. A reset during `READ` or
`FLUSH` changes no medium byte. A reset after a successful write preserves its
bytes even if software never read `STATUS` or never acknowledged the completion.

For both reset tears and `WRITE` errors, `old` is the selected block's persistent
value immediately before that event, after any earlier explicitly ordered media
fault, rather than a snapshot from command submission. `new` remains the payload
latched at submission. Thus an earlier media fault and a later tear have a single
specified composition for a given trace and mask; no unrecorded background write
can alter that result.

Reset wins over a final-step event at the same harness boundary: that operation
is in flight and may tear; a final step ordered earlier has already completed.
There is no completion after reset for the canceled command, including a delayed
host callback. The adapter must quiesce or fence off the canceled operation's
medium writes before accepting a new command; suppressing its status callback
alone does not establish this boundary. A fresh run opens the resulting
persistent image and begins with
reset volatile state. Startup must not recreate the original fixture over it.

The mask rule is a declared fault class, not an exhaustive NAND failure model.
Separate harness events can replace bytes at a named block, return another
block's intact bytes on `READ`, or fail a backend command. They are explicit
inputs recorded with the command and event boundary, not guest-writable fault
registers. A fault-free `READ` returns the addressed bytes; a misplaced-read event
can return intact wrong bytes with `DONE`, because the integrity layer must detect
that condition itself. This prevents a friendly device oracle from hiding the
R-10-021 obligation. No corruption event is silently interpreted as a trusted
root update, authenticated read or erased key.

The device does not parse a journal, recognize `rec_closes`, choose a root, skip a
torn record, stop at one, replay a transaction or clear durable regions. Feed the
same crashed image to either recovery parameter in `JournalIndex.v`: the device
answer is identical. Which recovered store is accepted still belongs to the
independent recovery-policy decision and the subsequent crash-refinement proof.
Storage integration owns the separately reviewed bytes-to-`Rec` decoder and
verification bridge for that experiment, including the representation of a
transaction's closing record. The statement artifact's `rec_landed` length check
alone cannot interpret arbitrary non-prefix bit tears or authenticate serialized
records. I-recovery needs the actual decoder over the device-produced bytes; a
harness that invents record validity flags in place of decoding those bytes does
not take that case. Authoring this bridge must leave the open record-verification
and commit-representation decisions explicit until their owners settle them.

## Decisive acceptance cases

These are acceptance predicates for the Sail device and wrapper. The local
Sail tests described below exercise parts of them; the table is not a record
that the complete acceptance cases pass. The harness derives addresses and iteration bounds from a valid
fixture with `N >= 2`; a generated payload family collectively distinguishes each
byte location and bit across the selected blocks. This is a family of patterns,
not a claim that one byte can uniquely name every location. It compares
full medium and volatile state where a case says unchanged. Every architectural
case emits its observed verdict through the existing HTIF test path, while the
harness records injected events and the before/after image identity. A host-only
reference exercise establishes harness behavior and cannot close device execution.

| Case | Stimulus | Required observation |
| --- | --- | --- |
| P-init | Start with exact backing; read geometry and status. | Supplied `B`, `N`; `IDLE/OK`; no implicit write to backing. |
| P-read | Select block, submit `READ`, issue fewer than `read_steps` progress events, then the final event. | `BUSY` before the final event; exactly one `DONE`; full selected payload, repeatably readable, with tag clear. |
| P-write | Select the last valid block; fill every staging word in shuffled order, replacing one; submit `WRITE` and complete. | Latest staged bytes at that block; adjacent blocks unchanged; success durable before status observation. |
| P-ack | Acknowledge a terminal result; repeat a new command. | Clean preparation; no old bitmap, payload or completion reused. |
| P-flush | Successful write, acknowledge, set an out-of-range `BLOCK`, submit `FLUSH`, then restart. | Flush ignores block argument; write survives; no additional data operation occurs. |
| P-progress | Submit with no status polling; supply all declared device steps. | Completion occurs; polling frequency does not drive progress. |
| N-start | Missing, short or oversized backing; zero/overflowing geometry; insufficient fixed model backing. | Startup refusal before any guest instruction or implicit backing mutation. |
| N-access | Each invalid direction, reserved offset, width and alignment; overlapping aperture ends and overflowing address arithmetic. | Fault or earlier architectural refusal; no device or RAM mutation, no truncated access. Entirely outside addresses are excluded from this case. |
| N-kind | Fetch, atomic and split requests at valid register/data offsets. | Refusal before any constituent device side effect. |
| N-authority | Untagged, insufficiently bounded or wrong-permission capability at an otherwise valid access. | Architectural capability refusal before device state changes. Mere knowledge of `base` or a block number grants nothing. |
| N-command | Unknown opcode; `READ`/`WRITE` with `BLOCK=N` or the largest unsigned value; `WRITE` missing one staging word. Combine errors to exercise precedence. | Latched `BAD_COMMAND`, `RANGE` or `INCOMPLETE` respectively; bus store succeeds; no backend request or medium mutation. |
| N-staging | Prepare data, rewrite `BLOCK`, then submit `WRITE` without refilling. | `INCOMPLETE`; no earlier preparation leaks across selection. |
| N-state | Write command, block or data while busy; command at terminal state; data load outside successful-read `DONE`; invalid `ACK`. | Bus fault; original command/result and full medium unchanged. |
| N-io-read | Inject read failure after a previous successful read and acknowledgement. | `ERROR/IO`; data load faults, including at offsets that held the previous payload. |
| N-io-write | Inject write failure with zero, full and non-prefix tear masks. | `ERROR/IO` even for a full mask; selected bits match the mask and other blocks remain unchanged. |
| N-io-flush | Inject barrier failure after an acknowledged successful write. | `ERROR/IO`; earlier durable bytes remain. |
| C-idle | Reset from `IDLE`, a validation error and each terminal result. | Clean volatile state; persistent image preserved. |
| C-inflight | Reset before command acceptance, after acceptance, at each progress boundary, and concurrent with the final event, for every command. | No pre-acceptance effect; pending write follows supplied tear mask; pending read/flush leaves medium unchanged; reset wins the tie; no terminal result survives. |
| C-durable | Reset after write completion but before status load and before `ACK`; reopen saved image. | Completed bytes survive with clean device state. |
| C-late | Complete a new post-reset command, then deliver the canceled command's delayed response. | New command and medium unchanged by the stale response. |
| I-corrupt | Corrupt an extent or return intact bytes from the wrong block in the composed storage image. | Device can return `DONE` and wrong bytes; the real system-integrity/AEAD path refuses before returning object bytes. Device-local success alone fails this case. |
| I-recovery | Run both exhibited recovery disciplines on the same device-produced crashed medium. | Identical device bytes; report the policy-dependent stores separately. No preferred store or M5.3 crash-half success is inferred. |

The M5.3 target predicate additionally owes the one-index-body link map, differing
cross-domain digests under the real crypto implementation, and execution with
M4.4's kernel interface. The table contributes the device and corruption cases;
it supplies none of those other producer artifacts. R1c-ii's wrapper evidence
compares accepted bus accesses, refusals, payloads, terminal results and reset
outcomes against the same fixture and input trace, with an explicit mapping from
model progress events to simulated cycles. It is differential testing, not RTL
refinement evidence or a physical latency qualification.

## Review and implementation handoff

The device review accepts the PIO abstraction, write-through durable success,
complete-access refusal and reset race ordering together, with simulation-only
use at the RTL boundary. The existing
[provenance record](../rtl/synthesis-provenance.md) says the selected upstream has
no block-device implementation. Choosing an upstream or authored wrapper and its
license/provenance disposition remains R1c-ii's act.

The [Sail device](../model/model/sys/block_device.sail) supplies fixed backing,
volatile staging and a single pending request, with explicit progress,
corruption, misplaced-read and reset inputs. Its medium capacity is 8192 bytes
and its staging capacity is 4096 bytes; geometry outside either capacity is
refused. The emitted configuration schema requires explicit backing bytes and
startup validates their exact length before copying them. Startup copies the
fixture once; chip reset preserves the resulting medium. Executor clock ticks
supply fault-free progress events independently of polling. The explicit harness
boundary gives reset priority over a simultaneous step; ordinary chip reset
selects the permitted zero-mask tear endpoint. Association tokens reject a
canceled or earlier command's delayed event before any medium effect.

The [local Sail tests](../model/model/unit_tests/test_block_device.sail) execute
the memory dispatch and device transitions, including repeated reads, shuffled
staging, write-through model completion, acknowledgement, validation precedence,
width/kind/crossing refusals, explicit progress, read and flush errors, bit tears,
earlier corruption, reset priority and stale events. They compare the actual
modeled medium and inspect device state. They do not emit architectural case
verdicts through HTIF or establish the complete acceptance family above.

The [payload and reset campaigns](../model/test/unit_tests/README.md) execute
generated families over the admitted fixture, including whole-medium comparisons,
all declared progress boundaries and stale responses. The generated
[authority corpus](../corpus/block-authority.s) supplies the capability-refusal
subset through HTIF, with separate observations of staging and medium state.
Their [scoped predicates](../docs/implementation/contracts/block-device-prerequisites.md)
retain the limits of finite fixture evidence.

The Sail persistent register models durability within one process. The
[host image adapter](../model/c_emulator/blkdev_image.h) carries it across
process exit by binding that register to one host file. `--blkdev-image` opens
an existing image and `--blkdev-image-create` makes one from the configured
fixture where no file exists, writing it beside the path and linking it into
place. The image's header records `B` and `N`, followed by exactly `N * B`
medium bytes. A missing, short, long, wrong-geometry, malformed or locked image,
or creation over an existing file, is a startup refusal before any ELF loads;
neither the file nor the register changes. A bound run replaces the fixture copy
with the image's bytes before the first instruction and begins with reset
volatile state, so a restart never recreates the fixture over the image.
Bound images are refused in RVFI mode, which bypasses device dispatch, and in
GDB server mode, whose model reinitialization and termination do not implement
the bound-image lifecycle. The GDB combination is refused before opening or
creating either the image or its receipt.

The model calls `blkdev_host_persist` at each persistent change, being a
completed `WRITE`, a `WRITE` error's tear, a reset tear and a media fault, and
at each fault-free `READ` and `FLUSH` completion. The adapter writes the changed
bytes through to the image and completes a data sync before answering; a
`FLUSH` completion issues a data sync of its own. A false
answer completes the command with `IO`. The adapter retains that failure, so
every later command also completes with `IO`, and no `READ` returns bytes a
restart would not reopen. With no bound image the platform layer answers true
and the register is the whole medium. The adapter chooses no tear: the model
applies the recorded mask before asking. `--blkdev-receipt` writes one sequenced
JSON object per line for the open, model inputs, each persistence answer and the close, naming
the image file by SHA-256 at open and, when the run reaches its normal end, at
close; a run that exits early leaves no close record. Schema 2 records each model
input call before its transition: whole-access checks, loads and stores, progress
epochs and error/misplaced-read inputs, effective tear masks, reset and simultaneous
boundary flags, and corruption bytes. Initial image binding is named by the open
record. Architectural refusals before device dispatch remain in the commit trace.
A requested receipt that cannot record
the opening identity refuses startup. A later receipt-write failure makes the
persistence answer and later commands fail with `IO`; already durable bytes
remain durable, including a full-block write whose receipt then failed. Failure
to complete the final receipt makes normal emulator termination fail. The
[receipt harness](../model/test/unit_tests/block_receipt.cpp) exercises these
three boundaries and the reopened bytes. A host process that exits
between two answers leaves the image as the last answer left it; one killed
inside an answer can leave a mixture of the old and new bytes of the block
being persisted. That mixture lies within the declared tear class but has no
recorded mask, and killing a process remains no evidence of the model's crash
transition.

The [image harness](../model/test/unit_tests/block_image.cpp) runs the actual
generated model with this adapter, one forked process per phase, ending phases
that model an abrupt exit with `_exit`. It checks the image file and a fresh
reopen through the register and PIO `READ`s after creation, a `WRITE` and an
out-of-range `FLUSH`, a completion before status observation or `ACK`, staging
alone and a pending write at every nonfinal boundary, reset tears with zero,
full and non-prefix masks at each block, a media fault before a tear, a `WRITE`
error's tear, a media fault alone and a host write that the image cannot hold.
It also checks each startup refusal and the emulator's own options. Its
inverted expectations fail at the reopened-medium comparison, including a
reopen that keeps the fixture copy instead of loading the image.

The [architectural persistence campaign](../tools/vos/block_persistence.py)
checks C-durable and P-flush with separate writer and reader emulator processes.
It compares the complete reopened medium, binds the writer's final image identity
to the reader's initial identity, and validates the input-event sequence. The
C-durable writer observes no status and sends no acknowledgment after its write;
the P-flush writer flushes with an out-of-range selected block. Wrong-byte and
fixture-reload readers must report their exact HTIF refusal. The full
`model corpus` command includes this campaign; `--persistence-only` selects it
for focused debugging. These finite device cases do not establish storage
authentication or recovery.
[StorageBridge.v](../proofs/StorageBridge.v) specifies a bytes-to-record decoder
for the selected recovery policy, authenticated through AesGcm.v's functional
reference, with its layout, commit-representation and nonce decisions left
explicit. Its separate review, the executable authentication and crypto path,
the recovery-policy implementation, the kernel join and the full M5.3 target
predicate remain their owners' work.

The bridge's checked writer and decoder enforce fitting geometry, exact medium
length and octet ranges. Its nonce encoding is injective within the admitted
generation range; generation reservation refuses exhaustion without wrapping.
Recovery checks the checkpoint's generation, journal and layout and preserves
its exact ordered acknowledged transaction prefix. The
[recovery-policy owner](../docs/implementation/storage-recovery-policy.md) retains
the independent checkpoint verifier, durable key-wide reservation and publication
ordering, full node-image format and executable crash/reopen campaign as joins
before device traces can be accepted through this bounded specification.

The integrator records partial M5.3 progress and remaining findings in the shared
checklist; this document grants no completed-item status, proof tier or
recovery-policy ruling.
