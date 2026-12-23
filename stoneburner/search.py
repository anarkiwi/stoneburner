"""Development-only exploration over measured arms."""

from collections import defaultdict
from itertools import chain

from .analysis import required


def complementary(view):
    """Find peers improving each other's losses, retaining distinct gain carriers."""
    gains = defaultdict(set)
    losses = {}
    for arm, result in view["arms"].items():
        if (
            result["decision"] == "blocked"
            and not result["unknown"]
            and not result["gates"]
        ):
            losses[arm] = set(map(tuple, result["losses"]))
            for key in result["gains"]:
                gains[tuple(key)].add(arm)
    for left in sorted(losses):
        for right in sorted(set().union(*(gains[key] for key in losses[left]))):
            if right > left and any(left in gains[key] for key in losses[right]):
                yield (left, right)


def interaction(first, second, combined):
    """Compute signed factorial contrasts on jointly measured required effects."""
    reports = (first, second, combined)
    if (
        len({(r["study"], r["baseline"]) for r in reports}) != 1
        or len({r["candidate"] for r in reports}) != 3
        or any(
            r["status"] != "complete" or any(g["verdict"] != "pass" for g in r["gates"])
            for r in reports
        )
    ):
        raise ValueError("incompatible factorial comparisons")
    a, b, ab = map(required, reports)
    if not a.keys() == b.keys() == ab.keys():
        raise ValueError("different factorial inventories")
    return [
        {
            "group": key[0],
            "key": key[1],
            "interaction": ab[key]["delta"] - a[key]["delta"] - b[key]["delta"],
        }
        for key in sorted(ab)
        if all(
            "delta" in rows[key] and rows[key]["verdict"] != "untested"
            for rows in (a, b, ab)
        )
    ]


def propose(ledger, study, *strategies, ttl=3600):
    """Run proposer callbacks outside the write lock and reject stale dispatch."""
    view = ledger.show(study)
    options = chain.from_iterable(strategy(view) for strategy in strategies)
    return ledger.ask(study, list(options), ttl=ttl, revision=view["revision"])
