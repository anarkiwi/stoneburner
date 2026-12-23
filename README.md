# Stoneburner

Coordinate paired algorithm experiments with a local SQLite ledger. Keep blocked candidates available for exploration, schedule follow-ups and require independent confirmation before advancing an incumbent.

Install on Linux with Python 3.11+ and SQLite with JSON support.

```sh
python -m pip install .
stoneburner --help
```

- [Run a study and integrate a native evaluator](docs/usage.md)
- [Deterministic integer measurements with invisisolver](docs/invisisolver.md)
- [Design and optional search methods](docs/design.md)
- [Plan](stoneburner/plan.schema.json) and [comparison](docs/comparison.schema.json) schemas

Run tests with `python -m pip install -r requirements-dev.txt` and `pytest -n auto --cov=stoneburner --cov-fail-under=86`.
