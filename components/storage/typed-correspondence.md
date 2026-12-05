# Finite typed-updater Gallina comparison

This comparison exercises the [typed storage entry](typed-entry.md) without changing its source-bound contract.

`python tools/run.py test --only storage_typed_correspondence` checks a finite
correspondence between the compiled typed updater and
[ExecutableIndex.v](../../proofs/ExecutableIndex.v). A fixed dictionary maps
complete six-word keys to strictly increasing natural ranks and distinct
complete 96-byte extent encodings to natural payload identities. The decoder
checks canonical node bytes, identity, generation and occupancy before
translating every allocated block, including prior roots, and refuses unknown
keys or extents. The dictionary is selected before the native operations, not
from the returned bytes.

The native sequence inserts, splits, replaces, batch inserts, deletes and
compacts. For each accepted step, the generated comparison checks published
shape, the flattened reference map and the observed native path-read answers
for every dictionary key. Earlier roots keep their byte prefixes and maps.
An unsorted batch and an exhausted arena refuse in both implementations.
The locked prover checks the generated equalities by conversion and
`rocqchk` rechecks the staged dependency closure; changing a returned known
extent identity causes conversion to refuse. The host-only translation case
does not compile the C or Gallina sources.

This finite witness projects complete keys and extents without comparing
arbitrary 384-bit key order or proving the C decoder, tree operations,
authentication, target correspondence or whole storage refinement. It supplies
no installed storage or recovery verdict.
