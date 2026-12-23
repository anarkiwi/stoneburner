"""Independent qualification and exploration views."""

from collections import defaultdict

VERDICT_ORDER = {"loss": -1, "neutral": 0, "gain": 1}


def required(report):
    """Index required effects by reporting group and metric."""
    return {
        (r["group"], r["key"]): r
        for r in report["coordinates"]
        if r["role"] in ("required", "target")
    }


def targets(manifest):
    """Coordinates that each need a gain in a plan or report."""
    return {key for key, row in required(manifest).items() if row["role"] == "target"}


def decide(report):
    """Classify an arm and preserve every blocker."""
    if report["status"] == "invalid":
        return {"decision": "invalid"}
    effects = required(report)

    def keys(verdict):
        return sorted(key for key, row in effects.items() if row["verdict"] == verdict)

    gains, losses, unknown = map(keys, ("gain", "loss", "untested"))
    unmet = sorted(targets(report).difference(gains))
    gates = {g["key"]: g["verdict"] for g in report["gates"] if g["verdict"] != "pass"}
    if "fail" in gates.values():
        decision = "quarantine"
    elif losses:
        decision = "blocked"
    elif unknown or gates:
        decision = "incomplete"
    elif gains and not unmet:
        decision = "nominate"
    else:
        decision = "retain"
    return {
        "decision": decision,
        "gains": gains,
        "losses": losses,
        "unknown": unknown,
        "unmet_targets": unmet,
        "gates": gates,
    }


def frontier(vectors):
    """Return the exact skyline, retaining tied arm identities."""

    tied = defaultdict(list)
    for arm, vector in vectors.items():
        tied[tuple(vector)].append(arm)

    def dominates(left, right):
        return all(a >= b for a, b in zip(left, right, strict=True))

    # Descending lexicographic order puts every possible dominator first.
    skyline = []
    for vector in sorted(tied, reverse=True):
        if not any(dominates(other, vector) for other in skyline):
            skyline.append(vector)
    return sorted(arm for vector in skyline for arm in tied[vector])


def explore(reports):
    """Summarize comparisons against a single frozen reference."""
    carriers = defaultdict(list)
    decisions = {}
    vectors = {}
    verdicts = {}
    exclusions = {}
    for report in reports:
        arm = report["candidate"]
        result = decide(report)
        decisions[arm] = result
        exclusions[arm] = result["decision"]
        if result["decision"] in ("invalid", "quarantine"):
            continue
        for gain in result["gains"]:
            carriers[gain].append(arm)
        effects = required(report)
        if result["unknown"] or result["gates"] or not effects:
            continue
        rows = [effects[key] for key in sorted(effects)]
        baseline = report["baseline"]
        verdicts[baseline] = (0,) * len(rows)
        verdicts[arm] = tuple(VERDICT_ORDER[row["verdict"]] for row in rows)
        missing = [key for key, row in effects.items() if "delta" not in row]
        if missing:
            exclusions[arm] = {"missing_deltas": sorted(missing)}
        else:
            del exclusions[arm]
            vectors[baseline] = verdicts[baseline]
            vectors[arm] = tuple(row["delta"] for row in rows)
    conflicts = []
    for gain, arms in sorted(carriers.items()):
        losses = [set(decisions[arm]["losses"]) for arm in arms]
        conflicts.append(
            {
                "gain": gain,
                "arms": sorted(arms),
                "common": sorted(set.intersection(*losses)),
                "alternatives": sorted(set.union(*losses)),
            }
        )
    return {
        "arms": decisions,
        "frontier_exclusions": exclusions,
        "frontier": frontier(vectors),
        "verdict_frontier": frontier(verdicts),
        "conflicts": conflicts,
        "nominations": sorted(
            a for a, d in decisions.items() if d["decision"] == "nominate"
        ),
    }
