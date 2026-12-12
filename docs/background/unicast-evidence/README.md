# Finite check of the Li–Li counterexample

The [survey](../open-math-conjectures.md#li-li-undirected-multiple-unicast-conjecture)
uses Braverman and He's [version 1 construction](https://arxiv.org/html/2610.10108v1).
The replay takes a local copy of that HTML article outside the checkout.
It uses only the numerical lists `C` and `J` in §4 and `R` and the order
`pi` in Appendix A. No upstream program or article is bundled or executed.

## Replay contract

Run [the checker](check.py) from the checkout root with the [project Python](../../../tools/pyproject.toml)
and the path to the saved article.

```console
python docs/background/unicast-evidence/check.py PATH_TO_ARTICLE.html
```

Acceptance requires the four lists to match the selected edition by digest,
the order to cover every vertex exactly once and the deleted edges to partition
into constants, ignored edges and demands. Rebuild the point–line incidences,
check physical distances and replay the linear code in vertex order. A missing
input, duplicate transmission, bad interpolation, missing demand or incorrect
output must fail. A control that zeros the symbol on physical edge 0 must
produce a decoding mismatch. The command must exit nonzero on a discrepancy
or unreadable input.

The replay reproduced all 157 demanded basis vectors, used each of the
735 physical edges once and found distance five for every demand. With edge
0 zeroed, a sink recovered the wrong vector. Changing an entry of the
deletion set also failed the input digest check.

## Why the check suffices

Each symbol carries its full coefficient vector over the field of nine elements.
A source supplies its own basis vector. At each vertex, the five known values
determine a homogeneous quartic. For input direction `u_i`, the weight at
direction `x` is

```text
product over j != i of det(x, u_j) / det(u_i, u_j).
```

Distinct directions make the denominators nonzero. These five quartics
evaluate to the identity matrix on the input directions, so they form a basis
of the five-dimensional space of homogeneous quartics in two variables.
Use the paper's coordinates without rescaling, cubing each coordinate at line
vertices. The resulting linear map decodes every input precisely when each
sink recovers its own basis vector. This avoids the need to prove a separate
dimension bound for the global solution space.

For execution `i`, let the vertex in position `j` send at slot `i+j`.
Its physical inputs arrive from earlier positions. Each physical edge has
a single sender, so successive executions never contend for it. The fixed
startup delay vanishes in the limiting rate. Every routed unit
uses at least five edges. Summing the 735 shared edge capacities over 157
demands bounds the common routing rate by `735/(5*157) = 147/157`.
The [ensemble handoff](../../assurance/proof-reuse/protocols.md#research-handoff-for-future-communication-proofs)
owns any application to a concrete topology.
