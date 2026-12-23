"""Paired case lineage and development scheduling."""

import pytest
from stoneburner import Repairs


def population(passed):
    """Two dependent cases and two independent ones."""
    return [
        (key, group, key in passed) for key, group in zip("abcd", "1123", strict=True)
    ]


def test_lineage():
    """A partial repair can be extended while preserving the first gain."""
    book = Repairs("base", population("abc"))
    book.observe({"arm": "trial"}, population("d"))
    first = ("x", "trial", "local", "ab")
    second = ("y", "trial", "broad", "ac")
    proposal = book.plan([first, second], 2)["proposal"]
    assert proposal["arm"] == "y" and proposal["preserve"] == ["d"]
    with pytest.raises(ValueError):
        book.observe({**proposal, "preserve": []}, population("ad"))
    outcome = book.observe(proposal, population("ad"))
    assert outcome["progress"] and outcome["unresolved"] == ["c"]
    follow = ("z", "y", "broad", "c")
    proposal = book.plan([first, follow, second], 1)["proposal"]
    assert proposal["arm"] == "z"
    result = book.observe(proposal, population("ac"))
    assert not result["progress"] and result["sacrificed"] == ["d"]
    assert result["baseline"] == {"gained": [], "lost": ["b"]}
    assert book.plan([second, follow], 1)["stop"] == "exhausted"
    assert book.plan([first], 0)["unresolved"]["y"] == ["b", "c"]


def test_invalid_evidence():
    """A changed group, invalid objective or duplicate cannot spend a trial."""
    for cases in [[], [("a", "g", 1)], [("a", "g", True)] * 2, [("", "g", False)]]:
        with pytest.raises(ValueError):
            Repairs("base", cases)
    book = Repairs("base", population("a"))
    with pytest.raises(ValueError):
        book.observe({"arm": "x"}, [("a", "wrong", True), *population("a")[1:]])
    book.observe({"arm": "x"}, population("b"))
    option = ("y", "x", "patch", "a")
    for options, budget in [
        ([option] * 2, 2),
        ([option], -1),
        ([("z", "x", "patch", "b")], 1),
    ]:
        with pytest.raises(ValueError):
            book.plan(options, budget)
