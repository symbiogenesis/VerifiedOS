# Exact checks of twelve finite Hadamard matrices

This directory retains the reproducible evidence behind the finite-order claim in
the [open mathematics survey](../open-math-conjectures.md#hadamard-matrix-conjecture).
It checks twelve compressed CSV matrices from the public `hoa64` mirror at commit
[`d825201089123126ce792d4921cba4ae1b8977a3`](https://github.com/bbeartheancient/hoa64/tree/d825201089123126ce792d4921cba4ae1b8977a3/matrices).
The source bytes are downloaded only for a local run; this repository does not
redistribute the matrices.

| File | Role |
| --- | --- |
| [manifest.json](manifest.json) | The complete twelve-file scope, pinned URLs, and expected SHA-256 digests of both compressed and decoded bytes |
| [verify.py](verify.py) | Exact verifier and report generator |
| [verification.json](verification.json) | Deterministic result generated from the manifest and matrix bytes |

Run both commands from the repository root with the Python minor declared in
[the tools project](../../../tools/pyproject.toml).

```console
python docs/background/hadamard-evidence/verify.py --input-dir out/hadamard-inputs --download
python docs/background/hadamard-evidence/verify.py --input-dir out/hadamard-inputs
```

The verifier checks the mirror, full commit hash and exact file URLs and
requires twelve distinct orders. The first command fetches each pinned URL,
checks its compressed digest before saving it, checks the decoded digest, and
verifies the matrix. The second command
rechecks the retained files without network access. Both compare their computed
results with `verification.json` and fail on any mismatch. `--write-report` is
available when intentionally regenerating the tracked report after a reviewed
change to the manifest or verifier.

The [row check](verify.py#check_rows) requires square dimensions and literal
`1` or `-1` entries. Each row has squared norm `n`. Two rows at Hamming
distance `d` have `n - d` matching signs and `d` opposite signs, so their dot
product is `n - 2d`. Testing `2d = n` for every distinct pair proves
`H H^T = n I` without rounding.

The controls include a valid matrix, a flipped sign, a non-sign entry and
a missing row. A fifth case uses a matrix of order five with positive
diagonal and negative off-diagonal. All its distinct row pairs have distance
two but dot product one, so comparing against a rounded-down half-order would
incorrectly accept it. The report covers the supplied matrices only.
General existence and fast transforms require separate evidence.
