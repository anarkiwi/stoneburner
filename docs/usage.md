# Running a study

Use one SQLite file per project on local storage with reliable file locking. Keep it private. Development reports and native evidence are stored in the database. The CLI writes JSON to stdout and progress to stderr. Examples use Bash and jq.

## Try a blocked change and a combination

Run in an empty directory after installing Stoneburner. This small adapter measures defect reductions on two fixed cases. The baseline has six and four defects respectively. Arm A improves the first case and harms the second. B is a dominated control. Both together improve the first without harming the second.

```bash
python - <<'PY'
from stoneburner import bundle

metrics = [{"group": case, "key": "defects", "role": "required"} for case in ("x", "y")]
plan = {
    "project": "example", "scope": "development", "budget": 3,
    "protocol": {"evaluator": "defects/1", "test": "exact", "seed": 0},
    "units": ["x", "y"], "coordinates": metrics, "gates": ["replay"],
}
base = [6, 4]
for arm, values in {"A": [2, 5], "B": [7, 4], "AB": [3, 4]}.items():
    rows = []
    for i, (metric, before, after) in enumerate(zip(metrics, base, values, strict=True)):
        delta = before - after
        verdict = "gain" if delta > 0 else "loss" if delta < 0 else "neutral"
        rows.append({**metric, "delta": delta, "verdict": verdict,
                     "witnesses": [f"/before/{i}", f"/after/{i}"]})
    bundle(arm, plan, "base", arm, rows, [{"key": "replay", "verdict": "pass"}],
           {"before": base, "after": values})
PY
sb=(stoneburner --db example.sqlite)
study=$("${sb[@]}" register A/plan.json base | jq -er .)
"${sb[@]}" import A B
"${sb[@]}" explain "$study" A --coordinate y defects
"${sb[@]}" show "$study"
echo '[{"arm":"AB","source":"combine","parents":["A","B"]}]' > proposals.json
token=$("${sb[@]}" ask "$study" proposals.json | jq -er .token)
"${sb[@]}" import AB --token "$token"
"${sb[@]}" history "$study"
"${sb[@]}" show "$study"
```

Expect one nomination, AB. The frontier contains A and AB. B stays in history. Before AB, the shared blocker for reducing defects on x is an increase on y. After AB that intersection is empty. Inspect individual losses even when the intersection is empty.

## Protect individual cases

Use `protected_bundle` for deterministic integer measurements where any
case regression must block nomination. Freeze the metric directions in
the protocol. Each sampling unit supplies a mapping from metric name to
case ID to integer value. A unit can contain several correlated cases.

```python
from stoneburner import protected_bundle, protected_coordinates

metrics = {"correct": "max", "cost": "min"}
plan = {
    "project": "checks", "scope": "development", "budget": 2,
    "protocol": {"evaluator": "checks/1", "stoneburner_protected_v1": metrics},
    "units": ["batch"], "coordinates": protected_coordinates(metrics), "gates": [],
}
before = {"batch": {"correct": {"a": 1, "b": 0, "c": 0}, "cost": {"total": 7}}}
after = {"batch": {"correct": {"a": 0, "b": 1, "c": 1}, "cost": {"total": 6}}}
protected_bundle("mixed", plan, "base", "mixed", before, after, [])
```

The decision is blocked. The required coordinate `correct.gain` is +2,
`correct.loss` is −1 and `cost.gain` is +1. Each coordinate sums the
magnitude of changes in its direction with losses signed negative.
Use binary measurements for counts. Use a single case for a unit total
when only the total needs protection. To demand a specific
improvement, set the role of its gain coordinate to `target` in the plan
and use that key, for example `correct.gain`, at confirmation. Loss
coordinates must remain required.

Both arms must cover the planned units and metrics, with matching
nonempty string case IDs per unit and metric. Empty case maps are allowed
when a metric has no applicable cases. The adapter must independently
check expected case coverage and validity of the measurements. The first
complete import pins the baseline case maps for the study and revision.
Choose one of the protected and exact protocols per study. Import and confirmation recompute the
coordinates from the paired evidence. Both protocols require integer deltas
and match effects by group and key regardless of report order. Evidence
pointers can accompany any effect, including a protected loss. Keep the ledger and bundles private.
Use the general adapter for statistical decisions on sampled data.

Pass `case_witnesses=True` to `protected_bundle` to link each nonzero
effect to its contributing cases. For example, after importing the mixed
comparison above with this option, `explain STUDY mixed --coordinate
protected correct.loss` returns the before and after values for case
`a` only. Pointers are sorted and escaped as JSON Pointer tokens. The
default omits links to keep reports small. Both modes store the same
paired evidence and enforce the same decision rules.

## Adapter contract

Freeze [plan.json](../stoneburner/plan.schema.json) before execution with `stoneburner.contract.encode(plan)`. The study ID hashes exact bytes. Reformatting changes it. Use unique JSON object keys and finite numbers in all files. Keep protocol invariant across cohorts. Include evaluator and adapter versions, resource bounds, seeds, pairing, fidelity and statistical rules. Put cohort-specific provenance in a separate top-level field. Use stable independent sampling IDs in units. Include all expected coordinates and gate names. Use immutable source, build and configuration identifiers for arms. The short example names are for demonstration.

The project runs its own workers and compares both arms directly under the same plan. Validate the actual inputs, scope, cost and case inventory in the adapter. Only the adapter knows how to check native results, statistical power, replay and conditional applicability. Stoneburner trusts the adapter's verdicts. Hashes detect changes to referenced bytes and do not authenticate the producer.

Call `bundle` as above with an unused output directory. Supply native evidence as a JSON object including raw measurements, attested input IDs, environment, attempt provenance, resource use and any witness references. The helper writes the exact manifest, evidence.json and [comparison.json](comparison.schema.json). Use positive deltas for improvements. Keep unknowns explicit. A conditional metric can be neutral without a delta only when the plan declares it inapplicable and a separate unconditional metric measures coverage. Omitted numeric effects exclude an arm from the numeric frontier.

Use `status="invalid"` with failure evidence for a crashed worker. Malformed bundles fail validation. A batch commits each import separately and can be replayed safely. A completed arm cannot be replaced within a revision and plan. Use a new study for changed settings or independently resampled comparisons. Include replicates in the native evaluation and report their paired analysis together.

## Require gains against multiple controls

By default any required gain can qualify a candidate once every required coordinate
is tested, no required coordinate loses and every gate passes. To require specific
gains, give those coordinates the `target` role in both plan and comparison.

For example, compare a candidate with the incumbent and an independent redraw
of the incumbent. Have the native evaluator report these coordinates under one
frozen protocol. Bind both reference identities and the paired inputs in that
protocol and record their measurements in the evidence.

```json
[
  {"group":"incumbent","key":"transfer","role":"target"},
  {"group":"redraw","key":"transfer","role":"target"},
  {"group":"incumbent","key":"latency","role":"required"},
  {"group":"redraw","key":"latency","role":"required"}
]
```

Both transfer comparisons must gain. A latency gain cannot compensate for neutral
transfer. A neutral target leaves the incumbent in place even if another target
improves. Losses and untested targets follow the usual blocking and incomplete
rules. See `unmet_targets` in the decision for the outstanding group and key pairs.
The numeric frontier and conflict analysis include target effects.

Use stable reporting groups across cohorts and put independent sample IDs in
`units`. The confirmation plan must preserve the exact target pairs, and the
primary key for the lock must name a target. Confirmation requires each target
to gain again. For sampled comparisons the evaluator determines whether a gain
is supported under its preregistered statistical rule.

## Deterministic integer measurements

For exact comparisons, set `protocol.stoneburner_exact_v1` to a map from every metric key to `"min"` or `"max"`. Include diagnostic keys. Call `exact_bundle(directory, plan, baseline, candidate, measurements, gates, evidence)` from `stoneburner`. The [invisisolver example](invisisolver.md) shows the full workflow.

Supply one JSON pair per planned group and key, for example `{"clock":{"inputs":[9,8],"probes":[2,8]}}`. Each pair contains the baseline integer followed by the candidate integer. With both metrics minimized the deltas are +1 and −6. A required inputs gain can qualify even when diagnostic probes increase. An increase in required probes would block nomination.

Pass the optional keyword argument `witnesses={("clock", "inputs"): ["/measurements/clock/inputs", "/native/route"]}` to link an effect to its measured pair and a route in the supplied evidence. Keys are planned (group, metric) tuples. Every pointer must resolve in the exported evidence document. Use `explain` to retrieve those values after import.

The helper records the pairs under `measurements` and the original evidence under `native`. On import and confirmation the coordinator recomputes every effect in plan order. The first complete development import pins all baseline values for that study and incumbent revision, including diagnostics. A changed baseline aborts the import. Use a fresh plan for changed inputs. Keep variable measurements such as wall time in native evidence. Adapters remain responsible for input identity, measurements, replay and gate verdicts. Report failed runs with the ordinary invalid bundle.

## Paired rates and other floating-point measurements

For a deterministic screen on frozen measurements, set
`protocol.stoneburner_real_v1` to the same map of metric directions and call
`real_bundle` with the same arguments as `exact_bundle`. Supply finite floats for
both arms, including endpoints such as `0.0` and `1.0`. For example, with
`{"error":"min"}`, the measurement `{"validation":{"error":[0.375,0.25]}}`
produces a gain of 0.125. The helper links each verdict to its measured pair.
The ledger verifies this pointer, the delta and verdict on ingestion and
confirmation. It pins the development reference vector on first complete import.

Use exactly one measurement protocol. The real protocol compares the sign of
the binary64 difference without rounding to integer counts or applying a tolerance.
It rejects overflow. Preserve the original denominators and sampling identities in
native evidence. A gain here describes the supplied measurements only. Use the
native comparator and `bundle` when uncertainty, test power or statistical
significance determines a verdict.

## Inspect a decision

In the example, `explain` returns A’s loss on y and the counts 4 and 5
from `/before/1` and `/after/1`. A worker can also attach a pair of replay
records to a failed gate.

```python
gate = {"key": "replay", "verdict": "fail",
        "witnesses": ["/baseline/replay", "/trial/replay"]}
```

Use `stoneburner --db example.sqlite explain STUDY ARM --gate replay`
or `ledger.explain(study, arm, gate="replay")`. For a coordinate, pass
`coordinate=(group, key)`. The default revision is the current one.
Supply `--revision N` to inspect an older development decision.

With `exact_bundle`, native gate pointers start at `/native`.
Each optional witnesses array contains unique, nonempty JSON Pointers
into evidence.json. Escape `~` as `~0` and `/` as `~1` within field names.
Bundle creation and import reject unresolved references. Choose small,
relevant records such as an instruction, decision path or trace mismatch.
The adapter controls what a reference reveals. Only give this command to
users authorized to see development evidence.

The lookup verifies the stored evidence digest and returns the verdict row
and only its referenced values. Rows without references return an empty
witness map. Completed development arms remain inspectable after quarantine.
Pending attempts, invalid results and sealed comparisons are unavailable.
Witnesses have no effect on qualification, ranking or budget.

## Replace the example with workers

Register the plan and incumbent once. Import archived pairs directly or call `ask` before each new run. A proposal file is a JSON array. Each entry needs an arm ID and a source from repair, combine, explore or resolve. Add behavior for visit balancing and optional provenance such as a hypothesis, intervention, witness and seed. A combination must supply `parents` as a two-element array of distinct completed arm IDs in the current study. The project supplies compatible implementations.

The scheduler rotates sources, then prefers less visited behavior classes and breaks ties by arm ID. It returns null when nothing is eligible or the plan's attempt budget is spent. Every reservation counts, even on timeout. Use `--ttl SECONDS` to set the lease before dispatch. The default is one hour. Import the corresponding bundle with its token. On expiry, ask again for a fresh reservation. Use history for prior revisions and interrupted attempts. Use show for current comparisons. Register a new plan before resolving a question on new units or changing fidelity.

## Confirmation

Choose a nominated candidate and a required metric it improved. Prepare a confirmation plan with the same project and protocol, all required metric names, at least the same gates and entirely fresh units. Freeze that plan before evaluating the arms. For example, given the variables above and an independently prepared plan, run the following commands at the corresponding stages.

```bash
"${sb[@]}" lock "$study" AB defects sealed-plan.json
# The coordinator evaluates base and AB on the locked cohort.
"${sb[@]}" confirm sealed-pair
# Only after a recommendation and explicit project approval.
"${sb[@]}" accept 0 AB
```

The first argument to accept is the revision returned by confirm. Acceptance changes only the ledger. All earlier comparisons remain historical. A recommendation requires the primary metric to improve again, no required losses or unknowns and passing gates.

One lock and one read are allowed per incumbent revision. A failed read consumes the look, including an incorrect path. A hold or failed read closes confirmation for that campaign. Plan a separate campaign with a fresh ledger and independent cohort for another look. The coordinator must enforce access and cumulative error budgets across ledgers. Keep sealed artifacts and database credentials away from proposers. Give them only development exports. Confirmation stores access events, a digest on successful read and the aggregate decision. It never stores the sealed result payload.

## Scope

The CLI coordinates native comparisons and project-supplied proposals. Projects retain execution, release approval, statistical testing and data access control. The optional Bayesian and diversity methods in the [design](design.md) can supply proposals externally. No optimizer dependency is required.

## Explore conditional solver results

For The Sentinel, use one group per landscape. Require a win comparison on
every board. Compare actions and emulated frames only when both arms win.
Declare that rule in the protocol and report each inapplicable cost as
neutral without a delta. A missing run is untested.

Suppose both challengers save actions on board 0. On board 42 the incumbent
wins, A loses and B wins with unchanged costs. All other verdicts are neutral.

| Arm | Board 0 actions | Board 42 win | Board 42 actions and frames |
|---|---|---|---|
| A | gain (3 fewer) | loss | neutral (inapplicable) |
| B | gain (1 fewer) | neutral | neutral (unchanged) |

With A alone, `show` returns an empty numeric `frontier`. Its
`verdict_frontier` contains A and the incumbent because each beats the
other on one coordinate. Adding B leaves only B on the verdict frontier.
Both action gains rank equally there. Inspect the evidence for their sizes.

The verdict frontier compares required and target coordinates using
loss < neutral < gain, with the incumbent neutral throughout. An arm
dominates another if it ranks at least as high everywhere and higher
somewhere. Ties survive. Both frontiers require passing gates and complete
required and target verdicts. Neither changes nomination or confirmation.

### Verify costs on paired successes

Use both protocol fields to compare costs only when both runs succeed.

```json
{
  "stoneburner_exact_v1": {"won": "max", "actions": "min", "frames": "min"},
  "stoneburner_paired_v1": {"actions": "won", "frames": "won"}
}
```

For each landscape, pass all three integer pairs to `exact_bundle`, including
the actual costs of unsuccessful runs. Each conditional metric names a binary
indicator in the same group. The indicator must be unconditional and have
role `required` or `target`. Only a pair of ones enables the cost comparison.
Otherwise the verdict is neutral with no delta. The ledger verifies that
omission on import and pins every baseline measurement, including unused costs.

### Distinguish censoring from failure

For paired exact studies, set `protocol.stoneburner_censored_v1` to `true`
to allow an unknown binary outcome. Use JSON `null` for a timeout on
either side. Its indicator and dependent metrics become untested without
numeric deltas. A known failure remains zero and participates in the
coverage comparison. Costs may be null on failed or censored sides only.

For example, given `{"lines":"lifted"}` as the paired conditions,
`{"lifted":[0,1],"lines":[null,80]}` reports a coverage gain and neutral
line count. Replacing the zero with null leaves both effects unresolved.
Both pairs are mandatory. The ledger pins nulls in the baseline. Start a
fresh study to substitute matched retry results.

## Directed repairs

Use `stoneburner.Repairs` beside a development ledger. Give each measured
case a stable key, cluster and Boolean result. Repeat the same population
for each arm. Include fold, metric and replicate in the key as needed.
The caller supplies legal interventions and the cases they target.

```python
from stoneburner import Repairs

book = Repairs("base", [("a", "x", True), ("b", "y", False)])
book.observe({"arm": "trial"}, [("a", "x", False), ("b", "y", True)])
next_step = book.plan([("child", "trial", "adjust", ["a"])], remaining=1)
proposal = next_step["proposal"]
result = book.observe(proposal, [("a", "x", True), ("b", "y", True)])
assert result["progress"]
```

Pass the selected proposal to `Ledger.ask` and evaluate the returned
lease. Keep the proposal and paired cases in native bundle evidence to
reconstruct the book by replaying observations in order. The in-memory
history reports changes against parent and baseline. Restoring at least
one target without losing a parent success counts as progress. Rank by
the intervention's Laplace-smoothed progress frequency, distinct target
clusters, preserved gains and stable ID. The rank is exploratory. Use
the normal verified comparisons for nomination and independent confirmation
for promotion. Remove interventions failing replication from the legal
options. On exhaustion or zero budget, `plan` returns a stop reason and
the outstanding losses by arm.
