# Fan-out completion contract

`python tools/run.py fanout` merges selected worktrees into local `main`,
records recommended validation and retires eligible worktrees. The integrator
resolves merge conflicts, co-reads and any acceptance checks outside the CI
workflows. The user owns publication and hosted CI.

## Publication and completion invariant

The [shared ownership rule](../AGENTS.md#worktree-isolation-and-ownership) and
[validation handoff](../AGENTS.md#tool-execution-and-validation) define session
completion on local `main`. `fanout` never pushes, fetches, contacts a remote,
dispatches or queries CI, or polls or waits for Host CI or Guest CI. CI monitoring
requires a separate explicit user instruction. Local completion supplies no hosted
passing evidence.

## Usage

After workers commit their handoffs and stop using their lanes, start with a clean
`main` checkout and run these commands there. Use `python3` on Linux.

```console
python tools/run.py fanout init batch-name --worktree <absolute-worker-path>
python tools/run.py fanout integrate batch-name
python tools/run.py fanout finish batch-name
python tools/run.py fanout status batch-name
```

Repeat `--worktree` for each batch-owned lane, including any temporary worktree used
to prepare integration changes. Use `--host-worktree` for a host-owned checkout to
merge its commits and leave its checkout and branch with its host. An empty lane
list supports an integrator-only batch. `--remote` defaults to `origin` and names
the local remote tracking ref used for the recommended CI comparison.
`--full-ci` recommends complete host and guest validation when an item's acceptance
requires it. `--cold` recommends every guest lane with cold installation and fresh
proofs. Use `--defer` repeatedly to retain other acceptance checks.

`init --reading-base COMMIT` records the full lowercase SHA of `main`'s
current commit or an ancestor. At completion, the base must be a proper ancestor
of the settled commit. The option is fixed at initialization and supplies the
user's `reading_base` input for [Guest CI](ci/README.md#inputs-and-execution).

`integrate` makes ordinary merges so Git preserves worker ancestry. Each merge
subject names the lane branch and the subject of its latest unmerged non-merge
commit, when available. Use this step when shared edits or requirement co-reads
need attention after the merges.
Resolve any conflicts on `main` and complete the merge before resuming.
`finish` integrates outstanding handoffs, runs `check --fix` and requires clean
settled inputs. It freezes the [shared change selection](ci/README.md#change-selection)
against the locally stored `refs/remotes/<remote>/main`, including work committed
before initialization. This ref may be stale; an unavailable comparison selects
full validation. An unchanged resume reuses the frozen selection.

When the frozen selection calls for full Host CI, local preparation runs
`typecheck`, `test --only test_lanes` and `test --only test_retained_evidence`,
each with a five-minute limit. The tool also rechecks the checkout and revision.
A finding, crash, timeout or changed checkout stops completion before retirement.
Hosted acceptance remains deferred.

After integration, `finish` can commit a set of integrator edits. Start with an
empty staging area and pass a checkout-relative `--path <file>` for each file with
`--message <message>`. The tool prints status and selected diffs, previews new
UTF-8 files, and shows the byte count and SHA-256 of a new non-UTF-8 file. It
stages the selected files so the checker can read them. If the checker reports
findings, resolve them and complete any required co-reads before resuming. If
repair succeeds, the tool commits any staged changes to the selected files.
Review and commit any other files changed by repair before finishing. The
integrator records co-read judgments and the verdicts of separate acceptance
checks.

`finish` records the settled local revision and retires eligible lanes.
`status` reads the local journal. Legacy journals retain recorded CI outcomes for
their tested revisions. An unchanged completed batch returns without repeating
preparation or retirement. Initialize a new batch if the integration revision
changes.

The journal is `out/fanout/<batch>/state.json`. Retained checkout outputs live under
that batch's `retained/` directory; native guest outputs stay on their native
filesystem under the build root's `fanout-retained/` directory. Retirement records
the destinations. Known log layouts and companion receipts are retained together.
Ambiguous shared logs and unknown legacy layouts stay in place and are listed as
deferred retention; the command does not guess their owner. Host output retention
uses same-filesystem renames and refuses cross-volume moves. Failed retention or
unsafe cleanup leaves a resumable refusal.
Keep the worker stopped throughout integration and retirement. Host-managed lanes,
dirty or unintegrated work, unexpected branch changes and unrelated lanes survive.

## Required behavior

- A batch records its `main` checkout, base revision, advisory remote name,
  explicitly selected worker paths and heads, lifecycle ownership, cold proof
  policy, full-validation policy, reading base or none, comparison base, changed
  paths, recommended checks and deferred acceptance checks. State and evidence
  live under the integration checkout's ignored `out/fanout/` directory.
  Unrelated worktrees are never inferred to be stale from age or a branch name.
- Integration preserves worker ancestry with ordinary Git merges, refuses changed
  handoffs and dirty workers, and stops on conflicts without resetting anything.
  Repair uses the owning checker. Commits stage only explicitly named paths after
  presenting their diffs; unresolved judgments and dirty inputs stop completion.
- Initialization and completion require local `main`, including old completed
  journals. Completion never publishes any ref, reads credentials, contacts remote
  Git or GitHub, dispatches CI, or sleeps to await a hosted run. Host CI and Guest
  CI never gate local retirement. The journal records a local settled revision
  independently of legacy CI evidence, and new batches create no hosted evidence.
- Frozen selection remains advisory and revision-bound. Cold installation and
  proof reading recommend every guest lane and keep the Host CI selection based
  on the changed paths. `--full-ci` recommends full Host CI and every guest lane.
  A prose-only selection can recommend no guest run. Missing comparison history
  or old journals without a full-validation policy retain full validation. No
  recommendation supplies a passing verdict or claims that the user has pushed
  or dispatched anything.
- Retirement is limited to explicitly batch-owned, clean, integrated worktrees
  under the primary checkout's `.worktrees/`. Host-managed checkouts remain owned
  by their host. Verify resolved containment, branch identity, ancestry and output
  retention before non-forced worktree and branch removal. Preserve useful ignored
  files and native guest outputs outside the retired lane; refuse unsafe paths,
  active output locks and unintegrated branches. Never perform blanket pruning.
- Persist progress atomically, make restart behavior explicit and revalidate inputs
  before resuming consequential steps. Retirement interrupted after removing a
  checkout resumes through its durable receipt. Preserve historical CI evidence
  only for the revision it actually describes. Never interpret pending, skipped,
  canceled or absent hosted checks as passed.

## Acceptance

Focused behavioral tests exercise real temporary Git repositories: integration
and retirement while remote refs remain unchanged, no network/credential/CI calls
or waits, offline initialization and completion, repeat completion, pending and
completed legacy journal resume, changed inputs, partial retirement, local tracking
comparisons and missing-history fallback, full/cold/reading overrides, and refusal
of the old wait option. Preparation findings, timeouts and concurrent input changes
must prevent retirement. Existing dirty-path, containment, branch, ancestry,
retained-output and host-managed preservation controls remain required.
Run focused tests and typecheck during implementation. The user owns the subsequent
push, Host CI and Guest CI; recommend full hosted validation for changes to this
orchestration tool. No local model or proof gate is needed.
