"""Bind a native comparison to its exact plan and evidence."""

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from .exact import effects


def encode(value):
    """Stable JSON bytes for files and content identifiers."""
    return json.dumps(
        value, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def digest(data):
    """Identify exact bytes."""
    return hashlib.sha256(data).hexdigest()


def bundle(
    directory,
    plan,
    baseline,
    candidate,
    coordinates,
    gates,
    evidence,
    status="complete",
):
    """Write a comparison directory without overwriting previous evidence."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    manifest, raw = encode(plan), encode(evidence)
    comparison = {
        "study": digest(manifest),
        "baseline": baseline,
        "candidate": candidate,
        "scope": plan["scope"],
        "coordinates": coordinates,
        "gates": gates,
        "status": status,
        "evidence": "urn:sha256:" + digest(raw),
    }
    validate(plan, comparison)
    for name, data in (
        ("plan", manifest),
        ("evidence", raw),
        ("comparison", encode(comparison)),
    ):
        with (root / f"{name}.json").open("xb") as stream:
            stream.write(data)
    return comparison


def validator(name):
    """Compile a packaged contract."""
    schema = json.loads(Path(__file__).with_name(name + ".schema.json").read_bytes())
    return Draft202012Validator(schema, format_checker=FormatChecker())


PLAN = validator("plan")
REPORT = validator("comparison")


def keyed(rows):
    """Check coordinate identities before indexing."""
    index = {(row["group"], row["key"]): row["role"] for row in rows}
    if len(index) != len(rows):
        raise ValueError("duplicate coordinate")
    return index


def validate(plan, report):
    """Enforce semantic identities beyond structural validation."""
    PLAN.validate(plan)
    REPORT.validate(report)
    if plan["scope"] != report["scope"] or report["baseline"] == report["candidate"]:
        raise ValueError("scope mismatch or identical arms")
    expected = keyed(plan["coordinates"])
    actual = keyed(report["coordinates"])
    gates = [item["key"] for item in report["gates"]]
    if len(set(gates)) != len(gates):
        raise ValueError("duplicate gate")
    if report["status"] == "complete" and (
        expected != actual or sorted(plan["gates"]) != sorted(gates)
    ):
        raise ValueError("comparison does not match planned coordinates and gates")


def exact_bundle(directory, plan, baseline, candidate, measurements, gates, evidence):
    """Export integer pairs and native evidence under a frozen exact protocol."""
    rows, _ = effects(plan, measurements)
    return bundle(
        directory,
        plan,
        baseline,
        candidate,
        rows,
        gates,
        {"measurements": measurements, "native": evidence},
    )
