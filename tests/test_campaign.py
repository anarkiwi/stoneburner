"""Resume, campaign limits and development proposal strategies."""

import pytest

from stoneburner import Ledger, bundle, complementary, interaction, propose


def export(root, arm, values, *, unit="dev", status="complete", stratum="new"):
    """Two required effects and one witnessed repair population."""
    axes = [{"group": unit, "key": key, "role": "required"} for key in "xy"]
    policy = {"max_looks": 2, "min_strata": {"new": 1}, "min_required": {"x": 1}}
    plan = {
        "project": "test",
        "protocol": {"confirmation_policy": policy},
        "units": [unit],
        "strata": {unit: stratum},
        "budget": 8,
        "coordinates": axes,
        "scope": "development" if unit == "dev" else "confirmation",
        "gates": ["check"],
    }
    rows = [
        dict(row, delta=v, verdict="gain" if v > 0 else "loss" if v < 0 else "neutral")
        for row, v in zip(axes, values, strict=True)
    ]
    gates = [{"key": "check", "verdict": "pass", "witnesses": ["/x"]}]
    return bundle(root, plan, "base", arm, rows, gates, {"x": values[0]}, status)


@pytest.mark.parametrize("failed", [True, False])
def test_campaign(tmp_path, failed):
    """An unsuccessful look consumes its cohort and its allowance."""
    with Ledger(":memory:") as ledger:
        export(tmp_path / "dev", "a", (1, 0))
        study = ledger.register(tmp_path / "dev/plan.json", "base")
        ledger.ingest(tmp_path / "dev")
        export(tmp_path / "wrong", "a", (1, 0), unit="wrong", stratum="old")
        with pytest.raises(ValueError, match="min_strata"):
            ledger.lock(study, "a", "x", tmp_path / "wrong/plan.json")
        for name in ("one", "two", "three"):
            path = tmp_path / name
            export(path, "a", (0, 0), unit=name)
            if name == "three":
                with pytest.raises(ValueError, match="budget"):
                    ledger.lock(study, "a", "x", path / "plan.json")
                break
            ledger.lock(study, "a", "x", path / "plan.json")
            if failed:
                with pytest.raises(FileNotFoundError):
                    ledger.confirm(tmp_path / "missing")
            else:
                assert ledger.confirm(path)["outcome"] == "hold"


def test_search(tmp_path):
    """Complementary controls can interact non-additively."""
    with Ledger(":memory:") as ledger:
        a = export(tmp_path / "a", "a", (2, -1))
        b = export(tmp_path / "b", "b", (-1, 2))
        ab = export(tmp_path / "ab", "ab", (3, 1))
        study = ledger.register(tmp_path / "a/plan.json", "base")
        ledger.ingest(tmp_path / "a")
        ledger.ingest(tmp_path / "b")

        def combine(view):
            for parents in complementary(view):
                yield {
                    "arm": "ab",
                    "source": "combine",
                    "parents": list(parents),
                    "behavior": "both",
                }

        lease = propose(ledger, study, combine)
        assert lease["proposal"]["parents"] == ["a", "b"]
        ledger.ingest(tmp_path / "ab", lease["token"])
        assert ledger.show(study)["behaviors"] == {"both": ["ab"]}
        assert [row["interaction"] for row in interaction(a, b, ab)] == [2, 0]
        with pytest.raises(ValueError):
            interaction(a, b, a)
        with pytest.raises(ValueError, match="stale"):
            ledger.ask(study, [], revision=1)


def test_resume(tmp_path):
    """Failed and expired dispatches cost budget and remain retryable."""
    with Ledger(":memory:") as ledger:
        export(tmp_path / "bad", "a", (1, 0), status="invalid")
        study = ledger.register(tmp_path / "bad/plan.json", "base")
        ledger.ingest(tmp_path / "bad")
        proposal = {"arm": "a", "source": "explore"}
        ledger.ask(study, [proposal])
        with ledger.db:
            ledger.db.execute("UPDATE attempts SET expires=0")
        state = ledger.resume(study)
        assert state.remaining == 6 and state.used == {"base"}
        lease = ledger.ask(study, [proposal])
        assert ledger.resume(study).active == {"a"}
        export(tmp_path / "a", "a", (1, -1))
        ledger.ingest(tmp_path / "a", lease["token"])

        def project(item, witness):
            return [("case", "g", item["arm"] == "b")], [
                ("case", "g", witness["/x"] > 0)
            ]

        state = ledger.resume(study, gate="check", population=project)
        assert state.book.history["a"]["baseline"]["gained"] == ["case"]
        with pytest.raises(ValueError, match="reference"):
            state.observe({"arm": "b"}, {"/x": 1})
