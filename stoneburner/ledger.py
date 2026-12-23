"""Transactional study storage. Each database belongs to one project."""

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from jsonschema import ValidationError
from tqdm import tqdm

from .repair import Repairs, replay

from . import campaign, protected
from .analysis import decide, explore, required, targets
from .exact import CENSORED, PAIRED, PROTOCOL, REAL, directions, effects
from .contract import (
    PLAN,
    decode,
    digest,
    encode,
    keyed,
    validate,
    validate_evidence,
    witnesses as resolve_witnesses,
)

SOURCES = ("repair", "combine", "explore", "resolve")

SCHEMA = """
CREATE TABLE IF NOT EXISTS project(id TEXT PRIMARY KEY, leader TEXT, revision INTEGER);
CREATE TABLE IF NOT EXISTS studies(id TEXT PRIMARY KEY, plan BLOB, cursor INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS exact_references(
 study TEXT, revision INTEGER, fingerprint TEXT, PRIMARY KEY(study,revision));
CREATE TABLE IF NOT EXISTS attempts(
 token TEXT PRIMARY KEY, study TEXT, revision INTEGER, arm TEXT, expires REAL,
 proposal BLOB, report BLOB, evidence BLOB, outcome BLOB);
CREATE INDEX IF NOT EXISTS history ON attempts(study, revision, arm);
CREATE UNIQUE INDEX IF NOT EXISTS accepted ON attempts(study,revision,arm)
 WHERE report IS NOT NULL AND json_extract(CAST(report AS TEXT),'$.status')='complete';
CREATE TABLE IF NOT EXISTS locks(
 revision INTEGER PRIMARY KEY, study TEXT, arm TEXT, primary_key TEXT,
 started REAL, outcome TEXT);
CREATE TABLE IF NOT EXISTS campaigns AS SELECT * FROM locks WHERE 0;
CREATE TABLE IF NOT EXISTS events(at REAL, kind TEXT, details BLOB);
"""


def read_plan(path):
    """Validate the exact bytes of a frozen manifest."""
    data = Path(path).read_bytes()
    plan = decode(data)
    PLAN.validate(plan)
    keyed(plan["coordinates"])
    if {CENSORED, PAIRED}.intersection(plan["protocol"]) and PROTOCOL not in plan[
        "protocol"
    ]:
        raise ValueError("paired conditions require exact measurements")
    if REAL in plan["protocol"] or PROTOCOL in plan["protocol"]:
        directions(plan, REAL if REAL in plan["protocol"] else PROTOCOL)
    elif protected.PROTOCOL in plan["protocol"]:
        protected.planned(plan)
    return digest(data), data, plan


def read_report(root, study, plan):
    """Verify both links before allowing a decision."""
    report = decode((root / "comparison.json").read_bytes())
    data = (root / "evidence.json").read_bytes()
    validate(plan, report)
    if report["study"] != study or report["evidence"] != "urn:sha256:" + digest(data):
        raise ValueError("study or evidence digest mismatch")
    evidence = validate_evidence(report, data)
    return report, data, verify_measurements(plan, report, evidence)


def verify_measurements(plan, report, evidence):
    """Check paired effects by identity and fingerprint their reference."""
    if report["status"] != "complete":
        return None
    real = REAL in plan["protocol"]
    if real or PROTOCOL in plan["protocol"]:
        rows, reference = effects(
            plan, evidence.get("measurements"), REAL if real else PROTOCOL
        )
        error = (
            "comparison differs from real measurements"
            if real
            else "comparison differs from exact measurements"
        )
    elif protected.PROTOCOL in plan["protocol"]:
        reference = evidence.get("before")
        rows = protected.effects(plan, reference, evidence.get("after"))
        error = "protected effects disagree with evidence"
    else:
        return None

    expected = {(r["group"], r["key"]): r for r in rows}
    for row in report["coordinates"]:
        delta = row.get("delta")
        wanted = expected[row["group"], row["key"]]
        if real and row.get("witnesses") != wanted["witnesses"]:
            raise ValueError("expected a witness for the measured pair")
        if (
            ("delta" in row and not isinstance(delta, float if real else int))
            or row["verdict"] != wanted["verdict"]
            or delta != wanted.get("delta")
        ):
            raise ValueError(error)
    return digest(encode(reference))


def candidates(proposals, controls, used, visits, cursor):
    """Stream eligible proposals in a deterministic priority space."""
    for item in proposals:
        if not isinstance(item["arm"], str) or not item["arm"].strip():
            raise ValueError("missing proposal arm")
        idx = SOURCES.index(item["source"])
        if item["source"] == "combine":
            parents = item.get("parents")
            if (
                not isinstance(parents, list)
                or len(parents) != 2
                or not all(
                    isinstance(parent, str) and parent.strip() for parent in parents
                )
                or parents[0] == parents[1]
            ):
                raise ValueError("combination requires two distinct controls")
            if not controls.issuperset(parents):
                continue
        if item["arm"] not in used:
            yield (
                (idx - cursor) % len(SOURCES),
                visits.get(item.get("behavior"), 0),
                item["arm"],
                encode(item),
            )


@dataclass
class Session:
    """Current revision and remaining study-wide dispatch allowance."""

    revision: int
    baseline: str
    remaining: int
    used: set
    active: set
    population: Callable | None
    book: Repairs | None = None

    def observe(self, proposal, witnesses):
        """Extend repair lineage from one newly verified comparison."""
        if self.population is None:
            raise ValueError("missing population projection")
        self.book = replay(
            self.book, self.baseline, proposal, self.population(proposal, witnesses)
        )


class Ledger:
    """Serialize writers before reading budget, revision or lease state."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level="IMMEDIATE")
        self.db.executescript(SCHEMA)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def event(self, kind, **details):
        """Append a timestamped audit record."""
        self.db.execute(
            "INSERT INTO events VALUES(?,?,?)", (time.time(), kind, encode(details))
        )

    def current(self):
        """Return project identity, incumbent and generation."""
        row = self.db.execute("SELECT * FROM project").fetchone()
        if not row:
            raise ValueError("initialize the ledger first")
        return row

    def register(self, path, baseline):
        """Register development inputs before dispatch."""
        if not isinstance(baseline, str) or not baseline.strip():
            raise ValueError("missing baseline arm")
        study, data, plan = read_plan(path)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.db.execute("SELECT 1 FROM project").fetchone():
                self.db.execute(
                    "INSERT INTO project VALUES(?,?,0)", (plan["project"], baseline)
                )
            if (
                self.current()[:2] != (plan["project"], baseline)
                or plan["scope"] != "development"
            ):
                raise ValueError("wrong project, baseline or development scope")
            for (stored,) in self.db.execute("SELECT plan FROM studies"):
                other = json.loads(stored)
                if other["scope"] == "confirmation" and set(
                    other["units"]
                ).intersection(plan["units"]):
                    raise ValueError("reserved confirmation units")
            self.db.execute(
                "INSERT OR IGNORE INTO studies(id,plan) VALUES(?,?)", (study, data)
            )
        return study

    def plan(self, study):
        """Restrict proposal operations to development studies."""
        row = self.db.execute(
            "SELECT plan FROM studies WHERE id=?", (study,)
        ).fetchone()
        plan = json.loads(row[0]) if row else {}
        if plan.get("scope") != "development":
            raise ValueError("unknown development study")
        return plan

    def spent(self, study):
        """Every dispatch consumes one attempt, including expired leases."""
        return self.db.execute(
            "SELECT count(*) FROM attempts WHERE study=?", (study,)
        ).fetchone()[0]

    def reserve(self, study, proposal, ttl):
        """Allocate a unique attempt inside the caller's write transaction."""
        if ttl <= 0 or self.spent(study) >= self.plan(study)["budget"]:
            raise ValueError("invalid lease or exhausted budget")
        token = uuid4().hex
        self.db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,NULL,NULL,NULL)",
            (
                token,
                study,
                self.current()[2],
                proposal["arm"],
                time.time() + ttl,
                encode(proposal),
            ),
        )
        self.event("dispatch", token=token, study=study, proposal=proposal)
        return token

    def history(self, study):
        """List development attempts across revisions without exposing lease tokens."""
        self.plan(study)
        rows = self.db.execute(
            "SELECT revision,proposal,expires,outcome FROM attempts WHERE study=? ORDER BY rowid",
            (study,),
        )
        return [
            {
                "revision": rev,
                "proposal": json.loads(raw),
                "state": (
                    json.loads(outcome)["decision"]
                    if outcome
                    else ("active" if expires > time.time() else "expired")
                ),
            }
            for rev, raw, expires, outcome in rows
        ]

    def resume(self, study, *, gate=None, population=None):
        """Recover current controls and optionally replay verified paired populations."""
        if (gate is None) != (population is None):
            raise ValueError("supply both gate and population")
        with self.db:
            self.db.execute("BEGIN")
            _, leader, rev = self.current()
            remaining = self.plan(study)["budget"] - self.spent(study)
            state = Session(rev, leader, remaining, {leader}, set(), population)
            for item in tqdm(self.history(study), unit="attempt", desc="resume"):
                if item["revision"] != rev or item["state"] in ("expired", "invalid"):
                    continue
                proposal = item["proposal"]
                arm = proposal["arm"]
                state.used.add(arm)
                if item["state"] == "active":
                    state.active.add(arm)
                elif population is not None:
                    row = self.explain(study, arm, gate=gate, revision=rev)
                    state.observe(proposal, row["witnesses"])
            return state

    def ask(self, study, proposals, ttl=3600, *, revision=None):
        """Rotate proposal sources, balancing visits within behavior classes."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            plan = self.plan(study)
            _, leader, rev = self.current()
            if revision is not None and rev != revision:
                raise ValueError("stale proposal revision")
            controls = set()
            used = {leader}
            visits = {}
            for arm, raw, expires, status in self.db.execute(
                "SELECT arm,proposal,expires,json_extract(CAST(report AS TEXT),'$.status') "
                "FROM attempts WHERE study=? AND revision=?",
                (study, rev),
            ):
                if status == "complete":
                    controls.add(arm)
                if status == "complete" or expires > time.time():
                    used.add(arm)
                behavior = json.loads(raw).get("behavior")
                visits[behavior] = visits.get(behavior, 0) + 1
            cursor = self.db.execute(
                "SELECT cursor FROM studies WHERE id=?", (study,)
            ).fetchone()[0]
            options = candidates(proposals, controls, used, visits, cursor)
            best = min(options, default=None)
            if best is None or self.spent(study) >= plan["budget"]:
                return None
            choice = json.loads(best[-1])
            self.db.execute(
                "UPDATE studies SET cursor=? WHERE id=?",
                ((SOURCES.index(choice["source"]) + 1) % len(SOURCES), study),
            )
            return {
                "token": self.reserve(study, choice, ttl),
                "proposal": choice,
                "baseline": leader,
                "study": study,
            }

    def bind_reference(self, study, revision, fingerprint):
        """Pin deterministic baseline measurements in the import transaction."""
        self.db.execute(
            "INSERT OR IGNORE INTO exact_references VALUES(?,?,?)",
            (study, revision, fingerprint),
        )
        (stored,) = self.db.execute(
            "SELECT fingerprint FROM exact_references WHERE study=? AND revision=?",
            (study, revision),
        ).fetchone()
        if stored != fingerprint:
            raise ValueError("baseline measurements changed")

    def ingest(self, directory, token=None):
        """Import archived development evidence or finish a leased proposal."""
        root = Path(directory)
        study, _, plan = read_plan(root / "plan.json")
        self.plan(study)
        report, evidence, fingerprint = read_report(root, study, plan)
        arm = report["candidate"]
        payload = encode(report)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            _, leader, rev = self.current()
            if report["baseline"] != leader:
                raise ValueError("stale baseline")
            if fingerprint:
                self.bind_reference(study, rev, fingerprint)
            rows = self.db.execute(
                "SELECT token,expires,report,outcome FROM attempts "
                "WHERE study=? AND arm=? AND revision=? ORDER BY rowid DESC",
                (study, arm, rev),
            )
            for prior, expires, stored, outcome in rows:
                if stored == payload and token in (None, prior):
                    return json.loads(outcome)
                if stored and json.loads(stored)["status"] == "complete":
                    raise ValueError("conflicting completed attempt")
                if token is None and stored is None and expires <= time.time():
                    raise ValueError("expired lease requires new dispatch")
                if expires > time.time() and prior != token:
                    raise ValueError("active lease")
            if token is None:
                token = self.reserve(study, {"arm": arm, "source": "archive"}, 3600)
            result = {"study": study, "arm": arm, "token": token, **decide(report)}
            updated = self.db.execute(
                "UPDATE attempts SET report=?,evidence=?,outcome=?,expires=0 "
                "WHERE token=? AND study=? AND revision=? AND arm=? AND expires>? "
                "AND report IS NULL",
                (
                    payload,
                    evidence,
                    encode(result),
                    token,
                    study,
                    rev,
                    arm,
                    time.time(),
                ),
            )
            if not updated.rowcount:
                raise ValueError("expired or mismatched lease")
            self.event("decision", **result)
            return json.loads(encode(result))

    def show(self, study):
        """Expose current development comparisons only."""
        with self.db:
            self.db.execute("BEGIN")
            _, leader, rev = self.current()
            reports = self.db.execute(
                "SELECT report FROM attempts WHERE study=? AND revision=? "
                "AND report IS NOT NULL ORDER BY rowid",
                (study, rev),
            )
            archive = {}
            for raw, arm in self.db.execute(
                "SELECT proposal,arm FROM attempts WHERE study=? AND revision=? "
                "AND json_extract(CAST(report AS TEXT),'$.status')='complete' ORDER BY arm",
                (study, rev),
            ):
                behavior = json.loads(raw).get("behavior")
                if behavior is not None:
                    archive.setdefault(str(behavior), []).append(arm)
            return {
                "behaviors": archive,
                "study": study,
                "baseline": leader,
                "revision": rev,
                "spent": self.spent(study),
                "budget": self.plan(study)["budget"],
                **explore(json.loads(r) for r, in reports),
            }

    def explain(self, study, arm, *, coordinate=None, gate=None, revision=None):
        """Read a specific verdict and its witnesses from a completed development arm."""
        self.plan(study)
        if (coordinate is None) == (gate is None):
            raise ValueError("select one coordinate or gate")
        if revision is None:
            revision = self.current()[2]
        stored = self.db.execute(
            "SELECT report,evidence FROM attempts WHERE study=? AND revision=? AND arm=? "
            "AND json_extract(CAST(report AS TEXT),'$.status')='complete'",
            (study, revision, arm),
        ).fetchone()
        if stored is None:
            raise ValueError("no completed comparison for this arm and revision")
        report, raw = json.loads(stored[0]), stored[1]
        if report["evidence"] != "urn:sha256:" + digest(raw):
            raise ValueError("evidence digest mismatch")
        if gate is not None:
            rows = (r for r in report["gates"] if r["key"] == gate)
        else:
            group, key = coordinate
            rows = (
                r
                for r in report["coordinates"]
                if (r["group"], r["key"]) == (group, key)
            )
        row = next(rows, None)
        if row is None:
            raise ValueError("unknown verdict")
        return {
            "study": study,
            "revision": revision,
            "baseline": report["baseline"],
            "candidate": arm,
            "evidence": report["evidence"],
            "row": row,
            "witnesses": resolve_witnesses(row, json.loads(raw)),
        }

    def lock(self, study, arm, primary, path):
        """Freeze a single independent confirmation before any evidence read."""
        target, data, plan = read_plan(path)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            project, leader, rev = self.current()
            dev = self.plan(study)
            if project != plan["project"] or plan["scope"] != "confirmation":
                raise ValueError("wrong confirmation project or scope")
            if encode(plan["protocol"]) != encode(dev["protocol"]) or not set(
                dev["gates"]
            ) <= set(plan["gates"]):
                raise ValueError("changed protocol or missing gate")

            campaign.coverage(dev, plan)
            goals = targets(dev)
            if goals != targets(plan):
                raise ValueError("changed confirmation targets")
            if goals and primary not in {key for _, key in goals}:
                raise ValueError("primary must name a target")

            def metrics(manifest):
                return {key for _, key in required(manifest)}

            if not metrics(dev) <= metrics(plan):
                raise ValueError("missing required metric")
            for (raw,) in self.db.execute("SELECT plan FROM studies"):
                if set(json.loads(raw)["units"]).intersection(plan["units"]):
                    raise ValueError("confirmation units already used")
            row = self.db.execute(
                "SELECT outcome FROM attempts WHERE study=? AND arm=? "
                "AND revision=? AND report IS NOT NULL ORDER BY rowid DESC LIMIT 1",
                (study, arm, rev),
            ).fetchone()
            result = json.loads(row[0]) if row else {}
            if result.get("decision") != "nominate" or primary not in {
                k for _, k in result["gains"]
            }:
                raise ValueError("requires a nominated primary gain")
            look = campaign.advance(self.db, rev, dev)
            self.db.execute("INSERT INTO studies(id,plan) VALUES(?,?)", (target, data))
            self.db.execute(
                "INSERT INTO locks VALUES(?,?,?,?,NULL,NULL)",
                (rev, target, arm, primary),
            )
            self.event(
                "lock",
                look=look,
                study=target,
                development=study,
                baseline=leader,
                revision=rev,
                arm=arm,
                primary=primary,
            )
            return target

    def confirm(self, directory):
        """Consume the look before reading. Keep sealed reports outside the ledger."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            _, leader, rev = self.current()
            row = self.db.execute(
                "SELECT study,arm,primary_key FROM locks WHERE revision=? "
                "AND started IS NULL",
                (rev,),
            ).fetchone()
            if not row:
                raise ValueError("no unused confirmation lock")
            study, arm, primary = row
            self.db.execute(
                "UPDATE locks SET started=? WHERE revision=?", (time.time(), rev)
            )
            self.event("access", study=study, revision=rev)
        try:
            return self._finish(directory, study, leader, arm, primary, rev)
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            with self.db:
                self.db.execute(
                    "UPDATE locks SET outcome='failed' WHERE revision=?", (rev,)
                )
                self.event("failed", revision=rev, study=study)
            raise

    def _finish(self, directory, study, leader, arm, primary, rev):
        root = Path(directory)
        actual, _, plan = read_plan(root / "plan.json")
        if actual != study:
            raise ValueError("wrong confirmation plan")
        report, _, _ = read_report(root, study, plan)
        if (report["baseline"], report["candidate"]) != (leader, arm):
            raise ValueError("wrong confirmation arms")
        result = decide(report)
        passed = result["decision"] == "nominate" and any(
            k == primary for _, k in result["gains"]
        )
        outcome = "recommend" if passed else "hold"
        with self.db:
            self.db.execute(
                "UPDATE locks SET outcome=? WHERE revision=?", (outcome, rev)
            )
            self.event(
                "confirmation",
                revision=rev,
                report=digest(encode(report)),
                outcome=outcome,
            )
        return {"revision": rev, "arm": arm, "outcome": outcome}

    def accept(self, revision, arm):
        """Advance only the explicitly accepted, current recommendation."""
        with self.db:
            changed = self.db.execute(
                "UPDATE project SET leader=?, revision=revision+1 "
                "WHERE revision=? AND EXISTS (SELECT 1 FROM locks WHERE revision=? "
                "AND arm=? AND outcome='recommend')",
                (arm, revision, revision, arm),
            )
            if not changed.rowcount:
                raise ValueError("stale or unconfirmed recommendation")
            self.event("accept", revision=revision, arm=arm)
            return self.current()
