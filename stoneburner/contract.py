"""Bind a native comparison to its exact plan and evidence."""

import hashlib
import json
import math
from pathlib import Path

from jsonpointer import EndOfList, JsonPointerException, resolve_pointer
from jsonschema import Draft202012Validator, FormatChecker

from .exact import REAL, effects


def encode(value):
    """Stable JSON bytes for files and content identifiers."""
    return json.dumps(
        value, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def decode(raw):
    """Reject ambiguous objects and non-finite values at the file boundary."""

    def unique(pairs):
        mapping = dict(pairs)
        if len(mapping) != len(pairs):
            raise ValueError("duplicate JSON key")
        return mapping

    def finite(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return value

    return json.loads(
        raw, object_pairs_hook=unique, parse_float=finite, parse_constant=finite
    )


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
    validate_evidence(comparison, raw)
    for name, data in (
        ("plan", manifest),
        ("evidence", raw),
        ("comparison", encode(comparison)),
    ):
        with (root / f"{name}.json").open("xb") as stream:
            stream.write(data)
    return comparison


def validator(name):
    """Use the stricter linear identity checks for arrays of verdict objects."""
    schema = json.loads(Path(__file__).with_name(name + ".schema.json").read_bytes())
    for field in ("coordinates", "gates"):
        array = schema["properties"][field]
        if array.get("items", {}).get("type") == "object":
            array.pop("uniqueItems")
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


def exact_bundle(
    directory,
    plan,
    baseline,
    candidate,
    measurements,
    gates,
    evidence,
    *,
    witnesses=None,  # pylint: disable=redefined-outer-name
):
    """Export integer pairs and native evidence under a frozen exact protocol."""
    rows, _ = effects(plan, measurements)
    if witnesses is not None:
        if witnesses.keys() - keyed(rows).keys():
            raise ValueError("unplanned witness coordinate")
        for row in rows:
            coordinate = row["group"], row["key"]
            if coordinate in witnesses:
                row["witnesses"] = witnesses[coordinate]
    return _paired(
        directory, plan, baseline, candidate, rows, measurements, gates, evidence
    )


def real_bundle(directory, plan, baseline, candidate, measurements, gates, evidence):
    """Export paired finite floats with a witness for each deterministic effect."""
    rows, _ = effects(plan, measurements, REAL)
    return _paired(
        directory, plan, baseline, candidate, rows, measurements, gates, evidence
    )


def _paired(directory, plan, baseline, candidate, rows, measurements, gates, evidence):
    return bundle(
        directory,
        plan,
        baseline,
        candidate,
        rows,
        gates,
        {"measurements": measurements, "native": evidence},
    )


def witnesses(row, evidence):
    """Resolve only the native evidence explicitly referenced by this verdict."""
    result = {}
    for path in row.get("witnesses", ()):
        try:
            value = resolve_pointer(evidence, path)
        except JsonPointerException:
            raise ValueError("unresolved evidence pointer") from None
        if isinstance(value, EndOfList):
            raise ValueError("unresolved evidence pointer")
        result[path] = value
    return result


def validate_evidence(report, raw):
    """Check referenced nodes against the exact serialized document."""
    evidence = decode(raw)
    if not isinstance(evidence, dict):
        raise ValueError("expected native evidence object")
    for rows in (report["coordinates"], report["gates"]):
        for row in rows:
            witnesses(row, evidence)
    return evidence
