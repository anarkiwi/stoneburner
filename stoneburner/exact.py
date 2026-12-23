"""Checked paired measurements for deterministic evaluators."""

import math

from jsonpointer import JsonPointer

CENSORED = "stoneburner_censored_v1"
PAIRED = "stoneburner_paired_v1"
PROTECTED = "stoneburner_protected_v1"
REAL = "stoneburner_real_v1"
PROTOCOL = "stoneburner_exact_v1"


def directions(plan, protocol=PROTOCOL):
    """Require one optimization direction per planned metric."""
    if len({REAL, PROTOCOL, PROTECTED}.intersection(plan["protocol"])) > 1:
        raise ValueError("choose one paired measurement protocol")
    rules = plan["protocol"].get(protocol)
    keys = {row["key"] for row in plan["coordinates"]}
    if (
        not isinstance(rules, dict)
        or rules.keys() != keys
        or any(value not in ("min", "max") for value in rules.values())
    ):
        raise ValueError("expected min or max for each planned metric")
    if CENSORED in plan["protocol"] and (
        plan["protocol"][CENSORED] is not True or PAIRED not in plan["protocol"]
    ):
        raise ValueError("censored measurements require paired conditions and true")
    if PAIRED in plan["protocol"]:
        if protocol != PROTOCOL:
            raise ValueError("paired conditions require exact measurements")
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


def _change(pair, direction, protocol, nullable):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError("expected two measurements")
    if protocol == REAL:
        if not all(isinstance(x, float) and math.isfinite(x) for x in pair):
            raise ValueError("expected two finite floats")
    elif not all(
        (nullable and x is None) or (isinstance(x, int) and not isinstance(x, bool))
        for x in pair
    ):
        raise ValueError("expected two integers")
    if None in pair:
        return None
    before, after = pair
    delta = before - after if direction == "min" else after - before
    if protocol == REAL and not math.isfinite(delta):
        raise ValueError("expected finite delta")
    return delta


def effects(plan, measurements, protocol=PROTOCOL):
    """Orient paired changes in manifest order and retain the reference vector."""
    rules = directions(plan, protocol)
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
    changes = {}
    for (group, key), pair in pairs.items():
        nullable = CENSORED in plan["protocol"] and (
            key in indicators or key in conditions
        )
        changes[group, key] = _change(pair, rules[key], protocol, nullable)
        if key in indicators and any(value not in (0, 1, None) for value in pair):
            raise ValueError(f"expected binary indicator for {group}/{key}")
    rows = []
    reference = []
    for row in plan["coordinates"]:
        group, key = row["group"], row["key"]
        pair = pairs[group, key]
        delta = changes[group, key]
        reference.append(pair[0])
        guard = pairs[group, conditions[key]] if key in conditions else ()
        if any(success and value is None for success, value in zip(guard, pair)):
            raise ValueError("missing measurement on successful side")
        if None in guard or (not guard and delta is None):
            rows.append(dict(row, verdict="untested"))
            continue
        if not all(guard):
            rows.append(dict(row, verdict="neutral"))
            continue
        if protocol == REAL:
            pointer = JsonPointer.from_parts(["measurements", group, key])
            row = dict(row, witnesses=[pointer.path])
        verdict = "gain" if delta > 0 else "loss" if delta < 0 else "neutral"
        rows.append(dict(row, delta=delta, verdict=verdict))
    return rows, reference
