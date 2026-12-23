"""Case-directed development proposals, independent of promotion policy."""

from collections import Counter
from fractions import Fraction


def _name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected nonempty identifier")
    return value


def _cases(cases):
    groups, passed = {}, set()
    for key, group, ok in cases:
        if _name(key) in groups or not isinstance(ok, bool):
            raise ValueError("duplicate case or non-boolean result")
        groups[key] = _name(group)
        if ok:
            passed.add(key)
    if not groups:
        raise ValueError("empty population")
    return groups, passed


class Repairs:
    """Pair cases, record intervention history and rank untried repairs."""

    def __init__(self, baseline, cases):
        self.baseline = _name(baseline)
        self.groups, passed = _cases(cases)
        self.passed = {baseline: passed}
        self.history = {}
        self.attempts = Counter()
        self.successes = Counter()

    def changes(self, parent, arm):
        """Return case gains and losses against any measured peer."""
        before, after = self.passed[parent], self.passed[arm]
        return {"gained": sorted(after - before), "lost": sorted(before - after)}

    def _proposal(self, arm, parent, action, keys):
        targets = set(keys)
        if not targets or not targets.issubset(
            self.passed[self.baseline] - self.passed[parent]
        ):
            raise ValueError("targets must be parent regressions")
        preserve = self.passed[parent] - self.passed[self.baseline]
        return {
            "arm": _name(arm),
            "source": "repair",
            "parent": parent,
            "intervention": _name(action),
            "targets": sorted(targets),
            "preserve": sorted(preserve),
        }

    def observe(self, proposal, cases):
        """Credit recovery of declared losses only if parent successes survive."""
        arm = _name(proposal["arm"])
        groups, passed = _cases(cases)
        if groups != self.groups or arm in self.passed:
            raise ValueError("unpaired population or repeated arm")
        parent = self.baseline
        entry = {}
        if proposal.get("source") == "repair":
            parent = proposal["parent"]
            action = proposal["intervention"]
            targets = set(proposal["targets"])
            expected = self._proposal(arm, parent, action, targets)
            if expected["preserve"] != proposal["preserve"]:
                raise ValueError("incorrect preservation objective")
            restored = targets & passed
            progress = bool(restored) and self.passed[parent].issubset(passed)
            self.attempts[action] += 1
            self.successes[action] += int(progress)
            entry.update(
                intervention=action,
                restored=sorted(restored),
                unresolved=sorted(targets - passed),
                sacrificed=sorted(set(expected["preserve"]) - passed),
                progress=progress,
            )
        self.passed[arm] = passed
        entry.update(
            parent=parent,
            changes=self.changes(parent, arm),
            baseline=self.changes(self.baseline, arm),
        )
        self.history[arm] = entry
        return entry

    def plan(self, options, remaining):
        """Prefer replicated progress and coverage of distinct target clusters."""
        if (
            not isinstance(remaining, int)
            or isinstance(remaining, bool)
            or remaining < 0
        ):
            raise ValueError("invalid remaining budget")
        unresolved = {
            arm: self.changes(self.baseline, arm)["lost"] for arm in self.history
        }
        if not remaining:
            return {"stop": "budget", "unresolved": unresolved}
        choices = {}
        for arm, parent, action, keys in options:
            if arm in self.passed:
                continue
            if arm in choices:
                raise ValueError("ambiguous proposal")
            choices[arm] = self._proposal(arm, parent, action, keys)
        if not choices:
            return {"stop": "exhausted", "unresolved": unresolved}

        def rank(item):
            action = item["intervention"]
            rate = Fraction(self.successes[action] + 1, self.attempts[action] + 2)
            clusters = {self.groups[key] for key in item["targets"]}
            return (-rate, -len(clusters), -len(item["preserve"]), item["arm"])

        return {"proposal": min(choices.values(), key=rank)}


def replay(book, baseline, proposal, populations):
    """Verify a projected reference and restore one completed observation."""
    before, after = populations
    if book is None:
        book = Repairs(baseline, before)
    elif _cases(before) != (book.groups, book.passed[baseline]):
        raise ValueError("changed repair reference")
    book.observe(proposal, after)
    return book
