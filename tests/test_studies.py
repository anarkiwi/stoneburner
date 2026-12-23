"""End-to-end comparisons across multiple study revisions."""

import json

import pytest
from jsonschema import ValidationError

from stoneburner import bundle
from stoneburner.cli import main
from stoneburner.ledger import Ledger


@pytest.fixture(name="ledger")
def study_ledger(tmp_path):
    """Use a persistent database per experiment."""
    store = Ledger(tmp_path / "test.sqlite")
    yield store
    store.db.close()


def pair(
    root,
    arm="AB",
    effects=(3, 0),
    *,
    scope="development",
    gate="pass",
    status="complete",
    budget=8,
    targets=None,
):
    """Export a controlled exact comparison with a diagnostic gain."""
    path = root / arm
    targets = targets or {}
    metrics = [
        {
            "group": targets.get(key, scope),
            "key": key,
            "role": "required" if key != "extra" else "diagnostic",
        }
        for key in ("first", "second", "extra")
    ]
    for metric in metrics:
        if metric["key"] in targets:
            metric["role"] = "target"
    plan = {
        "project": "demo",
        "scope": scope,
        "protocol": {"version": 1},
        "units": [scope],
        "budget": budget,
        "coordinates": metrics,
        "gates": ["replay"],
    }
    rows = []
    for metric, value in zip(metrics, (*effects, 1), strict=True):
        row = metric.copy()
        if value is None:
            row.update(verdict="untested")
        else:
            row.update(
                verdict="gain" if value > 0 else "loss" if value < 0 else "neutral",
                delta=value,
            )
        rows.append(row)
    bundle(
        path,
        plan,
        "base",
        arm,
        rows,
        [{"key": "replay", "verdict": gate}],
        {"effects": effects},
        status,
    )
    return path


def register(store, path):
    """Start from the incumbent."""
    return store.register(path / "plan.json", "base")


def test_combination(ledger, tmp_path):
    """A dominated control still contributes to a nominated combination."""
    paths = [pair(tmp_path, "A", (4, -1)), pair(tmp_path, "B", (-1, 0)), pair(tmp_path)]
    study = register(ledger, paths[0])
    for path in reversed(paths):
        result = ledger.ingest(path)
        assert ledger.ingest(path) == result
    view = ledger.show(study)
    assert view["frontier"] == ["A", "AB"]
    assert view["spent"] == 3
    assert view["arms"]["B"]["decision"] == "blocked"
    assert view["nominations"] == ["AB"]
    assert view["conflicts"][0]["common"] == []
    assert view["conflicts"][0]["alternatives"] == [("development", "second")]


@pytest.mark.parametrize(
    "effects,gate,decision",
    [
        ((1, None), "pass", "incomplete"),
        ((0, 0), "pass", "retain"),
        ((1, -1), "untested", "blocked"),
        ((1, 0), "fail", "quarantine"),
    ],
)
def test_decisions(ledger, tmp_path, effects, gate, decision):
    """A diagnostic improvement never overrides required evidence."""
    path = pair(tmp_path, effects=effects, gate=gate)
    study = register(ledger, path)
    assert ledger.ingest(path)["decision"] == decision
    assert not ledger.show(study)["nominations"]


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["coordinates"].pop(),
        lambda r: r["coordinates"][0].update(role="diagnostic"),
        lambda r: r["coordinates"][1].update(key="first"),
        lambda r: r["gates"].append({"key": "replay", "verdict": "fail"}),
        lambda r: r.update(scope="confirmation"),
        lambda r: r.update(candidate="base"),
        lambda r: r.update(study="0" * 64),
        lambda r: r["coordinates"][0].update(delta=-1),
    ],
)
def test_refuse(ledger, tmp_path, change):
    """A mismatched import leaves no decision."""
    path = pair(tmp_path)
    study = register(ledger, path)
    file = path / "comparison.json"
    report = json.loads(file.read_bytes())
    change(report)
    file.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises((ValueError, ValidationError)):
        ledger.ingest(path)
    assert ledger.spent(study) == 0


def test_budget(ledger, tmp_path):
    """Failed attempts consume budget and permit retry."""
    path = pair(tmp_path, status="invalid", budget=2)
    study = register(ledger, path)
    assert ledger.ingest(path)["decision"] == "invalid"
    retry = pair(tmp_path / "retry", budget=2)
    assert ledger.ingest(retry)["decision"] == "nominate"
    with pytest.raises(ValueError, match="conflicting"):
        ledger.ingest(pair(tmp_path / "change", effects=(2, 0), budget=2))
    with pytest.raises(ValueError, match="budget"):
        ledger.ingest(pair(tmp_path, "B", budget=2))
    assert ledger.show(study)["spent"] == 2


def test_lease(ledger, tmp_path, monkeypatch):
    """Expired workers cannot overwrite a newer reservation."""
    path = pair(tmp_path)
    study = register(ledger, path)
    choices = [{"arm": "AB", "source": "repair"}]
    monkeypatch.setattr("stoneburner.ledger.time.time", lambda: 100)
    old = ledger.ask(study, choices, 1)
    assert ledger.ask(study, choices) is None
    with pytest.raises(ValueError, match="active"):
        ledger.ingest(path)
    monkeypatch.setattr("stoneburner.ledger.time.time", lambda: 102)
    with pytest.raises(ValueError, match="expired"):
        ledger.ingest(path, old["token"])
    new = ledger.ask(study, choices)
    assert ledger.ingest(path, new["token"])["decision"] == "nominate"
    assert ledger.ask(study, choices) is None


def test_queue(ledger, tmp_path):
    """A second coordinator resumes round robin at the next source."""
    study = register(ledger, pair(tmp_path))
    choices = [
        {"arm": arm, "source": source, "behavior": arm[0]}
        for arm, source in (
            ("a", "explore"),
            ("aa", "explore"),
            ("b", "explore"),
            ("z", "repair"),
            ("y", "repair"),
            ("f", "resolve"),
            ("x", "resolve"),
        )
    ]
    assert ledger.ask(study, choices)["proposal"]["arm"] == "y"
    other = Ledger(tmp_path / "test.sqlite")
    assert [other.ask(study, choices)["proposal"]["arm"] for _ in range(5)] == [
        "a",
        "f",
        "z",
        "b",
        "x",
    ]
    other.db.close()


def test_confirmation(ledger, tmp_path):
    """Only a fresh cohort and explicitly accepted recommendation can advance."""
    dev = pair(tmp_path)
    study = register(ledger, dev)
    ledger.ingest(dev)
    check = pair(tmp_path / "sealed", scope="confirmation")
    path = check / "plan.json"
    with pytest.raises(ValueError, match="primary"):
        ledger.lock(study, "AB", "second", path)
    target = ledger.lock(study, "AB", "first", path)
    with pytest.raises(ValueError, match="unknown"):
        ledger.show(target)
    with pytest.raises(ValueError, match="already used"):
        ledger.lock(study, "AB", "first", path)
    assert ledger.confirm(check)["outcome"] == "recommend"
    assert ledger.current()[1] == "base"
    assert ledger.accept(0, "AB") == ("demo", "AB", 1)
    with pytest.raises(ValueError, match="no completed"):
        ledger.explain(study, "AB", gate="replay")
    assert ledger.explain(study, "AB", revision=0, gate="replay")["witnesses"] == {}
    with pytest.raises(ValueError, match="stale"):
        ledger.ingest(dev)
    with pytest.raises(ValueError, match="stale"):
        ledger.accept(0, "AB")


@pytest.mark.parametrize("tamper", [True, False])
def test_consumed(ledger, tmp_path, tamper):
    """A failed read and a different gain both consume the look."""
    dev = pair(tmp_path)
    study = register(ledger, dev)
    ledger.ingest(dev)
    check = pair(tmp_path / "sealed", scope="confirmation", effects=(0, 1))
    ledger.lock(study, "AB", "first", check / "plan.json")
    if tamper:
        (check / "evidence.json").write_bytes(b"{}")
        with pytest.raises(ValueError, match="digest"):
            ledger.confirm(check)
    else:
        assert ledger.confirm(check)["outcome"] == "hold"
    with pytest.raises(ValueError, match="unused"):
        ledger.confirm(check)
    with pytest.raises(ValueError, match="unconfirmed"):
        ledger.accept(0, "AB")


def test_cli(tmp_path, capsys):
    """Run the worker loop through the command line."""
    path = pair(tmp_path)

    def run(*args):
        main(["--db", str(tmp_path / "ledger.sqlite"), *map(str, args)])
        return json.loads(capsys.readouterr().out)

    study = run("register", path / "plan.json", "base")
    proposals = tmp_path / "queue"
    proposals.write_text('[{"source":"explore","arm":"AB"}]', encoding="utf8")
    token = run("ask", study, proposals)["token"]
    assert run("import", path, "--token", token)[0]["decision"] == "nominate"
    assert run("show", study)["nominations"] == ["AB"]
    with pytest.raises(SystemExit):
        run("show", "missing")


def test_controls(ledger, tmp_path):
    """Require both direct comparisons, including a dominated parent."""
    first = pair(tmp_path, "A", (4, -1))
    study = register(ledger, first)
    ledger.ingest(first)
    queue = [{"arm": "AB", "source": "combine", "parents": ["A", "B"]}]
    assert ledger.ask(study, queue) is None
    ledger.ingest(pair(tmp_path, "B", (-1, 0)))
    assert ledger.ask(study, queue)["proposal"] == queue[0]
    assert [r["state"] for r in ledger.history(study)] == [
        "blocked",
        "blocked",
        "active",
    ]


@pytest.mark.parametrize(
    "second,decision",
    [(1, "nominate"), (0, "retain"), (None, "incomplete"), (-1, "blocked")],
)
def test_joint_targets(ledger, tmp_path, second, decision):
    """Each target needs its own gain."""
    path = pair(
        tmp_path,
        effects=(1, second),
        targets={"first": "development", "second": "development"},
    )
    study = register(ledger, path)
    assert ledger.ingest(path)["decision"] == decision
    view = ledger.show(study)
    expected = [] if second == 1 else [("development", "second")]
    assert view["arms"]["AB"]["unmet_targets"] == expected
    assert view["nominations"] == (["AB"] if second == 1 else [])


def test_target_tradeoff(ledger, tmp_path):
    """A required gain cannot replace a target gain or excuse a loss."""
    a = pair(tmp_path, "A", (1, -1), targets={"first": "development"})
    b = pair(tmp_path, "B", (0, 1), targets={"first": "development"})
    study = register(ledger, a)
    assert ledger.ingest(a)["decision"] == "blocked"
    assert ledger.ingest(b)["decision"] == "retain"
    view = ledger.show(study)
    assert view["frontier"] == ["A", "B"]
    assert view["conflicts"][0]["gain"] == ("development", "first")
    assert view["conflicts"][0]["common"] == [("development", "second")]


def test_target_lock(ledger, tmp_path):
    """Keep target identities across cohorts and select a primary among them."""
    dev = pair(tmp_path, effects=(1, 1), targets={"first": "development"})
    study = register(ledger, dev)
    ledger.ingest(dev)
    check = pair(
        tmp_path / "sealed",
        scope="confirmation",
        targets={"first": "development"},
    )
    for group, targets in [
        ("other", ("first",)),
        ("development", ()),
        ("development", ("second",)),
    ]:
        changed = pair(
            tmp_path / group / str(len(targets)),
            scope="confirmation",
            targets=dict.fromkeys(targets, group),
        )
        with pytest.raises(ValueError):
            ledger.lock(study, "AB", "first", changed / "plan.json")
    with pytest.raises(ValueError, match="primary"):
        ledger.lock(study, "AB", "second", check / "plan.json")
    ledger.lock(study, "AB", "first", check / "plan.json")
    assert ledger.confirm(check)["outcome"] == "recommend"


def test_same_metric_across_references(ledger, tmp_path):
    """A neutral second reference prevents confirmation of a primary gain."""
    plan = {
        "project": "comparison",
        "protocol": {"version": 1},
        "budget": 1,
        "coordinates": [
            {"group": group, "key": "quality", "role": "target"}
            for group in ("incumbent", "redraw")
        ],
        "gates": [],
    }
    for scope, gain in (("development", 1), ("confirmation", 0)):
        rows = [
            {**metric, "delta": delta, "verdict": "gain" if delta else "neutral"}
            for metric, delta in zip(plan["coordinates"], (1, gain), strict=True)
        ]
        bundle(
            tmp_path / scope,
            {**plan, "scope": scope, "units": [scope]},
            "base",
            "candidate",
            rows,
            [],
            {"scores": [1, gain]},
        )
    dev = tmp_path / "development"
    study = register(ledger, dev)
    ledger.ingest(dev)
    check = tmp_path / "confirmation"
    ledger.lock(study, "candidate", "quality", check / "plan.json")
    assert ledger.confirm(check)["outcome"] == "hold"


def archive(path, pointer="/cases/a~1b~0c/0"):
    """A smaller output with a failed replay check."""
    metric = {"group": "a/b~c", "key": "size", "role": "required"}
    plan = {
        "project": "example",
        "scope": "development",
        "protocol": {"version": 1},
        "units": ["player"],
        "coordinates": [metric],
        "gates": ["replay"],
        "budget": 1,
    }
    return bundle(
        path,
        plan,
        "base",
        "trial",
        [{**metric, "verdict": "gain", "delta": 2, "witnesses": [pointer]}],
        [{"key": "replay", "verdict": "fail", "witnesses": ["/before", "/after"]}],
        {
            "cases": {"a/b~c": [0, "unrelated"]},
            "before": {"status": "ok"},
            "after": {"status": "trap", "pc": 123},
        },
    )


def test_explain(ledger, tmp_path, capsys):
    """A quarantined arm remains diagnosable after its source files are gone."""
    archive(tmp_path)
    study = register(ledger, tmp_path)
    assert ledger.ingest(tmp_path)["decision"] == "quarantine"
    (tmp_path / "evidence.json").unlink()
    with pytest.raises(ValueError, match="unknown verdict"):
        ledger.explain(study, "trial", gate="missing")
    with pytest.raises(ValueError, match="select one"):
        ledger.explain(study, "trial")
    result = ledger.explain(study, "trial", coordinate=("a/b~c", "size"))
    assert result["witnesses"] == {"/cases/a~1b~0c/0": 0}
    assert result["row"]["delta"] == 2
    main(
        [
            "--db",
            str(tmp_path / "test.sqlite"),
            "explain",
            study,
            "trial",
            "--gate",
            "replay",
            "--revision",
            "0",
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert result["witnesses"] == {
        "/before": {"status": "ok"},
        "/after": {"status": "trap", "pc": 123},
    }
    assert "unrelated" not in json.dumps(result)
    assert ledger.spent(study) == 1


@pytest.mark.parametrize(
    "pointer", ["", "/cases/~2", "https://example.org", "/missing", "/cases/a~1b~0c/-"]
)
def test_pointer(tmp_path, pointer):
    """Only resolvable pointers to proper subtrees are accepted."""
    with pytest.raises((ValueError, ValidationError)):
        archive(tmp_path, pointer)
    assert not (tmp_path / "comparison.json").exists()


def test_witness_import(ledger, tmp_path):
    """Validate worker-supplied links and check the evidence digest again on read."""
    report = archive(tmp_path)
    study = register(ledger, tmp_path)
    path = tmp_path / "comparison.json"
    raw = path.read_bytes()
    report["gates"][0]["witnesses"] = ["/absent"]
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(ValueError, match="unresolved"):
        ledger.ingest(tmp_path)
    assert ledger.spent(study) == 0
    path.write_bytes(raw)
    ledger.ingest(tmp_path)
    ledger.db.execute("UPDATE attempts SET evidence=?", (b"{}",))
    with pytest.raises(ValueError, match="digest"):
        ledger.explain(study, "trial", gate="replay")


def test_scope_before_read(ledger, tmp_path):
    """A development import must never open a locked result."""
    path = pair(tmp_path)
    study = register(ledger, path)
    ledger.ingest(path)
    sealed = pair(tmp_path / "private", scope="confirmation")
    ledger.lock(study, "AB", "first", sealed / "plan.json")
    report = sealed / "comparison.json"
    original = report.read_bytes()
    report.unlink()
    with pytest.raises(ValueError, match="unknown development"):
        ledger.ingest(sealed)
    report.write_bytes(original)
    assert ledger.confirm(sealed)["outcome"] == "recommend"


def test_protocol_types(ledger, tmp_path):
    """Boolean flags cannot substitute for integer protocol settings."""
    path = pair(tmp_path)
    with pytest.raises(ValueError, match="baseline"):
        ledger.register(path / "plan.json", " ")
    study = register(ledger, path)
    ledger.ingest(path)
    sealed = pair(tmp_path / "private", scope="confirmation") / "plan.json"
    plan = json.loads(sealed.read_bytes())
    plan["protocol"]["version"] = True
    sealed.write_text(json.dumps(plan), encoding="utf8")
    with pytest.raises(ValueError, match="changed protocol"):
        ledger.lock(study, "AB", "first", sealed)


@pytest.mark.parametrize("parents", ["AB", ["A", "B", "A"], ["A", "A"], ["A", 1]])
def test_parent_identity(ledger, tmp_path, parents):
    """Malformed parent declarations cannot reserve work."""
    first = pair(tmp_path, "A")
    study = register(ledger, first)
    ledger.ingest(first)
    ledger.ingest(pair(tmp_path, "B"))
    with pytest.raises(ValueError, match="two distinct"):
        ledger.ask(study, [{"source": "combine", "arm": "AB", "parents": parents}])
    assert ledger.spent(study) == 2


@pytest.mark.parametrize(
    "bad", [b'"candidate":"other",', b'"extra":NaN,', b'"extra":1e999,']
)
def test_ambiguous_report(ledger, tmp_path, bad):
    """Reject duplicate fields and nonfinite values before accepting a worker report."""
    path = pair(tmp_path)
    study = register(ledger, path)
    file = path / "comparison.json"
    file.write_bytes(b"{" + bad + file.read_bytes()[1:])
    with pytest.raises(ValueError, match="JSON"):
        ledger.ingest(path)
    assert ledger.spent(study) == 0


def test_private_validation_error(ledger, tmp_path, capsys):
    """A schema error must not print a sealed instance on stderr."""
    path = pair(tmp_path)
    study = register(ledger, path)
    ledger.ingest(path)
    sealed = pair(tmp_path / "private", scope="confirmation")
    ledger.lock(study, "AB", "first", sealed / "plan.json")
    report = sealed / "comparison.json"
    data = json.loads(report.read_bytes())
    data["coordinates"][0]["verdict"] = "private-result"
    report.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(SystemExit):
        main(["--db", str(tmp_path / "test.sqlite"), "confirm", str(sealed)])
    error = capsys.readouterr().err
    assert "invalid sealed" in error
    assert "private-result" not in error
    with pytest.raises(ValueError, match="no unused"):
        ledger.confirm(sealed)
