# Compare invisisolver policies

Install Stoneburner, build [invisisolver](https://github.com/anarkiwi/invisisolver) in release mode and run its `tests/fixtures.sh`. Run this example from the solver root with a fresh `target/paired` directory on local storage.

```bash
python - <<'PY'
import json
import subprocess
from pathlib import Path

from stoneburner import exact_bundle
from stoneburner.contract import digest, encode
from stoneburner.ledger import Ledger

out = Path("target/paired")
out.mkdir()
solver = Path("target/release/invisisolver")
build = digest(solver.read_bytes())
suite = out / "suite.json"
suite.write_bytes(Path("tests/study.json").read_bytes())
cases = json.loads(suite.read_bytes())
stories = {c["name"]: digest(Path(c["story"]).read_bytes()) for c in cases}
plan = {
    "project": "invisisolver",
    "scope": "development",
    "budget": 2,
    "protocol": {
        "evaluator": build,
        "adapter": "verified-length-or-depth-plus-one/v1",
        "stoneburner_exact_v1": {"cost": "min", "executed": "min"},
    },
    "units": sorted(set(stories.values())),
    "cases": cases,
    "stories": stories,
    "coordinates": [
        {"group": name, "key": key, "role": role}
        for name in stories
        for key, role in [("cost", "required"), ("executed", "diagnostic")]
    ],
    "gates": ["replay"],
}
manifest = out / "plan.json"
manifest.write_bytes(encode(plan))
ledger = Ledger(out / "study.sqlite")
policies = ["edges", "globals"]
arms = [f"{build}/{policy}" for policy in policies]
study = ledger.register(manifest, arms[0])

report = json.loads(subprocess.check_output([solver, "--study", suite, *policies]))
measurements = {}
for case, row in zip(cases, report["cases"], strict=True):
    name = case["name"]
    if case != row["case"] or name in measurements:
        raise ValueError(name)
    values = {"cost": [], "executed": []}
    for side, policy in zip(["leader", "candidate"], policies, strict=True):
        arm = row[side]
        if (arm["story_sha256"], arm["seed"], arm["policy"]) != (
            stories[name],
            case["seed"],
            policy,
        ):
            raise ValueError(name)
        length = arm["verified_length"]
        if length is None:
            if arm["stop"] not in {"budget", "depth", "frontier"} or arm["results"]:
                raise ValueError(name)
            length = case["depth"] + 1
        elif arm["stop"] != "goal" or not 1 <= length <= case["depth"]:
            raise ValueError(name)
        if not 1 <= arm["turns"] <= arm["executed"] <= case["budget"]:
            raise ValueError(name)
        values["cost"].append(length)
        values["executed"].append(arm["executed"])
    measurements[name] = values

pair = out / "globals"
gates = [{"key": "replay", "verdict": "pass"}]
exact_bundle(pair, plan, *arms, measurements, gates, report)
ledger.ingest(pair)
print(json.dumps(ledger.show(study), indent=2))
ledger.db.close()
PY
```

The solver replays every hit before returning success. A failed process aborts the example. A bounded miss costs one more than the longest allowed solution, so recovering a solution always improves that case. Executed probes include speculative work and remain diagnostic. The plan budget counts arm attempts. Each case has its own probe budget.

Expect gains on switches and clock and a tie on signal. The same story under another seed still shares a sampling unit. Recompiling a story can change its digest without creating independent evidence. Use genuinely fresh puzzles for confirmation and keep the evaluator build fixed.
