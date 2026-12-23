"""Explore solver trade-offs with conditional action counts."""

from itertools import permutations

from stoneburner.analysis import explore, frontier


def pair(arm, win="neutral", actions=None, gate="pass"):
    """Compare a landscape with action counts available only on paired wins."""
    moves = {"group": "335", "key": "actions", "role": "target", "verdict": "neutral"}
    if actions is not None:
        moves.update(delta=actions)
        if actions:
            moves.update(verdict="gain" if actions > 0 else "loss")
    return {
        "baseline": "base",
        "candidate": arm,
        "status": "complete",
        "coordinates": [
            {
                "group": "335",
                "key": "win",
                "role": "required",
                "verdict": win,
                "delta": {"gain": 1, "loss": -1, "neutral": 0}[win],
            },
            moves,
        ],
        "gates": [{"key": "replay", "verdict": gate}],
    }


def test_conditional_actions():
    """Missing action counts preserve win gains and ties only in verdict space."""
    result = explore([pair("won", "gain"), pair("same")])
    assert result["verdict_frontier"] == ["won"]
    assert result["frontier"] == []
    assert result["frontier_exclusions"]["won"] == {
        "missing_deltas": [("335", "actions")]
    }
    assert result["nominations"] == []
    assert explore([pair("same")])["verdict_frontier"] == ["base", "same"]


def test_distinct_magnitudes():
    """Verdict ties can differ in numeric dominance."""
    better = pair("short", actions=3)
    better["coordinates"].reverse()
    result = explore([pair("long", actions=1), better, pair("slow", actions=-1)])
    assert result["verdict_frontier"] == ["long", "short"]
    assert result["frontier"] == ["short"]


def test_unverified_arms():
    """Unresolved or failed evidence cannot displace the reference."""
    unknown = pair("unknown", "gain")
    unknown["coordinates"][1]["verdict"] = "untested"
    result = explore(
        [
            pair("slow", actions=-1),
            pair("failed", "gain", gate="fail"),
            pair("pending", "gain", gate="untested"),
            dict(pair("crash", "gain"), status="invalid"),
            unknown,
        ]
    )
    assert result["verdict_frontier"] == ["base"]


def test_skyline_with_ties():
    """Retain tied winners and discard tied dominated points in every input order."""
    vectors = {
        "a": (0, 4),
        "b": (2, 2),
        "c": (2, 2),
        "d": (2, 1),
        "e": (2, 1),
        "f": (3, 0),
    }
    for order in permutations(vectors):
        assert frontier({key: vectors[key] for key in order}) == ["a", "b", "c", "f"]
