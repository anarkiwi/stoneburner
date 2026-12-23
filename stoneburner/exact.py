"""Exact integer comparisons for deterministic evaluators."""

PROTOCOL = "stoneburner_exact_v1"


def directions(plan):
    """Require one optimization direction per planned metric."""
    rules = plan["protocol"].get(PROTOCOL)
    keys = {row["key"] for row in plan["coordinates"]}
    if (
        not isinstance(rules, dict)
        or rules.keys() != keys
        or any(value not in ("min", "max") for value in rules.values())
    ):
        raise ValueError("expected min or max for each planned metric")
    return rules


def effects(plan, measurements):
    """Orient paired changes in manifest order and retain the reference vector."""
    rules = directions(plan)
    if not isinstance(measurements, dict) or any(
        not isinstance(metrics, dict) or not metrics
        for metrics in measurements.values()
    ):
        raise ValueError("expected nonempty metric maps by group")
    pairs = {
        (group, key): pair
        for group, metrics in measurements.items()
        for key, pair in metrics.items()
    }
    expected = {(row["group"], row["key"]) for row in plan["coordinates"]}
    if pairs.keys() != expected:
        raise ValueError("measurement inventory differs from plan")
    rows = []
    reference = []
    for row in plan["coordinates"]:
        group, key = row["group"], row["key"]
        pair = pairs[group, key]
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or any(
                isinstance(value, bool) or not isinstance(value, int) for value in pair
            )
        ):
            raise ValueError(f"expected two integers for {group}/{key}")
        before, after = pair
        reference.append(before)
        delta = before - after if rules[key] == "min" else after - before
        verdict = "gain" if delta > 0 else "loss" if delta < 0 else "neutral"
        rows.append(dict(row, delta=delta, verdict=verdict))
    return rows, reference
