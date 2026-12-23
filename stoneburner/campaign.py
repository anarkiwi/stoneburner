"""Frozen confirmation coverage and per-revision access accounting."""

import json
from collections import Counter

from .analysis import required


def policy(plan):
    """Read the confirmation requirements frozen in the protocol."""
    return plan["protocol"].get("confirmation_policy", {})


def coverage(dev, plan):
    """Check independently declared sample sizes and required measurement counts."""
    rules = policy(dev)
    if len(plan["units"]) < rules.get("min_units", 1):
        raise ValueError("insufficient confirmation units")
    strata = plan.get("strata", {})
    if "min_strata" in rules and strata.keys() != set(plan["units"]):
        raise ValueError("missing confirmation strata")
    for name, counts in (
        ("min_strata", Counter(strata.values())),
        ("min_required", Counter(key for _, key in required(plan))),
    ):
        if any(counts[key] < n for key, n in rules.get(name, {}).items()):
            raise ValueError(f"insufficient confirmation coverage: {name}")
    if "protected_cases" in dev and "protected_cases" not in plan:
        raise ValueError("missing protected case inventory")


def advance(db, revision, dev):
    """Archive a consumed unsuccessful campaign within the initial allowance."""
    row = db.execute(
        "SELECT outcome FROM locks WHERE revision=?", (revision,)
    ).fetchone()
    if not row:
        return 1
    first = db.execute("SELECT plan FROM studies ORDER BY rowid LIMIT 1").fetchone()
    limit = min(
        policy(json.loads(first[0])).get("max_looks", 1),
        policy(dev).get("max_looks", 1),
    )
    count = db.execute(
        "SELECT count(*) FROM campaigns WHERE revision=?", (revision,)
    ).fetchone()[0]
    if row[0] not in ("hold", "failed") or count + 1 >= limit:
        raise ValueError("confirmation locked or budget exhausted")
    db.execute(
        "INSERT INTO campaigns SELECT * FROM locks WHERE revision=?", (revision,)
    )
    db.execute("DELETE FROM locks WHERE revision=?", (revision,))
    return count + 2
