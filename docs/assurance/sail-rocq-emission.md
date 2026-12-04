# Sail Rocq emission qualification

Q35o remains open. The canonical target omits unused `Real`, and its generation
identity binds the native plugins Sail selects. A private syntax candidate
preserves the minimal and canonical types' elaborated declarations; the
handwritten support and candidate types compile strictly without diagnostics.
The [canonical candidate replay](#canonical-candidate-replay) also compiles the
untouched main with Q35p's [tag-outcome support](sail-memory-bindings.md) and
reads its recursive kernel context. The [canonical main frozen comparison](#canonical-main-frozen-comparison)
matches all native declarations between the installed and patched emitters.
Hosted immutable-plugin qualification and production support carriage remain open.

## Retained evidence

- [Current refreshed canonical emission receipts](../implementation/retained-evidence/q35o-holdfast-refresh-20261204/manifest.json), SHA256 `633e2e03fca3e77baf027d308ebac8043225f0397a15923e0eeaeafe1ad6449e`.
  Stock and patched emission receipts and frozen comparison against current `model/` (`33508d2a`, sources aggregate `07c0a1a5...`, `rv64d.v` `ad132d22...` vs `1a8dfaa4...`, 3,558 declarations, 31 axioms).
- [Current canonical main frozen comparison](../implementation/retained-evidence/q35o-holdfast-main-20261204/manifest.json), SHA256 `57398cc5a326127f26519b42dc3e1bf4cc2f42c8ee55e3b4f1086382131806cd`.
  Common dependency identities, compiler and query commands, stock diagnostics and matching per-declaration digests (`status: identical`, `library_inputs_unchanged: true`).
- [Current canonical candidate replay](../implementation/retained-evidence/q35-holdfast-canonical-20261204/manifest.json), SHA256 `fd9a9495e4e46cfce8c60278752fadac17b8a96fcfeca9cea0879e52147286c1`.
  Stock and candidate emission identities, strict zero-diagnostic compilation, recursive `rocqchk -o` closure (`45.88 s`), and named 31-axiom reconciliation.
- [Historical refreshed canonical emission receipts](../implementation/retained-evidence/q35o-holdfast-refresh-20261203/manifest.json), SHA256 `d65db5d9956cd99ad39861ffd707bf50077cdba27a83eeb02151b83dc183fabb`.
  Stock and patched emission receipts and frozen comparison for the prior `087f83a8`/`9695d0c8` `model/` (`rv64d.v` `ddd4aacc...` vs `f99c6e43...`, 3,546 declarations, 31 axioms).
- [Historical canonical main frozen comparison](../implementation/retained-evidence/q35o-holdfast-main-20261203/manifest.json), SHA256 `3e874a8a5807781a6e8777d4ddd1df49733aafe71d6e6e8a7b70fc753b27a6ba`.
  Common dependency identities, compiler and query commands, stock diagnostics and matching per-declaration digests (`status: identical`, `library_inputs_unchanged: true`).
- [Historical canonical candidate replay](../implementation/retained-evidence/q35-holdfast-canonical-20261203/manifest.json), SHA256 `208e87d79636b939dd65d15015b7a7716b194a78ff49ab9ed25bb2dc759a57d1`.
  Stock and candidate emission identities, strict zero-diagnostic compilation, recursive `rocqchk -o` closure (`36.58 s`), and named 31-axiom reconciliation.
- [Historical refreshed canonical emission receipts](../implementation/retained-evidence/q35o-holdfast-refresh-20261125/manifest.json), SHA256 `7fc628e8bdd8774e8059faf0713f64e573d70b1b3aa7f46744c7e60a3c00d477`.
  Stock and patched emission receipts for the prior `569951b7` model source identity,
  with exact output agreement against both historical receipts.
- [Historical canonical main frozen comparison](../implementation/retained-evidence/q35o-holdfast-main-20261125/manifest.json), SHA256 `90c4da2f5d91dde4969e3d70757bf11c3ac3de502effde663aaaef85d634bc25`.
  Common dependency identities, compiler and query commands, stock diagnostics
  and matching per-declaration digests.
- [Historical canonical candidate replay](../implementation/retained-evidence/q35-holdfast-canonical-20261124/manifest.json),
  SHA256 `7372aa91c69788edf57e531c9b333ad3ce820cf7432a6f543deca56ea5947188`.
  Stock and candidate emission identities, strict compilation, the native
  kernel context, named assumption reconciliation and focused controls.
- [Scoped canonical syntax](../implementation/retained-evidence/q35o-scope-20261023/manifest.json),
  SHA256 `30f9caabab5f9e92c949242b527a8702b4a6a19ec022ef821b7367465305b32c`:
  private patch, four notation controls, canonical generation identity and strict
  diagnostic at base `59f8a9e9`.
- [Retained Dune project for the emitter rebuild](../implementation/retained-evidence/q35o-emitter-build-input/manifest.json),
  SHA256 `3747b0d8f9dc6118b5d3e887cd684cbd4e15b0030c08e5829d7316b5035ff593`.

## Canonical target and loader identity

The alternate module argument selects `SailStdpp.Base`,
`SailStdpp.ConcurrencyInterfaceTypes`, `SailStdpp.ConcurrencyInterface` and
`SailStdpp.ConcurrencyInterfaceBuiltins`. Both generated files omit
`SailStdpp.Real`. The receipt retains the unchanged frozen configuration,
133-source aggregate, 31 already classified emitted axioms and actual installed
plugin population. Complete generated canonical files remain native and untracked
under the [tracking decision](canonical-machine-term.md#7-tracking-decision).

Sail 0.20.3's `src/bin/sail.ml`, SHA256
`82cf0ee3369b235d58e3028ac1c4de916986b2377a6b192a7cee086962f12ec8`,
uses ordered `SAIL_PLUGIN_DIR` directories when present, otherwise Dune's plugin
sites. Presence of `SAIL_NO_PLUGINS` disables loading. Native enumeration loads
files whose `Filename.extension` equals `.cmxs`: installed OCaml 5.4.1 controls
exclude `.cmxs` and `..cmxs` but include `.hidden.cmxs`. Native and Python directory
selection orders agree for the observed installation.

Fresh identity refuses the independent `SAIL_DIR` and `DUNE_DIR_LOCATIONS`
selectors on the default-plugin route, requiring explicit absolute plugin
directories instead. The selected library directory must also be absolute.
Disabled, empty, relative, missing and duplicate backend selections refuse.
Before/after comparisons bind every selected plugin and directory order,
including plugins able to register another backend. They are input inventories,
not an atomic Dynlink trace; legacy receipts retain their original omissions.

Metadata subprocesses inherit the full environment and use unique absolute
temporary directories. Eleven focused `model_rocq` cases cover plugin mutations,
hidden filenames, order changes, overrides, refusals and cleanup; locked Windows
and Linux typechecking passes.

## Handwritten support and canonical types qualification

The model-owned `riscv_extras.v` explicitly imports `List` and `Lia` from
`Stdlib`, and compiles strictly without diagnostics alongside the emitted
`rv64d_types.v` and `rv64d.v` in the [canonical candidate replay](#canonical-candidate-replay).
The untouched `rv64d_types.v` outputs retain identical elaborated readings across
original and patched emitters (`-disallow-sprop` suppresses generated `_sind`
declarations). Private support reconstructs from the authenticated paired release
and Q35g/Q35n patches without fuzz.

## Immutable syntax trial and exact stop

The candidate derives from Sail 0.20.3's `src/sail_coq_backend/pretty_print_coq.ml`
at `3df54034910b31a1e00d948ee965b2e9603d68e0`. Its in-file BSD-2-Clause notice and
release `LICENSE` were read before incorporation. The patch adds explicit `Proof`
openings and rewrite-database declarations, emits Q35n's level-0
`sail_update (r with field := e)` syntax with unchanged expansions, and imports
`Defs` with the locked prover's `-(notations)` filter. Four outcome notations are
declared in `sail_concurrency_scope`; their expansions remain `Defs.bind`,
`Defs.bind0` and `Defs.pure_early_return_bind`, including `>>$`'s ignored argument.
No warning, primitive, Gallina statement, executable expansion, pin or acceptance
compiler changes.

The minimal concurrency probe adds an enum, record, variant and record update.
Both output modules compile strictly without diagnostics and repeat byte for byte.
At identical original settings, all 347 declarations (300 types, 47 main) and
283 transparent/inductive print targets retain identical elaborated readings.
Four strict controls establish the original expansions of `>>=`, `>>`, `>>$=`
and `>>$` by reflexivity with closed assumption queries. This qualifies the finite
canonical V1 probe; V2 and custom `concurrency_monad_params` remain unqualified.

Canonical types compile strictly. Against the earlier support, the untouched main
stops at `write_tag_bool` in `__WriteRAM_Meta`: it returns
`Prompt_monad.monad bool` where `M unit` is required. No output was post-edited.
This is the semantic boundary owned by Q35p.

## Remaining acceptance

Q35p's semantic qualification and Q35q's [native census](sail-support-inventory.md)
are independent prerequisites. The manual [emitter qualification workflow](../../.github/workflows/sail-emitter-qualification.yml)
cold-builds the checksum-bound syntax patch, compares stock and candidate canonical
emission receipts and requires the candidate to repeat byte for byte. Its
driver records the paths and hashes of Sail and Z3 from the runner's cold
installation before emission. It checks the release revision against the
scoped syntax qualification and checks the backend source at both sides of
the patch against that qualification's file identities before running Dune.
Run `python tools/ci/sail_emitter_qualification.py --preflight` to check the
live checkout against the frozen inputs before dispatching the workflow.
Each receipt must identify those executables, and the Sail command selected by
CMake must resolve to the same installed Sail. The driver also requires the
refreshed model inputs and the exact Sail library sources, arguments, output
bytes and emitted axioms bound to the
[frozen comparison](#canonical-main-frozen-comparison). The workflow also checks
the checkout's [handwritten Rocq support](../../model/handwritten_support/riscv_extras.v)
against the source digest recorded when the frozen declarations were read. A
change to that file requires fresh readings even if both emissions repeat. The
driver verifies the retained Rocq library inventory against its digest and
requires the comparison's final library stability check to have passed. The
result records the inventory and handwritten source digests alongside the
comparison, input record and generation receipt digests.
The `revision` input selects the exact commit on `main` carrying the current
guard and model inputs. The hosted verdict remains due. Q35b consumes the strict
compile, closure and size with qualified production support. Q35n owns cold
production carriage. The handwritten proof-maintenance handoff requires cold
Guest CI under the existing proof workflow. Hosted execution and verdicts remain
user-managed under the [validation handoff](../../AGENTS.md#tool-execution-and-validation).

At the next qualified compiler comparison, exercise the direct and nested
effectful top-level value definitions from [Sail PR 1790](https://github.com/rems-project/sail/pull/1790)
and the numeric unification and cast regression from [Sail PR 1795](https://github.com/rems-project/sail/pull/1795).
Compare emitted declarations, transparent bodies and exact assumptions on the
then-qualified support. The frozen replay below binds the existing Sail 0.20.3
emitter and its syntax patch.

## Canonical candidate replay

At `498127d6`, `model rocq` emitted the frozen hart-0 term with the installed
plugin and with a private plugin rebuilt from the retained syntax patch. The
receipts bind the same model source population and configuration, and each
identifies the plugin population it used. The rebuilt binary has its own digest.
The candidate uses the locked Sail and Rocq switches, a private stdpp-bitvector
build and the checksum-bound coq-sail support patches.

Rocq 9.3.0 compiled all 29 selected support modules, the minimal emitted caller
and its tag controls, and the handwritten support and both canonical modules with
the strict settings. Both canonical sources were compiled as emitted. The
resulting `rv64d.vo` is 5,207,215 bytes. Its compile took 69.91 seconds and peaked
at 1,779,688 KiB. The recursive kernel check took 80.45 seconds and matched the
31 floating-point axioms by name against both emissions and the
[classified list](canonical-machine-term.md#the-31-the-emission-declares).
Its context also records `rv64d_types.Interface.outcome` among the inductives
elaborated under the checker's default indices policy. F-480's 31 floating-point
axioms are admitted by name for the emitted canonical term under `R-06-011` and
`R-05-164`, while hosted Q35o emitter qualification, hosted Q35q/Q35n support
carriage, and Q35b consumer closure on qualified support remain open.

## Canonical main frozen comparison

The two generation receipts from the [canonical candidate replay](#canonical-candidate-replay)
bind the untouched stock and patched emissions to the same model inputs.
Rocq 9.3.0 compiled both emissions at identical original settings, using the
same private tag-outcome support and the same handwritten support source.
The stock emissions produce the retained syntax diagnostics. Strict
compilation of the patched emission is recorded in the candidate replay.

Native inventory, `Check`, `About` and `Print` cover every declaration in
`rv64d.v`. The reader checks the classified floating-point axioms by name and
checks that each `Print` shows an axiom declaration. The normalized readings
are byte-identical and include types, declaration metadata and all printed
executable bodies. The bundle binds both full reading digests and the matching
field digests for every declaration.
The complete reads and compiled objects stay in native build storage.

The vector rounding-mode comment in `99659edd` changes one source digest in
the generation receipts. Paired re-emission at `569951b7` confirms the same
configuration, arguments, ordered plugin identities and emitted axioms as the
historical pair. Each refreshed emission reproduces both of its frozen files
byte for byte. The comparison reuses the readings bound to those bytes.
