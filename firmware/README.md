# Firmware

The boot firmware verifies and measures images, records the measurements and
transfers control to the next stage. The
[boot-handoff contract](../docs/implementation/contracts/boot-handoff.md)
defines the staged interfaces and campaign acceptance.

| Path | Role | Scope limit |
| --- | --- | --- |
| [include/vos_boot.h](include/vos_boot.h) | The boot image layout, the measurement encoding, the handoff record and the bring-up composition's constants; the implementation owner the contract's tables are checked against | A production composition: the attested devicetree owes the production values |
| [include/vos_keccak.h](include/vos_keccak.h), [crypto/keccak.c](crypto/keccak.c) | Keccak-f[1600] and SHAKE256 in integer C, the one primitive the release computes | A constant-time, masked or reduction-level artifact; no binary carries those claims |
| [crypto/README.md](crypto/README.md), [include/vos_signature.h](include/vos_signature.h) | Bounded scalar C verifiers for SLH-DSA-SHAKE-256s and ML-DSA-87, with an SLH callback for the release policy | Binary constant-time, masking or refinement evidence; the [verifier guide](crypto/README.md#hosted-target-campaign) records the bounded target execution evidence |
| [rot/boot_verify.c](rot/boot_verify.c) | The RoT's measured release of the boot core into the M-mode stage, in the contract's order | The signature implementation: its policy binds either the actual SLH verifier or an explicitly selected test fixture |
| [mmode/handoff.s](mmode/handoff.s) | The M-mode stage's kernel handoff, lowered by hand to the assembler dialect | The M-mode firmware's installation of a composed graph (R-07-028), which MModeFirmware.v states and nothing yet executes |
| [harness/rot_stage_main.c](harness/rot_stage_main.c) | The host driver that runs the release with main SRAM as buffers, selecting real SLH verification or the fixture, with an input-race control for each | Firmware; the fixture verifier is not a signature scheme |
| [harness/kernel_entry_fixture.s](harness/kernel_entry_fixture.s) | A kernel-entry fixture that checks the handoff state and reports through HTIF, with the bring-up kernel layout | M4.4's kernel |
| [harness/rot_inputs.s](harness/rot_inputs.s) | A probe that reads the RoT's lifecycle state, entropy verdict and floor under the RoT composition | Firmware |
| [harness/slh_target.c](harness/slh_target.c) | One translation unit for compiling the existing SHAKE and SLH callback through the selected purecap backend | The complete RoT release stage or a passing target execution claim |
| [harness/rot_release_target.c](harness/rot_release_target.c) | The target measurement, signature decision, placement and handoff-record preparation, with captured results for comparison | The chain runtime, release/latch door use, ROM/A-B/counting or the separately signed kernel stage |
| [chain/vos_chain.h](chain/vos_chain.h) | The target chain composition's constants, verdicts, records and C entry points, which [the contract's section 9](../docs/implementation/contracts/boot-handoff.md#9-the-target-chain) states and the chain's C and assembly share | A change to `include/` or `crypto/`, which M7.1f's staged manifest binds byte for byte; an implementation of any chain stage |
| [chain/mmode.c](chain/mmode.c), [chain/mmode_entry.s](chain/mmode_entry.s) | The chain's M-mode stage: a compiled body that verifies the stage-2 kernel image with ML-DSA-87 under the root its measured image carries, places and measures it by doublewords and checks the item-6 response's binding, beside the hand-lowered entry that derives its capabilities, installs section 6's kernel-entry state and reports refusals through HTIF | The C lowering of `cspecialrw` and `csealentry`; authentication of the item-6 response |
| [chain/rom.c](chain/rom.c), [chain/rom_entry.s](chain/rom_entry.s), [chain/rot_policy.s](chain/rot_policy.s) | The chain's ROM: items 1 to 3, the entropy and root refusals, SLH-DSA verification of the stage-0 runtime image under the lifecycle's root, its placement, item 4 and the state record, with the assembly that reads the devices and the ROM's root table | The metal-mask ROM itself, which no composition gives an aperture |
| [chain/runtime.c](chain/runtime.c), [chain/runtime_entry.s](chain/runtime_entry.s), [chain/chain_common.c](chain/chain_common.c) | The chain's RoT runtime: the bring-up reset table's ready predicates and pet decisions, A/B selection and boot counting, SLH-DSA verification of the selected M-mode image, item 5, the handoff record and the release, and the item-6 service; the assembly is the runtime's only door user | Q33's production reset table; the clearing of the attempt count after a successful boot |
| [chain/preamble.s](chain/preamble.s) | The runtime-only runs' preamble, performing the ROM's two device acts before entering the runtime | Firmware: it stands in for the ROM's device acts in the watchdog cases |
| [chain/target/](chain/target/manifest.json) | The chain campaign's staged inputs, written by `run.py boot-handoff chain-stage` where the contained compiler is: the compiled ROM, runtime, mutant and M-mode streams, the signed images as hex, the disposable public keys and a manifest binding every source, compiler and image identity and section 9.13's freeze; `chain-verify` holds them to the checkout | The contained compiler or any private key |
| [chain/kernel_stage.s](chain/kernel_stage.s) | The kernel-entry fixture laid out as the chain's separately signed stage-2 payload, its eleven checks unchanged | M4.4's kernel |

## Execution paths

`boot-handoff run` executes the RoT release as host C. Its M-mode handoff and
kernel-entry fixture run under `verifiedos.json`, and its input probe runs under
`verifiedos-rot.json`. The host release defaults to a fixture verifier. Pass
`--signature-scheme slh256s` to exercise the real verifier.
`boot-handoff release-target` executes the compiled release-preparation body
and SLH verifier on the modeled RoT.

The [target-chain campaign](../docs/implementation/contracts/boot-handoff.md#9-the-target-chain)
executes the compiled ROM, RoT runtime, item-6 service and M-mode stage in
separate single-hart runs joined by captured bytes. The modeled boot-control
window supplies the latch, slot, attempt and release operations. The campaign
ends at the kernel-entry fixture. M7.1 owns authenticated boot through the real
roster. [Measured boot acceptance](../docs/implementation/completion-log.md#m35b-lower-and-compose-the-remaining-measured-boot-chain)
· [Roster contract](../docs/implementation/contracts/boot-roster.md)

## Checks

The [boot-handoff harness contract](../docs/implementation/contracts/boot-handoff.md#7-the-harness)
owns `boot-handoff run` and `layout`; its
[verifier binding and execution limits](../docs/implementation/contracts/boot-handoff.md#8-open-joins-and-findings)
distinguish the fixture, real signature verification and `release-target`.
The [signature-verifier guide](crypto/README.md) owns the bounded
`signature-target` trial and the cryptographic comparison campaigns.

Use `python tools/run.py boot-handoff <subcommand> --help` for command inputs.
Follow the [tool guide's filesystem placement](../tools/README.md#where-a-file-lives-and-which-lane-touches-it)
for native outputs and disposable signing material.
The [kernel-entry contract](../docs/implementation/contracts/boot-handoff.md#6-the-kernel-entry-and-initial-capability-handoff)
owns the scheduled composition and its initialization descriptor; the
[target-chain contract](../docs/implementation/contracts/boot-handoff.md#9-the-target-chain)
owns the composed firmware campaign.

The firmware C uses bounded loops and fixed storage. Image-derived lengths
are checked against the composition before use as loop bounds. The
[host harness](../tools/vos/boot_handoff.py) compiles its C units at `-O2`
with `-ffreestanding -fno-builtin`. The [licensing map](../COPYRIGHT.md#the-map)
assigns Apache-2.0 to the original firmware sources and CC-BY-4.0 to this guide.
