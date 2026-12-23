"""Exact effects, reference stability and sealed read verification."""

import json
from contextlib import closing

import pytest

from stoneburner import exact_bundle
from stoneburner.ledger import Ledger


def export(root, arm="trial", *, scope="development", cost=8, gain=1, witnesses=None):
    """Pair a route gain with increased diagnostic work."""
    plan = {
        "project": "routes",
        "scope": scope,
        "units": [scope],
        "protocol": {
            "stoneburner_exact_v1": {"cost": "min", "work": "min", "hits": "max"}
        },
        "budget": 3,
        "coordinates": [
            {"group": scope, "key": key, "role": role}
            for key, role in (
                ("cost", "required"),
                ("hits", "required"),
                ("work", "diagnostic"),
            )
        ],
        "gates": ["replay"],
    }
    directory = root / scope / arm
    measurements = {scope: {"work": [3, 6], "hits": [0, gain], "cost": [cost, 7]}}
    exact_bundle(
        directory,
        plan,
        "base",
        arm,
        measurements,
        [{"key": "replay", "verdict": "pass"}],
        {"witness": "route"},
        witnesses=witnesses,
    )
    return directory


def test_reference(tmp_path):
    """Compare all candidates to the same reference, even across restarts."""
    path = tmp_path / "ledger.sqlite"
    first = export(tmp_path)
    ledger = Ledger(path)
    with closing(ledger.db):
        study = ledger.register(first / "plan.json", "base")
        result = ledger.ingest(first)
        assert result["decision"] == "nominate"
        assert result["gains"] == [["development", "cost"], ["development", "hits"]]
    ledger = Ledger(path)
    with closing(ledger.db):
        with pytest.raises(ValueError, match="baseline measurements"):
            ledger.ingest(export(tmp_path, "drift", cost=9))
        assert ledger.ingest(export(tmp_path, "tie", gain=0))["gains"] == [
            ["development", "cost"]
        ]
        assert ledger.show(study)["spent"] == 2
        assert ledger.show(study)["frontier"] == ["trial"]


def test_recompute(tmp_path):
    """A changed delta is invalid even if its sign and evidence hash agree."""
    dev = export(tmp_path)
    sealed = export(tmp_path, scope="confirmation", cost=11)
    ledger = Ledger(tmp_path / "ledger.sqlite")
    with closing(ledger.db):
        study = ledger.register(dev / "plan.json", "base")
        ledger.ingest(dev)
        ledger.lock(study, "trial", "cost", sealed / "plan.json")
        for directory in (dev, sealed):
            path = directory / "comparison.json"
            report = json.loads(path.read_bytes())
            report["coordinates"][0]["delta"] = 99
            path.write_text(json.dumps(report), encoding="utf-8")
        with pytest.raises(ValueError, match="differs from exact"):
            ledger.ingest(dev)
        with pytest.raises(ValueError, match="differs from exact"):
            ledger.confirm(sealed)
        with pytest.raises(ValueError, match="no unused"):
            ledger.confirm(sealed)


@pytest.mark.parametrize("bad", [True, 1.0, None, "1"])
def test_integer_pairs(tmp_path, bad):
    """Reject implicit numeric coercion."""
    with pytest.raises(ValueError, match="two integers"):
        export(tmp_path, gain=bad)


def test_inventory(tmp_path):
    """Reject incomplete coordinates and undeclared directions."""
    path = export(tmp_path)
    plan = json.loads((path / "plan.json").read_bytes())
    for measurements in (None, {"development": {"cost": [1, 2]}}):
        with pytest.raises(ValueError, match="expected|inventory"):
            exact_bundle(path, plan, "base", "other", measurements, [], {})
    plan["protocol"]["stoneburner_exact_v1"]["hits"] = "up"
    with pytest.raises(ValueError, match="min or max"):
        exact_bundle(path, plan, "base", "other", {}, [], {})


def test_exact_witness(tmp_path):
    """A pointer can identify the measured pair without overriding its effect."""
    pointer = "/measurements/development/cost"
    path = export(
        tmp_path, witnesses={("development", "cost"): [pointer, "/native/witness"]}
    )
    report = path / "comparison.json"
    data = json.loads(report.read_bytes())
    ledger = Ledger(tmp_path / "ledger.sqlite")
    with closing(ledger.db):
        study = ledger.register(path / "plan.json", "base")
        data["coordinates"][0]["delta"] = 2
        report.write_text(json.dumps(data), encoding="utf8")
        with pytest.raises(ValueError, match="exact measurements"):
            ledger.ingest(path)
        data["coordinates"][0]["delta"] = 1
        report.write_text(json.dumps(data), encoding="utf8")
        ledger.ingest(path)
        result = ledger.explain(study, "trial", coordinate=("development", "cost"))
        assert result["witnesses"] == {pointer: [8, 7], "/native/witness": "route"}


def test_bad_witness(tmp_path):
    """Fail before writing an unbound coordinate or pointer."""
    with pytest.raises(ValueError, match="unplanned witness"):
        export(tmp_path, witnesses={("unknown", "cost"): ["/native/witness"]})
    with pytest.raises(ValueError, match="unresolved evidence"):
        export(tmp_path, witnesses={("development", "cost"): ["/native/absent"]})
    assert not (tmp_path / "development/trial/comparison.json").exists()


def test_reordered_effects(tmp_path):
    """Match integer effects by coordinate and retain the planned baseline order."""
    first = export(tmp_path)
    path = first / "comparison.json"
    report = json.loads(path.read_bytes())
    report["coordinates"].reverse()
    work = report["coordinates"][0]
    ledger = Ledger(tmp_path / "ledger.sqlite")
    with closing(ledger.db):
        study = ledger.register(first / "plan.json", "base")
        work["delta"] = -3.0
        path.write_text(json.dumps(report), encoding="utf8")
        with pytest.raises(ValueError):
            ledger.ingest(first)
        work["delta"] = -3
        path.write_text(json.dumps(report), encoding="utf8")
        assert ledger.ingest(first)["decision"] == "nominate"
        ledger.ingest(export(tmp_path, "tie", gain=0))
        assert ledger.show(study)["frontier"] == ["trial"]
