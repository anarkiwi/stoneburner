"""Finite paired effects and their evidence."""

import json
from contextlib import closing

import pytest

from stoneburner import real_bundle
from stoneburner.exact import PROTOCOL, REAL
from stoneburner.ledger import Ledger


def export(root, arm="trial", *, cost=None, protocols=(REAL,)):
    """Minimize cost while maximizing throughput."""
    directions = {"cost/~unit": "min", "rate": "max"}
    plan = {
        "project": "demo",
        "scope": "development",
        "units": ["sample"],
        "protocol": {key: directions for key in protocols},
        "budget": 2,
        "coordinates": [
            {"group": "a~/b", "key": key, "role": "required"} for key in directions
        ],
        "gates": [],
    }
    values = {"cost/~unit": [1.5, 1.25] if cost is None else cost, "rate": [2.0, 2.5]}
    path = root / arm
    real_bundle(path, plan, "base", arm, {"a~/b": values}, [], {})
    return path


def test_real_evidence(tmp_path):
    """Orient both changes, resolve escaped pointers and freeze the reference."""
    path = export(tmp_path)
    report = json.loads((path / "comparison.json").read_bytes())
    assert {r["key"]: r["delta"] for r in report["coordinates"]} == {
        "cost/~unit": 0.25,
        "rate": 0.5,
    }
    ledger = Ledger(tmp_path / "ledger.sqlite")
    with closing(ledger.db):
        study = ledger.register(path / "plan.json", "base")
        assert ledger.ingest(path)["decision"] == "nominate"
        result = ledger.explain(study, "trial", coordinate=("a~/b", "cost/~unit"))
        assert result["witnesses"] == {"/measurements/a~0~1b/cost~1~0unit": [1.5, 1.25]}
        with pytest.raises(ValueError, match="baseline measurements"):
            ledger.ingest(export(tmp_path, "drift", cost=[1.75, 1.25]))


def test_real_tampering(tmp_path):
    """Recompute the magnitude even when the verdict still agrees."""
    path = export(tmp_path)
    file = path / "comparison.json"
    report = json.loads(file.read_bytes())
    report["coordinates"][0]["delta"] = 0.125
    file.write_text(json.dumps(report), encoding="utf8")
    ledger = Ledger(tmp_path / "ledger.sqlite")
    with closing(ledger.db):
        ledger.register(path / "plan.json", "base")
        with pytest.raises(ValueError):
            ledger.ingest(path)


@pytest.mark.parametrize(
    "pair",
    [
        [1.0],
        [1.0, 2.0, 3.0],
        [1, 2.0],
        [1.0, False],
        [float("nan"), 1.0],
        [1.0, float("inf")],
        [1e308, -1e308],
    ],
)
def test_invalid_pair(tmp_path, pair):
    """Require two finite floats and a finite difference."""
    with pytest.raises(ValueError):
        export(tmp_path, cost=pair)


@pytest.mark.parametrize("protocols", [(PROTOCOL,), (REAL, PROTOCOL)])
def test_incompatible_protocol(tmp_path, protocols):
    """A real comparison cannot declare integer arithmetic."""
    with pytest.raises(ValueError):
        export(tmp_path, protocols=protocols)
