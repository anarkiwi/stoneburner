"""Native projections and protected inventories."""

import pytest

from stoneburner import (
    Ledger,
    decode,
    digest,
    exact_plan,
    native_witnesses,
    pair_rows,
    protected_batch,
    protected_coordinates,
    provenance,
)
from stoneburner.protected import effects, PROTOCOL


def test_exact_inputs(tmp_path):
    """Preserve censorship and escape arbitrary identifiers."""
    keys = {"win": "max", "time": "min"}
    config = exact_plan(["a/b"], keys, paired={"time": "win"}, censored=True)
    assert config["protocol"]["stoneburner_paired_v1"] == {"time": "win"}
    assert pair_rows(
        {"a/b": {"win": False, "time": None}}, {"a/b": {"win": True, "time": 1}}, keys
    ) == {"a/b": {"win": [0, 1], "time": [None, 1]}}
    assert native_witnesses(["a/b"], keys)["a/b", "win"][0] == "/native/before/a~1b"
    with pytest.raises(ValueError):
        pair_rows({}, {"a": {}}, keys)
    with pytest.raises(ValueError):
        exact_plan(["a"], keys, roles={"absent": "target"})
    source = tmp_path / "file"
    source.write_bytes(b"input")
    assert provenance([source]) == {"file": digest(b"input")}
    with pytest.raises(ValueError):
        provenance([source, source])


def test_batch(tmp_path):
    """Freeze expected controls before replay and import every challenger."""
    metrics = {"ok": "max"}
    plan = {
        "project": "motion",
        "budget": 2,
        "scope": "development",
        "protocol": {PROTOCOL: metrics},
        "coordinates": protected_coordinates(metrics),
        "units": ["u"],
        "gates": [],
        "protected_cases": {"u": {"ok": ["take", "held"]}},
    }

    def evaluate():
        assert decode((tmp_path / "plan.json").read_bytes()) == plan
        return {
            "u": {arm: {"ok": {"take": i, "held": 1}} for i, arm in enumerate("abc")}
        }

    with Ledger(":memory:") as ledger:
        view = protected_batch(ledger, tmp_path, plan, "a", evaluate)
        assert view["nominations"] == ["b", "c"]
        assert view["spent"] == 2
        with pytest.raises(ValueError, match="inventory"):
            protected_batch(ledger, tmp_path / "bad", plan, "a", {})
    for missing in ({}, {"take": 0}):
        partial = {"u": {"ok": missing}}
        with pytest.raises(ValueError, match="planned cases"):
            effects(plan, partial, partial)
    plan["protected_cases"]["u"]["ok"] = ["take", "take"]
    with pytest.raises(ValueError, match="invalid protected"):
        effects(plan, {}, {})
