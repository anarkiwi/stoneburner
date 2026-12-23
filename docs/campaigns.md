# Shared evaluation and campaigns

## Native adapters

Import the helpers directly from `stoneburner`. For a rectangular inventory of integer measurements, merge the generated coordinates and protocol with the evaluator's frozen settings.

```python
from stoneburner import exact_plan, native_witnesses, pair_rows

metrics = {"won": "max", "actions": "min"}
layout = exact_plan(boards, metrics, paired={"actions": "won"}, censored=True)
layout["protocol"]["evaluator"] = evaluator_id
pairs = pair_rows(before, after, metrics)
links = native_witnesses(boards, metrics)
```

Pass the pairs and links to `exact_bundle` with native evidence shaped as
`{"before": before, "after": after}`. Group identifiers are escaped as JSON Pointer components. The adapter validates native identities, limits, replay and conversions. Use `roles` to override individual metric roles.

Use `provenance(paths)` to record SHA-256 by unique file name. Place common source, dependency and evaluator digests and immutable limits inside the protocol for equality at confirmation. Record arm-specific source revisions, effective configuration, actual environment and artifact references in native evidence. The library does not attest that an executable produced a supplied report.

## Multi-arm protected evaluation

Declare `protected_cases` at the top level of a plan, keyed by unit and then metric with a nonempty array of distinct case IDs for each metric. Both sides must cover this inventory. Legacy plans without this field only enforce equality between arms.

```python
from stoneburner import Ledger, protected_batch

with Ledger(database) as ledger:
    view = protected_batch(ledger, output, plan, "reference", evaluate)
```

The zero-argument evaluator runs after registration. It returns a mapping indexed by unit, arm, metric and case. Supply one baseline and the same challengers for every unit. Use a fresh output directory, gate-free protocol and sufficient budget for all challengers. Each comparison commits separately.

## Resume and repair

`ledger.resume(study)` returns the current baseline, revision, active arms, used arms and remaining dispatch budget. Expired and invalid dispatches consume budget but allow retries. All completed controls, including quarantined arms, are retained for repair.

For repair lineage pass `gate="replay", population=project`. The projection accepts a proposal and the gate's verified witness mapping and returns two populations of (case, cluster, passed) triples. The reference must agree across observations. Check any native proposal identity in the projection. The returned `state.book` is a Repairs instance once evidence exists. Use `state.observe(proposal, witnesses)` to extend the book after a verified import. Refresh the snapshot to update lease and budget state. Pass `revision=state.revision` to `ask` to reject stale scheduling.

## Search

`propose(ledger, study, *strategies)` calls each strategy with a development view and submits the resulting proposals through the ordinary scheduler. Use the view's `behaviors` mapping to find previously measured controls. Inspect `frontier_exclusions` for incomplete evidence and missing numeric deltas. Conditional metrics remain absent on unpaired successes.

`complementary(view)` yields pairs of blocked arms each gaining on a loss of the other. Supply a compatible composition and a distinct arm ID before dispatch. For measured, validated reports from a common baseline use `interaction(a, b, ab)` to calculate the combined delta minus both parent deltas on jointly observed required coordinates. The caller verifies lineage. These diagnostics never promote an arm.

## Confirmation policy

Freeze the policy inside `protocol` before registering development. For example,

```json
{"confirmation_policy":{"max_looks":2,"min_units":4,"min_strata":{"hard":2},"min_required":{"won":4}}}
```

The first registered plan caps the project's looks per revision. The nominating plan may impose a smaller limit. Each new lock after a hold or failed read requires entirely fresh units. Archived looks retain their study identities and outcomes. A recommendation or an in-progress lock precludes another look. A process crash during access leaves the lock consumed. Use a prespecified statistical error allocation across looks. Stoneburner counts accesses and leaves inference to the evaluator.

For stratified coverage, provide a top-level `strata` mapping from every confirmation unit to a label. Required counts measure coordinates including targets, while unit counts measure independent unit identifiers. Use stable identities across campaigns. Aliases and statistical independence cannot be verified from labels alone.
