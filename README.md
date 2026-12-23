# Stoneburner

#### Keep agents on task improving algorithms across sessions while reconciling contradictory improvement metrics.

Coordinate paired algorithm experiments with a local SQLite ledger. Keep blocked candidates available for exploration, schedule follow-ups and require independent confirmation before advancing an incumbent.

Install on Linux with Python 3.12+ and SQLite with JSON support.

```sh
python -m pip install pystoneburner
stoneburner --help
```

For a source checkout, use `python -m pip install .`. The Python import and CLI are both `stoneburner`.

- [Run a study and integrate a native evaluator](https://github.com/anarkiwi/stoneburner/blob/main/docs/usage.md)
- [Deterministic integer measurements with invisisolver](https://github.com/anarkiwi/stoneburner/blob/main/docs/invisisolver.md)
- [Campaigns, repair replay and multi-arm evaluation](docs/campaigns.md)
- [Design and optional search methods](https://github.com/anarkiwi/stoneburner/blob/main/docs/design.md)
- [Plan](https://github.com/anarkiwi/stoneburner/blob/main/stoneburner/plan.schema.json) and [comparison](https://github.com/anarkiwi/stoneburner/blob/main/docs/comparison.schema.json) schemas

Run tests with `python -m pip install -r requirements-dev.txt` and `pytest -n auto --dist=worksteal --cov=stoneburner --cov-fail-under=86`.
