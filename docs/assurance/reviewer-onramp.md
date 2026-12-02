# Reviewing the requirements register

*Non-normative guidance for independent, Coq-literate reviewers. The [requirements register](../requirements-register.md) governs the review (R-05-150a).*

## 1. Scope of review

Audit the register entry by entry and cite requirement IDs (R-05-150, R-05-152).

- Evaluate obligations from their entries. Look for normative claims missing from the register (R-05-151). [Design rationale](../spec.md)
- Compare derived views with their governing entries. Correct inaccurate views and bring defective requirements to the review gate. [Coverage matrix](coverage-matrix.md) · [Absence contract](../hardware/absence-contract.md)
- Check specification status and premises in the inventory. Check implementation and validation scope at the recorded revision. [Crown-jewel inventory](crown-jewels.md) · [Completion log](../implementation/completion-log.md)

## 2. How to read one entry

Use the [entry format](../requirements-register.md#how-to-read-this) to check each obligation.

1. All acceptance criteria must hold and each must contribute to the decision. `IS` entries are definitions or classifications whose correctness is reviewed.
2. Each entry must contain the facts needed to decide it. Report any missing fact as a finding. Delete or make testable any clause that contributes nothing.
3. `· Fail-closed:` and `· RoT-fresh:` declare membership in the seam register and freshness enumeration. The checker compares declarations with both sets. K-20 flags candidate refusal seams for review. Judge whether either marker is missing.
4. Confirm the named crown-jewel specification matches the obligation. Prose bookmarks derive from requirement IDs. The checker resolves them. Read the target to judge whether it supports the entry.

## 3. Conventions that can look like errors

Permanent IDs allow gaps, letter suffixes and struck entries. A reference to another entry's set keeps one definition. Review counts and sets at their source and use the checker to detect stale copies. Report missing generators and incorrect sources. [Register conventions](../requirements-register.md#how-to-read-this) · [Review stability](../background/critique.md)

K-12 checks that linked headings and anchors exist. Read the linked section to confirm the reference fits.

## 4. Co-read ledger

Use `coread --show` to read an entry and its cited prose, then `coread --bless` to record agreement for that text. K-61 flags edits to either side. Reviewers judge agreement independently. [Co-read commands](../../tools/README.md#running-them)

## 5. Questions for the reviewer

Look for criteria that check only for a claim, enumerations that assume completeness and proofs against inadequate specifications. Record disagreements or new defects. [Existing critiques](../background/critique.md)

## 6. Review tools and validation evidence

Use `view` to browse entries with their prose, `rtl provenance` for absence bindings and `oracle list` for differential coverage. [Commands](../../tools/README.md#one-entry-point-and-the-commands-under-it) · [Checker rules](../../tools/check-rules.md)

Use the [check schedule](../../tools/README.md#check-scheduling-during-fan-out) for validation and handoff. Read hosted results against the [CI contract](../../tools/ci/README.md).

## 7. Where a finding goes

Cite the affected requirement ID. The [findings register](findings-register.md) indexes project findings by plan owner.

1. Propose a correction for a wrong obligation.
2. Give a case the criterion incorrectly admits or refuses.
3. Record unregistered normative prose as an extraction defect under R-05-153.

For an unbuilt artifact already listed in the [crown-jewel inventory](crown-jewels.md), identify the defect in its obligation or criterion.
