# Finite rank-48 identity replay

This is the accepted scope for an independent exact check of the ordinary
`4x4x4_48_204` construction cited by the [survey](open-math-conjectures.md).
The host `matrix-identity` command consumes the six explicitly supplied PLinOpt
`.sms` and `.slp` files for L, R and P. It never executes those programs as
Python or compiles upstream software. Inputs stay outside this repository.

```console
python tools/run.py matrix-identity replay --fetch --output ABSOLUTE_REPORT_PATH
python tools/run.py matrix-identity replay --source-dir ABSOLUTE_INPUT_DIRECTORY
python tools/run.py matrix-identity check-report
```

The [retained report](rank48-replay.json) checks all 4,096 bilinear coefficients,
48 products and 204 linear operations (200 additions/subtractions and four
halvings), with both corruption controls refused. Its upstream identity is
[the pinned PLinOpt edition](../../tools/matrix-identity/plinopt.json).
`check-report` checks receipt identities without retrieving or rerunning external
inputs; only `replay` performs the finite mathematical check.

Acceptance requires strict parsing of sparse rational matrices and a bounded
linear straight-line language. Duplicate entries, undefined or overwritten
variables, unknown syntax, extra outputs, wrong dimensions and nonlinear
operations are refused. The replay checks that every nonunit scaling halves
its input. It charges additions, subtractions, negations and nonunit scalings
separately from bilinear products. Copies are free in this algebraic count.

Exact symbolic interpretation must match each program to its matrix. Let
`i = 4a + b`, `j = 4c + d` and `k = 4e + f` be the row-major indices of two
inputs and an output. The coefficient of `A[i] B[j]` in `C[k]` is
`sum_r P[k,r] L[r,i] R[r,j]`. Ordinary multiplication requires this to be
one when `a = e`, `b = c` and `d = f`, and zero otherwise. Bilinearity makes
these [coefficient checks](../../tools/vos/matrix_identity.py#tensor)
sufficient for all rational inputs. They establish a 48-product upper bound.
Optimality would require a separate lower bound.

The first negative control changes one coefficient of `L` and requires the
symbolic program comparison to fail. The second changes its program to agree
with the wrong coefficient. All three maps must now match their programs,
and the bilinear coefficient check must reject their composition. A parser
failure or rejection at the wrong step invalidates the replay.

The retained report binds all six input hashes, the immutable upstream revision
and the local checker source hashes. Replay from a supplied directory works
offline. Fetching the pinned inputs, when explicitly requested, uses a unique
system temporary directory and hash-checks every file against the recorded
input manifest. Tests use small authored identities and negative cases; no
benchmark, external proof replay or target implementation is implied.

This checks a finite rational identity and its straight-line operation count.
It supplies no Rocq theorem, compiler correspondence, floating-point equality,
numerical stability, target timing, bounded scratch implementation or approval
to replace the frozen FP32 pilot. Alternative-basis recursion costs are outside
this ordinary-basis replay. Q30g still owns any later arithmetic slice.
