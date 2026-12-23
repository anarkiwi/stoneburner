"""Directional effects for exact, paired integer measurements."""

from jsonpointer import JsonPointer

from .contract import bundle, keyed
from .exact import PROTECTED as PROTOCOL


def protected_coordinates(metrics):
    """Plan separate required totals for improvements and regressions."""
    if (
        not isinstance(metrics, dict)
        or not metrics
        or any(
            not isinstance(key, str)
            or not key.strip()
            or direction not in ("min", "max")
            for key, direction in metrics.items()
        )
    ):
        raise ValueError("expected metric names with min or max directions")
    return [
        {"group": "protected", "key": f"{key}.{effect}", "role": "required"}
        for key in sorted(metrics)
        for effect in ("gain", "loss")
    ]


def _check(mapping, expected, level):
    if not isinstance(mapping, dict) or mapping.keys() != expected:
        raise ValueError(f"mismatched {level}")


def _changes(before, after, sign):
    if not isinstance(before, dict):
        raise ValueError("expected case mapping")
    _check(after, before.keys(), "cases")
    for case, old in before.items():
        new = after[case]
        if not isinstance(case, str) or not case.strip():
            raise ValueError("expected nonempty case ID")
        if any(not isinstance(v, int) or isinstance(v, bool) for v in (old, new)):
            raise ValueError("expected integer measurements")
        yield case, sign * (new - old)


def planned(plan):
    """Check the frozen directions and protection roles."""
    metrics = plan["protocol"].get(PROTOCOL)
    rows = protected_coordinates(metrics)
    roles = keyed(plan["coordinates"])
    for row in rows:
        if (
            row["key"].endswith(".gain")
            and roles.get(("protected", row["key"])) == "target"
        ):
            row["role"] = "target"
    if keyed(rows) != roles:
        raise ValueError("expected protected coordinates")
    if "protected_cases" in plan:
        inventory = plan["protected_cases"]
        _check(inventory, set(plan["units"]), "protected units")
        for cases in inventory.values():
            _check(cases, metrics.keys(), "protected metrics")
            for ids in cases.values():
                if (
                    not isinstance(ids, list)
                    or not ids
                    or any(not isinstance(i, str) or not i.strip() for i in ids)
                    or len(set(ids)) != len(ids)
                ):
                    raise ValueError("invalid protected cases")
    return metrics, rows


def effects(plan, before, after, *, case_witnesses=False):
    """Compare the same units, metrics and cases before aggregating each sign."""
    metrics, rows = planned(plan)
    index = {row["key"]: row for row in rows}
    for row in rows:
        row["delta"] = 0
    units = set(plan["units"])
    for arm in (before, after):
        _check(arm, units, "units")
        for values in arm.values():
            _check(values, metrics.keys(), "metrics")
    for unit, values in before.items():
        for key, direction in metrics.items():
            if "protected_cases" in plan:
                _check(
                    values[key],
                    set(plan["protected_cases"][unit][key]),
                    "planned cases",
                )
            sign = 1 if direction == "max" else -1
            for case, change in _changes(values[key], after[unit][key], sign):
                suffix = ".gain" if change > 0 else ".loss"
                row = index[key + suffix]
                row["delta"] += change
                if change and case_witnesses:
                    row.setdefault("witnesses", []).extend(
                        JsonPointer.from_parts((side, unit, key, case)).path
                        for side in ("before", "after")
                    )
    for row in rows:
        if "witnesses" in row:
            row["witnesses"].sort()
        delta = row["delta"]
        row["verdict"] = "gain" if delta > 0 else "loss" if delta else "neutral"
    return rows


def protected_bundle(
    directory, plan, baseline, candidate, before, after, gates, *, case_witnesses=False
):
    """Write a comparison with the original measurements as paired evidence."""
    rows = effects(plan, before, after, case_witnesses=case_witnesses)
    evidence = {"before": before, "after": after}
    return bundle(directory, plan, baseline, candidate, rows, gates, evidence)
