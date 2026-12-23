# Paired studies with independent exploration and promotion

A project owns its evaluator, data, build and acceptance rules. Stoneburner records which comparisons are valid, which changes qualify for confirmation and which experiments could resolve a conflict. Each project has a separate ledger. No scores cross projects.

## Why retain blocked changes?

Suppose two fixed cases count defects. Lower is better. An optimization removes duplicate work but also discards a useful state. A second change preserves that state at a cost.

| Implementation | Case A | Case B | Decision against incumbent |
|---|---:|---:|---|
| Incumbent | 6 | 4 | Reference |
| Deduplicate | 2 | 5 | Explore, B regressed |
| Preserve state | 7 | 4 | Dominated, retain as a control |
| Both | 3 | 4 | Nominate |

A process that only edits accepted changes can miss the fourth row. Even a Pareto archive can drop the second parent. Record all four runs. For B, the effect of preserving state is 0 alone and −1 with deduplication. Replay the first discarded state to test the explanation. Confirm the combination against the incumbent. Never infer its performance by adding parent deltas.

## Boundary and storage

Start with one local SQLite file per project and an immutable artifact directory. A worker receives an arm and plan, emits native artifacts and reports completed/total units, elapsed time and throughput. The adapter calls the native comparator on two artifacts. The coordinator imports the resulting [comparison](comparison.schema.json) in a transaction. A project can begin with archived runs and no worker integration.

| Record | Identity and contents |
|---|---|
| Study | SHA-256 of immutable plan bytes. Include project, evaluator and adapter versions, scope, cohort and split digests, ordered cases, pairing and cluster keys, seeds, fidelity, resource limits, metric definitions, required gates, statistical policy, budget, stopping rule and access policy. |
| Arm | Digest of source tree, dependencies, build, model and effective configuration. Record parent IDs, intervention, mechanism hypothesis and predicted witness separately. |
| Attempt | Study, arm, replicate and attempt number. Keep actual runtime environment, input attestations, exit status, cost, artifact digests and logs. Retry infrastructure failures with a new attempt. Freeze the retry policy before observing scores. |
| Comparison | Ordered baseline and candidate arm IDs, study, immutable evidence URI and verdicts. Evidence binds exact attempts, native report, units, raw values, denominators, uncertainties and witness references. |
| Decision | Append-only event with comparison IDs, incumbent revision, rule version, reasons, proposer, proposal seed and budget debit. Record every confirmation access, including failed reads. |

Hash the common plan separately from arm-specific inputs. Declare permitted differences in advance. Store private artifacts locally under access control. A URI can be an opaque content identifier. Never give a proposer credentials for sealed evidence.

Use a unique reservation per study, arm and replicate with an expiring lease. Commit one accepted artifact per reservation. Charge actual work including failed attempts. Reject late writes from an expired lease. Reuse results only on exact identity matches. A changed evaluator requires rescoring both sides from sufficient raw evidence or rerunning both.

## Import and decision procedure

Schema validation checks structure. The following semantic checks require the plan and artifacts.

1. Verify identities, scope, digests, execution limits and complete case coverage against the plan. Reject duplicate gate keys or duplicate (group, key) coordinates, role changes, missing mandatory rows and unexpected rows. Validate actual paired inputs even if the plan IDs match. A partial or mismatched comparison is invalid. Preserve its logs and exclude it from ranking.
2. Apply the project's validity rules. A crashed evaluator is invalid. A valid search reaching its budget is a bounded miss. A failed correctness gate quarantines the arm for repair. Keep paired failures visible. For conditional metrics such as route length, declare applicability from both outcomes and require an unconditional success coordinate. Never impute a length for a miss.
3. Normalize optional deltas so positive means improvement. Group identifies the reporting slice or case. Preserve the sampling clusters separately in evidence. An adapter emits gain, loss, neutral or untested according to the frozen rule. Diagnostics explain changes and cannot qualify an arm.
4. Require every gate to pass. Any required loss blocks nomination. Any untested gate or required coordinate leaves evidence incomplete even if another coordinate improved. Report all reasons together. With complete evidence and no losses, require a gain on every coordinate marked `target`. Targets are required coordinates. Plans without targets require at least one required gain. Otherwise retain the incumbent. Never use a weighted sum to cancel a loss.
5. A development nomination only unlocks confirmation. Freeze one challenger, its baseline and the confirmation plan before access. Apply the registered confirmation rule and all release gates on fresh data. By default require the same named primary gain and no required loss or unknown. Projects with aggregate-only evaluation must predefine what the aggregate can certify. Insufficient disclosure leaves stronger claims open.
6. Record a recommendation. The project alone accepts a release. Update the incumbent atomically only if its revision still matches. Recompare stale challengers directly against the new incumbent. Significance and pairwise preference are not transitive.

For a fixed deterministic corpus, compare exact outcomes per case. For sampled data, pair at the independent unit, retain effects and intervals and respect the native family of tests. A neutral verdict under a difference test means no detected change. It cannot certify equivalence. If noninferiority is required, register justified margins and simultaneous one-sided bounds before collection. A bound crossing the allowed limit leaves the result unresolved. Do not infer sample size from correlated rows.

Repeated adaptive development comparisons are exploratory. Within-report multiplicity correction does not cover repeated nominations. Use one locked confirmation or a prespecified sequential design with an error budget across looks. Retire exposed confirmation cases before using their failures for development. Respect stricter access limits.

## Choosing the next experiment

Maintain two views over the ledger. The incumbent view implements the decision procedure. The exploration view indexes all valid development arms, including dominated controls. Compare vectors only within one plan with matching applicability. Use Pareto dominance on complete comparable effect vectors for display and prioritization. For noisy data mark this frontier provisional. Do not delete arms or infer dominance from missing results.

For each required gain g, index the arms with that gain. For each such arm a, store its required losses L(a) and unknowns separately. Intersect L(a) across gain carriers to find common blockers. A shared loss among tested arms is a hypothesis about those implementations. It does not establish necessity. Count independent mechanisms and affected groups, retain paired witnesses, and distinguish a local conflict from a failure on another case. An empty intersection can still mean every arm is blocked.

Use a budgeted round-robin queue over the following proposal sources. Skip empty queues, deduplicate by plan and arm, and persist queue position. Reserve a turn for each active source before repeating one, subject to the remaining resource budget. Break ties by stable proposal ID.

* **Repair** a gain carrier at the first divergent decision implicated in a loss. Prefer conflicts replicated across distinct groups. Ask the project to supply a targeted intervention and a falsifying observation.
* **Combine** compatible changes with complementary costs. Require a declared composition or a human-authored patch. Run the missing cells of the baseline, A, B, A+B design on identical inputs.
* **Explore** a previously untried mechanism or behavior, including a descendant of a dominated arm. Choose the least visited declared behavior class. Keep this queue independent of immediate gain.
* **Resolve** an unknown with new independent development units or a higher fidelity run of both arms. Create a new plan for the changed scope. Repeating deterministic inputs cannot increase independent evidence.

Stop when no feasible proposal remains or the registered budget is spent. Report the best eligible nomination under the preregistered tie rule, unresolved conflicts, untested slices, cost and remaining controls. A cheap screen may prioritize work but cannot substitute for full evaluation. No finite search guarantees escape from all local minima.

## Optional search integrations

For behavior diversity, use [MAP-Elites](https://arxiv.org/abs/1504.04909) with project-defined descriptors such as the first changed decision stage. Keep cell representatives for scheduling and preserve the full ledger.

For expensive, parameterized experiments, expose an ask/tell adapter to BoTorch. Fit a surrogate to continuous development effects with replicate uncertainty. Use [noisy expected hypervolume improvement](https://arxiv.org/abs/2105.08195) to propose batches on a small set of declared objectives with fixed scales and reference point. Model feasibility separately. Keep all original coordinates for decisions. Do not fit to verdict labels, count invalid attempts as poor scores or optimize sealed results. For unrelated code patches without meaningful features, use the mechanism queue.

Evaluate proposers prospectively from the same starting arms and compute allowance. Compare against incumbent-only search and random feasible proposals on independent development tasks. Report cost to first qualifying improvement, tasks without one at budget, distinct conflicts resolved and confirmation failures. Historical logs can test decisions but cannot score unrun proposals.

## Adoption tests

Start in read-only mode. Replay native decisions and explain every discrepancy before allowing nominations. Test the four rows above, permuted arm order, a missing case, a duplicate key, a diagnostic-only gain, an underpowered slice, a failed replay, a stale incumbent and an interrupted retry. A second import must not double-count evidence. Verify that a proposer cannot read confirmation artifacts. Then enable proposal scheduling within one project's development budget.
