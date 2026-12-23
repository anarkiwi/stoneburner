"""Shared construction of native study inputs and paired comparisons."""

from hashlib import file_digest
from pathlib import Path

from jsonpointer import JsonPointer
from tqdm import tqdm

from .contract import encode, keyed
from .exact import CENSORED, PAIRED, PROTOCOL, directions as validate_directions
from .protected import protected_bundle


def exact_plan(groups, directions, *, roles=None, paired=None, censored=False):
    """Declare a rectangular inventory with optional per-metric roles."""
    roles = {} if roles is None else roles
    if roles.keys() - directions.keys():
        raise ValueError("unknown metric role")
    protocol = {PROTOCOL: directions}
    if paired is not None:
        protocol[PAIRED] = paired
    if censored:
        protocol[CENSORED] = True
    rows = [
        {"group": group, "key": key, "role": roles.get(key, "required")}
        for group in groups
        for key in directions
    ]
    keyed(rows)
    result = {"coordinates": rows, "protocol": protocol}
    validate_directions(result)
    return result


def pair_rows(before, after, metrics):
    """Transpose two native maps, converting boolean indicators to integers."""
    if before.keys() != after.keys():
        raise ValueError("different group inventories")
    keys = tuple(metrics)

    def value(row, key):
        number = row[key]
        return int(number) if isinstance(number, bool) else number

    return {
        group: {key: [value(row, key), value(after[group], key)] for key in keys}
        for group, row in before.items()
    }


def native_witnesses(groups, metrics):
    """Link paired native rows by escaped group identifier."""
    keys = tuple(metrics)
    return {
        (group, key): [
            JsonPointer.from_parts(("native", side, group)).path
            for side in ("before", "after")
        ]
        for group in groups
        for key in keys
    }


def provenance(paths):
    """Hash source files by unique basename without loading them into memory."""
    hashes = {}
    for path in map(Path, paths):
        if path.name in hashes:
            raise ValueError("duplicate source name")
        with path.open("rb") as stream:
            hashes[path.name] = file_digest(stream, "sha256").hexdigest()
    return hashes


def protected_batch(ledger, output, plan, baseline, results):
    """Import complete gate-free protected comparisons against one reference."""
    root = Path(output)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "plan.json"
    with path.open("xb") as stream:
        stream.write(encode(plan))
    study = ledger.register(path, baseline)
    if callable(results):
        results = results()
    arms = set(next(iter(results.values()), {}))
    if (
        results.keys() != set(plan["units"])
        or baseline not in arms
        or len(arms) < 2
        or any(row.keys() != arms for row in results.values())
        or plan["gates"]
    ):
        raise ValueError("invalid batch inventory or gates")
    candidates = sorted(arms - {baseline})
    if any(not arm or Path(arm).name != arm or arm == ".." for arm in candidates):
        raise ValueError("invalid arm directory")

    def column(arm):
        return {unit: row[arm] for unit, row in results.items()}

    before = column(baseline)
    for arm in tqdm(candidates, unit="arm"):
        protected_bundle(
            root / arm,
            plan,
            baseline,
            arm,
            before,
            column(arm),
            [],
            case_witnesses=True,
        )
        ledger.ingest(root / arm)
    return ledger.show(study)
