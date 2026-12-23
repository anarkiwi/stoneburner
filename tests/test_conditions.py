"""Guard exact solution costs with paired wins."""

import json
from contextlib import closing

import pytest

from stoneburner import exact_bundle
from stoneburner.exact import effects
from stoneburner.ledger import Ledger


@pytest.fixture(name="plan")
def solver_plan():
    """Use one paired win and one landscape with a new solution."""
    return {
        "project": "solver",
        "scope": "development",
        "units": ["42", "335"],
        "protocol": {
            "stoneburner_exact_v1": {"cost": "min", "won": "max"},
            "stoneburner_paired_v1": {"cost": "won"},
        },
        "budget": 3,
        "coordinates": [
            {"group": group, "key": key, "role": "required"}
            for group in ("42", "335")
            for key in ("cost", "won")
        ],
        "gates": ["replay"],
    }


@pytest.fixture(name="results")
def solver_results():
    """Retain the action counts even on losses."""
    return {
        "42": {"cost": [10, 8], "won": [1, 1]},
        "335": {"cost": [5, 12], "won": [0, 1]},
    }


def export(path, plan, results):
    """Write a paired comparison."""
    exact_bundle(
        path,
        plan,
        "base",
        path.name,
        results,
        [{"key": "replay", "verdict": "pass"}],
        {},
    )
    return path


def test_paired_ingest(tmp_path, plan, results):
    """The ledger checks applicability and retains the full reference."""
    directory = export(tmp_path / "trial", plan, results)
    ledger = Ledger(tmp_path / "ledger.sqlite")
    with closing(ledger.db):
        ledger.register(directory / "plan.json", "base")
        path = directory / "comparison.json"
        data = json.loads(path.read_bytes())
        paired, _, single, _ = data["coordinates"]
        assert paired["delta"] == 2
        assert single["verdict"] == "neutral" and "delta" not in single
        for row in (single, paired):
            original = row.copy()
            if row is single:
                row["delta"] = 0
            else:
                del row["delta"]
            path.write_text(json.dumps(data), encoding="utf8")
            with pytest.raises(ValueError):
                ledger.ingest(directory)
            row.clear()
            row.update(original)
        path.write_text(json.dumps(data), encoding="utf8")
        result = ledger.ingest(directory)
        assert result["decision"] == "nominate"
        assert sorted(result["gains"]) == [["335", "won"], ["42", "cost"]]
        results["335"]["cost"][0] += 1
        with pytest.raises(ValueError, match="baseline measurements"):
            ledger.ingest(export(tmp_path / "drift", plan, results))


@pytest.mark.parametrize("wins", [[0, 0], [1, 0], [0, 1]])
def test_unpaired(plan, results, wins):
    """An early loss cannot earn a cheaper solution."""
    plan["coordinates"][1]["role"] = "target"
    results["42"]["won"] = wins
    rows, _ = effects(plan, results)
    assert "delta" not in rows[0] and rows[0]["verdict"] == "neutral"


@pytest.mark.parametrize("wins", [[2, 1], [0, -1]])
def test_binary(plan, results, wins):
    """Check both sides even when the first disables the cost."""
    results["42"]["won"] = wins
    with pytest.raises(ValueError):
        effects(plan, results)


def test_guard_contract(plan, results):
    """Each guard must be unconditional and protected in its own group."""
    guards = plan["protocol"]["stoneburner_paired_v1"]
    guards["won"] = "cost"
    with pytest.raises(ValueError):
        effects(plan, results)
    del guards["won"]
    plan["coordinates"][1]["role"] = "diagnostic"
    with pytest.raises(ValueError):
        effects(plan, results)
    del plan["coordinates"][1]
    del results["42"]["won"]
    with pytest.raises(ValueError):
        effects(plan, results)
