# VerifiedOS

VerifiedOS is developing an in-order CHERI-RISC-V SoC and a seL4-inspired multikernel. Its planned proof chain connects the specification, source, machine code, Sail ISA model and RTL. Security takes priority over performance and compatibility. [Implementation status](PLAN.md#current-summary)

The first release targets a general-purpose laptop and defers the browser, handset and server ensemble. The design favors open standards where they preserve its guarantees. The compatibility plan proposes OpenCL, SPIR-V and HIP and assesses Vulkan and Vulkan SC frontends. [Laptop requirements](docs/spec.md#r-18-004a) · [Release scope](docs/spec.md#r-18-004) · [Open standards policy](docs/spec.md#r-04-001a) · [Compute and graphics compatibility](docs/implementation/compute-compatibility.md)

[Design highlights](#design-highlights) · [Bug-class inventory](#bug-classes-removed-by-construction) · [Specification](#specification) · [Project plan](PLAN.md) · [License](#license)

## ✨ Design highlights <a id="design-highlights"></a>

### Bespoke seL4-inspired multikernel

Each core runs a minimal capability kernel with seL4-style endpoints and a static CHERI object graph. The design targets non-interference. Services run in confined compartments. [Kernel design](docs/spec.md#r-07-001)

### Deterministic where a guarantee needs it, elastic where the desktop does

The fixed tier reserves time and memory for trusted services and deadlines. Desktop apps launch, close and share resources within their elastic domain's budget. [Fixed tier](docs/spec.md#r-07-037f) · [Elastic domains](docs/spec.md#r-07-037e)

### Fixed-latency on-die memory with end-to-end ECC

On-die SRAM and denser gain cells provide two fixed-latency classes with CHERI tags, ECC and revocation checks. Bulk capacity depends on part qualification. [Memory placement and timing](docs/hardware/isa-profile.md#7-microarchitectural-mandates-carried-by-the-profile)

### One die is one machine, and a server is several

Each die is a complete machine. The later server ensemble links machines with separate memory and trust roots by scheduled, authenticated messages. [Machine boundary](docs/spec.md#r-15-162) · [Ensemble limits and qualification](docs/spec.md#r-02-003a)

### CHERI in place of the usual protection hardware

CPU and DMA accesses use physical addresses and hardware-checked CHERI bounds and permissions. [ISA exclusions](docs/hardware/isa-profile.md#6-exclusions)

### Temporal safety and definite initialization

At admission, CHERI-TAL checks lifetimes and definite initialization in native binaries. At runtime, revocation invalidates stale authority before reuse, and zeroization erases prior-tenant data. [Admission](docs/spec.md#r-05-029) · [Revocation and reclamation](docs/spec.md#r-08-004)

### No speculative or out-of-order execution

Cores issue in order. Static branch prediction may fetch from the wrong path. Execution waits for the branch to resolve. [Audited speculative and history-dependent structures](docs/hardware/absence-contract.md)

### No simultaneous multithreading (SMT)

Each core has one hardware thread. [Thread-context audit](docs/hardware/absence-contract.md#3-the-register)

### Scalar, vector and matrix cores

Scalar, vector and matrix cores share a capability model and expose class-specific instructions. They run graphics, optional software inference and device control. Optional immutable inference hardware requires separate qualification. [Core classes](docs/hardware/isa-profile.md#8-core-classes) · [Inference module](docs/spec.md#r-04-010b)

### On-die OpenTitan-class root of trust

A scalar CHERI core handles measured boot, key custody and attestation. [Root of trust](docs/spec.md#r-09-001)

### Holder-controlled generation signing

The device holder controls which public keys can authorize a system generation, including whether to keep the vendor's generation key. The boot ROM verifies the root-of-trust runtime under a separate lifecycle-specific root. The runtime uses that same root to verify the machine-mode firmware. [Generation signing roots](docs/spec.md#r-09-036a) · [Boot signature bindings](docs/implementation/contracts/boot-handoff.md#5-measurement-and-the-operations-the-boot-image-calls)

### The device builds its own software

The resident toolchain builds and proves software locally. Native builds execute in successor generations. A precomposed host validates and interprets Wasm bundles in the current session. [Resident toolchain](docs/spec.md#r-13-027) · [Application admission](docs/spec.md#r-02-008)

### Memory planned before boot, with elastic pools for the desktop

Composition assigns fixed-tier memory and reserves desktop pools. Apps allocate from their domain's pool for their memory class and island. An app declared isolated, such as a credential manager, gets its own domain, label and pools. [Pool placement](docs/spec.md#r-08-047a) · [Allocation and reuse](docs/spec.md#r-08-047b) · [Isolated apps](docs/spec.md#r-14-011c)

## 🧱 Bug-class inventory <a id="bug-classes-removed-by-construction"></a>

The inventory describes the intended release design. The mode labels identify how the design addresses each risk. Native guarantees apply to admitted native apps and interpreter hosts. The Wasm engine must confine a guest to its arena and declared interfaces. Object lifetimes and bounds within the guest's linear memory follow the guest semantics. [Implementation status](PLAN.md#current-summary) · [Wasm guest guarantees](docs/spec.md#r-14-013a)

[RISC-V and microarchitecture](#risc-v-and-microarchitectural-omissions) · [CHERI bounds](#cheri-capability-tags-bounds-and-monotonicity) · [Compartments and lifetime](#cheriot-lineage-compartments-sentries-and-lifetime) · [Time partitioning](#static-time-partitioning) · [Write-before-read](#mon-chéri-property-re-homed-without-a-second-tag-plane) · [Binary admission](#cheri-tal-and-binary-admission) · [OS and supply chain](#verified-os-io-storage-and-supply-chain-construction) · [Detected faults](#faults-the-machine-detects-rather-than-prevents) · [Transferred obligations](#obligations-discharged-elsewhere) · [Proof artifacts](#the-proof-artifacts-themselves) · [Limits](#what-this-inventory-does-not-claim)

- 🕳️ **Absent** · Design omits the enabling mechanism.
- 🛡️ **Enforced** · Runtime protection, such as CHERI access checks or authenticated reads.
- ✋ **Rejected** · An admission or release gate refuses the artifact.
- ✅ **Proved** · Release requires a machine-checked theorem. [Proof-artifact gates](#the-proof-artifacts-themselves) · [Theorem inventory](docs/assurance/crown-jewels.md)
- 🔔 **Detected** · Covered faults trigger correction or fail-stop.
- 🤝 **Transferred** · The named party owns the obligation.
- 🚩 **Residual** · The obligation remains open. [Residual risks](docs/spec.md#17-residual-risks-the-honest-ceiling)

### RISC-V and microarchitectural omissions

| Potential bug or attack class | Construction | Mode |
| --- | --- | --- |
| Transient-execution attacks driven by speculative instructions | The in-order design permits static wrong-path fetch and excludes speculative execution, reorder buffers and reservation stations | **🕳️&nbsp;Absent** |
| Cross-thread SMT leakage and sibling-thread state corruption | Each core has one hardware thread and one thread context | **🕳️&nbsp;Absent** |
| Poisoning or aliasing of any dynamic predictor state | Static prediction omits BHT/PHT, BTB and RAS state | **🕳️&nbsp;Absent** |
| Cache timing and cache-eviction side channels | The two memory classes have no cache hits, misses or evictions. Composition fixes each address's memory class | **🕳️&nbsp;Absent** |
| Cache-coherence protocol and stale-cache bugs | The cacheless design eliminates coherence protocols and stale cache lines | **🕳️&nbsp;Absent** |
| Address-translation and paging bugs | The ISA implements physical addressing and omits virtual memory, MMUs, page tables, TLBs, walk caches and shootdowns | **🕳️&nbsp;Absent** |
| Privilege-ring confusion and S/U transition bugs | Machine mode alone is implemented. Privileged operations require an unforgeable CHERI permission on PCC | **🕳️&nbsp;Absent**<br>**🛡️&nbsp;Enforced** |
| Configuration gaps and inconsistent views across parallel protection hardware | CHERI governs CPU and DMA access. PMP, IOMMU and IOPMP are absent | **🕳️&nbsp;Absent** |
| LR/SC livelock and spurious-failure retry loops | The ISA excludes `Zalrsc`, and admission rejects its retry loops | **🕳️&nbsp;Absent**<br>**✋&nbsp;Rejected** |
| Compare-and-swap retries and ABA | The ISA excludes `Zacas` compare-and-swap | **🕳️&nbsp;Absent** |
| Self-modifying-code and instruction-stream synchronization bugs | Runtime excludes executable writes, writable executable memory, writable-to-executable promotion and `fence.i`. Same-session Wasm runs as interpreted data | **🕳️&nbsp;Absent** |
| DRAM read-disturbance bit flips on the fast class | SRAM latches lack the capacitors and refresh cycles involved in Rowhammer and RowPress. The table below covers weaker SRAM disturb modes | **🕳️&nbsp;Absent** |
| Read-disturbance on the bulk class | Qualification measures capacitorless gain-cell disturb. Cell margin, ECC and fixed refresh cover measured faults without access-reactive counters. Uncorrectable faults stop the machine | **🔔&nbsp;Detected**<br>**🚩&nbsp;Residual** |
| Access-dependent refresh timing from activation counters, alerts or back-off | First-class SRAM needs no refresh. Bulk gain cells refresh in slots fixed at composition. Supply-current leakage during bulk refresh remains a [physical residual](docs/spec.md#r-17-058e) | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| Memory-bus probing and DIMM or module interposition | On-die memory omits external buses, modules and die-to-die memory links. Ensemble links carry scheduled frames between complete machines and exclude loads and stores | **🕳️&nbsp;Absent** |
| Cold-boot remanence | Both memory classes and key storage need construction-specific power-loss qualification. Completed zeroization and authority discharge do not establish erasure after abrupt loss; the [physical residuals](docs/spec.md#r-17-058) remain explicit | **🚩&nbsp;Residual** |
| History-dependent prefetch channels | Prefetchers are absent | **🕳️&nbsp;Absent** |
| Reactive DVFS and power-control channels | Composition fixes each partition's operating point. Switches select its assigned clock-divider ratio and rail set-point without consulting workload or temperature | **🕳️&nbsp;Absent** |
| Interconnect and quality-of-service contention channels | The design requires a static time-division fabric schedule with no best-effort arbitration. The isolation model and proof remain open | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| Contention between high-assurance memory islands | A high-assurance island hosts one domain and occupies a whole SRAM macro or tier. Each island has its own path, arbiter and revocation array. The isolation proof remains open | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| Contention between low-sensitivity islands sharing an SRAM macro, or domains sharing an island | Static arbitration assigns island slots and core sub-slots. Islands on the same macro share periphery, power delivery and thermal mass. Domains within an island also share bank ports and the atomic stage | **🚩&nbsp;Residual** |
| Operand-dependent latency on operations admitted for secrets | The ISA requires fixed latency for covered operations, including integer divide, vector floating-point on subnormals, and atomics. Misaligned accesses trap before a split access can occur | **🛡️&nbsp;Enforced** |
| Variable-latency `vfdiv` or `vfsqrt` on a secret operand | If an implementation leaves either instruction variable-latency, admission requires a flow proof that it receives no secret operand. [Vector floating-point timing](docs/spec.md#r-15-082) | **✋&nbsp;Rejected** |
| Secret-dependent address timing across SRAM banks | The flow discipline rejects a secret-labeled address, scalar or vector element, in admitted secret-typed code, and the non-work-conserving schedule confines the term to the issuing partition's own slot; no constant-time claim is made outside that code | **✋&nbsp;Rejected** |

The timing rows cover architectural timing. The crypto core's masked datapath addresses power and near-field electromagnetic leakage under a separate probing model; its limits appear in [CHERI-TAL and binary admission](#cheri-tal-and-binary-admission).

The [microarchitectural absence contract](docs/hardware/absence-contract.md) lists structures the audit must not find. The [frozen ISA profile](docs/hardware/isa-profile.md) defines the architecture.

### CHERI capability tags, bounds, and monotonicity

| Potential bug or attack class | Construction | Mode |
| --- | --- | --- |
| Buffer overflows and out-of-bounds access, down to sub-object fields | Tagged capabilities enforce pointer bounds. Fixed-tier placement and composition-fixed desktop size classes allow exact narrowing. Installation rejects rounded bounds | **🛡️&nbsp;Enforced**<br>**✋&nbsp;Rejected** |
| Pointer and device-address forgery | Authority derives from an existing capability. Integers and raw bits cannot forge a tagged capability | **🛡️&nbsp;Enforced** |
| Pointer-provenance violations | Hardware preserves the validity tag only through authorized capability operations. The tag attests validity without encoding the derivation history | **🛡️&nbsp;Enforced** |
| Permission escalation and confused derivation | Derivation can only narrow bounds and permissions | **🛡️&nbsp;Enforced** |
| Corruption reaching across any isolation boundary | Access to objects, compartments and kernel partitions requires bounded capabilities rooted in the static distribution | **🛡️&nbsp;Enforced** |
| Unsafe-language or compiler-emitted code bypassing spatial checks | Hardware checks machine accesses from every source language | **🛡️&nbsp;Enforced** |
| DMA bypassing spatial or revocation checks | Device transfers carry explicit capability operands checked like CPU accesses. Each fabric grant rechecks the live window against the revocation bitmap. The fabric proof remains open | **🛡️&nbsp;Enforced**<br>**🚩&nbsp;Residual** |
| Writable-code injection and executable-data promotion | The capability encoding makes store and execute mutually exclusive. Only the measured-boot loader writes executable memory in either class, before releasing any core. Runtime writes target permanently nonexecutable regions | **🕳️&nbsp;Absent**<br>**🛡️&nbsp;Enforced**<br>**✅&nbsp;Proved** |
| Corrupted pointers accidentally becoming live authority | A modified capability loses its validity tag or fails its bounds and permission checks | **🛡️&nbsp;Enforced** |

### CHERIoT-lineage compartments, sentries, and lifetime

| Potential bug or attack class | Construction | Mode |
| --- | --- | --- |
| Ambient authority and authority acquired by name | Compartments name only manifest capabilities. The design omits a global namespace and ambient device access | **🕳️&nbsp;Absent**<br>**🛡️&nbsp;Enforced** |
| `setuid`-style privilege escalation | There is no uid/gid identity to assume and no `fork()` to inherit it through; authority is only what the manifest delegates | **🕳️&nbsp;Absent** |
| Path traversal and `../` escape | A path is only an app-local alias for a manifest capability; no runtime `mount`/`bind`, global directory, or path-based capability lookup can reach outside the manifest | **🕳️&nbsp;Absent** |
| TOCTOU races through filename and link re-resolution | A capability identifies its object directly. Without symlinks, use requires no name resolution | **🕳️&nbsp;Absent** |
| Shell injection and `system()`-style string-to-process execution | Command requests ask the service manager to start a compartment with delegated capabilities. The platform omits text shells, `fork()`/`exec()` and `PATH` lookup | **🕳️&nbsp;Absent** |
| Environment-variable injection | No environment block exists to inherit or poison | **🕳️&nbsp;Absent** |
| Argument injection between composed commands | The command interpreter pipes typed values between typed-signature commands, never byte streams for each stage to reparse | **🕳️&nbsp;Absent** |
| Dispatch hijack, handler registration to content sniffing | Composition fixes and signs the finite handler/translator graph, ruling out runtime registration and rerouting | **🕳️&nbsp;Absent** |
| Malicious or compromised dependencies corrupting their caller or reaching unrelated resources | Attacker-facing and over-authorized libraries are separate least-authority compartments in the static graph | **🛡️&nbsp;Enforced**<br>**✅&nbsp;Proved** |
| Escape from an embedded script engine into its host | The Wasm interpreter must prove soundness and confinement against pinned semantics. Adversarial guests can affect hosts and peers only through declared imports and exports. App-supplied engines retain this obligation | **✅&nbsp;Proved**<br>**🤝&nbsp;Transferred** |
| Forged entry points and calls into the middle of a component | Sealed forward-edge sentries constrain entry to declared sites | **🛡️&nbsp;Enforced** |
| Forged or replayed return addresses | Sealed backward-edge sentries constrain return sites | **🛡️&nbsp;Enforced** |
| Unprivileged code accessing system registers or switch machinery | Access-system-register authority is a permission on PCC, held only by the kernel | **🛡️&nbsp;Enforced** |
| Stale capabilities surviving object reuse | Linear lifetime typing, revocation epochs, a budgeted sweep, quarantine and per-load checks against the loading island's revocation array remove stale authority before reuse. The next grant for the window invalidates device copies. Desktop chunks wait for the same sweep | **🛡️&nbsp;Enforced**<br>**✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Heap-allocator corruption, double allocation, and cross-app heap grooming on the desktop | The verified pool service provides disjoint, exactly bounded chunks, zeroed before handoff and swept for revocation before reuse. CHERI confines an app's heap damage to its own chunks. Pool capabilities cannot leave the domain | **✅&nbsp;Proved**<br>**🛡️&nbsp;Enforced** |
| Runtime creation of unreviewed protection domains or authority edges | Compartments, imports, exports, shared windows, and schedule slots are fixed and checked at composition or package admission; launching a desktop app activates a context the composition already placed | **🕳️&nbsp;Absent**<br>**✋&nbsp;Rejected** |
| Kernel memory exhaustion and allocation-failure paths | Composition places every kernel object. The kernel omits post-boot allocation and its primitive | **🕳️&nbsp;Absent** |
| Out-of-memory kills and cross-compartment memory pressure | Fixed-tier compartments exhaust only their own allotments; there is no shared kernel heap or reclaim policy. Desktop pool exhaustion follows a declared sequence within its domain, hibernating background apps and preserving the focused app. No global reserve, victim scan or kill daemon exists. Pressure between apps in one domain remains a residual | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| Permission-dialog spoofing and confused consent delegation | Only the trusted powerbox narrows and grants device authority. A root-of-trust latch lights the hardware indicator and reserves prompt rendering and touch for the trusted-path agent. Apps and the compositor cannot draw, overlay or authorize it | **🛡️&nbsp;Enforced**<br>**✅&nbsp;Proved** |
| A declassification grant wider than the object it named | The non-interference theorem models powerbox grants as delimited releases bounded by CHERI to the object named in consent. The user owns object selection | **✅&nbsp;Proved**<br>**🛡️&nbsp;Enforced** |
| A declassification an attacker can drive | For every compromised-component strategy, the decision to release, released data and recipient depend only on unforgeable consent and verified powerbox logic | **✅&nbsp;Proved** |
| An inter-level edge that outlives the act that created it | First-class revocation bounds the grant's lifetime. An overlong edge violates revocation | **✅&nbsp;Proved**<br>**🛡️&nbsp;Enforced** |

### Static time partitioning

A compartment receives a fixed-table slot or whole core at composition; no runtime action can enlarge that share. This bounds interference, not availability under fault, a separately recorded residual. Each desktop elastic domain is one such tenant: inside one, apps share its slots by a proved proportional share rather than by fixed slots, and the rows below say where that changes the claim.

| Potential bug or attack class | Construction | Mode |
| --- | --- | --- |
| CPU starvation and scheduling denial of service by a hostile or runaway compartment | Each core runs a table-driven cyclic executive of fixed, time-triggered slots: no priorities, no run queue, and no runtime decision over the table. Inside a desktop elastic domain a runaway app receives only its proved proportional share and cannot touch another tenant's slot | **🕳️&nbsp;Absent**<br>**✅&nbsp;Proved** |
| Priority inversion and priority-inheritance chains | There are no priorities to invert, so no inheritance chain can form; the desktop's dispatch uses weights and virtual deadlines rather than priorities, and no call blocks | **🕳️&nbsp;Absent** |
| Kernel lock contention | There is no shared mutable kernel data, no kernel locks, and no kernel threads; the kernel runs on the caller's budget | **🕳️&nbsp;Absent** |
| Interrupt storms and interrupt-driven preemption of an unrelated partition | Interrupt arrival is latched pending state read by ordinary loads in the owner's own slot; the slot-boundary timer is the machine's only asynchronous trap | **🕳️&nbsp;Absent** |
| Termination and progress channels between partitions | The frame is non-work-conserving across labels: a partition that idles, diverges, or faults burns its slot without moving any boundary, so peers observe the schedule, never its progress. A compartment can read its own slot width, and apps sharing a desktop elastic domain share a label and can observe one another's activity through their own timing and the pool; both are recorded residuals. An app [declared isolated](docs/spec.md#r-14-011c) runs in a domain and label of its own, outside the others' view | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| A desktop app's time or memory spilling into the fixed tier or another tenant | Each elastic domain's envelope of slots, cores and pool is fixed at composition; no app's runtime choice moves another tenant's slot or byte, the boundary timer never cuts an app mid-reaction, and no capability derived from the pool can leave the domain | **🕳️&nbsp;Absent**<br>**🛡️&nbsp;Enforced** |
| Slot overruns spilling into another partition's time | Admission proves via interval arithmetic that slot budgets fit the major frame. Overrun restarts the offender | **🕳️&nbsp;Absent**<br>**✅&nbsp;Proved** |
| Forced revocation sweeps spilling into another partition's time | Grant churn sweeps only the granter's footprint, within fixed slots that cannot grow | **🕳️&nbsp;Absent**<br>**✅&nbsp;Proved** |
| Cross-machine back-pressure, flow-control stalls, and contention over an ensemble link | The link's slot tables are an output of the admission artifact beside the fabric schedule: non-work-conserving, no arbitration, no retry, no flow control, so a peer can fill its own slots and never move this machine's frame; the unauthored isolation-model residual applies | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |

### Mon CHÉRI property, re-homed without a second tag plane

CHERI-TAL implements Mon CHÉRI's **write-before-read** guarantee statically, without a runtime metadata plane. Eager zeroization prevents prior-tenant disclosure.

| Potential bug class | Construction | Mode |
| --- | --- | --- |
| Reads of any uninitialized location, representation padding included | A load type-checks only where the slot's initialization attribute is set on every incoming control-flow path | **✋&nbsp;Rejected** |
| Disclosure of a prior tenant's data through unwritten memory | Allocation eagerly zeroizes the slot before it enters its new live range | **🕳️&nbsp;Absent** |
| Treating device-filled memory as initialized before DMA completion | The verified HAL consumes exclusive CPU ownership and returns initialized ownership only on completion | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Partial or ambiguous initialization across an IPC boundary | Typed IDL messages and copy-once parsers write fixed destinations whole and carry initialization state explicitly | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |

### CHERI-TAL and binary admission

| Potential bug class | Construction | Mode |
| --- | --- | --- |
| Use-after-free and dangling pointers | Linear lifetime typing tracks each allocation through the binary and rules out dereferencing freed allocations | **✋&nbsp;Rejected** |
| Double use or double free of linear authority | Linear and affine capabilities deny duplication, so an authority cannot be spent twice | **✋&nbsp;Rejected** |
| Data races across threads, compartments, or devices | Live writable authority excludes every overlapping alias; shared synchronization cells must have explicit atomic types | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Type confusion and ABI mismatch | Type and ABI conformance are checked on the final binary | **✋&nbsp;Rejected** |
| Malformed control flow and calls to undeclared callees | Both halves of CFI and the manifest callee set are checked on the final binary | **✋&nbsp;Rejected** |
| Implicit integer wrap | Modular and saturating arithmetic require explicit operations. The ISA omits arithmetic exceptions and unwinding | **✋&nbsp;Rejected** |
| Overflow or underflow over static bounds | Arithmetic rules carry range conditions. The device checks closed numerals directly and reads runtime-dependent bounds as declared premises discharged by release-time proofs | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Overflow in code admitted at Tier 2 | Tier 2 leaves overflow as a residual. Incorrect in-range results remain a functional-correctness obligation at every tier | **🚩&nbsp;Residual** |
| Silently dropped security-bearing verdicts | Relevance typing requires binaries to examine integrity, freshness, admission and transaction verdicts | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| A wrong response to an examined verdict | Handling an examined failure correctly remains a functional-correctness obligation | **🚩&nbsp;Residual** |
| Ambient mutable state escaping the authority graph | The image is inspected for hidden mutable state (globals, lazy statics, thread-locals, singletons) and capabilities outside its declared initial set | **✋&nbsp;Rejected** |
| Secret-dependent timing in admitted code | The constant-time type discipline rejects secret taint at branches, addresses, and variable-latency operations; unstructured residuals carry a relational proof over the leakage model | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Nonce and initialization-vector reuse | A linear nonce is consumed by sealing and cannot be duplicated, stored, or reached twice, even across a restored checkpoint or a re-derived key | **✋&nbsp;Rejected** |
| Secret residue in a returning compartment | The final binary must erase secret-typed values and their copies, including those in scalar registers, compiler spill slots and caller frames | **✋&nbsp;Rejected** |
| Power and near-field electromagnetic analysis of the crypto core | The secret-handling datapath is masked. Artifact checks verify *d*-probing and composition theorems under a probing model whose silicon faithfulness remains an assumption | **✅&nbsp;Proved**<br>**🚩&nbsp;Residual** |
| Secret residue from a restarted compartment | The restart path erases the compartment's whole footprint before reuse | **🛡️&nbsp;Enforced** |
| Secret-dependent traps and the restart they cause | Constant-time typing makes trap choice a function of public inputs, and restart consumes only the offender's slots | **✋&nbsp;Rejected**<br>**🕳️&nbsp;Absent** |
| A crash record disclosing more than its labeled fault class | The sentinel receives only a fault label from a closed enumeration. Proving that the record reveals no more than that class remains open | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| Unit, dimension, and clock-domain confusion in quantity arithmetic | Quantities carry a phantom dimension decided by type equality and erased before code generation, so cycles cannot stand in for microseconds or bytes for elements | **✋&nbsp;Rejected** |
| Unbounded or slot-overrunning execution | Syntax-directed WCET and loop-bound proofs must fit the static slot. Desktop apps prove bounded intervals between compiler-inserted yields without loop bounds | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Stack exhaustion and unbounded recursion | The enumerated call graph and proved recursion bounds determine worst-case stack use. Admission rejects unbounded depth | **✋&nbsp;Rejected** |
| Stack-clash writes into adjacent objects | Bounded stack capabilities trap overruns before they reach neighbors and require no guard page | **🛡️&nbsp;Enforced** |
| Compiler-created memory-safety regressions | Safety is checked from the final machine code and its derivation; compiler pedigree is not an admission input | **✋&nbsp;Rejected** |
| Compiler or build-farm output that does not implement its included source | Each package carries its exact content-addressed source closure and a correspondence theorem through assembly, linking and the final image. Installation checks the proof and binary types on-device | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |

### Verified OS, I/O, storage, and supply-chain construction

| Potential bug, fault, or attack class | Construction | Mode |
| --- | --- | --- |
| Parser bugs, from unchecked lengths to recursive-input exhaustion | Every attacker-facing format uses a schema-bounded, non-recursive, verified Narcissus parser | **🕳️&nbsp;Absent**<br>**✅&nbsp;Proved** |
| Representation-padding leaks in encoded output | Copy-once serialization emits only bytes the schema defines, so no stale padding reaches the wire | **✅&nbsp;Proved** |
| Non-canonical encodings parting byte identity from value identity | Signing, hashing, addressing and equality require a machine-checked canonicity theorem for the descriptor. Decoding is injective, and re-encoding reproduces the exact input bytes | **✅&nbsp;Proved**<br>**✋&nbsp;Rejected** |
| Query injection, the `SQL`-shaped class | Queries carry a namespace capability and typed bounded predicate. Results derive only from the supplied capability even under the most permissive predicate | **🕳️&nbsp;Absent**<br>**🛡️&nbsp;Enforced** |
| Configuration injection and text-configuration parsing divergence | Trusted components parse no runtime text configuration; each generation compiles configuration to typed signed objects | **🕳️&nbsp;Absent** |
| Authority smuggling through IPC payloads | On-die and ensemble ring payloads carry only indices into a pre-delegated session table. Ensemble frames refer to the receiver's table | **🛡️&nbsp;Enforced**<br>**✅&nbsp;Proved** |
| Ring protocol violations, publication race to peer mutation | One canonical bounded SPSC ring library, linear ownership transfer, explicit atomics, and `Ztso` fences define the only transitions | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| DMA time-of-check/time-of-use races over a live buffer | Submission consumes the CPU's exclusive capability and returns it only after device completion | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved** |
| Deadlock and livelock in shared filesystem operations | RefFS-style linearizability and MoLi definite-release proofs are prerequisites to temporal admission | **✅&nbsp;Proved** |
| Torn writes and inconsistent crash recovery | The log and filesystem carry crash-refinement proofs | **✅&nbsp;Proved** |
| Process-resume state corruption | Measured boot reconstructs recovery state without a saved execution image | **🕳️&nbsp;Absent** |
| Offline storage tampering and ciphertext substitution | Authenticate-then-return AEAD and the Merkle structure reject unauthenticated data before any byte is returned | **🛡️&nbsp;Enforced**<br>**✅&nbsp;Proved** |
| Silent storage corruption and bit rot | Patrol reads scrub decay and read-disturb by rewriting pages near the correction limit. Faster corruption fails authentication | **🔔&nbsp;Detected** |
| Unauthorized rollback of system generations | Signed roots, monotonic counters, and an anti-rollback floor constrain which generation may boot | **🛡️&nbsp;Enforced**<br>**✅&nbsp;Proved** |
| Replaying spent or revoked state through a restored backup | Backups seal only rollbackable typed regions under a holder-reproducible key. Keys, credentials, grants and freshness-protected state stay on-device. Restore re-derives authority and excludes spent tokens, attempt counters and revoked grants. Backups survive duress erase. [Backup contract](docs/spec.md#r-10-038) | **🕳️&nbsp;Absent**<br>**🚩&nbsp;Residual** |
| Reopening test, debug, or manufacturing access | A fixed acyclic lifecycle uses one-way OTP fuses. Leaving test permanently disables all debug and manufacturing interfaces at once | **🕳️&nbsp;Absent**<br>**🛡️&nbsp;Enforced** |
| RMA returning a production device to a debuggable state with its secrets intact | Production exits only through authenticated terminal RMA after crypto-erase | **🛡️&nbsp;Enforced**<br>**🕳️&nbsp;Absent** |
| Engineering-key acceptance outside the factory | ROM measures lifecycle state before verifying payloads, attesting every transition. State-specific roots exclude engineering keys from production | **🛡️&nbsp;Enforced** |
| Executable-loading and dynamic-linking bugs | A small verified content-addressed reader and capability-wiring table replace on-device ELF loading, dynamic linking, relocation and executable-format parsing | **🕳️&nbsp;Absent**<br>**✅&nbsp;Proved** |
| Malicious or compromised supply-chain output bypassing platform safety | Admission rechecks binary types and proofs regardless of build origin. Correspondence binds the binary to its included source closure. Least-authority compartments confine malicious dependencies | **✋&nbsp;Rejected**<br>**✅&nbsp;Proved**<br>**🛡️&nbsp;Enforced** |
| Protocol downgrade and negotiation confusion | Composition fixes one configuration, ciphersuite and version per protocol. An offer outside that configuration terminates the association without fallback | **🕳️&nbsp;Absent** |
| Ensemble-link interposition, peer substitution, or frame replay | Composition fixes identities and configuration for mutually attested encrypted sessions. Keys stay in the crypto core and each machine runs its own generation. Failed or mismatched attestation refuses the link. Invalid or replayed frames stop it. The session model remains open | **✅&nbsp;Proved**<br>**🚩&nbsp;Residual** |
| Link and radio state-machine flaws | A Lustre control plane refines a formal model of the standard's state machine, making unmodeled states, transitions, and timers unreachable | **✅&nbsp;Proved** |
| Model unfaithfulness and composed session security | The sequencer provably runs the model curated from the protocol's machine-checked symbolic security analysis. Residuals include fidelity to the prose standard, symbolic abstractions of primitives and reliance on external analyses as evidence outside the trust base | **🚩&nbsp;Residual** |
| Firmware bugs in auxiliary processors, baseband to management engine | Attested host software drives fixed-function hardware. Programmable foreign processors are absent | **🕳️&nbsp;Absent** |

### Faults the machine detects rather than prevents

| Potential bug or fault class | Construction | Mode |
| --- | --- | --- |
| Single-event and multi-cell upsets | Every array from the register file to main memory is ECC-corrected, and interleaving separates adjacent-cell strikes | **🔔&nbsp;Detected** |
| A bit flip forging or destroying capability authority | Validity-tag corruption changes authority. DECTED corrects double errors and detects triple errors | **🔔&nbsp;Detected** |
| Latent errors accumulating past the correction distance | Background scrubbing finds and repairs errors while they are still correctable | **🔔&nbsp;Detected** |
| An uncorrectable error | The access fails stop | **🔔&nbsp;Detected** |
| SRAM disturb and half-select upsets | End-to-end ECC corrects these weaker analogs of DRAM disturbance | **🔔&nbsp;Detected** |
| A dead or degraded noise source weakening the entropy root | Startup and continuous tests cover independent sources spanning at least two physical mechanisms. Failed tests trigger fail-stop. Undetected failures remain a residual | **🔔&nbsp;Detected**<br>**🚩&nbsp;Residual** |
| Physical fault injection, glitching to laser to EM | [Supply, clock, timing-margin and light sensors](docs/spec.md#r-16-008g) trigger fail-stop on excursions. ECC corrects stored-state faults; tag and bounds checks trap capability corruption; the multikernel confines live-kernel faults for restart; watchdogs handle wedged cores. Undetected datapath corruption remains a residual | **🔔&nbsp;Detected**<br>**🚩&nbsp;Residual** |
| A fault the layered detectors miss | Coverage beyond the single-fault model is evidence-tier. Consumer-grade transient datapath strikes remain outside the claim | **🚩&nbsp;Residual** |
| Skipped critical instructions under an injected fault | The certifying compiler tracks control-flow signatures for boot verification, credential comparison and lifecycle transitions. Acceptance requires a comparison-derived token proved absent under every covered single fault, including fall-through and truncation | **🔔&nbsp;Detected**<br>**✅&nbsp;Proved** |
| A fault-corrupted detector that cannot report itself | A detection-only lockstepped sentinel pair latches divergence as a fail-stop signal to the root of trust. It uses no third replica or voting | **🔔&nbsp;Detected** |
| A partition alive but wedged, or a runaway holding its core | The sentinel monitor handles restart, revocation or rollback at slot boundaries. The root-of-trust watchdog uses an independent slow clock and can reset the machine within a slot as a last resort | **🔔&nbsp;Detected**<br>**🚩&nbsp;Residual** |
| Reset loops hardening into permanent denial of service | Boot counting breaks reset loops into minimal recovery and bounds downtime | **🔔&nbsp;Detected** |
| An uncorrectable ensemble-link session frame | Forward error correction processes frames at fixed latency. Failed authentication stops the link without delivery. The machine continues and re-establishes the link at a scheduled instant | **🔔&nbsp;Detected** |

### Obligations discharged elsewhere

| Class the platform does not close | Where the obligation goes, and what the platform still contributes | Mode |
| --- | --- | --- |
| Injection into an app-supplied interpreter, including browser JavaScript | **The compartment author.** Apps using their own engine instead of the platform's verified Wasm interpreter must handle guest injection themselves. Browser JavaScript is also contained without a verification claim. In either case, manifest capabilities limit damage to the app's authority | **🤝&nbsp;Transferred** |
| Upset rates and component reliability beyond what the die's own correction covers | **The deployment.** The platform mandates correction at every point; the deployment selects the radiation-hardening grade, the one source-rate lever an enclosure cannot supply | **🤝&nbsp;Transferred** |
| The user granting the authority they meant to grant | **The human.** The attested, unspoofable powerbox makes the grant mechanism trustworthy and CHERI-bounded, but no proof can establish that the user named the right object; the abuse-resistance half of that ceiling is booked open | **🤝&nbsp;Transferred**<br>**🚩&nbsp;Residual** |

### The proof artifacts themselves

Every **Proved** claim must pass the checks below. They guard against undeclared assumptions, vacuous theorems and specifications too weak to reject a bad implementation.

| Potential bug class | Construction | Mode |
| --- | --- | --- |
| A shipped theorem resting on more than its declared assumptions | The gate checks extracted proof dependencies for exactly the axioms and assumptions in the requirements register | **✋&nbsp;Rejected** |
| A vacuous theorem: an impossible premise or an empty quantified domain | The build requires constructed witnesses for quantified records and lists them beside constants. Review checks that witnesses satisfy theorem hypotheses. General vacuity is undecidable. [Residual risk](docs/spec.md#17-residual-risks-the-honest-ceiling) | **✋&nbsp;Rejected**<br>**🚩&nbsp;Residual** |
| A specification so weak that anything refines it | Every refinement and policy claim supplies an instance the specification rejects. Review judges whether the instance meaningfully tests it. [Residual risk](docs/spec.md#17-residual-risks-the-honest-ceiling) | **✅&nbsp;Proved**<br>**🚩&nbsp;Residual** |

### What this inventory does not claim

This inventory does **not** claim to eliminate memory leaks, incorrect app intent, specification errors, cryptographic hardness failures, denial of service, social-engineering mistakes, analog or physical attacks, or every protocol flaw. Canonicity covers this platform's encodings. Agreement with an independent peer additionally requires that peer's grammar, interpretation, and implementation correspondence. A cooperating peer can supply artifacts for a bounded equivalence proof; without them, parser differentials remain untrusted evidence and a [recorded residual](docs/spec.md#r-17-016b).

The [coverage matrix](docs/assurance/coverage-matrix.md) traces every registered property and boundary to its coverage claims. The [residual risks](docs/spec.md#17-residual-risks-the-honest-ceiling) and [design critique](docs/background/critique.md) record the remaining limits and open proof work.

## 📐 Specification <a id="specification"></a>

[Design, requirements, evidence and implementation guides](docs/README.md)

## Repository layout

| Directory | What it owns |
| --- | --- |
| [firmware/](firmware/) | Boot chain, root-of-trust firmware and boot-handoff harnesses |
| [kernel/](kernel/) | Kernel implementation and host harness |
| [components/](components/) | System services, libraries and their local harnesses |
| [interfaces/](interfaces/) | Shared interface declarations, schemas and examples |
| [model/](model/) | Executable Sail ISA model |
| [rtl/](rtl/) | Authored hardware RTL and synthesis configuration |
| [proofs/](proofs/) | Gallina specifications, proofs and proof metadata |
| [corpus/](corpus/) | Assembly programs and manifest for differential execution |
| [tools/](tools/) | Build, generation and validation tools |
| [upstream/](upstream/) | Pinned upstream repositories |
| [docs/](docs/) | Design, requirements, contracts and evidence |

## ⚖️ License <a id="license"></a>

Original documentation is [CC BY 4.0](LICENSE-docs.md); original code and proofs are [Apache 2.0](LICENSE.md). The modified [Sail model](model/) retains its [BSD two-clause license](model/LICENCE). The [licensing map](COPYRIGHT.md#the-map) owns path-specific terms and exceptions; [THIRD-PARTY.md](THIRD-PARTY.md) records upstream components.
