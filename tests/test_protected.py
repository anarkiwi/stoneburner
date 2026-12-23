"""Paired integer observations retain regressions within a sampling unit."""

import json
from copy import deepcopy

import pytest

from stoneburner import protected_bundle, protected_coordinates
from stoneburner.ledger import Ledger


@pytest.fixture(name="plan")
def exact_plan():
    """Use opposite metric orientations over the same units."""
    metrics = {"hits": "max", "errors": "min"}
    return {
        "project": "demo",
        "scope": "development",
        "protocol": {"stoneburner_protected_v1": metrics},
        "units": ["one", "two"],
        "budget": 2,
        "coordinates": protected_coordinates(metrics),
        "gates": [],
    }


BEFORE = {
    "one": {"hits": {"a": 1, "b": 0}, "errors": {"x": 5}},
    "two": {"hits": {}, "errors": {"x": 2}},
}


def test_hidden_loss(tmp_path, plan):
    """Separate opposed deltas even when each metric improves in total."""
    after = {
        "two": {"hits": {}, "errors": {"x": 3}},
        "one": {"hits": {"b": 3, "a": 0}, "errors": {"x": 1}},
    }
    arm = tmp_path / "mixed"
    report = protected_bundle(arm, plan, "base", "mixed", BEFORE, after, [])
    assert {r["key"]: r["delta"] for r in report["coordinates"]} == {
        "hits.gain": 3,
        "hits.loss": -1,
        "errors.gain": 4,
        "errors.loss": -1,
    }
    evidence = json.loads((arm / "evidence.json").read_bytes())
    assert evidence["before"] == BEFORE
    assert evidence["after"] == after
    ledger = Ledger(tmp_path / "study.sqlite")
    try:
        study = ledger.register(arm / "plan.json", "base")
        assert ledger.ingest(arm)["decision"] == "blocked"
        after["one"]["hits"]["a"] = 1
        after["two"]["errors"]["x"] = 2
        clean = tmp_path / "clean"
        protected_bundle(clean, plan, "base", "clean", BEFORE, after, [])
        assert ledger.ingest(clean)["decision"] == "nominate"
        assert ledger.show(study)["nominations"] == ["clean"]
    finally:
        ledger.db.close()


@pytest.mark.parametrize("keys", [("one",), ("one", "hits"), ("one", "hits", "a")])
def test_wrong_identity(tmp_path, plan, keys):
    """Matching counts cannot establish pairing."""
    after = deepcopy(BEFORE)
    level = after
    for key in keys[:-1]:
        level = level[key]
    level["other"] = level.pop(keys[-1])
    with pytest.raises(ValueError):
        protected_bundle(tmp_path, plan, "base", "bad", BEFORE, after, [])


@pytest.mark.parametrize("value", [True, 1.0, "1", None])
def test_invalid_value(tmp_path, plan, value):
    """Reject implicit numeric conversions."""
    after = deepcopy(BEFORE)
    after["one"]["hits"]["a"] = value
    with pytest.raises(ValueError):
        protected_bundle(tmp_path, plan, "base", "bad", BEFORE, after, [])


def test_invalid_plan(tmp_path, plan):
    """A missing effect or an unknown orientation invalidates the comparison."""
    plan["coordinates"].pop()
    with pytest.raises(ValueError):
        protected_bundle(tmp_path, plan, "base", "bad", BEFORE, BEFORE, [])
    with pytest.raises(ValueError):
        protected_coordinates({"hits": "either"})


def test_import_verifies_evidence(tmp_path, plan):
    """A valid digest alone cannot authorize a claimed gain."""
    path = tmp_path / "pair"
    report = protected_bundle(path, plan, "base", "candidate", BEFORE, BEFORE, [])
    report["coordinates"][0].update(delta=1, verdict="gain")
    (path / "comparison.json").write_text(json.dumps(report), encoding="utf-8")
    store = Ledger(tmp_path / "test.sqlite")
    try:
        store.register(path / "plan.json", "base")
        with pytest.raises(ValueError, match="disagree"):
            store.ingest(path)
    finally:
        store.db.close()


def test_protected_target(tmp_path, plan):
    """Cost savings alone cannot satisfy a target on hits."""
    after = deepcopy(BEFORE)
    after["one"]["errors"]["x"] = 0
    for row in plan["coordinates"]:
        if row["key"] == "hits.gain":
            row["role"] = "target"
    protected_bundle(tmp_path, plan, "base", "cheaper", BEFORE, after, [])
    store = Ledger(tmp_path / "study.sqlite")
    try:
        store.register(tmp_path / "plan.json", "base")
        assert store.ingest(tmp_path)["unmet_targets"] == [["protected", "hits.gain"]]
    finally:
        store.db.close()


def test_reference_drift(tmp_path, plan):
    """Changing both input maps cannot silently remove a protected case."""
    first, second = tmp_path / "first", tmp_path / "second"
    protected_bundle(first, plan, "base", "same", BEFORE, BEFORE, [])
    changed = deepcopy(BEFORE)
    del changed["one"]["hits"]["a"]
    protected_bundle(second, plan, "base", "short", changed, changed, [])
    store = Ledger(tmp_path / "study.sqlite")
    try:
        store.register(first / "plan.json", "base")
        store.ingest(first)
        with pytest.raises(ValueError, match="baseline measurements changed"):
            store.ingest(second)
    finally:
        store.db.close()


def test_protected_witness(tmp_path, plan):
    """A case witness explains a loss without weakening integer verification."""
    after = deepcopy(BEFORE)
    after["two"]["errors"]["x"] = 3
    report = protected_bundle(tmp_path, plan, "base", "trial", BEFORE, after, [])
    report["coordinates"].reverse()
    loss = next(row for row in report["coordinates"] if row["key"] == "errors.loss")
    loss["witnesses"] = ["/before/two/errors/x", "/after/two/errors/x"]
    path = tmp_path / "comparison.json"
    store = Ledger(tmp_path / "study.sqlite")
    try:
        study = store.register(tmp_path / "plan.json", "base")
        loss["delta"] = -1.0
        path.write_text(json.dumps(report), encoding="utf8")
        with pytest.raises(ValueError):
            store.ingest(tmp_path)
        loss["delta"] = -1
        path.write_text(json.dumps(report), encoding="utf8")
        assert store.ingest(tmp_path)["decision"] == "blocked"
        result = store.explain(study, "trial", coordinate=("protected", "errors.loss"))
        assert result["witnesses"] == {
            "/before/two/errors/x": 2,
            "/after/two/errors/x": 3,
        }
    finally:
        store.db.close()


def test_case_witnesses(tmp_path, plan):
    """Keep paired evidence local to its direction and stable across mapping order."""
    unit, metric = "a/b", "cost~per/item"
    plan["units"] = [unit]
    metrics = {metric: "min"}
    plan["protocol"]["stoneburner_protected_v1"] = metrics
    plan["coordinates"] = protected_coordinates(metrics)
    before = {"x~/": 1, "same": 4, "z": 3, "a": 2}
    after = {"a": 1, "z": 0, "same": 4, "x~/": 7}

    def export(name, old, new):
        return protected_bundle(
            tmp_path / name,
            plan,
            "base",
            "trial",
            {unit: {metric: old}},
            {unit: {metric: new}},
            [],
            case_witnesses=True,
        )

    report = export("pair", before, after)
    assert report == export(
        "reverse", dict(reversed(before.items())), dict(reversed(after.items()))
    )
    rows = {r["key"]: r["witnesses"] for r in report["coordinates"]}
    assert set(rows[metric + ".gain"]) == {
        f"/{arm}/a~1b/cost~0per~1item/{case}"
        for arm in ("before", "after")
        for case in ("a", "z")
    }
    expected = {
        "/before/a~1b/cost~0per~1item/x~0~1": 1,
        "/after/a~1b/cost~0per~1item/x~0~1": 7,
    }
    assert set(rows[metric + ".loss"]) == set(expected)
    store = Ledger(tmp_path / "study.sqlite")
    try:
        study = store.register(tmp_path / "pair" / "plan.json", "base")
        store.ingest(tmp_path / "pair")
        result = store.explain(
            study, "trial", coordinate=("protected", metric + ".loss")
        )
        assert result["witnesses"] == expected
    finally:
        store.db.close()


def test_optional_witnesses(tmp_path, plan):
    """The default omits pointers and unchanged rows never need evidence links."""
    after = deepcopy(BEFORE)
    after["two"]["errors"]["x"] = 3
    args = (plan, "base", "trial", BEFORE, after, [])
    plain = protected_bundle(tmp_path / "plain", *args)
    assert all("witnesses" not in row for row in plain["coordinates"])
    linked = protected_bundle(tmp_path / "linked", *args, case_witnesses=True)
    assert {row["key"] for row in linked["coordinates"] if "witnesses" in row} == {
        "errors.loss"
    }
