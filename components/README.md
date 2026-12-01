# System components

Each component keeps its source, public headers and local harnesses together.
Start with its README for the interface, specification and validation commands.

| Area | Components |
| --- | --- |
| Boot and platform control | [Supervisor](supervisor/), [environmental sensors](env-sensors/) |
| Memory and I/O | [Copy service](copy-service/), [DMA service](dma-service/), [elastic pool](pool/), [object router](router/) |
| Storage and recovery | [Storage](storage/), [update transactor](transactor/), [backup](backup/), [trusted backup screens](trusted-screen/), [semantic checkpoints](checkpoint/), [deterministic replay](replay/) |
| Attestation and custody | [Attested TLS](attested-tls/), [session custody](session-custody/), [witness validation](witness-validator/) |
| Application execution | [Wasm host](wasm-host/), [inference admission](inference-admission/), [compatibility workflow](compat-workflow/) |
| Composition and self-hosting | [Device generation](device-generation/), [resident toolchain](resident-toolchain/) |

Shared declarations live in [interfaces/](../interfaces/), Gallina models in
[proofs/](../proofs/), and repository-wide test drivers in [tools/tests/](../tools/tests/).
