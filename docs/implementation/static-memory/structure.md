# Static-memory structure: the deletion parameter

> Non-normative research. The [requirements register](../../requirements-register.md)
> remains authoritative; nothing here changes an admission criterion, and research
> outputs confer no landing credit and accept no requirement. The proofs below are
> human-readable arguments over the baseline's finite integer model, not
> machine-checked theorems. Each claim is labelled as a peer-reviewed citation, an
> elementary argument proved here, a finite executable outcome, or an open question.

The [baseline](baseline.md#structural-questions-left-open) measures distance from
laminar lifetimes by the fewest intervals `k` whose deletion makes the family
laminar. Computing `k` takes polynomial time. Two stacks attain the peak load
whenever the crossing graph is bipartite, including every case with `k <= 1`.
Already at `k = 2`, deciding whether the load is attainable is
[NP-complete for binary extents](#load-attainment-is-np-complete-at-deletion-number-two).
For triangle-free crossing graphs the first possible gap is at three deletions,
where [the same hardness holds](#hardness-at-the-triangle-free-threshold).

## Problem statement and input encoding

An instance has `n` objects. Object `i` has a positive integer extent `w_i` and a
nonempty half-open reservation interval `J_i = [b_i, e_i)` with integer endpoints;
extents and endpoints are encoded in binary, so the input length is the sum of their
bit lengths and is unrelated to their magnitudes. There is one arena with origin
zero, every nonnegative integer base is legal, alignment is one, nothing is pinned,
and no owner, bank, bounds or multiple-execution constraint applies. A placement
assigns each object a base `a_i`; it is legal when any two objects whose intervals
intersect have disjoint extents `[a_i, a_i + w_i)`. `L_charge` is the largest sum of
extents live at one instant and `OPT` the least span of a legal placement, so
`L_charge <= OPT` by the [baseline's inequality](baseline.md#executions-objects-and-physical-charge).

Two intervals **cross** when they intersect and neither contains the other, which
with half-open integer intervals is the strict interlacing `b_i < b_j < e_i < e_j`
or its mirror. Equal intervals contain each other and do not cross; adjacent
intervals such as `[0, 2)` and `[2, 3)` are disjoint. The **crossing graph** has the
objects as vertices and the crossing pairs as edges. A family is laminar exactly
when this graph has no edge, and the **deletion number** `k` is the least number of
vertices whose removal deletes every edge.

## Replay and identity

From the host checkout:

```console
python tools/run.py static-memory structure --json
python tools/run.py test --only static_memory_structure
python tools/run.py test --only static_memory_structure --slow
```

The command calls [`report`](../../../tools/vos/static_memory_structure.py), whose
receipt keeps every field of the earlier structural report and adds, per case, the
dynamic programme's deletion set, the crossing graph's two-colouring or odd cycle,
and the justified exact search; it adds the evaluated decomposition contracts, their
witnesses, a sweep over every small interval shape, and a seeded random sample of
larger families. The enclosing experiment receipt binds the source bytes of the module
and of this document. The measured figures, that is the optima, deletion numbers,
bounds, node counts and the tallies of the sweep and the sample, live in that receipt.
The receipt replays the finite cases. The general proofs stand separately.

## The deletion number is polynomial

**Peer-reviewed source.** The crossing relation is the overlap relation on intervals:
two intervals are adjacent when they intersect without nesting. Gavril proved that
overlap graphs of interval families are exactly the circle graphs and gave
polynomial algorithms for a maximum clique and a maximum independent set of a
circle graph given its representation: F. Gavril, [*Algorithms for a maximum clique
and a maximum independent set of a circle graph*, Networks 3 (1973), pages 261 to
273](https://onlinelibrary.wiley.com/doi/10.1002/net.3230030305). The identification
of the crossing graph with an overlap graph, and of a minimum deletion set with the
complement of a maximum independent set, are elementary and stated here rather than
attributed to that paper, which works with chord representations and says nothing
about this repository's equal-interval convention.

**Elementary argument proved here.** Let `c_0 < ... < c_m` be the distinct
endpoints, so `m + 1 <= 2n`. Write `I(s, t)` for the intervals `[c_p, c_q)` with
`s <= p < q <= t`, write `w(s, t)` for the number of intervals equal to `[c_s, c_t)`,
and let `F(s, t)` be the size of a largest laminar subfamily of `I(s, t)`. Then
`F(s, s) = 0` and, for `s < t`:

```text
F(s, t) = w(s, t) + max( F(s + 1, t),  max over s < q < t of  F(s, q) + F(q, t) )
```

*Proof.* Every interval of `I(s, t)` nests in `[c_s, c_t)`, so the `w(s, t)` equal
copies join any laminar subfamily of the rest without creating a crossing; a largest
subfamily therefore contains them, and the recurrence counts them once. Let `S'` be
the remaining members of a largest subfamily. If no member of `S'` starts at `c_s`,
then `S'` lies in `I(s + 1, t)`. Otherwise let `q` be the largest end index among
members of `S'` starting at `c_s`; then `q < t`. Any member `[c_p, c_q')` of `S'` with
`p < q < q'` would have `p > s` by the choice of `q` and would cross `[c_s, c_q)`, so
every other member lies in `I(s, q)` or in `I(q, t)`, which gives the upper bound.
Conversely a laminar family in `I(s, q)` and one in `I(q, t)` are jointly laminar
because every interval of the first ends by `c_q` and every interval of the second
starts at or after `c_q`, so they are disjoint; and a laminar family in
`I(s + 1, t)` is one in `I(s, t)`. Hence equality. The maximum laminar subfamily is
`F(0, m)`, its complement is a minimum deletion set, and `k = n - F(0, m)`, because
any deletion set that leaves a laminar family has a laminar complement. The table
has at most `4 n^2` cells and each is filled by at most `2n` additions of counts, after
one sort of the endpoints; the magnitudes of the endpoints are only compared. The
work is therefore polynomial in the binary input length.

**Finite outcome.** [`maximum_laminar_subfamily`](../../../tools/vos/static_memory_structure.py)
implements the recurrence with equal intervals grouped by their compressed endpoint
pair, reconstructs the kept set, and checks that the removed set hits every crossing
pair. The focused tests compare its minimum with the existing subset enumeration on
every three-interval family over four coordinates and on seeded random families, and
check equal intervals, adjacent endpoints, the empty family and input permutation.

## Two laminar stacks attain the charged load

**Theorem, proved here.** If the objects split into two laminar subfamilies, which
is exactly the case that the crossing graph is bipartite, then `OPT = L_charge`, and a
placement attaining it is constructed by sorting and two stack passes.

*Proof.* Place the first subfamily by the [baseline construction](baseline.md#a-complete-laminar-special-case):
at any instant its live objects form a chain of nested groups placed consecutively
from the origin, so they occupy exactly `[0, load_1(t))`. Place the second subfamily
by the same construction and reflect it, giving each object the base
`L_charge - base - extent`; at instant `t` it occupies exactly
`[L_charge - load_2(t), L_charge)`. Because `load_1(t) + load_2(t) <= L_charge` at every
instant, the two occupied bands never meet, every base is a nonnegative integer, and
the span is at most `L_charge`, which is also a lower bound. The bases are computed by
the constructor's sorting and stack, so the construction is polynomial and enumerates
no addresses.

**Corollaries.** Deletion number at most one leaves a laminar family plus one
object, which is a split into two laminar subfamilies, so every family with `k <= 1`
has `OPT = L_charge`. More generally the theorem
applies whenever some minimum deletion set is itself laminar, and to families with
arbitrarily large `k` whose crossing graph happens to be bipartite. Bipartiteness is
decided by a breadth-first two-colouring of the crossing graph; when it fails, the
two equally coloured neighbours close an odd cycle of crossing pairs, which the
receipt carries as the certificate. The converse of the theorem is false: the
canonical-remainder witness below has a triangle in its crossing graph and still
attains its load, so the theorem is a sufficient condition and not a
characterization.

**Finite outcome.** [`two_stack_placement`](../../../tools/vos/static_memory_structure.py)
builds the placement, passes it through the independent checker, and refuses a
non-laminar half, a non-partition, non-unit alignment and a capacity below the load.
The tests replay the placement cell by cell, independently of the module's checker,
compare its span with the address-enumerating oracle's optimum on seeded random
bipartite families, and check that every non-bipartite family's certificate is a
simple odd cycle of crossing pairs whose deletion number is at least two.

## Load attainment is NP-complete at deletion number two

**Theorem, proved here.** Deciding `OPT = L_charge` is NP-complete even when the
crossing graph consists of one triangle and isolated vertices, the only endpoints
are integers from zero through five, and no base is prescribed. In this family
`k = 2`, since two vertices cover the triangle and one cannot. Membership in NP
follows by guessing bases bounded by the load, checking all interfering pairs
and computing the peak at starts. The load is at most the sum of the extents,
so the certificate has polynomial bit length. The graph restriction is also
checkable in polynomial time.

**Reduction.** Take a nonempty list of positive binary integers `w_i` with
sum `2h`. [Karp's PARTITION problem](https://doi.org/10.1007/978-1-4684-2001-2_9)
asks whether a subset sums to `h`. Requiring an even total preserves hardness
because doubling every input integer preserves the answer. Put `L = 2h + 2`
and construct the following objects.

| Object | Extent | Reservation |
| --- | --- | --- |
| A | 1 | `[0, 3)` |
| R | 1 | `[1, 4)` |
| B | `h` | `[2, 5)` |
| P | `L - 1` | `[0, 1)` |
| X_i for each item | `w_i` | `[1, 2)` |
| Q | `h + 1` | `[3, 4)` |
| S | `L - h` | `[4, 5)` |

The only crossings are among A, R and B. Every other interval is a single
tick, so it is disjoint from or contained in each interval it meets. The
loads at ticks zero through four are `L, L, h + 2, L, L`. The construction
uses only sums and differences of polynomial bit length and adds six objects.

In span `L`, A and P tile the arena at tick zero. Reflect addresses if
necessary so A occupies cell zero. At tick four B and S also tile the arena,
so B must touch an edge. B overlaps A in time at tick two, forcing B to
occupy `[h + 2, L)`. At tick three R and Q tile the remaining `[0, h + 2)`.
R cannot occupy cell zero because it coexists with A at tick one. Hence R
occupies cell `h + 1`. At tick one the X objects must now fill `[1, h + 1)`
and `[h + 2, L)`, two bands of length `h`. Contiguity prevents an object
from straddling R, so the objects in the first band give a partition.

Conversely, pack each half of a partition consecutively into its band. Use
the forced positions for A, R and B, put P at one and put Q and S at zero.
This attains `L`. Even without a partition, span `L + 1` suffices. Keep A, P
and S in place, put R at one and B at `h + 3`, and start both the consecutive
list of all X objects and Q at two during their disjoint reservations.
Thus the two possible optima of the reduction are exactly `L` and `L + 1`.

An exact algorithm running in `f(k) * poly(input length)` time would therefore
solve PARTITION in polynomial time by setting `k = 2`, even if given a minimum
deletion set such as A and B. This excludes such an algorithm unless `P = NP`.
The reduction uses binary extents. It proves neither strong NP-hardness nor
a constant-factor approximation barrier.

**Sharp gap witness.** Take the single item of size two. No subset sums to one,
so the peak is four and the optimum five. In table order the bases
`[0, 1, 4, 1, 2, 2, 0]` attain five. The two-stack theorem excludes a gap for
smaller deletion numbers. For a positive control, two unit items have the same
total and admit a placement at four.

**Replay contract.** The structural report must replay the gap and positive
control with both exact solvers, agree on the load and deletion number, and
pass independent optimality checking. The focused structural tests must also
compare the reduction with subset enumeration on small inputs, check the
displayed bases cell by cell and check every proper subfamily of the gap
witness for load attainment. These finite tests exercise the construction.
The general equivalence rests on the argument above.

## A sharp gap threshold for triangle-free crossing graphs

**Theorem, proved here.** Among families with a triangle-free crossing graph, the
least deletion number permitting `OPT > L_charge` is three.

*Lower bound.* An odd cycle of length at least five needs at least three vertices
to hit all its edges: each chosen vertex hits only two cycle edges. A triangle-free
graph with a vertex cover of size at most two therefore has no odd cycle, so the
two-colouring procedure succeeds and the two-stack theorem gives `OPT = L_charge`.
Without triangle-freeness the same theorem excludes deletion numbers zero and one.

*Upper bound.* Use the following objects, each row giving identity, extent and
reservation interval. These are the `g0` through `g6` definitions of the already
mechanized `gap_family` in [StaticMemoryLaminar.v](../../../proofs/StaticMemoryLaminar.v),
now emitted as the `five-cycle-load-gap` contract by
[`load_gap_contract`](../../../tools/vos/static_memory_structure.py):

```text
g0: 1, [2, 4)    g1: 2, [3, 5)    g2: 2, [4, 6)
g3: 1, [2, 5)    g4: 3, [5, 6)    g5: 3, [0, 3)
g6: 2, [1, 2)
```

The crossing graph is precisely the cycle `g0, g1, g2, g3, g5, g0`, with `g4` and
`g6` isolated. It has no triangle and needs three deletions: two vertices hit at
most four of its five edges, while deleting `{g1, g3, g5}` hits every edge.
The load is five. Here is a direct proof that span five is impossible, independent
of address enumeration.

At instant one, `g5` and `g6` fill the arena, so `g5` occupies an edge band of
length three. Reflect addresses if necessary to make that band `[0, 3)`. At
instant two, `g5`, `g0` and `g3` fill the arena, forcing the two unit objects to
occupy cells three and four. At instant four, `g1`, `g2` and `g3` fill the arena;
two extents of length two and one unit can put that unit only at zero, two or four.
Thus `g3` is at four and `g0` is at three. At instant three, `g1` coexists with
both unit objects and has base zero or one. At instant four, `g1` and `g2` tile
`[0, 4)`, forcing `g1` to zero and `g2` to two. But at instant five `g4` needs
three consecutive cells beside `g2`'s `[2, 4)`; the free bands have lengths two
and one, a contradiction. The bases `[4, 1, 3, 0, 0, 1, 4]` in identity order
give a legal placement of span six. Hence `OPT = 6 > 5 = L_charge`.

The proof file already mechanizes the latter inequality and the matching legal
placement by exhaustive computation with a completeness theorem. The crossing-graph
argument above connects that existing result to the deletion parameter; it is a
human-readable proof. The [extent-gcd lemma](#an-exact-search-without-address-enumeration)
below also proves that multiplying all these extents by any positive integer `d`
gives `OPT = 6d` and `L_charge = 5d`, with the same triangle-free graph and deletion
number. Thus this is an infinite family at the sharp triangle-free threshold.

**Finite outcome.** The structural receipt replays the unit-scale witness with
both exact solvers and the independent optimality checker, and emits a binary-scale
version. The focused tests additionally certify that every proper subfamily of the
unit-scale witness attains its own load, with a placement checked cell by cell.
That establishes inclusion-minimality for these specified objects and extents.
The least object count over other families and extents is not established.

## Hardness at the triangle-free threshold

**Corollary, proved here.** Deciding load attainment is NP-complete even for
a five-cycle plus isolated vertices. Use the same PARTITION input and double
the weights if needed to ensure `h >= 2`. Keep the intervals of the five-cycle
witness above. Give `g0` extent one, `g1, g2, g3` extent `h` each, `g5` extent
`2h - 1` and `g6` extent `h + 1`. Replace `g4` by the item objects of extents
`w_i`, all with its interval `[5, 6)`. This preserves the crossing cycle and
adds only isolated vertices. The loads from tick zero are
`2h - 1, 3h, 3h, 2h + 1, 3h, 3h`.

In span `3h`, the tiling at tick one lets us reflect to put `g5` at zero.
At tick two the base of `g3` is either `2h - 1` or `2h`. At tick four
three equal extents tile the arena, so this base is a multiple of `h`.
Since `h >= 2`, it is `2h`, with `g0` at `2h - 1`. At tick four `g1`
must start at zero or `h`. The latter would overlap `g0` at tick three,
so `g1` starts at zero and `g2` at `h`. At tick five `g2` therefore
separates two length-`h` bands for the items. As before, a partition is
necessary and sufficient. In the reverse direction use these bases, put
`g6` at `2h - 1` and pack the two halves consecutively in the outer bands.
Membership in NP and polynomial bit cost follow as in the triangle case.
Focused tests must compare these instances with subset enumeration too.

Both reductions extend to any larger fixed deletion number by adding
disjoint time blocks, each containing one pair of crossing unit objects.
Each block increases the minimum vertex cover by one and fits within the
existing load independently. This preserves the answer and creates no
triangle in the five-cycle construction.

## Decompositions refuted by small witnesses

Each contract below is a natural way to reduce placement to the deleted objects and
the laminar remainder. [`decomposition_values`](../../../tools/vos/static_memory_structure.py)
evaluates each proposal for every minimum deletion set of each witness.
An independent checker replays the exact oracle's optima. The table gives the
least object count at which each contract fails,
using the larger family for a pair. The report's sweep independently checks for
smaller refutations in its bounded domain.

| Contract | Statement | Fails at | Why not earlier |
| --- | --- | --- | --- |
| `bottom-block` | For some minimum deletion set, placing the deleted objects optimally on their own at the origin and stacking the laminar remainder above that block is optimal | three objects | Two objects with `k = 1` cross, so they coexist and every placement spans both extents |
| `signature` | The optimal span is a function of the remainder's charged load and the multiset of deleted extents | a pair of families with three and two objects | With no deletion the load determines the span. A crossing pair must coexist, so its span is the remainder load plus the deleted extent |
| `band` | For some minimum deletion set, the optimum is the larger of the load and the deleted objects' own optimal span plus the remainder's largest load during their lifetimes | four objects | `k <= 1` is settled by the two-stack theorem; the only three-object family with `k = 2` is three mutually crossing intervals, which share an instant, so every stack of them is optimal |
| `canonical-remainder` | For some minimum deletion set, the constructor's placement of the remainder at the origin extends to an optimal placement by choosing bases for the deleted objects alone | five objects | The argument below covers all extents on at most four objects |

**Canonical remainder with at most four objects.** A laminar
minimum deletion set works by the two-stack theorem. A bipartite graph on at
most four vertices has such a set. If its minimum cover has size two, the two
colour classes must each have size two, since either class is itself a cover.
A smaller minimum cover is already laminar.

A non-bipartite graph on at most four vertices contains a
triangle of crossing intervals, which share an instant. If every pair of
objects overlaps, they all share an instant by taking the latest start, and
any minimum deletion set can be stacked above its canonical remainder.

In the remaining case the fourth object X is disjoint from a triangle member
T. Keep X and T at the origin and delete the other two triangle members.
This cover is minimum because of the triangle. Stack the two deleted objects
down from the load, putting the ones that overlap X first. Both fit above T
by the common instant of the triangle. Those overlapping X fit above X because
together with X they too intersect pairwise and share an instant. Thus the
canonical placement extends at the load, for arbitrary positive extents.

The witnesses, with intervals written `[start, reuse)` and unit extents unless stated:

- **`bottom-block-witness`.** `a = [0, 1)` with extent two, `b = [1, 3)`, `c = [2, 4)`.
  Only `b` and `c` cross, so either alone is a minimum deletion set. Whichever is
  deleted, `a` stays in the remainder and its extent alone is the family's load, so
  the block decomposition stacks the deleted object above that load; the whole family
  nevertheless fits within the load, because `a` fills it while alone and `b` and `c`
  share it afterwards.
- **`signature-pair-small` and `signature-pair-large`.** The small family is
  `a = [0, 2)` and `b = [1, 3)` with extent two; deleting `a` leaves a remainder whose
  load is `b`'s extent, with `a`'s extent deleted, and the two objects coexist, so the
  span is the sum of both extents. The large family is `a = [0, 1)`, `b = [0, 2)`,
  `c = [1, 3)`; deleting `c` leaves a remainder of the same load, since `a` and `b`
  coexist, with the same deleted extent, yet the family fits within its load because
  `a` and `c` never coexist and `c` takes `a`'s cell. Equal signatures, different
  optima.
- **`band-witness`.** `a = [0, 2)`, `b = [0, 4)`, `c = [1, 3)`, `d = [3, 5)` with extent
  two. The crossing pairs are `a` with `c` and `b` with `d`, which share no object, so
  a minimum deletion set takes one object from each pair; for every such set the band
  bound exceeds the optimum, which equals the load. The bound prices the deleted
  objects as one block above the remainder's peak, although the member that makes the
  block tall and the remainder's peak never coincide.
- **`canonical-remainder-witness`.** `r1 = [0, 2)`, `r = [0, 3)`, `d1 = [1, 4)`,
  `d2 = [2, 5)`, `r2 = [4, 6)` with extent two. The crossing pairs are `d1` with `d2`,
  `r1` and `r`, and `d2` with `r` and `r2`, so `{d1, d2}` is the only minimum deletion
  set and the crossing graph contains the triangle `d1, d2, r`. The constructor
  places `r` below `r1` and `r2` at the origin; every cell below the load except the
  top one is then occupied while `d1` starts and again while `d2` ends, and `d1` and
  `d2` coexist, so within the load both would need that top cell and the canonical
  remainder forces a span above the load. A placement at the load exists in which
  `r2` sits above `d2`: the remainder is not placed canonically in any optimal
  placement of this family.

**What stays unrefuted within the searched space.** The default report sweeps every
interval shape with at most three objects and extents at most two, and the slow test
sweeps every shape with four objects at the same extent bound, both against the
exact oracle. Within those domains no family with a nonzero deletion number has an
optimum above its charged load, and no four-object family refutes the
canonical-remainder contract. The report also draws a seeded random sample of families
larger than the sweep exhausts, whose seed, size and domain are fields of the receipt,
and decides each by the justified search: a placement returned at the load certifies
attainment independently of the search's completeness, because the checker accepts
the placement and the load is a lower bound, while a completed search above the load
would be a candidate counterexample that the receipt records with the oracle's replay.
The sample reaches non-bipartite families with deletion number at least two and
contains no family above its load; that is finite evidence about the sampled families
and nothing more. The named five-cycle witness above is outside those sampled
families, as is the triangle witness at deletion number two.

## An exact search without address enumeration

**Lemma, proved here (left-justification).** For every legal placement there is a
legal placement of no greater span in which every base is zero or equals the top of
an interfering object whose extent lies below it.

*Proof.* While some object violates the condition, lower it by one. The only
interfering objects it can newly meet are those whose top equals its old base, and
the condition says there are none; objects above it move no closer. The span never
grows, the sum of bases decreases and is bounded below by zero, so the process stops
at a placement satisfying the condition.

**Lemma, proved here (extent-gcd lattice).** Let `d` be the greatest common divisor
of the positive extents. Every legal placement can be replaced by one of no greater
span whose bases and span are multiples of `d`. Consequently a placement within
capacity `H` exists exactly when one within `d floor(H / d)` exists, and multiplying
all extents by a positive integer `s` multiplies the optimum by exactly `s`.

*Proof.* Left-justify a placement. A supporting object's base is strictly smaller
because its extent is positive. Induction in increasing base order therefore
makes every base a sum of extents, hence a multiple of `d`; the maximum of their
tops is also a multiple. For scaling, multiplying a legal placement gives the
upper bound `s OPT`. Left-justify an optimum of the scaled instance: every base is
a multiple of `s`, so dividing all bases and extents by `s` gives a legal placement
of the original instance and proves the reverse inequality. The empty family has
span zero and uses quantum one by convention.

**Completeness, proved here.** Sort such a placement by base, breaking ties by
identity. Each object's supporting neighbour has a smaller base and so precedes it.
A search that places objects in nondecreasing base order, with identity ties, and
offers each object only base zero and the tops of already placed interfering
objects, therefore visits every left-justified placement of a given height.
[`justified_exact`](../../../tools/vos/static_memory_structure.py) runs that search as a
feasibility test, remembering placed sets whose completion failed because the
remaining subproblem depends only on the placed set, and finds the least feasible
height by binary search over multiples of the extent gcd between the load, below
which the load bound refuses every height, and a feasible upper bound. The upper
bound is the laminar remainder stacked
at the origin with the deleted objects placed consecutively above it, which is legal
because deleted objects then occupy their own address bands; when it exceeds the
capacity the search is first run at the largest gcd multiple within the capacity;
the lattice lemma makes an infeasible result there a complete infeasibility for the
original capacity, including its residual cells. The receipt records the gcd as
`height_quantum`. A bipartite crossing graph skips the search entirely.

**Scope.** Candidate bases are sums of extents and heights are compared, never
scanned, so the search runs unchanged on the receipt's binary-scale families where
the address-enumerating oracle cannot. The number of heights tested is logarithmic
in the sum of extents divided by their gcd, hence polynomial in the input length;
common scaling leaves the sequence of normalized heights and the search node count
unchanged. Each feasibility test is
exponential in the object count in the worst case, so this is an exact algorithm and
not a parameterized one. A work-budget cutoff reports `incomplete` with the proved
bounds and no optimum. The tests compare its span with the existing oracle on seeded
random families, check its certificate, cutoff, capacity, refusal and permutation
behaviour, and solve the canonical-remainder witness by search at its load. They
also compare common-scaled gap families through binary magnitudes, capacities
between lattice points and budget cutoffs against the unit-scale result.

## Limits of fixing deleted objects first

One approach would fix the deleted objects' bases from a small candidate set
and then place the laminar remainder around them. Two facts clarify the limits
of this approach.

**Candidate bases are subset sums.** In a left-justified optimal placement each
deleted object rests on a chain of supporting objects, so its base is a sum of extents
along that chain. Even at `k = 1` there can be exponentially many such bases.
Give `m >= 2` objects the same lifetime `[0, 2)` and extents
`1, 2, ..., 2^(m-1)` in powers of two. One unit object with lifetime `[1, 3)`
crosses all of them and is the unique minimum deletion set. All objects
coexist, so every consecutive stack in any order is left-justified and
optimal. Choosing the subset below the unit object realizes all `2^m` bases
from zero through `2^m - 1` in an instance of polynomial bit length in `m`.
This rules out enumerating all such bases efficiently. The two-stack
construction still finds one optimum directly.

**The remainder around fixed obstacles is hard, proved here by reduction.** Given
positive integers `w_1, ..., w_n` with even sum `S`, PARTITION asks whether some subset
sums to `S / 2`; it is NP-complete under binary encoding, a peer-reviewed classical
result: R. M. Karp, [*Reducibility among combinatorial problems*, in Complexity of
Computer Computations, Plenum Press, 1972, pages 85 to 103](https://doi.org/10.1007/978-1-4684-2001-2_9).
Take `n` remainder objects, all with interval `[0, 1)` and extents `w_i`, which are
equal intervals and hence laminar, one obstacle of extent one fixed at base `S / 2`
during `[0, 1)`, and height `S + 1`. The free cells are the two bands below and above
the obstacle, each of capacity `S / 2`; the extents sum to `S`, so a legal placement
covers every free cell, each contiguous extent lies within one band, and the bands
are a partition. Conversely a partition places the objects. Deciding whether a
laminar remainder has a legal placement of a given height around one fixed obstacle
is therefore NP-hard under binary encoding, already for a single obstacle and a
remainder of equal intervals. This says nothing under unary encoding and nothing
about the original problem: the reduction's whole family is laminar with `k = 0`, so
the constructor places it at its load without fixing any base in advance, and the
obstacle's base at `S / 2` is the adversary's choice, whereas a placement with the
obstacle at zero is already optimal for this family. It shows that the remainder
subproblem cannot serve as a polynomial oracle for arbitrary candidate bases; a
parameterized algorithm of this shape must restrict the candidates and prove the
remainder tractable for those candidates together.

**Consequence for candidate sets.** Suppose one could compute in polynomial
time a polynomial-size list of bases per deleted object covering some optimum
and solve the remainder in polynomial time at each candidate combination.
At `k = 2`, enumerating all pairs would decide load attainment in polynomial
time. The [unrestricted-base reduction](#load-attainment-is-np-complete-at-deletion-number-two)
therefore excludes these joint guarantees unless `P = NP`.

## Research handoff for the open structural proofs

The survey's [near-laminar results](../../background/open-math-conjectures.md#project-specific-questions-not-established-named-conjectures)
refer to the exact binary-encoded model above. The next mechanization can state
the deletion recurrence, two-stack placement and left-justification lemmas against
that model, with the executable recurrence and candidate checker as separate
refinement targets. The existing laminar theorem and load-gap witness are proof
inputs; they do not establish these additional arguments by analogy.

For `k = 2`, a mechanization should prove both directions of the PARTITION
reduction and bound the construction's bit cost. Useful proof tests retain equal endpoints,
adjacency, binary-scaled extents, the noncanonical-remainder witness and the
triangle-free `k = 3` gap. An extension to alignment or pinned bases starts a
separate statement and retains the existing constrained-base counterexamples.
This handoff changes none of the research item's open status.

## What remains open

- The complexity for unary extents at the two thresholds.
- A machine-checked statement of the deletion-number recurrence, the two-stack
  theorem and the left-justification lemma; the arguments here are human-readable.
- Every extension the baseline names: non-unit alignment, restricted positions,
  owner, bank and multiple-execution constraints need their own parameters and
  encodings, and the alignment counterexample in the report already breaks
  peak equality for constrained bases.
- The source-lifetime bridge: none of this establishes that a compiler exports
  reservation intervals with a small deletion number, or any interval family at all.

The [research agenda's structural item](../../background/static-memory-research.md#research-todo-list)
remains open under its full acceptance conditions; this document supplies the
polynomial parameter, the bipartite extension, both sharp gap thresholds,
the binary hardness reduction, refutations and exact search over the extent-gcd lattice.
