"""Fact-check gate evaluation (DESIGN.md 10.2): share of planted wrong numbers caught.

Method (deterministic, seed fixed):
  1. From a real evidence ledger, write one correct sentence per numeric entry, citing it,
     in the display convention the thesis uses (for example "Cost of equity is 12.1%.").
  2. Check every correct sentence: any failure is a false alarm.
  3. Plant errors: pick 50 sentences (with replacement across ledgers if needed) and
     replace the number with a wrong one. Wrong values are drawn from fixed distortions
     (x0.5, x0.8, x0.9, x0.95, x1.05, x1.1, x1.25, x2, and +/-1 percentage point for
     percentages), skipping any that would still round to the true value.
  4. Caught rate = planted sentences the gate fails / 50. Bar: 95% or more.

Only aggregate counts are reported publicly; the sentences contain ledger values.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from researchdesk.agents import factcheck as FC
from researchdesk.agents.ledger import Entry, Ledger

SEED = 20261130
N_PLANTED = 50
FACTORS = (0.5, 0.8, 0.9, 0.95, 1.05, 1.1, 1.25, 2.0)


def sentence_for(e: Entry, shown: str) -> str:
    return f"{e.label} is {shown}."


def show(e: Entry, v: float) -> str:
    """Write ``v`` (in the entry's own units) as the ledger would display it."""
    return Entry(e.id, e.label, v, e.unit, e.source).display()


def numeric(ledger: Ledger) -> list[Entry]:
    return [e for e in ledger.entries.values()
            if e.value is not None and e.value != 0 and e.unit != "text"]


@dataclass
class EvalResult:
    correct_sentences: int = 0
    false_alarms: int = 0
    planted: int = 0
    caught: int = 0
    missed_examples: list[dict[str, Any]] = field(default_factory=list)

    @property
    def caught_rate(self) -> float:
        return self.caught / self.planted if self.planted else 0.0


def wrong_value(e: Entry, rng: random.Random) -> float | None:
    """A distorted value that does not round to the true one when displayed."""
    true_shown = show(e, e.value)  # type: ignore[arg-type]
    options = [e.value * f for f in FACTORS]  # type: ignore[operator]
    if e.unit == "ratio":
        options += [e.value + 0.01, e.value - 0.01]  # type: ignore[operator]
    rng.shuffle(options)
    for v in options:
        cand = show(e, v)
        n = FC.extract_numbers(cand)
        if cand != true_shown and n and not FC.matches(n[0], e):
            return v
    return None


def evaluate(ledgers: list[Ledger], n_planted: int = N_PLANTED,
             seed: int = SEED) -> EvalResult:
    rng = random.Random(seed)
    res = EvalResult()
    pool: list[tuple[Ledger, Entry]] = []
    for L in ledgers:
        for e in numeric(L):
            s = sentence_for(e, e.display())
            ok = FC.check_sentence(s, [e.id], L).ok
            res.correct_sentences += 1
            if not ok:
                res.false_alarms += 1
            pool.append((L, e))
    if not pool:
        return res
    picks = [pool[i % len(pool)] for i in rng.sample(range(max(len(pool), n_planted)),
                                                     n_planted)]
    for L, e in picks:
        v = wrong_value(e, rng)
        if v is None:
            continue
        s = sentence_for(e, show(e, v))
        res.planted += 1
        if not FC.check_sentence(s, [e.id], L).ok:
            res.caught += 1
        elif len(res.missed_examples) < 5:
            res.missed_examples.append({"id": e.id, "true": e.display(),
                                        "planted": show(e, v)})
    return res
