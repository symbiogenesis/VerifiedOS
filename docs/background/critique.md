# Critique

This non-normative assessment records open design and assurance concerns and the work that addresses them. Cite permanent requirement IDs and artifact sections. Retarget resolved concerns to dispositions or completion records and keep historical measurements with their owners. [Requirements](../requirements-register.md) · [Q-series](../../PLAN.md#q-assessment-actions) · [Dispositions](architectural-alternatives.md) · [Adopted lineage](inspirations.md) · [Specification and theorem status](../assurance/crown-jewels.md)

## The architecture's irreducible compromises

Even complete proofs leave product tradeoffs and limits of the chosen toolchain. This section weighs those compromises and consequences outside the findings ledger.

### The two theses

The security case rests on capability isolation, artifact admission, explicit authority, resource bounds and refinement to hardware. The product case is a useful general-purpose laptop within memory, latency and energy budgets. Q10 owns the product judgment.

An elastic desktop domain lets eligible same-label public-data apps use peers' idle time and allocate from reserved pools. Trusted services and deadlines keep fixed budgets. Q34 qualifies these domains and measures isolated-app costs. The demonstration must support multitasking, local builds and media within fallback bulk-memory capacity. First release defers the browser. New native software needs a successor generation. Validated Wasm can launch in the current session. [R-07-037e](../spec.md#r-07-037e) · [R-07-037g](../spec.md#r-07-037g) · [R-08-047b](../spec.md#r-08-047b) · [R-18-004b](../spec.md#r-18-004b) · [R-17-053b](../spec.md#r-17-053b) · [R-13-001a](../spec.md#r-13-001a) · [R-14-013e](../spec.md#r-14-013e)

Peers in one domain can observe dispatch latency and share, pool occupancy, launch and hibernation (R-17-007b). Those observations can reveal keystroke timing and give colluding apps an unbounded channel. The trusted path protects device credentials and consent. Secrets typed into apps use the app boundary. R-14-011c gives a separately declared app, such as a credential manager, its own domain and label. Undeclared apps still share observations with siblings, so the vendor or holder must choose correctly. Isolation costs a separate pool alongside the general pool's 1 GB minimum (R-18-004a) and a background share at the population limit. Neither cost is measured. Q34i owns placement and pool pricing, and Q10 owns the user-facing consequence.

Verified allocation with space bounds, graded dependent types, safe effect handlers, proof-oriented systems languages and verified compilers supply starting points. Whole-system memory bounds still need to cover asynchronous cancellation, device references and revocation together. [Proof reuse by source](../assurance/proof-reuse-bearing.md) · [Graded foundation](https://github.com/symbiogenesis/HoldFast/blob/main/docs/extensions/graded-foundation.md)

### Work-plan economy

- **Reuse fixtures and qualify producers.** Q34g supplies the official Wasm corpus adapter, generator and reducer. Q34f and Q34h reuse fixture identities and add host and producer evidence. Rebuild prepared data from validated modules to avoid a persistent IR admission path (R-14-013h). Q34h tries an existing small native C-to-Wasm compiler first. Q30b/Q30c share pilots and qualify diagnostic and direct-GEMM sources before replacing them. Acquisition and adaptation still owe Core 3.0, confinement, native admission and source correspondence.
- **Build to interfaces and qualify at integration.** Hosts, producers, protocols and adapters can proceed beside their proof foundations once interfaces are ready. Q34f/g/h establish the minimal Wasm workflow before Q34j considers acceleration for a measured need. Every shipped form requires the whole language, both engine theorems, native resource and yield bounds, and product limits. Record performance misses at the minimal checkpoint. Conditional allowances confer no measured savings. Optional module, ensemble, browser and next-standard work remains priced outside MVP dependencies. The bounded CIC foundation and full Wasm proof remain open.
- **Qualify prerequisites before multiplying consumers.** Q6a's supply decision precedes broad laptop work while scalar MVP tracks proceed. An adverse result returns to Q10 with workload and threat claims intact. Q39's qualified producer and Q43's genuine reuse precede final shared M7 capture. First consumers exercise shared foundations, including Q35d and Q34g's collector client. Keep the locked safe prover and audit exact assumptions during dependency work. Guest producer and shared lowering remain future reviews at their owning contracts, with concessions stated before adoption.

### The three objections

**The two-class memory system is a rational defeat, and still a defeat.**
The conceptually clean machine has one uniform latch-based memory, with 6T cells where density matters and higher-transistor-count cells wherever stability, voltage margin, or read isolation matters more.
That machine has one access contract, one retention story, one power-off story, and no placement decision whose meaning depends on which kind of cell holds an address.
It also cannot supply the multi-gigabyte capacity real general-purpose computing headroom asks for—more RAM being strictly better for desktop multitasking, local builds, graphics, and media even with R-18-004a(vii)'s mandatory resident LLM floor retired—inside a reticle-limited half-field device.

R-15-247 answers with oxide-semiconductor 2T0C gain-cell decks for bulk storage.
The answer is defensible, but it gives back much of the conceptual compression the all-SRAM design bought: a second fixed latency, a retention deadline, scheduled refresh and discharge, bank-current and power-delivery constraints, a second power-off confidentiality story, and a placement rule with no promotion or migration escape hatch.
Worse, the second class is normative before R-15-247m's repaired-macro qualification exists and before the [bank-count exploration](../hardware/bank-count-dse-contract.md) has the physical coefficients that prune or rank a candidate.
The higher-transistor-count all-SRAM machine remains the prettier architecture; the gain-cell machine is the capacity compromise, not an equally elegant refinement.
R-17-063b states the sharpest form of the compromise itself: the combined process stack is an axiom of the design and an offering of no foundry, which is a central feasibility assumption and not a supply-chain inconvenience.
The [current public supply screen](../hardware/memory-supply-screen.md) credits substantial component progress: operating oxide-memory arrays and complete memory tiers, wafer-scale integration, a low-temperature complementary SRAM cell and production High-NA use. A claim that every ingredient is only hypothetical would misstate that evidence. The screen still finds no supplied route to the combined process and repaired protected macro; Q6b and Q10 own that remaining supply and product decision, and R5 owns its qualification.
What is unresolved is the combination rather than any one axis of it, capacity, bank bandwidth, activation current, repair and yield, predictable access, thermal compatibility with logic and manufacturable integration together, and a good result on one axis establishes none of the others.

**The executable golden model does not become the product merely because it runs.**
On the hardware side the golden artifact is a C emulator generated from Sail, while the product is synthesized RTL that must be shown to refine the Sail term.
On the software side the host oracle is Gallina lowered through CertiCoq to Wasm, while the device artifact is GC-free purecap machine code produced through CompCert-C, Fiat/Bedrock synthesis, Vélus, or the arena route.
The [implementation plan](../../PLAN.md) does preserve one important identity: once produced, the same purecap device binary runs on the emulator, the RTL in co-simulation, and the FPGA.
But that binary is not the host oracle, and the Sail emulator is not the RTL.
What separates each executable artifact from the product differs in kind, and the distance is where much of the hardest work sits:

| Artifact | What executes | What still separates it from the product |
| --- | --- | --- |
| The Sail-generated emulator | A host-native simulator of the target machine | The simulator is not a fabricated processor; the RTL and its correspondence remain |
| The Gallina functional oracle | Extracted host-side Wasm, or the OCaml fallback | Its runtime and memory behaviour are not the admitted GC-free device implementation |
| The refined GC-free software | CompCert-C implementations of the load-bearing components, compiled purecap | The C must refine the Gallina specification, and the plan defers those proofs through bring-up |
| The generated imperative software | Synthesis, arena lowering and verified DSL compilation where each applies | Generation and compilation need their correctness arguments, and need not create a second maintained source |
| The device image | One purecap binary on the emulator, the RTL in co-simulation and the FPGA | Nothing: the identity is real, and it is what spares those environments separate ports |

The accurate charge is therefore **separate semantic and operational representations, with independently authored implementations on significant paths**, and not two unrelated codebases everywhere.
For kernel and storage code an executable specification may use convenient values and abstract state where the implementation needs explicit layout, bounded storage, ownership transfer and device effects, so the project maintains both descriptions and their refinement, and the implementation easiest to relate to the model need not meet the physical budget.
That is two ways to fail after the reference works, the real implementation too expensive or the practical one too hard to connect to the reference, and a change can cost a model edit, an implementation edit and a proof repair together: the model's development velocity is not the product's.
Compiling Gallina directly supplies neither GC-free execution, bounded allocation, capability enforcement nor the timing contract, and running the emulator as the product on commodity hardware would make the host processor and its runtime part of a different assurance argument.
The direction that reduces the split is less hand-maintained semantic duplication: single-source mechanized synthesis (`Rupicola`/`Bedrock2 → Clight`, `Narcissus → copy-once Clight`, `Vélus Lustre → Clight`, and `S31b`/`U-10` declarative register generation) and the shared `CHERI-CompCert` native purecap backend (`R-18-014`, `R-18-015`) as the primary operational lowering routes where their verified Clight bridges hold, manual CompCert-C refinement kept where low-level capability manipulation or abstraction earns its cost rather than as the default consequence of maintaining parallel Gallina and hand-written C sources everywhere, and no second native compiler project when the certifying safe-Rust MIR front end and Gallina synthesis routes can share the one CHERI-CompCert backend.
Q2 owns the single-source lowering route. M1.6 measures it on the wire-parser consumer.

**Storage source improvements still need their production joins.** R-10-001's
runtime witness authenticates the requested Merkle path; the stronger complete-DAG
audit remains a cold-image check. The numeric L1 fixture does not represent L2's
complete key or inline extent authentication metadata. The
[bounded typed codec](../../components/storage/typed-entry.md) supplies those bytes and fitted
geometry; M5.3d/M5.4 still owe typed-node routing, retained-root selection and the
C/Gallina/target correspondence. Q44 owns protected immutable resident backing
and its lifecycle evidence; mutable host buffers retain byte authentication even
when membership is cached. Q42a's BA-STREAM must demonstrate a backup larger than
volatile scratch using the authenticated manifest/chunk protocol, with no partial
publication. The logical PIO block witness supplies no physical NAND packing,
queue, DMA, endurance or latency bound; the
[device refinement boundary](../../interfaces/block-device-contract.md) keeps
those availability-layer and target obligations explicit. Source-level crypto
changes likewise leave binary constant-time, masking and target WCET qualification
open under the crypto owner.

Substantial combinations already exist in the [strategy's closest-prior-art comparison](https://github.com/symbiogenesis/HoldFast/blob/main/docs/assurance/verification-strategy.md#closest-matches-to-the-complete-workflow): DeepSEA generates representation/refinement machinery for a restricted systems language, Sepref refines abstract algorithms into imperative implementations, and the verified Dafny subset and Bedrock2/Kami example connect different source workflows to stronger execution endpoints.
Q2b compares those mechanisms against its actual client and selected anchors before new machinery is authored; the [capability-law results](https://github.com/symbiogenesis/HoldFast/blob/main/docs/assurance/verification-strategy.md#capability-aware-and-parametric-verification) make the source-level question concrete. The missing lowering, assembly, linking, image construction, RTL refinement and proof connections remain owned work. Finding an upstream theorem supplies no automatic saving.

**The language comparison is retained without commissioning its missing foundations.** Q19a rejects the presentation candidate on imported-dependency freshness, Q19b retains bounded library and batch-workflow evidence, and Q20a fixes a comparison protocol. Q2c/Q21 decline commissioning the missing concrete laws and compiler foundations. Q19c, Q20b and Q20c are therefore canceled, not waiting jobs on the boot path. Their [retained protocol](https://github.com/symbiogenesis/HoldFast/blob/main/docs/assurance/workflow-contract.md#commissioning-disposition) permits a new proposal only for a concrete blocked consumer with checked prerequisites, a complete estimate and a finite stop threshold. No productivity or production-byte result is claimed.

The [proposed core](https://github.com/symbiogenesis/HoldFast/blob/main/docs/assurance/verification-strategy.md#a-compositional-core) still needs evidence that stable type indices, mutable observations, capture effects, resource restoration and dependent verification compose on actual clients. Useful syntax and isolated examples supply no such proof. Existing backend, optimization, admission and final-artifact duties stay with Q2b/Q3b, M1, M6 and M7; retiring an optional comparison does not retire them. M1.3 retains its applicable Chamois comparison, and Q2b retains the VeriFFI design comparison under the [research contract](https://github.com/symbiogenesis/HoldFast/blob/main/docs/assurance/verification-strategy.md#research-that-changes-the-experiments).

M4.4's scalar restart slice supplies development evidence for the
kernel-to-supervisor-to-service path. M7.1a still owns the authenticated roster
and qualified installed-image replay. M6.1b owns qualification of the Vélus
route. The C supervisor supplies the bounded interim behavior. The CIC
foundation has its own qualification checkpoint before broader construction.
[Scalar integration](../implementation/contracts/boot-roster.md#2a-scalar-integration-and-producer-joins)

**Future products are choices, not hidden release prerequisites.** Ensemble implementation, immutable inference modules, the browser pilot and the next compute slice remain explicitly unfunded options. Their prices stay visible, and moving them out of the committed queue claims no reduction in their eventual cost. Required extractor evaluation and all selected security, confinement and resource obligations remain. Whole-loop Wasm handlers and nested-interpreter specialization open only for a measured workload need with priced proof and qualification work; complete Core 3.0 and the required compact/register-resident interpreter stay committed.

**Reuse is broad in the bibliography and narrow in the shipped artifact.**
The project does pull in many third-party projects, but predominantly as pinned readings, executable references, differential oracles, proof lineages, or designs to re-home in Coq.
Very little can be lifted unchanged into the final machine because the platform rejects the POSIX/Linux contract, standard privilege and memory machinery, ordinary executable loading, runtime allocation, firmware controllers, and any load-bearing proof checked outside the selected kernel.
The custom capability dialect, typed IDL profile, package format, kernel, memory system, and admission language then narrow the reusable set again.

Most individual refusals are defensible.
Their compound cost is still an ecosystem island: less hardware choice, fewer mature drivers and libraries, less upstream testing on the exact configuration, and more code for which this project is the first serious integrator.
Standards buy more than compatibility.
They buy independent implementers, adversarial interoperability, accumulated failure knowledge, test corpora, replacement suppliers, and a second interpretation of prose that can disagree with the first.
The design is right to reject a standard whose mechanism violates a security invariant, but it should count the loss of that epistemic diversity every time, not only the loss of applications that happen to speak the interface.
Which of the refusals are the price of the guarantees and which are policy stronger than the guarantees require is sorted [in the second movement](#refusals-that-are-policy-rather-than-isolation).

The sharper form of this objection is not about code, and putting it in code understates it.
What the design deletes is every **ratchet**: this profile is its own application profile rather than a member of a ratified one (R-15-001, R-15-012), which the [version matrix](../hardware/cheri-version-matrix.md) names as the single largest structural difference from RVY and the reason a row there reads *integrate* where this profile reads *delete*; no MMU means no mainstream kernel boots even as a stopgap; no on-device loader leaves the world's binary tooling read-only useless against the image format; there is no JIT; Wasm enters exactly once, as a version-frozen full Core 3.0 guest language whose complete proof remains a release prerequisite (R-14-013b, Q34g); and the dialect forks the CHERI mainstream far enough that the imported conformance methodology arrives without its encoding, R-15-005's single-encoding requirement refusing the one that carries it.
Each disposition is defensible where it is made, and their sum is a machine with no degrade-to-boring configuration, which is where the two premises stop being symmetric.
The hardware premise carries an evidence tier and a ladder to climb it (R-01-002a, R-01-002b, R-18-010), so a unit can ship while its isolation claim stands below the design's fixed point; the software premise admits no interval at all, R-18-002 foreclosing a capability-degraded interim by name and R-18-020 making the TAL producer and the on-device checker hard prerequisites with no trusted-toolchain fallback.
What that costs is critical-path exposure rather than compatibility, and R-01-002a books it.

### The memory question, read as a product question

**Static placement leaves stranded capacity.** R-08-012's elimination claim needs a narrower theorem: contiguous offline placement need not attain peak live payload, and fixed owners, size classes, alignment and delayed reuse leave additional capacity unavailable to a request. R-08-018b and R-08-019 already acknowledge parts of this cost. The [static-memory research agenda](static-memory-research.md) states the mathematical distinctions, relevant research and proposed experiments; Q5 owns the placement comparison, Q22 the reclamation boundaries, and Q10 the useful-workload judgment. These comparisons preserve the value of fixed budgets and no MMU while testing how much capacity those choices strand.

**More transistors per cell buy stability and voltage margin, not capacity.**
A latch-based all-SRAM machine has the simpler retention story, and read-decoupled cells can raise read stability and lower the minimum operating voltage, which at one operating point repays their area in energy and at another does not; extra ports, longer lines, sensing choices and periphery all count, and [the performance estimates](../performance/performance-estimates.md) already qualify both the density and the access speed of the low-leakage option.
All-SRAM becomes the right answer by choosing a workload that fits it, never by assuming better SRAM circuits deliver dense-memory capacity: a bigger latch does not cure a shortage of bits, and stacking latches on this monolithic process wants complementary-device manufacturing that R-15-173a's grading does not treat as solved.
None of that proves all-SRAM impossible.
It means the current product floor and the current physical restrictions have no demonstrated all-SRAM realization.

**Flat addressing is not uniform physical cost.**
A large SRAM is not a register file scaled up: decoders, wires, bank arbitration, ECC and the interconnect remain, and one cell technology does not give every location the latency of a small nearby array.
Uniform latency is bought by padding to a worst case, which simplifies reasoning and can slow the common case; explicitly banked local memories under fixed access classes expose the geometry without a transparent cache, and are the less elegant and possibly the better engineering.
Three questions travel under one word here and none entails the others: one capability-addressed space, one cell technology, and one latency contract.
What the design rightly refuses is uncontrolled, hidden, history-dependent behaviour, and that is not the same thing as more than one physical cost.

**Two classes are not the offence.**
Explicit SRAM beside bulk storage is a sensible architecture and implies neither cache replacement, coherence, dynamic migration nor a second authority model, so the design is better than a tiered-memory reading of it suggests.
The problem is the combination: an unqualified bulk technology, rigid placement, no absolute performance evidence, and an insistence on the physical restrictions even where they might defeat the product.
Two proven memory classes would be a better product foundation than one hypothetically perfect class.
The compromise also spends security: R-17-058f leaves the power-off plaintext window without a confidentiality construction and R-17-058e books the refresh's power and near-field readout, finding 8 carries both, and erasing capability tags stops the machine using stale authority without erasing the plaintext a physical observer recovers.
R-15-247s's refusal of a trust gradient is defensible for the architectural authority checks, which are shared, and is not a statement of equal physical confidentiality; the residuals say otherwise.

**Capacity has more than one ceiling, and the format is the one still cheap to move.**
R-15-002a's address space is an encoding limit; R-15-002c's product limit covers both memory classes and the non-memory apertures; fabricated usable bits, the bits an island can reach, and the bandwidth its workload is granted are three limits again.
Widening the address field supplies no cells, no bandwidth and no energy, and restricting one fabrication proposal today is no physical proof that a permanent width stays sufficient, the register itself calling model-size sufficiency a bet.
The wider format costs pointer density and changes representation and tooling, but this is an unreleased design: R-15-007d freezes the width at the profile and stored authority is what makes the freeze permanent, so the growth question is judged before a deployed population turns it into a migration, which is Q6's decision and the register act it raises rather than takes.

**The escape routes are alternatives to evaluate, not designs that keep every current axiom.**

| Option | What it preserves or improves | What it costs | Reading |
| --- | --- | --- | --- |
| A smaller workload on qualified all-SRAM | Simple retention, no bulk refresh, fewer physical assumptions | Smaller local models and less application breadth | The best near-term demonstrator, with the scope reduced openly |
| An explicit bulk store for public immutable weights | Authority-bearing working state stays local, and external data is checked against a signed root | Transfer bandwidth, verification buffers, stalls and visible access patterns | The strongest candidate for capacity, at a limited confidentiality concession |
| Encrypted, authenticated mutable external bulk | Capacity without giving external memory authority over plaintext or capability validity | Freshness metadata, crypto throughput, access-pattern exposure and more proof work | A serious alternative and not a free substitute |
| Separate SRAM dies behind a protected interface | Latch-based storage kept, fabrication choices separated | Density and leakage remain, and link and packaging obligations return | A manufacturability option, not a capacity or power cure |
| Public weights in read-mostly nonvolatile storage | Public model weights no longer treated as secret volatile state | Read bandwidth, endurance where writes occur, interface behaviour and image integrity | Worth testing as a weight store, not assumed suitable as general RAM |
| Quantization, smaller models, shorter contexts | Less traffic and storage under the present architecture | Quality and function, with application state still needing capacity | The low-mechanism lever, measured for actual usefulness |
| An ensemble of whole machines over ensemble links | Capacity and aggregate throughput by machine count with nothing shared, every present axiom kept on each machine | A link contract, a session and its model, a fourth schedule output, a skew bound, and a composed non-interference statement, each priced at Q23 | The server instantiation (R-02-003a), not a capacity cure for one machine and no escape route for the phone |

Public weights are consumed only after authentication against a trusted model identity, no executable authority or hardware tag is imported from an external store, keys, trusted metadata and the small verification buffers stay on the die, and transfers are bounded and explicit rather than demand-paged.
The limits are real: with sparse or expert-routed inference the addresses can reveal prompt-dependent behaviour even when the fetched weights are public, a fixed transfer schedule or a larger fetched set narrows that leak at a bandwidth cost, confidential KV state and user-derived media inherit nothing from the public-weight argument, and an untrusted store can always deny service, so a hard deadline wants buffering, redundancy or a separately established delivery bound.
For mutable confidential bulk, encryption alone is insufficient, integrity, freshness, address binding and atomic data-and-metadata updates all mattering, and a bounded explicit store that avoids rebuilding an MMU and a cache hierarchy still adds a substantial verified subsystem, which may nonetheless be a smaller total dependency than a new memory process.
R-17-059a already scopes the attacker who reaches the plaintext after a first-class key is gone, which is a reason to compare an authenticated-encryption design concretely rather than to assume the unencrypted memory path R-15-199 states dominates every alternative.
The experiment to run first is public immutable bulk and not general external RAM: it tests high-volume immutable weight offloading with the least authority and confidentiality baggage (beside optional plug-and-play R-04-010b modules), it conflicts with the present one-die topology (R-15-162) and so would change the architecture, and it abandons neither the capability thesis nor the proof-carrying-software thesis.
Q6 owns the topology comparison. The current product excludes deployments that require a protected abrupt-loss confidentiality window. [Remanence threat decision](../hardware/remanence-threat-decision.md)

### Immutable inference modules and the boundary they add

**Immutability reduces mutable machinery without establishing trustworthy inference.** The optional module path at R-04-010b and R-12-085f needs a complete circuit, board and build closure. A fixed weight set can retain a learned trigger, and a board can surround fixed arithmetic with a programmable controller, private writable state or an unexamined management path. Q24a owns the classification contract, Q24b the exact reproducible model and licence record, and Q24f the physical dossier. Open weights help inspection, while training code, data provenance, checkpoints and reproducible quantization answer different questions; a promised future model provides none of those artifacts. Q24b begins with a small dense model whose entire closure can be examined, and larger models remain contingent on their own evidence.

**Proof-carrying hardware has several different subjects.** Q24c checks certificates and binds admitted design identity to a freshly authenticated unit; Q24d proves host containment even when the card sends arbitrary messages; Q24e proves the cooperating circuit's finite arithmetic and private-state behavior. Those are separate claims. A valid circuit theorem establishes no physical manufacturing identity, a unit key proves possession rather than faithful fabrication, and a correct multiplication proves neither factual accuracy nor benign generated instructions. The circuit-to-unit and physical leakage limits remain R-17-058i's residual and Q24f's qualification work. Module KV cache, activations, scratch buffers and keys remain confidential mutable state even when every weight is hardwired, and revoking a grant cannot retract a prompt already delivered.

**Modularity gives an immutable model a replacement lifecycle and adds a physical trust object.** Q24f owns cold-swap qualification; Q24g owns orderly replacement while the host runs and the separate containment predicate for surprise removal. A precomposed socket can keep fixed buffers, drivers and idle slots while absent, and Q24c confines insertion to an already admitted design and finite unit set, but neither property isolates a shorted supply pin or proves erasure after power disappears. Q24d binds each powerbox grant to the requesting agent endpoint, admitted unit, model/design, selected inputs, result destination and activation epoch; authority belongs to that endpoint and never to generated text. Electrical qualification, session freshness and explicit consent must all hold on the same candidate before Q24h credits a usable replacement mode.

**A hardwired card is not established as a pure improvement over the other inference paths.** Q24h compares the complete trusted and proved surface, workload, energy, private-state exposure, model flexibility, physical lifecycle and cost against ordinary on-die and remote inference. Faster arithmetic can still spend more host crypto capacity, fixed schedule slots, manufacturing trust or replacement effort. The laptop floor requires a full composed workload under its own power and physical limits, not a smaller desktop throughput figure. Q24h therefore keeps the optional module out of M8a and retains the existing inference choices; removing one needs a separate scope decision supported by the whole comparison.

### Unknown unknowns and underweighted consequences

**A model that fits in memory may still be unusable for inference.**
Second-class density is often illustrated with optional local language models (ternary quantization recommended whenever LLMs are involved, though R-18-004a(vii) is retired so main RAM carries no mandatory wholly-resident LLM and optional Taalas-style R-04-010b modules offload inference off host RAM), and for optional software inference capacity is not its binding performance quantity here.
R-15-247p and R-12-085 make the second-class bank grant set the admitted token rate, and the performance account states that inference is bandwidth-bound while the matrix array's compute multiple acts on a term that is already slack.
At low batch size, generation repeatedly streams much of the resident weight set; fitting the weights proves neither useful tokens per second nor acceptable joules per token.
Until the qualified macro supplies sustained bandwidth, bank activation current, bitline energy, retention work, and thermal behavior together, the optional software-inference case remains a capacity result in search of a product result, even though general-purpose workloads still benefit directly from larger bulk RAM (`more RAM is better`).
The bound is first-order and it is enough: for dense low-batch decoding that reads the participating weights each token, tokens per second are at most the sustained bandwidth granted to inference over the weight bytes read per token, and KV traffic, dequantization and scheduling make the achieved rate worse; batching, reuse, sparsity and different algorithms change the denominator and are assessed on their own behaviour.
More matrix operations per second do not move that ceiling, more banks buy bandwidth at periphery, current and capacity efficiency, and quantization helps directly at an accuracy and decoding cost that does not disappear.
What is wanted is a useful model at an acceptable response rate inside a sustained power budget, not a capacity figure or an operations-per-second figure, and Q4 measures the demand side before any supply is added.

**Private inference and efficient sparse inference pull in opposite directions, and the design resolves it by scope rather than by mechanism.**
R-15-171 admits a mixture-of-experts model only with every expert resident and fixed top-k, making the amount of work per token constant while routing still selects expert addresses.
R-05-070 rejects any secret-labeled value that reaches a memory address, so the two coexist only because R-12-085 keeps session content outside the secret label: a prompt carries its client's confidentiality label and never the constant-time one, the server is not a secret-touching compartment, and a client holding secret-labeled material has no typed channel to it.
The same scoping admits variable context lengths, token-dependent sampling, early exits, sparse attention, and paged KV-cache techniques on the same footing and no other.
What it costs is stated in two places: the routing's data dependence is confined to the server's partition by the schedule and rides the near-field residual R-17-058e books, and a secrecy class that wanted those techniques constant-time gets no local inference at all.
The workload used to justify dense memory is thus also the workload whose modern efficiency tricks the constant-time policy could never admit, which is why they are kept outside it.

**Static perfection spends utilization twice.**
The offline memory plan does excellent work: it colors non-overlapping live ranges, charges a compartment on the peak of its aggregate live set rather than the sum of separate peaks, and makes exhaustion local and explicit.
It cannot pool across an island boundary, and R-15-172 still sizes an island to its peak rather than the machine to the sum of averages.
The [occam/transputer precedent](inspirations.md#occam-perihelion-helios-the-transputer-and-xmos-xcore-static-channels-in-silicon-and-the-boundary-every-rendezvous-machine-stops-at) sharpens the name: the planner really does delete classic allocator external fragmentation, so this is not the transputer's dynamic-heap "Swiss cheese" recurring under another spelling (R-08-012).
What remains is **reservation fragmentation**: an empty pre-colored slot or pool member is physically idle yet unusable by a compartment the static plan did not assign it to, and a bank bound to another island cannot be borrowed at all (R-08-012c, R-08-047).
The machine's aggregate idle capacity is therefore a sum of residues that need not be spendable by the workload peaking now.
A conventional virtual-memory system combines address indirection with machine-wide physical-page allocation, allowing a page no longer backing one address space to back another; the advantage is statistical multiplexing across owners, not a better packing algorithm.
This machine deliberately forgoes that general free-page pool (R-08-045).
The cyclic executive makes the same trade in time: R-07-036 burns an idle slot across confidentiality labels rather than donating it.
Population rungs, same-label rotation, suspension, and declared shedding soften the result, but no mechanism lends an idle bank, pool member, or slot across the boundary that made it safe.
The binding failure is refusal at composition rather than pressure at run time, R-15-171 admitting no swap and no overcommit and R-08-047 refusing a borrow, so a roster can fail to compose because no packing across owners, bank grants, and latency classes exists rather than because total demand exceeds total silicon, and the one instrument that prices a packing, [the placement search](../implementation/placement-search.md), ranks span used, unused reservation and padding inside one island over a witness plan and carries no bank or latency-class term, so a packing across owners is priced by nothing still.
And the sizing judgment recurs one level down rather than retiring: each compartment is now its own memory planner declaring its own static pools, so what the doctrine abolishes at the machine it relocates onto every author.
The product therefore pays for peak isolation in both bytes and cycles, so effective capacity and throughput can fall together on bursty interactive workloads.
Read as a product rather than as an allocator, that is the objection in its sharpest form: a correct refusal can still be a product failure.
Excellent offline packing does not abolish uncertainty about what a person does next, proving that a declared population fits does not prove its limit comfortable, and variable demand must fit a predetermined envelope that resources outside it cannot rescue.
For a fixed communications terminal that is excellent; for an exploratory personal computer it is a loss of function and not a slower implementation of the same function, which is why [the README](../../README.md)'s memory heading claims *no allocator waste* and not *no wasted memory*: a class of allocator waste is removed, and fabricated memory is not thereby usefully occupied.

**Usable is a product property the floor does not measure.**
For ordinary expectations of a phone or laptop the risk is serious, and for a curated appliance it is not inevitable: a slower machine can interact well under sensible foreground budgets, and a fast arithmetic unit cannot make up for missing applications, incompatible services, capacity refusals or a long update round trip.
R-18-004a's floor is better than a feature list, its members having to coexist on one configuration, and a minimum demonstration is not a representative personal workload: comfort wants headroom and the awkward transitions, a call during camera work, a large incoming object while inference holds its context, lost connectivity, a full pool, and an update with durable work pending.
Browser deferral excludes a larger share of ordinary laptop workflows than of any other form factor's, the best-known machine of this class being a browser, which may still be the right scope reduction and makes the first product a general-purpose native desktop rather than a Chromebook replacement. The communications scope is narrower than the floor's call member suggests: no artifact in the corpus carries a messaging capability of any kind, so a release satisfying every clause of the floor ships a laptop that can hold a call and cannot run a messaging client. Q16 took that as a release-scope refusal (R-17-051a) rather than an unimplemented gap.
Fail-stop is not availability: correctly refusing corrupt memory, a bad clock state or an unsafe transition can still interrupt a call, and the laptop carries no emergency path at all (R-02-003b), so nothing on it manufactures coverage, spare physical resources or availability through faults.
Q10 is where useful behaviour, correspondence, resource accounting and physical feasibility have to meet on one configuration, and where the scope is revised if the laptop floor does not close.

**Proof simplicity can become a proxy for physical truth.**
R-15-108 correctly makes proof simplicity an objective of design-space exploration, because a smaller state machine is cheaper to refine and easier to audit.
The Goodhart risk is that a compact formal model can be obtained by pushing difficult behavior below the model boundary: a memory access becomes one fixed constant, while process variation, retention, droop, yield, and temperature become qualification assumptions.
The second memory class is the clearest instance, adopted partly because carrying one architecture with two constants is formally smaller than carrying a branch over whether the class exists.
A design that is easy to state is not thereby easy to fabricate, and a constant in Sail can be the name of an unsolved analog system rather than a simplification of one.

**A small implementation trust base can still have a large conceptual trust base.**
One Coq kernel and one Sail anchor minimize the code that may grant a theorem, which is a real strength.
They also concentrate common-mode error: an omitted observation, a wrong capability rule, a weak non-interference statement, or a mistaken physical abstraction can be shared by every proof above it.
The review gate and the independent QEMU, RTL, parser, and protocol oracles are the right responses, but those oracles are deliberately evidence rather than authority.
They can reveal disagreement and cannot make agreement evidence that the shared abstraction is the right one.
The project's smallest trusted *implementation* therefore depends on a much larger trusted act of judgment: choosing the right semantics and leakage model in the first place.
The bespoke pieces compound it: a custom capability encoding, a custom code encoding, a new admission language, a modified compiler path, a new kernel and a bespoke memory system are not independent simplifications, each able to shrink a local state machine while growing the correspondence work the project owns, and one proof kernel makes the trusted implementation of inference small without making the specifications or the physical assumptions small.

**Energy is a weaker gate than correctness, despite being existential for the reference product.**
The architecture moves codec, graphics, radio, sensor, and inference work onto general-purpose verified cores to delete firmware trust bases.
It also burns schedule slack, keeps large memory populations at declared retention states, performs background refresh, ECC scrub, and revocation reclamation, and gives up the energy efficiency of mature fixed-function media blocks.
Some of those costs are individually small and several are offset by static power states, but they compose inside a mobile or laptop thermal envelope.
The critique below already observes that no scheduled artifact can falsify the design in joules.
A system can close every logical theorem and still fail as a portable computer because the battery, skin temperature, acoustic cooling budget, or sustained clock cannot carry the proof-friendly realization.

**The memory bet is a yield and economics bet as well as a device-physics bet.**
A repaired test macro can establish cell behavior and still say little about the yield of a reticle-scale logic die carrying many memory decks, native capability tags, stronger tag ECC, repair structures, power delivery, and tight cross-tier alignment.
Repair must preserve the fixed-latency contract and the island binding rather than merely return the nominal bit count.
If usable yield or test time is poor, the architecture can be functionally correct and commercially impossible, with no external module or commodity memory vendor available to absorb that risk.

**Evolution remains proof-gated even where initial construction is modular.**
A component whose implementation changes under a stable contract can often be re-certified locally, and the design has a fast containment path while the full fix is proved.
A change to a semantic anchor, capability encoding, protocol grammar, memory map, leakage model, or shared interface reopens the seams above it; support for a new radio generation or memory technology may also require new silicon.
This is the security benefit of freezing the machine and the operational cost of doing so.
The risk is not merely slow feature delivery: it is a long degraded interval after the outside world changes in a way the frozen assumptions did not anticipate.

**Native installation still pays roster-level work and a boot.**
R-13-028's fixed packages avoid construction and package-local CIC checking for
unchanged artifacts whose exact proof context remains admitted. That does not
make an install proportional only to the changed package: object hashing,
concrete-layout TAL, fresh modular linkage/instantiation, placement,
initialization, wiring, the handler graph, scheduling and global resource checks
still cover the resulting roster. A native
package change remains a generation activated at boot (R-13-001a), so its visible
cost includes restart and restoration of declared durable state.

The proof-reuse boundary also has an implementation cost. A package-local theorem
must expose the contract premises the fresh composition check discharges, and
reuse must authenticate the prior checked-set root, bind exact proof and checker
contexts, and commit new evidence atomically with the generation. A host cache or
successful artifact hash cannot supply the missing modular correspondence,
TAL/CIC consumers or resident target joins in
[the production handoff](../implementation/contracts/production-admission.md).

No device turnaround figure establishes how much this work costs. The
[toolchain residency report](../performance/toolchain-residency.md) carries host
sizing evidence rather than a conversion to device latency. Q9 measures the
holder's turnaround, M1.10 and M6.10 own the resident implementation, and Q31's
[package-layer comparison](../implementation/comparisons/package-layer.md)
measures capacity and timing against optional replacement-artifact optimization.
Fixed package spans and retained exports may spend scarce memory; the default
construction boundary supplies no measured claim that those costs fit.

**The largest unknown unknown is correlation.**
The bespoke memory, capability dialect, compiler path, static kernel, scheduling model, package format, and server ecosystem are often justified independently.
They are not independent bets.
Most depend on the same premises: workloads can be bounded ahead of time, fixed latency is affordable, offline composition can replace adaptation, and enough optimized code can be recovered without dynamic machinery.
If one premise fails at product scale, several layers can fail together: the memory plan no longer fits, the schedule no longer admits, the compiler cannot hide the latency, and compatibility offers no substitute implementation.
The project is strongest when it deletes one mechanism after another from a proven base; it is weakest where several novel mechanisms lean on the same unmeasured physical or workload assumption.

**Concurrency is available on the authoring and not on the premises, which is the correlation above read forward into the evidence programme.**
[The implementation plan](../../PLAN.md) separates a lane's write boundary from the machine it runs on, and is right that isolating files and build trees isolates no CPU, so its fan-out is priced in wall time rather than in correctness.
What that pricing does not reach is what comes back.
An item is separable when its inputs, its write boundary and its acceptance predicate are separable, and none of those is the premise it stands on, so lanes dispatched independently against a shared premise return results a single refutation retires together, and the paragraph above is the list of premises broad enough to do it.
Concurrency therefore buys calendar time, and it buys independence of outcome only where it does not share the premise: that is what separates an independent implementation attacking a semantic anchor from a second lane authored out of the same one, and adding lanes is not what produces the early falsifiers [the assessment below](#overall-assessment) asks for.

### Overall assessment

The architecture is unusually coherent, and many of its bespoke choices are defensible when judged one at a time against the stated goal of minimizing trust.
The criticism is that local defensibility does not establish global practicality.
The strongest idea here is a capability-confined, proof-admitted machine whose authority and resource use are explicit; the weakest is that the cleanest local restriction must remain the best global architecture after enough other restrictions have accumulated around it.
Higher-transistor-count all-SRAM is the cleaner memory design if the useful workload fits and is not a demonstrated escape from the capacity constraint; two explicit memory classes are not intrinsically a mistake; making an unqualified one mandatory while closing off mature physical alternatives is the much larger gamble.
Centering the primary workload target on laptop, power-user desktop, multimedia, gaming, web browsing, and server (web/database/storage) performance — while keeping resident local AI supported on-die via the M-class matrix track ([IME/VME/AME](architectural-alternatives.md#m-class-matrix-architecture-and-the-20252026-risc-v-matrix-tracks-ime-vme-ame)) and booking frontier-scale local AI offload to a modular Taalas-like inference appliance under Q24 — narrows that gamble from the demand side, while the four physical and packaging routes evaluated in [Single-latency-class high-capacity SRAM ("The Holy Grail")](architectural-alternatives.md#single-latency-class-high-capacity-sram-the-holy-grail-re-opening-one-class-all-sram-realizations) (FEOL-before-Cu sequential-3D crystalline 6T SRAM under R-17-061a, hybrid FEOL-Si-latch + BEOL-IGZO-pass-gate 6T SRAM, all-n-type `4T2R`/`6N` oxide static latches, and full-field $858\text{ mm}^2$ or reticle-stitched $1600\text{ mm}^2$ monolithic silicon) attack it from the supply side under Q6.
The golden-model concern belongs beside that gamble: the convenient thing that executes is not automatically the thing that ships, the distance between them holds much of the hardest work, and it is minimized before the components that must cross it multiply.
The programme most needs early falsifiers rather than further obligations: a qualified dense-memory macro exercised at the bandwidth and energy point local inference needs, a production-path vertical slice connecting the executable specifications to real device binaries and RTL, and independent implementations that attack the semantic anchors rather than merely agree with them.
Until those exist, the design's conceptual beauty is real, but it is the beauty of a conditional construction whose hardest conditions are physical, economic, and ecological rather than logical.
The consistent course is a smaller, measurable appliance and a real implementation chain, no promise yet of a general personal computer, and no acceptance of architectural purity as sufficient justification for a device that cannot comfortably perform the work used to justify building it.

## Proof research and the premises it can remove

**Cryptographic proofs need a claim-specific premise record.** R-05-162a separates computational conjectures, idealized models and concrete attack estimates. R-17-049e and R-17-049f require the corresponding games, oracle access and parameter evidence; naming MLWE alone cannot carry a concrete security estimate, and naming a random oracle cannot establish a concrete hash instantiation. The [crypto research record](../assurance/proof-reuse/crypto.md) distinguishes these obligations and the different hash properties consumed by storage, boot and signatures. Q28a owns the first concrete dossier and the confidentiality-horizon review. An attack paper, a refuted attack heuristic or a revised quantum resource estimate is evidence to assess, not a measured migration deadline or a security proof.

**A smaller proof theory earns its price only if it checks the required corpus.** The [CIC qualification](../assurance/cic-checker-qualification.md) requires the selected syntax, computation rules, metatheory and serializer correspondence to be stated together. A well-founded-eliminator route may remove a particular guard-checking obligation, but only with its own soundness argument and a checked account of the proof terms it can express. M6.2b-0 owns that decision and its foundation work; Q28 does not price it again. Research-scale formalizations show that large collaborations can finish difficult proofs. They do not measure this project's kernel, compiler or refinement work, so the [foundation evidence](../assurance/proof-reuse/foundations.md) changes neither the calibration nor the estimate by itself.

**Admission soundness does not promise practical completeness.** R-17-038 records the service cost of bounded checking, and the [TAL](../languages/typed-assembly-language.md) fixes a closed-numeral side-condition language rather than an unrestricted arithmetic solver. A correct artifact can still exceed the declared proof or checking budget. The contract must retain the finite grammar and resource refusals when the language grows; a generic complexity result about a richer language neither proves this fragment intractable nor authorizes extending it.

**Composition research supplies methods, not this machine's missing composition.** Trace-relating secure compilation already provides ways to state and compose preservation across different observations. R-05-161 and R-17-064 still owe concrete relations between this tower's observations, compatible attacker contexts, and a reviewed account of the channels in scope. The [language reuse record](../assurance/proof-reuse/languages.md#trace-relating-secure-compilation-and-composition) supplies the source boundary; U-25 owns the compiler seam statement under Q28's ownership map, while the whole-tower linking proof remains outside that slice. No literature survey establishes that a completeness theorem for all physical channels is available, or that no relevant compositional theory exists.

**Packing, entropy and parser agreement have different missing premises.** The [memory research agenda](static-memory-research.md) distinguishes classical dynamic storage allocation from this machine's ownership, alignment and bank constraints; Q5b still owes a feasible placement for the actual workload. R-15-241ca and the [TRNG source contract](../hardware/trng-source-model-contract.md) make finite entropy, independence, leakage and accumulation bounds prerequisites to any statistical-extraction credit. Q28b owns a finite extractor qualification; S5 keeps supplier characterization. R-17-016b makes peer agreement an artifact-access and correspondence problem, and Q28c tests a cooperating peer within a declared bounded language. Neither source independence nor publication of our grammar discharges the corresponding obligation alone.

## Selected operating-system research

[Q49](../../PLAN.md#q49) qualifies bounded trials using the local proof and
implementation owners. A donor's result counts at the boundary its theorem or
experiment actually observes.

- **Observed authority needs complete state and named effects.** The [snapshot comparison](../assurance/proof-reuse/hardware.md#capability-reachability-from-a-development-snapshot) adds shortest capability paths to the static composition review. R-08-005b and R-15-074 govern which capabilities a load delivers. R-08-006/R-08-007a require the boot, saved-context, grant and device holder inventory before reuse. A sealed entry can confer a service effect even when its private memory is unreachable by loads. Q49b therefore binds any such effect to an observed local call and applies the [switcher comparison](../assurance/proof-reuse/hardware.md#hw-20-griotte-callreturn-and-relational-compartment-reasoning). Q49a and Q49g's completed accesses supply workload evidence. Q49b still needs a complete stopped-state producer.
- **The switcher proof starts at a loader-final state.** The [November Griotte result](https://cheriot.org/verification/2026/11/24/griotte-verification-effort.html) reaches the upstream CHERIoT switcher and its exception and context paths. R-15-069 maps the initial-state premises and a bounded call into the local ABI. R-07-020 and R-07-040 require local evidence for abandonment at a timer cut, cleanup before reuse and the synchronous kernel-fault outcome. M4.4 consumes those cases under the exact [proof-edition comparison](../assurance/proof-reuse/hardware.md#hw-20-griotte-callreturn-and-relational-compartment-reasoning).
- **A decoded register address supplies one premise of a device transition.** R-05-083 covers generated field accessors. The [device comparison](../implementation/contracts/device-registers.md#device-protocol-and-route-comparison) joins independent decode, bus effects and protocol progress through acknowledgement. The Q49c witness supports the R1c-ii/R2 integration. A generated register sequence or independently collected trace can exercise that evidence. R-18-010 still governs the refinement, with separate persistence and timing evidence at the backend.
- **A response bound needs the publication, the visit and the terminal event.** R-12-096 makes an acquired index authoritative. R-07-029a and R-11-006 bind calls and schedule visits. Q49d's bounded C checker supplies interleaving diagnostics. Q49e-ii binds publication and completion to machine events and charges service and visits to the signed schedule. The [interactive timing proof](../assurance/proof-reuse/systems.md#sys-interactive-timing-event-bounds-at-machine-code) gives a machine-code precedent. For Q23, [Welder](../assurance/proof-reuse/systems.md#sys-welder-compositional-reconciliation) makes each phase dependency's progress assumptions explicit. Both local arguments need finite service and fault premises.
- **State ownership and callback effects must survive transport.** R-05-161 requires concrete seam observations and R-05-164 limits assumptions. Q49e-i keeps installed bytes, the resolved target and slot ownership distinct. For retained reads, R-10-006a/R-10-006b require exact version, authority, common metadata traffic and retirement behavior. Q49e-iii uses the [observable callback specification](../assurance/proof-reuse/systems.md#sys-cris-executable-effects-with-ownership-assertions) for one read. [Tulip](../assurance/proof-reuse/systems.md#sys-tulip-permissioned-state-machines) supplies a way to let one owner append while another relies on an immutable prefix. The local case still requires cross-version and late-completion refusals and a complete metadata-write observation.
- **Allocator gains depend on declared demand and completed reuse.** R-08-047b fixes class geometry and requires exact bounds and zeroing. The [pool comparison](../implementation/static-memory/literature.md#matched-comparison-and-acceptance) uses size-class trees only to propose composition-time layouts. Prepared stock counts only already assigned slots whose holders have discharged and whose zero pass has completed. Q49f requires an improvement under admitted demand with preparation, metadata, outstanding holders and worst-case service charged to the existing envelope.

## The hardware assurance tier

The design leaves every isolation boundary dependent on CHERI. Failures in the
shared capability mechanism, including monotonicity, revocation or tag handling,
can therefore affect multiple boundaries. The full argument needs the CHERI-TAL
soundness theorem and the RTL-to-Sail refinement. Their open premises are listed
in the [crown-jewel inventory](../assurance/crown-jewels.md).

R-01-002a and R-01-002b require the hardware claim to name its tier per core.
Conformance, equivalence and netlist checks support evidence-tier claims. A
core reaches theorem tier when its unbounded refinement is admitted. Any release
still requires software certificates and the certifying admission pipeline.
R-03-006 applies the same tier distinction to defended threats, and R-18-010
stages the refinement. [Goals](../requirements-register.md#1-goals),
[threat model](../requirements-register.md#3-threat-model),
[realization](../requirements-register.md#18-realization)

A reviewer must check the tier in the device's attestations and public claims
against its admitted evidence. The checker verifies document bindings. The
review gate judges whether each claim follows from the evidence.

## The remaining production chain

**1. Production composition and its assurance chain remain open.** The
[completion log](../implementation/completion-log.md) records implemented
components and the evidence for each. For example, the scalar restart campaign
observes the kernel, supervisor and copy service together on the development
target. The fixed-package observer replays exact development images. Those
records identify the remaining authenticated handoff, qualified producer and
full-roster replay work. Q10 still owns the end-to-end product judgment.
[Scalar restart and service effects](../implementation/completion-log.md#m44b-i-bind-scalar-restart-and-service-effects),
[fixed-package image replay](../implementation/completion-log.md#m71a-i-observe-and-replay-exact-fixed-package-images)

### How to read proof evidence

A Gallina statement artifact defines a property over specified data and
semantics. Its witnesses exercise the statement, for example by inhabiting its
hypotheses or distinguishing a rejected case. A product proof also has to bind
those definitions and hypotheses to the maintained executable, binary or
hardware. Some proof modules already establish functional and protocol results
for their reference definitions. The
[crown-jewel inventory](../assurance/crown-jewels.md) records the concrete
premises each theorem target still needs.

The proof gate inventories compiled constants, checks claimed theorem types
and assumptions against the declared set, and runs the kernel recheck. Consult the
[portable proof receipt](../../proofs/proof-evidence.json) for the audited
revision. The assumption audit uses the exact set declared under R-05-164.
R-05-166 separately requires non-vacuity evidence.
[Proof gate](../../tools/README.md#current-evidence-and-generated-documentation)

The [semantic transport theorem](../../proofs/ApexTheorem.v#SemanticTransport)
relates inputs, adversary contexts, assumptions and released observations. The
[apex field-binding map](../assurance/field-bindings.md) records the remaining
concrete bindings. Q46c retains the repair's cold hosted acceptance.

## The review gate audits its own reflection

**2. The gate is referential and the risk is semantic.** [§5](../requirements-register.md#5-languages--verification)'s release gate exists because "a proof against a wrong spec verifies perfectly," and R-18-034 states plainly that the gate "audits the register rather than this prose," so an unverified extraction stands between the reviewer and the design of record and is declared the authoritative object. That an automated checker cannot decide whether a statement is the *right* statement is a property of checkers, not a repairable defect, and charging it as a gap would be a category error. What is chargeable is the residue, in three pieces.

**The instrument is strong and the wrong shape.** `check.py` checks **referential integrity**: cited bookmarks resolve, requirements carry traces, no view drops a requirement in its bearing subsections, no asserted count disagrees with its artifact, no document carries encoding damage. Its reach includes this document: every count asserted here is anchored in the checker's registry and recomputed, so an edition of this critique cannot quietly disagree with the artifacts about a number. A requirement can nonetheless resolve perfectly, trace perfectly, appear in every view, count correctly, and state the wrong thing.

**Face one: part of the review budget is spent on the document rather than the machine, and the class wants a tag.** A class of acceptance criteria is discharged by inspecting the prose rather than the artifact: *"the axiom is stated in [§6](../requirements-register.md#6-trusted-computing-base) and [§17](../requirements-register.md#17-residual-risks), not implied"* (R-06-014); *"the consent TCB is named in [§6](../requirements-register.md#6-trusted-computing-base) rather than hidden in userland"* (R-06-018); *"the cost is booked rather than omitted"* (R-12-020). These entries are **not** defects under R-05-153: that rule catches a claim that cannot be restated as an atomic, testable requirement, and "the consent TCB is named in [§6](../requirements-register.md#6-trusted-computing-base)" is atomic and testable by inspection, which is a test. The defect is one layer over, in R-05-152 making the register the audited object: a criterion that is a fact about the commentary spends the gate's scarcest resource, a reviewer's attention on the one pass that decides whether the specification says the right thing, on editorial hygiene. The repair is a **tag rather than a defect entry**: mark the spec-hygiene entries as such, so the review can price them instead of discovering them one at a time.

**Semantic review is revision-specific.** A review of a prior edition does not establish that the current corpus says what its authors intend. Changed requirement/prose pairs need the independent reading the co-read workflow records.

**Face two: the extraction-defect list opens on the wrong axis, and its own stated class is empty.** The list is empty, and the register is right that "an empty list is not the same as a swept one." But look at what the list is instrumented to catch. Its findings arrive from building a derived view and machine-checking it, which reports an enumeration two documents disagree about, never a passage that would not decompose, because nothing re-reads the prose against that question. **R-05-153's actual class, a normative claim that would not decompose, has zero entries**: no requirement has yet been booked as standing for a passage that resisted restatement, and face one's entries are not the missing ones, because they decomposed fine, into requirements about the document. So two readings stand. Either the prose was atomic throughout, implausible for a document whose [§17](../requirements-register.md#17-residual-risks) entries routinely run five clauses deep with three parenthetical qualifications, or the extraction **accommodated** the prose where it should have confronted it. The register does not claim otherwise: its standing instruction is that sweep 2's question "has not been asked exhaustively, so further instances should be assumed present rather than absent." The channel that reports what the *prose* refused to decompose is not running, and an agenda drawn from enumerations alone means the meeting R-18-035 calls the review gate's agenda has barely started.

**Face three: the derived views can be wrong in the half nothing checks.** [crown-jewels.md](../assurance/crown-jewels.md) is declared "Normative as a **view**." The *quantitative* half of that class is closed the only way such things close: `check.py` classifies each inventory row, checks membership against the register, and computes the coverage matrix's standing from those rows. Deliberately presented current figures are checked against their owners. The *qualitative* half, which is most of it, is untouched: whether a row's `partial` is doing work `not authored` should do, whether a cited requirement is the *right* ground, whether a discharge mode in [coverage-matrix.md](../assurance/coverage-matrix.md) reports what its cited requirements actually carry, invisible by construction wherever the claim names no place. Every artifact that arrives widens that surface, machine-checked for **presence** and none for **truth**, and a view is normative whether or not it has been read. The only lever this finding has is substitution: *whether R-17-030a's seams are the right ones* is not answerable, but it is **replaced** by a mechanical question it implies, whether every requirement using the vocabulary of refusal is conferred or dispositioned (finding 3). The matrix is where that lever's reach is easiest to read and hardest to extend: one of its discharge modes, `residual`, names [§17](../requirements-register.md#17-residual-risks) rather than a construction, so a cell reporting its remainder as booked there is decidable against the section it names, while the rest of the vocabulary names constructions and stays a reading. That substitution is available wherever a qualitative claim has a lexical shadow it can be held against, and most of the list above has none.

**3. A membership claim is decidable against its own members and undecidable against the world.** R-17-016 closes the crown-jewel list by conferral: membership is asserted by each requirement that has it, [crown-jewels.md](../assurance/crown-jewels.md) is the one place the conferrals are collected, and `check.py` fails on a conferral with no row or a row with no requirement. R-17-030r and R-10-013a carry the identical rule: a requirement specifying a mechanism whose failure action is to stop records the refusal against itself on a `· Fail-closed:` property line, a requirement placing state under the monotonic counter records it on a `· RoT-fresh:` line, the R-17-030 seams and R-10-013 collect them, and the checker fails on a conferral no collection carries and on a seam standing under no conferral. The conferral-to-collection relationships are decidable in both directions. What no checker can grep for is not membership; it is the *predicate*, and conferral does not need to.

**Conferral closes completeness for none of the three sets, and the registers say so.** A specification that ought to confer crown-jewel status and does not is exactly as invisible as a refusal that ought to confer and does not; what conferral closes is the *collection's disagreement with the requirements*, which is the smaller property. Each register claims the decidable half in its own text and declines the other, which is the only honest form of the claim.

**The machinery is not the result, and a completeness convention fails exactly where it is most expensive.** Against the completeness residue the checker carries the only instrument available to it: the vocabulary of refusal is over-approximated across every requirement body, and each candidate it catches must confer, be collected, or be dispositioned by name with a reason. The scan earns its keep: the seam register carries four members the enumeration alone missed, and one of them is the sharpest member in it. **Every fault detector on this machine answers detection by stopping** (uncorrectable ECC, tag integrity, the control-flow signature on the three protected sequences, the sentinel's lockstep comparator, the environmental sensors, residual synchronizer failure), each of them right to stop, and the adversary who provokes them is the radiated-EMI and electromagnetic-fault-injection adversary [§3](../requirements-register.md#3-threat-model) admits by name and [§15](../requirements-register.md#15-hardware-platform) shields against. A probe held near the enclosure stops a device that is behaving correctly, needs no software access at all, and gives R-17-030l's life-safety composition a fourth cause: a user who cannot place an emergency call because a detector caught an injected fault. The other three members are the entropy health test, whose sole failure action is fail-stop and whose meeting is every operation needing fresh randomness; the display path, whose visible blank is a caught fail-stop on the surface the consent prompt is drawn on, reaching denial of the prompt from a direction the compositor seam does not cover; and budget admission refusal, which also costs R-17-030e its claim to be the only member whose denial cannot reach a running unit.

**What stands is the residue.** The vocabulary agenda is lexical, proves no totality, and is defeated by an author who rewords rather than decides; the dispositions are judgments recorded in a tool; neither is a quantifier over the semantic predicate, because there is none to build. So the only thing worth building is the agenda that forces a person to decide, on every run, for every candidate the vocabulary can reach. The fail-closed, RoT-fresh and formal-discharge agendas carry the recorded candidate dispositions. The RoT-fresh dispositions identify entries that enforce the floor or provide the counter without placing state under it; those judgments record the review evidence for an enumeration closed by convention.

**The absence register checks removed structures; retained fetch reach has its own criterion.** The static-path buffer passes R-15-104's stream-dependence test, while Q11's R-15-104a checks the complete requested footprint against current PCC authority and the executable physical map before fabric issue. A request outside that authority produces no run-ahead traffic. Queued authorization and returned data cannot outlive a PCC authority change unchecked. Depth has no independent frozen cap, so additional finite depth still owes the same stream, timing and pipeline-drain obligations. The range rule adds no absence row and no fence-cost magnitude: already-issued requests remain outstanding until completion or cancellation, and refusing endpoint reach supplies no completion bound. Q11 closes the range decision; the implementation and its timing evidence remain the RTL and timing-model owners' work.

## The opposing artifact, and the instruments it waits on

**4. The floor exists and most of its instruments do not.** The register states what the first release does for a user: seven active named workload members (item `(vii)` retired; numbering preserved) carried together on one composed configuration (R-18-004a), five capacity, bandwidth, and area comparisons pricing them (R-18-004b), a demonstration set fixed before the candidates are known (R-18-004d), and both bound to the parameter exploration as hard constraints that prune rather than price (R-15-109a), all stated on the branch where R-15-163's grading does not return so that a materials result adds headroom and never defines the floor. Four clause classes fail before any cycle magnitude exists: the two per-class residency comparisons against the composed roster's own measured footprint, the roster's completeness, the declared ceilings read against their floors, and the format-and-descriptor enumeration. A deletion that costs capacity, or that costs a payload the handler that would open it, is contradictable on the composed system, which is a negative result the method could not previously produce at all.

The rest of the floor is stated against artifacts nobody has built, and R-18-004c books which gate decides each clause rather than letting the clauses read as decided: the schedule R-11-017 emits for every schedule-derived clause, [crown-jewels.md](../assurance/crown-jewels.md) row 15's latency magnitudes for every cycle-valued one, R-15-247m's qualification of a macro nobody has built for the second-class supply figures and the per-island grant, and the design-space exploration [PLAN.md](../../PLAN.md) schedules no item for. Energy is a declared per-mode figure rather than a clause, because no pre-silicon artifact reaches joules and the plan carries no tapeout, shuttle, or silicon item at all.

So the ledger runs both ways on capacity and completeness and still one way on time, power, and area. The residue this finding names is not a missing product floor but a floor whose falsifiers are concentrated in the one gate that exists, and whose remaining falsifiers are hostage to the same two unauthored crown jewels the rest of this catalogue counts: the deletion that costs *cycles* is contradictable exactly when row 15 is written, and the deletion that costs *joules* is not contradictable by anything this plan schedules.

**5. The cache deletion depends on an unauthored physical premise, and the premise is now two constants rather than one.** Flat per-class access latency is what replaces DRAM's row-buffer variance and turns the worst-case memory-access term into a fixed constant (R-15-163, R-15-164, R-15-247), and *deterministic* does not imply *fast*. The magnitudes that decide whether either constant is livable are [crown-jewels.md](../assurance/crown-jewels.md) row 15, *the timing-annotated Sail model's latency magnitudes*, status **not authored** (R-17-041, R-15-095, R-18-024): the table exists and carries a row per operation class, and not one figure in it is measured. The static hierarchy with fixed per-region latency classes that a poor result would otherwise want as its fallback is already the design rather than an escape from it: R-15-247 makes main memory two static latency classes under one placement discipline, assigned at composition by the memory plan that already assigns banks (R-08-012a, R-08-012e), each entering [§11](../requirements-register.md#11-updates) as one architecturally visible constant, with no cache, no migration, no wake-on-access, and no promotion between them. So the escape route is spent, and the exposure widens in the same act: there are two constants to be unlivable rather than one, and the second class's four are additionally hostage to R-15-247m's qualification measurement of a repaired megabit-class macro that nobody has built (R-15-247n, R-15-247s).

## The theorem tier covers the hardware nobody has written

**6. Single-prover purity holds exactly where nothing exists, and is abandoned where artifacts do.** The Kami/Kôika Coq refinement is "the only unbounded vehicle" (R-17-039) and is authored **for the net-new blocks that have no legacy RTL**: the capability/tag-carrying DMA fabric, the TDM NoC, the fixed-function sequencers. Those blocks do not exist. The cores that *do* exist (CHERI-CVA6, Ara, Gemmini) close by riding "Sail-generated SystemVerilog plus commercial FEV," which R-17-039 concedes "trusts the equivalence tool," or by a deferred proof over shipped SystemVerilog conditioned on "**if** a foundational Verilog-semantics account matures" (with open-source `CIRCT` `circt-lec`/`circt-bmc` available as a second non-commercial instruction-slice equivalence check).

The absence contract has the identical shape: Kôika blocks close in-prover as a predicate over the Coq term; imported cores close on "a structural **audit, not a theorem**." [absence-contract.md](../hardware/absence-contract.md) states this plainly, and states that day one *is* the imported-core half, "which is exactly the half that closes on audit" — and neither structural table-absence (`A-01`–`A-22`) nor single-trace functional equivalence by itself proves a 2-safety relational constant-time non-interference property (`R-15-100`, `LeaVe`/`RTL2MµPATH`) over in-order pipeline forwarding and arbitration.

The composed statement is uncomfortable and is nowhere made: **the strongest claims this design makes about the processor it will actually run on rest on a commercial tool's say-so and a netlist search, while the Coq tier (the whole argument for the single-prover discipline) covers only hardware that has not been designed.** That is not dishonest; both halves are booked. It is unassembled, and assembled it says the trust story for the CPU is evidence-tier for the foreseeable future. The absence contract's day-one availability, which [§18](../requirements-register.md#18-realization) celebrates, is availability of the *weaker* discharge form. R-01-002a names the evidence-tier vehicles where G2 is claimed, so the *isolation* claim carries its tier; the observation here, that the single-prover discipline's own tier covers only blocks nobody has designed, is stated in neither [§17](../requirements-register.md#17-residual-risks) nor the absence contract. The tier is carried by the claim that rides the hardware and not by the argument for the discipline that is supposed to underwrite it.

## Booked but open

**7. Duress books its own failure modes and not the dynamic that creates them.** R-17-054's third limit books the honest half: the erase is "a countermeasure rather than a guarantee," it protects future recoverability only, which concedes the adversary who images the device first and compels second, and it is irreversible on accidental entry. R-17-030h carries the seam, stating that the erase is irreversible on the wrong side of a human protocol this design does not model. What neither books is the dynamic a publicly specified duress feature creates: an adversary who knows the feature exists compels *both* credentials, or watches for the erase and escalates against the person rather than the device. The mechanism's real protection is that human protocol; the document names it as unmodeled without saying what its failure costs; and the erase is irreversible on exactly the side where the coercion continues. The entry is narrow and it is not closed, because overclaiming this feature endangers the user who relies on it most.

**A backup gives the holder recoverability and gives the coercing adversary a second target.** The design multiplies the ways a holder loses data: storage keys live in one on-die root that erases under duress, crypto-erases on the way to repair and stops on an uncorrectable fault. R-10-038 answers with a holder-keyed copy that carries no authority and no fresh state (R-10-039), and R-17-054a books its price: the copy sits outside the duress erase, the lock state and the attempt counter. That sharpens finding 7's dynamic rather than adding a new one, since an adversary who knows backups exist compels the recovery secret as readily as the credential, and the erase protects nothing a backup holds. Migration rests on the holder confirming the receiving device's roots on the trusted path, a consent act that inherits the comprehension residual R-17-013 books. Q42 owns the contract; the service, the screens that show the recovery secret and the migration session are priced when it lands.

**8. Physical and sub-partition side channels grow more load-bearing as the device model grows more adversarial.** Probe-level power/EM beyond the masking theorems' model, TEMPEST coupling, RF fingerprinting against link-layer unlinkability, macro-internal and inter-tier coupling, and the event-driven sensor readout's data-dependent timing are all booked (R-17-003b, R-17-055, R-17-058/059) and none is closed. The *seized-and-once-unlocked* and *duress* cases put a physical adversary in scope **by design**, which raises the weight of exactly these residuals. R-17-059 states the sharpest version itself: "the design has **no defence-in-depth layer beneath the package boundary** on the memory path … and if it is ever judged wrong there is no second mechanism behind it." That is the dominant fact again, at the physical layer, stated by the document against itself, and unlike the isolation tier it has no ladder, because a package boundary admits no staged discharge form.

The second static latency class adds two residuals here rather than inheriting any, and both are worse in kind than what this section already carried, while first-class and crown-jewel SRAM now also explicitly book stationary `RETAINED`-mode **Leakage Power Analysis (LPA)** (R-17-058) across long locked standby intervals (R-15-189b) and R-15-184/`sigma_disturb` explicitly bounds intra-bank 2T0C capacitive read/write, prolonged-row-assertion (`RowPress`-analog $C_{\text{gd}}$), and shared-column write-bitline (`WBL`) disturbance across the retention window (`R5`). **R-17-058e is the sharper of the two**: the class's refresh is a read-and-rewrite of every cell running unconditionally and periodically over the whole array, so a power or near-field probe yields a recurring whole-memory Hamming-weight readout **with no access induced at all**, which is the only member of this class that needs neither software nor a request to provoke. Its reach is narrower than the array and the narrowing is real rather than a mitigation, any optional host-resident model weights being public; what it bites on is the user-derived fraction—framebuffers, decoded media, interpreter arenas, workspace pools, and KV cache when optional host inference is composed. It is why R-15-189m's disclosure claim is stated of the rail rather than of a domain's current. **R-17-058f carries the unprotected plaintext window**: its confidentiality-relevant duration is a qualification result, not the minimum retention time needed for correct operation. R-15-247d/e/q govern authority discharge and orderly mode exit; they do not erase data or guarantee completion after abrupt loss. R5 and R5a own the actual bulk, first-class and key-storage measurements. Both classes' exposure windows remain unqualified. [Remanence threat decision](../hardware/remanence-threat-decision.md)

The analog leakage claim depends on the probing model's fidelity to the die.
The inventory records a partial model with composition and reduction results.
The remaining work includes semantic review, correspondence with the masked
netlist and silicon characterization. A proof over the model can miss leakage
from physical effects outside it. [Probing-model status](../assurance/crown-jewels.md),
[analog residual](../spec.md#r-17-058a)

**The detector of the injection itself is the least verified detector on the die.** Every other fault detector here acts on a fault's effect. R-16-008g's supply, clock, timing-margin and light sensors, the class OpenTitan's Earl Grey top carries, act on the excursion that delivers it, and outside the three protected sequences they are the only continuous detector of a fault in the RoT's own logic, against the adversary the seized-device and duress cases put in scope. They are the right trade in the design's own currency: detection only, no architectural state, no ISA surface. They buy none of the claims the rest of this catalogue counts. The sensors are analog circuits specific to a process, outside every model here; their thresholds and coverage are characterization results; the transient datapath strike stays at R-17-058b; and each sensor is one more member of finding 3's composition, a trip a probe can provoke. Q41 owns the contract and the characterization plan, and names the circuits as an external prerequisite rather than pricing them.

**9. Three budgets are well-posed and none names its figure.** R-17-035 splits containment (fast, monotone, no proof) from remediation (proof-gated) and budgets *the window*; the quantity in which repeated forcing of the degraded subset is visible is **windows per unit time**. R-03-007/008 put denial in scope and R-17-030m supplies the quantity: entries into containment are budgeted as a rate and recorded as an attested countable event class rather than absorbed as containment succeeding, and the `B-06`×`P-5` cell reads `proved / detected`, the honest mode for it. What is open is what the ceiling *is*. The obligation says the quantity must exist and be recorded, no requirement names a figure, and a well-posed budget with no figure in it is materially better than an unposed one and is not the same as a closed one.

**The second instance is the counter's, and its unstated end is the one that binds.** R-10-013d computes the sustained epoch ceiling from the monotonic counter's rated endurance and the target service life, refuses a composition whose declared commit rates sum past it, and reserves a platform share no application rate can crowd out, which is the same well-posed shape from the supply side. What it does not state is a floor of update generations per device lifetime. Incident response is what spends generations fastest, so the condition under which the remaining headroom decides whether a device can still be fixed is exactly the one the budget's unstated end governs, and a device approaching that end has no specified behaviour because the end is not specified.

**The third instance is admission's, and it is the one every install meets.** R-06-015a puts every proof the CIC kernel checks on the install path under a step and working-set budget, makes exhaustion identical in outcome to a proof that fails to check, and is explicit that the budget is a delivery parameter and not a soundness one, since setting it lower narrows what installs and can never widen what is admitted. That is the well-posed shape a third time. The numeral itself lives in the generation's admission artifact, no entry states a floor or a ceiling for it, and the one direction the register constrains is that exhaustion refuses, so what a device will actually admit is a composer's parameter rather than a platform property. Its two failure directions land on different parties, a figure chosen low costing deliveries and one chosen high costing the user the interval R-17-035a books, and nothing in the corpus decides between them.

## The overview says more than the corpus beneath it

*Closable by writing where a summary sentence outruns the qualification standing deeper in the corpus, and charged to Q1 rather than numbered; such a sentence is repaired at its site and deleted here, so what stands is the overclaim no sentence repair reaches.*

**Naming a cost does not pay it.** Booking a residual is much better than hiding one and does not establish that the residual is tolerable in the proposed deployment, and a proof gate refusing an unusable composition is sound behaviour by the gate and not success by the product.

---

## Rejections whose reasoning is premise-dependent

*Scope for this movement: [architectural-alternatives.md](architectural-alternatives.md) owns dispositions and [inspirations.md](inspirations.md) owns lineage. The open concerns here name their implementation-plan owners and are read against the normative register. Q22 qualifies revocation completion, witness policy, attestation binding, generated RTL correspondence, phase service and storage comparison; R5 and R5a qualify the physical remanence premise.*

A consistent disposition can still depend on an unproved premise. Narrowed claims and explicit acceptance criteria make that dependence reviewable; the assessments below must establish the missing evidence before the corresponding claim can strengthen.

**The single-prover axiom names its ground, and the ground is premised on the theorem this catalogue is waiting for.** R-05-011a grounds the rule on composition rather than on a defect ranking among kernels: T is one linked development, and a constituent discharged in a second logic joins its union only across a semantics bridge nobody has built. That ground depends on T: the apex statement is authored and the concrete linking theorem is unproved, so the reason for holding to one logic is itself an obligation nothing has discharged. What bounds the exposure is scope, not maturity. R-05-011b confines the rule to trust-base membership and maps any citation of it onto one of three commitments taken elsewhere, R-05-011c reads it as one logic rather than one checking program against a design whose own admission runs two, and R-05-016a takes proof diversity in the only direction that costs nothing, a re-check that can reject and cannot grant. Most of the family stands on other grounds once that scoping is applied, and the residue that still turns on the axiom alone is the trust-base half: the seL4 and VeriBetrFS/Perennial re-proofs and R-17-047's Lean-as-checker refusal, all three waiting on the same unproved composition.

The PMP backstop and shadow stack dispositions depend on open CHERI refinement work. The PMP-backstop, IOMMU, MTE, shadow-stack, and initialization-plane rejections all name CHERI as the mechanism the design verifies most deeply, while R-17-039 records the Sail-to-RTL layer as the least-built and notes no artifact at full-application-core scale. R-17-039a sorts them by what the arrow actually supplies: the PMP backstop and the shadow stack's backward edge are hostage outright, hedging one failure on the imported core the three-route ladder reaches last and standing meanwhile on evidence about the mechanism they were to hedge; the IOMMU's ground is the single address space and MTE's is the rule against a statistic, neither of which the arrow carries; and the initialization plane keeps a genuinely disjoint mechanism in eager zeroize, for the disclosure consequence alone. So the disjoint-failure-domain hedge is dropped on the strength of a future artifact for the first pair, R-17-037 books that concentration honestly, and what stays open here is that pair rather than the five. One further reading belongs beside it: a verified primary is not immune to every reason for an independent backstop, since removing duplicate protection shrinks the implementation and its proof obligations without removing specification mistakes, model mismatch, fabrication defects or every transient fault. A second mechanism may share failures and may not earn its cost, and that is a fault-domain analysis rather than a consequence of the primary being verified, which is the assessment Q3's fault-model clause asks for at the touched boundary; it is no argument for reintroducing an MMU as a precaution.

**The in-order core's latency cost still needs measurement.** Fixed memory
latencies make the access budget explicit, while dependent loads still stall.
R-15-015's scoreboard allows independent instructions to execute while a load is
pending. Its effectiveness depends on the instruction dependencies and each
class's measured latency. The dynamic scheduler's added timing state and proof
obligations ground the rejection. Finding 5 tracks both missing magnitudes.
[Evaluated alternatives](architectural-alternatives.md#non-speculative-out-of-order-execution-and-invisible-speculation),
[scoreboard rule](../spec.md#r-15-015)

**Post-loss confidentiality needs the last recoverable copy.** R5/R5a measure the power-loss paths. Q50d requires complete plaintext, key and derivation-state coverage and qualifies the last recoverable copy under the declared physical conditions before a production release. [Remanence decision](../hardware/remanence-threat-decision.md)

*The documents are internally disciplined about booking honest residuals, and most of the weaknesses above are acknowledged somewhere in the text. The charge is that the dispositions cite those premises as settled when arguing against alternatives.*

**Witnessed inclusion alone permits targeted selection.** Q22b qualifies witness faults, persistent state and trust transitions. Q50e requires an independently checkable mapping from a public release identity and declared variant to one artifact, and tests competing histories and offline selection. Private holder compositions and availability retain their separate boundaries. [Publication policy](../spec.md#r-13-023a)

**A fresh measurement needs a session endpoint.** R-12-015c requires the evidence, appraisal, freshness and channel-key ownership to agree on the peer being authenticated. Q22c classifies replay, concurrent-session substitution and relay through another valid device, preserving R-09-025a's software-versus-unit scope. The service's credential role alone establishes neither endpoint binding nor a cryptographic protocol proof.

**A circuit theorem stops where its statement stops.** A formal HDL can prove a source or circuit model while an unverified emitter still determines the RTL sent to synthesis. Q22d tests the exact-output boundary symmetrically across candidate HDLs and records any remaining trusted seam; the later refinement owner must connect the actual emitted artifact before claiming the closing theorem.

## Refusals that are policy rather than isolation

*Some of the compatibility the design gives up is the price of the guarantees it chooses, and some follows from policies stronger than those guarantees require. AA often shows that a proposal violates a commitment already selected, which establishes consistency and not that the commitment is the best trade. This section sorts the refusals by which they are; the calls it raises are Q9's and Q8's, and no disposition is restated here.*

**The losses that are the price of the guarantees.** Unrestricted legacy binaries, arbitrary privileged firmware, unrestricted DMA and transparent execution of uncertified native code each conflict directly with the authority and admission model, and a stock Linux personality is not a small compatibility patch; the absence of speculative execution and of unrestricted cross-domain resource borrowing has a concrete security rationale as well. None of these is casually restored to recover a benchmark.

**Source-level APIs are not ambient authority.** Bounded adapters for useful library interfaces, explicit-context filesystem APIs and familiar typed application interfaces can preserve capability confinement; full POSIX semantics may be the wrong shape, and refusing a useful subset because it resembles an existing API throws away reusable code without establishing an extra theorem. R-04-001a makes standard reuse the default and requires a concrete requirement conflict, measured resource limit or owned implementation gap for each divergence.

**RISC-V compute prior art supports a frontend and runtime workstream.** [The source comparison](../implementation/compute-compatibility.md#prior-art-and-what-it-establishes) distinguishes PoCL and Codeplay's CPU/vector routes, Vortex's different SIMT architecture, chipStar's HIP-to-SPIR-V route and SiFive's RISC-V-host/AMD-GPU demonstration. R-13-018a through R-13-018c select standard source/IR semantics and bounded adapters without relaxing admission, memory, scheduling or hardware absences. Q30 owns the feature audit, certifying OpenCL pilot and HIP/library qualification; source/API compatibility, conformance and full ROCm are separate decisions. The open gap is the complete verified lowering and admitted runtime, not whether a RISC-V instruction set can express compute kernels. A missing proof delays delivery and does not authorize a weaker certificate.

**Computing code as data is not executing newly generated native code, and this reading has been taken.** W^X does not by itself forbid a compiler producing an artifact, a local proof search, or execution inside a verified interpreter, and the design already admits compartment-private interpreter caches (R-14-008c) at a conceded intra-compartment timing variability. The wider ban was a resource and product policy as well as a security choice, and it is withdrawn: R-13-027 makes the toolchain resident and obliges that every generation the device runs it can also produce, R-13-027a composes it into the static memory and time plan as a declared composition mode, R-13-027b puts the signature that makes a local composition installable behind the holder's consent act, and R-02-008 keeps newly built native code out of the running generation, while R-14-013e admits a validated Wasm bundle as interpreter data in a precomposed elastic host. Native self-build is priced at M1.10, M6.10 and Q26; Q34f owns the app host. Neither path trusts the local producer (R-13-013).

**An external authenticator is not necessarily a platform protection authority.** R-12-020's roaming-key exclusion avoids firmware and parser exposure, and a bounded, capability-confined protocol client need give the key no access to platform memory or control. The key's behaviour stays outside the platform's end-to-end theorem, above all for the credentials it holds, which is an honest external-service boundary and not automatically a failure of platform isolation; a separate possession factor also has a value the built-in authenticator does not reproduce, independence from the loss or compromise of this device, and the current choice gives that up on a very broad reading of what counts as a foreign computer.

**Firmware-free does not entail general-purpose software.** A verified fixed-function media block with bounded interfaces satisfies the core authority and verification goals, the design already admitting fixed-function arithmetic, cryptographic and maintenance mechanisms; moving another bounded operation into hardware adds proof work, and keeping it in software adds timing, power, compiler and scheduling obligations, so what is compared is the total cost. The principle against opaque firmware is strong and it does not entail a ban on specialized implementation; Q8 is where a demonstrated bottleneck is weighed against such a block.

**The current dialect deserves a stronger justification than local compactness.** The narrow capability format (R-15-007) has a genuine footprint benefit and the custom instruction representation answers real image pressure; together they forfeit standard binaries, part of upstream validation and tooling reuse while adding local representation obligations. That may be worth it, and the comparator is the entire delivered system and its maintenance rather than a smaller field or decoder. Compatibility supplies independent implementations, testing, replacement components and accumulated failure knowledge, so losing that diversity can lower practical assurance even as the trusted code count falls. Q14 records that cost for comparison; R-15-007 keeps ratified RVY open to an amendment that may change the format and widths.

## Where the documents admit a simpler design suffices

The MultiZone entry is the bluntest: PMP-only's appeal is real and almost entirely about realization, and it is rejected as the base *on the goal function, not the effort function*, so for a goal short of maximal assurance the simpler design suffices and the document says so. KataOS is the foil for that reading, an assurance tier short on every shared axis and shipped. The gen-2 deferrals are the same admission from the other side: barrel multithreading, deferred-fault poison loads, and wider superscalar are all held against the in-order tax binding, so if performance never binds the simpler base suffices, and if it does the base was over-simplified. The capacity ceilings, the graded realizations, and the costs booked for judder, throughput, credential portability, and radio coverage are conceded where they are made, each a limit on the product rather than a defect in the argument.

## App inactivity is not a memory-reclamation predicate

The [workflow literature review](../implementation/workflow-profiles.md) supports finite mode selection but exposes two independent gaps: frozen apps still hold backing, and schedulable endpoint modes do not establish a schedulable switch. R-14-011a and R-14-011b require semantic checkpoint, full retirement, sanitization and checked physical rebinding; R-11-018 now charges carry-in work, first-service gaps and transition memory, while R-11-018a separates workflow recipes from power modes and admits only reachable combinations. Q32 owns formalization, executable integration and measurements, all open. Its comparison includes checkpoint space, continuing messaging services, immutable code, quarantine and restore workspace, so zero private working set cannot be reported as zero total app cost.

Revocation remains necessary for compromised holders and asynchronous references even when source lifetimes are proved. The extra general heap allocator is deferred, not the temporal-safety obligation. New CHERI temporal-safety preprints are comparison candidates with changed architectural premises, not evidence that the existing barrier or its hardware connection can be removed.

## Resident read traffic needs its own ownership contract

Linux's [folio-read proposal](https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/%2B/refs/heads/noref-filemap-read-with-llm) identifies repeated small reads whose lifetime bookkeeping writes one common metadata line. R-07-004's disjoint kernels and R-15-164's absence of CPU caches remove that particular shared-kernel/coherence mechanism. They do not prohibit common counters in a storage service: R-15-029 retains atomic reference counts and R-15-087 orders updates at the memory bank. Software file caching remains possible without CPU caches.

A narrow contract is worth the retained-capacity and ownership proof cost before that service is completed. R-10-006a requires an executable retained-read path whose successful resident reads add no common lifetime or replacement-metadata writes; R-10-006b requires bounded reservations and safe retirement under eviction, replacement and hostile holders. The [contract](../implementation/contracts/resident-object-reads.md) charges both the avoided traffic and the memory/lifecycle cost, preserves authentication at every read and leaves mutable extent accounting intact. Q44 owns the reference, implementation and traffic/reclamation qualification; M5.3d supplies its storage/target join and M5.4 consumes it on the object-reader path. All remain open. No hardware absence or finite write-count witness establishes linear storage throughput.

## Rust library soundness and runtime boundaries

The [FORGE Rust standard-library analysis](https://forge-blog.github.io/posts/rust-std-memory-safety/)
identifies panic during a broken invariant, incorrect caller implementations,
and mismatched assumptions about shared OS/libc state. R-05-100 excludes native
unwinding and nonlocal recovery; R-05-086 through R-05-092 exclude hidden mutable
state, and the purecap, no-MMU target has no Unix signal-stack mapping to unmap.
Those exclusions address the article's concrete panic and Unix mechanisms in
the specified target, not host development tools or extracted execution.
Implementation and proof gaps prevent claiming they are already eliminated.

**Safe source and CFI do not establish semantic callback contracts.**
R-13-013 already rejects a source-lint shortcut, and R-05-031/R-13-012 require
native library memory safety. Their qualification still needs adversarial
callbacks: changing borrowed slices, lying lengths, inconsistent comparators,
search ranges for a different object and false UTF-8 claims. Capability bounds
alone cannot establish logical length or encoding validity, nor exclude corrupt
metadata within one backing object. Tier-2 arithmetic scoping does not license
unchecked capacity arithmetic needed for library safety. R-05-114's callee set
enumerates reachable calls without proving their semantic postconditions or
making synchronous reentry safe.

**Crash-only control flow still needs complete retirement.** Removing unwind
does not discharge an outstanding DMA loan, saved context, peer handle or
registered reference before reuse, and ordinary destructors can reenter on a
normal return. Q22a's bounded barrier evidence is not the kernel/pool/supervisor
implementation join. R-14-013a separately excludes object safety inside Wasm
linear memory; its native host/import confinement remains mandatory even for
guest exceptions, cancellation and reentry.

[Q47](../../PLAN.md#q-assessment-actions) owns the linked-closure inventory,
adversarial qualification and existing proof-owner joins under the
[runtime-boundary contract](../implementation/contracts/runtime-boundary-hardening.md).
It stays open until exact native artifacts and checked safety/lifecycle proofs
meet the predicate. The compiler, TAL, HAL, kernel, pool and interpreter retain
their implementation duties; documenting this disposition supplies no safety
verdict and commissions no upstream library import.

## Redundancy and complexity the documents admit

**Revocation has one mechanism with a completion obligation.** R-08-004 keeps the bitmap/load-filter and background-sweep design. A resident capability can be dereferenced without a fresh capability load, so the bitmap mark cannot itself retire live registers, saved contexts or outstanding loans. Q22a qualifies the bounded completion barrier and reuse predicate; M4.4 and R2 own its single- and multi-hart realization. This preserves the derivation-tree rejection without treating that rejection as a proof of complete revocation.

**Temporal safety composes static and dynamic obligations.** The memory plan fixes placement, the TAL linear and affine discipline constrains admitted code, and the runtime filter, completion barrier, quarantine and sweep govern revoked authority and reuse. R-05-159 requires their conjunction. Q22a must state which guarantees rely on TAL admission and which reject arbitrary machine-code actions; examples confined to the admitted subset cannot establish the broader claim.

**One canonical IDL schema carrying types, wire layout, and flow labels.** A WIT-derived type layer, a FIDL-derived packed wire layer, and first-class flow labels are unified into a single canonical schema (`interfaces/ring-reference.json` → `proofs/RingContract.v`, R-12-010, R-12-013) so no two-formalism translation seam exists, though the combined expressive surface remains real.

**Five retained instruments are kept on performance arguments alone.** Fractional LMUL, three VLENs, vector masking, indexed gather/scatter with segment operations, and hardware divide and remainder each fail the deletion gate on cycles rather than on proof benefit. The rejected-simplifications table records these as judgment calls.

**Three asymmetries a critic can name.** Macro-op fusion is admitted precisely because it is architecturally transparent while other transparent extensions are cut; the sentinel gets the only lockstepped core, since a detector cannot report its own corruption; the eUICC is the sole admitted foreign computer. Each is justified in place.

**Deferred machinery still looms.** Static code overlays and generation-tag temporal safety are both preserved as options, and each would retire a removal the absence contract enumerates: the `Zifencei` exclusion, whose ground is that no runtime write-then-execute consumer exists, together with the deleted on-device loader for the first; the second-metadata-plane exclusion for the second. Both are named in that register against the trigger that would fire them (R-15-100b, R-15-047, R-13-010, R-15-035), so the removals read as contingent on the capacity bets exactly where they are.

---

## Register: weak acceptance criteria

A substantial class of acceptance criteria are documentation-presence checks, consistency citations, tautologies, or existence-of-a-booking checks rather than decision procedures, and finding 2 records review snapshots of its lexical core with their selection rules and names the tag that repairs it. What those snapshots do not show is the distribution, which is uneven and mostly explicable:

| Where | Character |
| --- | --- |
| [§17](../requirements-register.md#17-residual-risks) | Weakest by design, and honest about it: the preamble declares acceptance to be *booked with its owner and scope rather than absorbed*, so nearly every entry's criterion is a presence-of-text check |
| [§15](../requirements-register.md#15-hardware-platform), [§12](../requirements-register.md#12-system-servers), [§5](../requirements-register.md#5-languages--verification) | Largest absolute counts, mixing crisp mandates with bookings and scope statements |
| [§1](../requirements-register.md#1-goals) | Ends rather than obligations, carrying [§17](../requirements-register.md#17-residual-risks)'s preamble device for the three goals that name one predicate and no parts |
| [§3](../requirements-register.md#3-threat-model), [§9](../requirements-register.md#9-boot--root-of-trust), [§11](../requirements-register.md#11-updates), [§13](../requirements-register.md#13-packaging--supply-chain), [§14](../requirements-register.md#14-userland) | Mostly crisp |

The recurring *the [§17](../requirements-register.md#17-residual-risks) residual entry exists* pattern is sound bookkeeping and content-free about the underlying claim.

## Register: the conferral mechanism

**The two registers take opposite directions, and each says which and why.** R-17-030 grows by *addition*, a refusal booked by writing a seam beside the others, so an author with a refusal to book owes a seam of their own rather than an amendment to somebody else's obligation; R-10-013 grows by *amendment* and gates its own conferrals, its sentence being a budget over a counter with a rated endurance rather than a roll-call of members. The asymmetry is the design and not an oversight, because the same direction on both would either put a roll-call inside R-17-030, which R-17-016 forbids as a second statement of membership free to drift, or let the counter's budget grow one entry at a time with nobody reading the total.

## Register: machinery cost

**Letter-suffixed entries record insertions.** The register's coverage section derives their count from the entries. Prose-order numbering with permanent IDs preserves references through those insertions; reviewers can use the entries and their history to assess edit rate against review stability.

**The register and [spec.md](../spec.md) are two sources by measurement rather than by default, and the obvious repair is refused on stated grounds.** Deriving either document from the other is evaluated and declined. The transclusion measurement is recorded in [tools/vos/coread.py](../../tools/vos/coread.py): the median shingle overlap between an entry and the prose it spans is low, no pair approaches identity, and the two bodies of text are of different orders, so the documents are one obligation written twice on purpose and there is nothing to transclude. Entry order is not spec anchor order, and the register's subsection headings occur nowhere in spec.md, so an embedded source block would need hand-authored order and subsection keys, which is the position encoding the register's file layout already supplies. `check.py --fix` writes its repairs back verbatim from the served text and the selftest requires the tracked tree to stand at that fixpoint, so any generated *tracked* document puts the generator and the repair in a standing write conflict. And the register is already the sole authority: its identity is register-held at R-05-152 and R-18-034/035, and everything mechanically derivable is machine-held by the K-rules. The one direction that is sound is register to generated view, which [run.py view](../../tools/vos/cli/view.py) takes and which costs nothing, the view being written outside the corpus and never a source. What the refusal leaves standing is the residue below, which is the honest cost of the choice rather than a defect in it.

**The pair discipline has a second blind spot, and the cite-don't-restate rule is what closes it.** K-61 reads a pair as owed only when one of its two sides is edited, so a pair whose sides both argue from a figure a third entry owns reads as read when that entry moves, both sides standing exactly as they were blessed while the claim they carry has gone false. The tell is an Accept that argues from a restated figure rather than citing the entry that owns it. The remedy where the fact is genuinely co-stated is a K-68 pin, and where it is not, a citation, which is how R-15-002a's Accept is written: the width bounded by what one die carries, and the per-class budgets left to R-15-170 and R-15-173a to state.

**Shortening the register is not a copy-editing job, and every large lever is spent.** Its mass is obligation and acceptance lines, its trace citations are derived from the entry's own id, which is what K-02 holds, and the declined-alternative constructions that read as padding are the decision record. Relocating acceptance rationale into the prose returns almost nothing and is closed by R-05-152, which keeps acceptance content inside the audited artifact; a shingle scan over entry pairs finds few sets stated twice, and collapsing a duplicate to a citation pays only where the duplicate is a list or a set, a single consequence sentence costing about what its citation would. Three repetitions stay by requirement: the per-feature admission-test disposition R-15-010 has each feature record, the [§17](../requirements-register.md#17-residual-risks) seam bodies whose naming of the meeting mechanisms is their content (R-17-017), and the crown-jewel acceptance formula, which confers for a different specification each time. What remains sits in the longest entries, disproportionately [§15](../requirements-register.md#15-hardware-platform)'s, and it reads as slack until measured against the prose bookmark span that covers most of it: a coverage-checked prune of the declined-alternative essays returns a few percent and deletes decision record, so a proposal to shorten the register names its lever and its cost before it opens with a wording pass. Two traps in that measurement: the bookmark-bearing line alone reads as a thin headline, because the rationale continues on the lines below it, and co-located bookmarks collapse a naive span to one line and report zero coverage for prose that plainly covers the entry.

A discharge annotation binds a proof statement to a requirement ID. K-105
validates the target and the form of the annotation. K-106 includes the claim in
the generated ledger. The semantic reading under R-05-150 decides whether the
statement satisfies the requirement. Specification status and apex field
instantiation need their own judgments and evidence. The inventory tracks the
specification and its premises, and the field map binds proof evidence to
specific fields of the apex vocabulary.
[Checker rule registry](../../tools/check-rules.md),
[crown-jewel inventory](../assurance/crown-jewels.md),
[apex field bindings](../assurance/field-bindings.md)

Q18's proof headers record compact requirement references and a fingerprint
of the selected register bodies. K-108 checks which files are excluded and
K-109 regenerates the headers after arithmetic repair. Review the cited prose
when assessing whether a proof interprets the requirement correctly.
[Proof header and receipt guide](../../tools/README.md#current-evidence-and-generated-documentation)

---

## Portable planner integration and its evidence boundary

Q5b consumes the [portable static-memory planner](../implementation/portable-memory-planner.md)
as a host experiment over bounded components. A checked baseline and independently
checked candidates make non-regression precise for the stated pool objective;
they do not imply reduced compiler cost, physical residency or target latency.
The MiniMalloc interchange, ExecuTorch adapter and TFLite Micro demonstration
expose concrete compatibility boundaries. Optimality requires excluding every
better legal layout, with encoding completeness whenever solver certificates are
used. Q22 owns qualified late-device and retained-authority completion, while the
contract extraction proof remains conditional on actual executions matching the
declared bounded behavior. Q10 decides useful admitted workload after these
costs and input-model assumptions are qualified.

Q5b's [static-memory literature disposition](../implementation/static-memory/literature.md)
separates genuine artifact reuse from an independently authored implementation of
a paper's idea. The optional LRAT experiment supplies portable evidence under
R-05-011b and grounds no admitted claim; the refused certificate-checker arm is
recorded at [the certified-optimal placement entry](architectural-alternatives.md#certified-placement-and-infeasibility-no-new-certificate-machinery). idealloc proposals pass the existing placement checks.
The resource-aware interface charges retained storage and pairs credit with
checked fixed backing: a free-byte total alone supplies no suitable block.
Q22 still owns the physical completion and reuse premises, and the executable
contract extractor still owes source and target refinement. The adoption map
records the alternatives and their prerequisites rather than treating their
citation as implementation credit.

## HoldFast first-release qualification

The [HoldFast delivery plan](https://github.com/symbiogenesis/HoldFast/blob/main/PLAN.md#holdfast-first-release-delivery) owns first-release qualification, including kernel-checked elaboration and first-slice conformance. The [authoring work](https://github.com/symbiogenesis/HoldFast/blob/main/PLAN.md#remaining-holdfast-ergonomics) owns remaining surface ergonomics.

## Production laptop security assessment

A security ranking cannot establish how close a general-purpose laptop is to an information-theoretic limit. Confidentiality has a precise ceiling only after fixing the observer, permitted disclosures, resources and horizon. Availability needs assumptions about hardware, power and cooperating peers. Proofs establish the stated model and physical measurements establish results over tested conditions. The production decision requires a useful configuration satisfying all its gates together. [Production qualification](../../PLAN.md#production-security-qualification)

| Finding | Disposition |
| --- | --- |
| A theorem or measurement from another image, board or workload can make an incomplete candidate appear qualified. | Q50a binds the claim, assumptions, actual workload, complete proof dependencies and revision-specific physical evidence. A research prototype keeps its documented standing. |
| A value grant can implicitly release timing. Individually bounded observations can identify a secret jointly. | Q50b separates release dimensions and bounds coalition observations over complete histories. Q50c checks the actual authority graph before sharing desktop resources or delivering protected data into a guest. General Wasm remains usable on public data. |
| A powered memory path, a single-fault theorem and a probing bound each cover different conditions. | Q50d requires every protected copy, effects at the physical commit point, joint leakage/fault evidence and same-part qualification. A second address-translation authority is unnecessary for a deny-only safety condition. |
| Threshold publication witnesses and anti-rollback counters already exist. Their presence leaves publisher targeting, signer loss and acknowledgement semantics unresolved. | Q50e covers independent signer custody and rotation, public artifact selection, checked crypto usage and the exact recoverable state. General network/storage crypto retains its computational assumptions. A one-time pad would additionally require private independent one-use key material as long as the payload, authentication and protected endpoints, without solving availability or metadata disclosure. |
| Local parsing, a primitive reduction and an application-level symbolic attestation proof leave the actual protected session effect open. The browser already partitions origins. | Q50f closes the exact session and authorization path. Q29 adds lifecycle proof on the shipped browser when offered. Agreement with arbitrary peers remains outside the claim. |
| Trusted rendering and standing-grant inspection leave unsolicited interruption and repeated sensitive export possible. | Q50g requires holder-initiated review, reserved revoke controls and one bounded transfer. Human trials have separate error and task-completion criteria. Keep the current grant projection and omit a stored historical consent trail, whose capture creates another sensitive record and cannot establish informed intent. |
| Fast revocation alone says little about a muted detector, a frozen update mirror or what the holder can still do during repair. | Q50h reserves a measurable minimum service, independently checks update freshness and drills activation with the primary route unavailable. Fix authorship and unpowered time have different owners from on-device deadlines. |

## The work list

Outstanding assessment actions are maintained in
[PLAN.md](../../PLAN.md#assessment-follow-through), including permanent critique
item 10 under Q22e. The findings and their disposition remain in this critique.

## Not gaps: the ceilings this document keeps naming

*These are stated correctly, they are permanent or nearly so, and numbering them as findings would pad this catalogue's own count in the way it charges the specification with inflating claims elsewhere.*

- **Specification error is first-ranked, and is the reason the inventory exists.** The crown-jewel inventory names the specifications, each a small oracle that must be *stated* right and whose wrongness no proof catches: the delimited-release bound, the ASN.1/UPER codec, the dedup keyed-digest interface, the HAL's DMA postconditions, the IDL initialization annotations, the WCET latency magnitudes, the `Zkt`/`Zvkt` leakage model, the Ztso and static-prediction fetch models, every wire-format mapping, each Lustre program. The inventory makes that review scope explicit, with a status and an owner for each specification.
- **Fabrication trust has a measured evidence ceiling.** IRIS inspection supplies evidence for the structures its actual procedure resolves, supplemented by electrical checks. R-17-063 retains the below-resolution adversary; a logic-tier inspection target does not mean every transistor is resolved, and specified passive upper tiers do not prove their fabricated implementation is passive. Q6's physical-supply comparison carries the process, procedure, resolved structures and residual scope before crediting an inspection claim.
- **The bedrock assumptions, the human, and the eUICC stay outside the trusted computer.** The computational conjectures, idealized models and concrete-estimate premises indexed by R-05-162a and R-17-049 remain explicit cryptographic limits; the user is outside every consent theorem, on the comprehension half that stays irreducible (R-17-013) and the remaining deception and coercion after bounded request handling (R-17-013e); the eUICC remains "the one tolerated foreign computer," contained to zero platform authority but an admitted exception to the design's defining claim. All three are permanent, and the *no foreign computers / everything verified* framing should keep saying so out loud.
- **Verifying the checker is the wrong instrument, and the register has decided the question three times already.** A checker's real risk is not unsoundness but a rule that decides nothing: a pattern encoding its own answer, a count with no predicate, a comparison made against an empty set. A soundness proof is useless against that, since a rule that always passes is trivially correct against a specification saying it always passes; the instrument for it is falsification, and `run.py selftest` already requires every rule to fail on a deliberately broken tree. The polarity is benign beside it, a false green costing a drifted document the R-05-150 review re-derives and a false red costing an author an afternoon, and no item of R-06-001's seven-item TCB is a checker of this kind. R-05-020 admits a new anchor only on three shown conditions of which retiring an interim is one, and this retires none. What settles it is precedent rather than argument: R-05-064 deleted a whole verified translation-validation route rather than deferring it and booked the cost, and R-05-066 states the general rule, that an untrusted producer whose output an existing checker re-validates is admissible and free to be aggressive. Verifying a producer instead of checking its output is the named anti-pattern, and the tools are producers.
- **A record's field list is a lexical fact, so the apex parse stays in Python and on the host wave.** The standing proposal is that where a prover run already happens the artifact should emit its own metadata rather than be parsed for it, and that [apex.py](../../tools/vos/apex.py)'s regex over the `Vocabulary` record of [ApexTheorem.v](../../proofs/ApexTheorem.v) should become a `Compute` printing its own Prop-field list. It is refused on the proposal's own principle, which splits *lexical* facts, a comment annotation or a constant's name, decided by Python on the host wave with no toolchain, from *semantic* facts about terms, what a theorem quantifies over or whether a witness inhabits a type, which are the prover's. A field list is a declaration read off the source text and sits on the first side, so the move would contradict the rule it is filed under. The cost is concrete rather than stylistic: that one parse backs K-42, K-43 and K-44 and a floor of K-47, and `tools/check.py` runs in CI on a clone with no submodule checked out and no prover installed, so the move would take four rules CI decides today and make them undecidable there. The prover's reader is guest-only besides, and a harness is staged outside [proofs/](../../proofs/) deliberately, the proof gate compiling everything it finds there. What the proposal was right about is the failure it feared, a parse that silently returns the wrong thing while every gate stays green, and that is answered where it arises rather than by moving the parse: the guard that could not report the one shape it was added to catch is the defect worth having found.
- **The booked residuals are booked, not overlooked.** Wrong responses to a failed verdict, runtime-value-dependent overflow, analog power and EM leakage, human consent, protocol-standard flaws, and fail-closed denial are each recorded as residuals rather than as overlooked bugs; where one earns a finding above (3, 8), it earns it for what the booking still lacks, not for being missing. A booking says nothing about whether a deployment can bear the residual, which no finding here charges and the product reading above prices.

---

*A note on what is not here: the mechanism-level architecture is settled, internally consistent, and in several places genuinely excellent. The three seam registers, the two-class entropy record, the containment/remediation split, and the graded-inspectability position are all strong work. The composition axis is instrumented in both directions: [coverage-matrix.md](../assurance/coverage-matrix.md) composes **properties at a boundary**, one cell per pair, machine-checked for presence; R-17-030a composes **mechanisms at a seam**, on the rule [§17](../requirements-register.md#17-residual-risks) uses for retained mechanisms and refusals alike; and R-01-002a/R-03-006 carry the discharge tier up to where the claims are read. Each is paragraph-sized, engineering-free, and changes what a reader of [§1](../requirements-register.md#1-goals) or [§3](../requirements-register.md#3-threat-model) alone concludes.*

*The qualification stands: **composition is a legibility instrument, and not one of the nine numbered findings above is a legibility problem.** The work list is where the calls live; the findings are what no paragraph closes. And everything composed is machine-checked for presence and none of it for truth, which is finding 2 landing on the newest artifacts in the repository.*
