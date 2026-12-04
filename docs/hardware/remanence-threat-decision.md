# Deployment threat decision for memory remanence

A production laptop must protect live private data, credentials and volatile keys across uncontrolled power loss within its declared physical threat envelope. R-15-200a selects protected local storage and transfer paths. R-15-199 continues to exclude a general memory-path cipher. This contract defines the release decision, consumes the [topology comparison](memory-topology-comparison.md) and supplies no physical qualification. [Requirements register](../requirements-register.md)

## 1. The decision and its forfeits

The product owner records a deployment identity, which data remains sensitive after abrupt loss, the physical access and cooling capability of the attacker, retained/back-powered supplies, the required confidentiality window and the recovery methods in scope. The decision is over those declared conditions, not the word mobile or the medium's name.

| Arm | Admission condition | Forfeit |
| --- | --- | --- |
| Characterize a prototype | Label the unit as a research prototype and record the recoverable classes and unqualified structures | No production laptop release or post-loss protection claim |
| Release a production laptop | The R-15-200a construction covers the complete sensitive working set and meets the frozen recovery bound on the production revision and lot | Charge its capacity, energy, physical circuitry, latency and proof costs against the laptop workload floor |
| Decline that deployment | The required window cannot be supported by the available construction/evidence | The product does not serve that deployment; this is scope control, not hardening |

The [powered placement rule](../spec.md#r-15-200b) excludes protected plaintext from ordinary refreshed bulk even when a loss-triggered clear would qualify after power-off. Delivering content to an authorized recipient leaves local copies under the original placement policy. A production composition unable to place its entire protected workload on qualified paths fails the product gate. A prototype can still measure the unqualified path.

## 2. Retention is not recoverability

An operational minimum retention time bounds how long the implementation can rely on correctly reading written state under its declared operation. Its lower bound supplies the refresh deadline. A confidentiality-relevant maximum recoverability window bounds how long the stated adversary can still extract sensitive information after a named power/erase event, with cold, retained-power, ageing and measurement uncertainty included. Neither bound follows from the other. A last unsuccessful normal read is not an upper bound against a stronger recovery method, and a right-censored experiment supplies no maximum.

R-15-247c prohibits a sanitization or containment guarantee resting on decay. R-15-247q's confirmed mode-exit construction narrows which domains remain live at sudden loss but does not execute when the attacker simply removes power. Invalidating tags removes authority and leaves confidentiality a separate question. The [R5 protocol](macro-qualification-protocol.md) characterizes second-class exposure; [R5a's protocol](sensitive-state-lifetime-protocol.md) separately inventories first-class, register and dedicated key-storage copies, including expanded keys and derivation state.

## 3. Production construction and alternatives

### Protected local storage

Constrain sensitive working state to identified storage and transfer paths with an autonomous loss response. Show by construction that each sensitive storage element clears or becomes inaccessible to the specified acquisition methods before their earliest access, and that repower cannot expose an uncleared copy. For an active clear, qualify the loss detector, worst-case independent energy, maximum clear time and response to partial or back-powered rails. A copy on a path with no adequate construction invalidates the composition. The footprint includes frames, spills, pipelines, keys and derivation state. Qualify persistent roots separately against the post-loss adversary. Recipients of an authorized delivery have their own declared custody.

During powered operation, enumerate each continuously refreshed or scanned path. Reconcile the software placement inventory to physical storage and every effectful agent, including firmware, DMA, display, partial frames, crash buffers and pad provisioning. For an intentional display, identify the authorized projection and where plaintext must appear to produce it, then qualify the incidental observations on that path. Inject a mapping of a private framebuffer to refreshed memory as a negative control and exercise private media and document placement at peak simultaneous load. [Production placement](../spec.md#r-15-200b) · [Joint physical qualification](../spec.md#r-17-058j)

### Reduced retained sensitive bulk

Reduce the admitted sensitive working set, context, concurrency or durable-resume scope until a separately qualified construction can cover every remaining sensitive copy. State which features and capacities are lost and re-evaluate the simultaneous release floor. Zero sensitive bulk in the second class does not qualify first-class state by implication. This arm reduces exposure through product scope and is not a new hardware protection claim.

### Encrypted bulk with independently qualified key destruction

State a standard authenticated construction, actual key custodian, every usable key/expanded-key/derivation copy, key establishment and lifetime, and the destruction event under abrupt loss. Qualification must support the required key-versus-data ordering for the declared adversary; same-die placement and nominal SRAM volatility establish neither equal nor unequal lifetime. R-17-059a's powered-die analysis cannot decide the power-off case.

Adopting the encrypted-bulk alternative would require a separate register change to R-15-199 and the integrity-tree exclusion. Authenticate data with freshness, address and generation binding and atomic data/metadata updates. Specify torn writes and rollback. Masked primitives alone do not qualify a memory-protection subsystem.

For each arm, the result record carries capacity and metadata overhead, masked cryptographic throughput where used, local and external traffic, boot/recovery behavior, abrupt-loss behavior and transition latency. Values are owed to the actual construction and measurements, never borrowed from a host benchmark. Access-pattern, live-probe, power and denial-of-service residuals stay separately named even if ciphertext confidentiality is supported.

## 4. Acceptance and ownership

Freeze the protected labels, power event and attacker envelope, confidentiality horizon, earliest acquisition time, recovery-advantage ceiling above the best inference from permitted observations and confidence before measuring. An unprotected positive control must exceed the ceiling. Distinguish the electrical upper bound on clearing from the statistical evidence that a specified recovery method remains within budget. Reconcile the placement proof to netlist and peripheral state, measure at every relevant rail and life corner and account for model uncertainty. A missing copy, right-censored bound used as a maximum, unintended back-power path, missing evidence or a workload that exceeds protected capacity keeps production qualification open.

R5 and R5a supply the macro and key-state measurements. M9a joins the physical envelope to the composed workload. The production release dossier binds both to the shipped configuration and lot. The [Q7 completion record](../implementation/completion-log.md#q7-qualify-remanence-and-key-lifetime-across-both-memory-classes) records the earlier scope decision. [Production release](../spec.md#r-18-004f)
