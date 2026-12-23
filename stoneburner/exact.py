"""Exact integer comparisons for deterministic evaluators."""

PAIRED = "stoneburner_paired_v1"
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
    if PAIRED in plan["protocol"]:
        conditions = plan["protocol"][PAIRED]
        if (
            not isinstance(conditions, dict)
            or not conditions
            or not conditions.keys() <= keys
        ):
            raise ValueError("expected paired conditions for planned metrics")
        roles = {(r["group"], r["key"]): r["role"] for r in plan["coordinates"]}
        for group, key in roles:
            if key in conditions:
                guard = conditions[key]
                if (
                    not isinstance(guard, str)
                    or guard in conditions
                    or roles.get((group, guard)) not in ("required", "target")
                ):
                    raise ValueError(
                        "expected unconditional required paired indicator in each group"
                    )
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
    conditions = plan["protocol"].get(PAIRED, {})
    indicators = set(conditions.values())
    for (group, key), pair in pairs.items():
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or any(
                isinstance(value, bool) or not isinstance(value, int) for value in pair
            )
        ):
            raise ValueError(f"expected two integers for {group}/{key}")
        if key in indicators and any(value not in (0, 1) for value in pair):
            raise ValueError(f"expected binary indicator for {group}/{key}")
    rows = []
    reference = []
    for row in plan["coordinates"]:
        group, key = row["group"], row["key"]
        before, after = pairs[group, key]
        reference.append(before)
        if key in conditions and not all(pairs[group, conditions[key]]):
            rows.append(dict(row, verdict="neutral"))
            continue
        delta = before - after if rules[key] == "min" else after - before
        verdict = "gain" if delta > 0 else "loss" if delta < 0 else "neutral"
        rows.append(dict(row, delta=delta, verdict=verdict))
    return rows, reference
