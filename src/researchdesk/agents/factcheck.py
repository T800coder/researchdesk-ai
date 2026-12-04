"""Gate 3, the narrative fact-check (DESIGN.md 9.4). Deterministic: no LLM.

For every sentence of the thesis:
  1. Every cited ID must exist in the ledger.
  2. Every number in the sentence must match a NUMERIC entry the sentence cites.

A number matches an entry when, in the entry's display convention (ratios as percent),
  |text - value| / |value| <= 1%,  or  text equals the value rounded to the number of
  decimals the text shows (so "0.9" matches a beta of 0.88 shown to one decimal).

A sign written in the text (+12%, -31%) must match the entry's sign; without a written
sign the sign is carried by words ("a drawdown of 51%") and magnitudes are compared.

Numbers written as words (two to twenty, and tens) are checked like digits.

Not treated as claims: dates (2026-03-31), years (FY2026, 2025-26), counts of a period
("5-year", "12 months", "30 days", "year 1"), scale adjectives ("nine-point scale"),
alphanumeric hyphenated identifiers ("H-1B", "COVID-19", "Tier-1"), a confidence level
before VaR ("95% VaR"), and evidence IDs wherever they appear. Unicode hyphens, dashes and
the minus sign are read as "-".
A draft that fails is regenerated once with the failures listed; a sentence that still
fails is removed and the removal is logged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from researchdesk.agents.ledger import Entry, Ledger

TOL = 0.01

_ID = re.compile(r"\[[^\]]*\]|\b[FCVSMDN]:[A-Z0-9&]+:[^\s,;()\]]+")
_CITE_WORD = re.compile(r"\(\s*cite[^)]*\)", re.I)
_YEAR_N = re.compile(r"\byear[\s-]?\d+\b", re.I)
# Hyphens, dashes and minus signs that writers and models use for "-".
_DASHES = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
                         "\u2014": "-", "\u2212": "-", "\u00a0": " ", "\u202f": " "})
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_CONF = re.compile(r"\b9[059](?:\.\d+)?\s?%\s*(?=(?:\w+\s){0,2}(?:VaR|value at risk|confidence))",
                   re.I)
_PERIOD = re.compile(r"\b\d+(?:\.\d+)?\s*-?\s*(?:year|month|day|week|quarter)s?\b", re.I)
_YEAR = re.compile(
    r"\b(?:FY\s?)?(?:19|20)\d{2}(?:\s?-\s?\d{2,4})?\b|\bFY\s?\d{2}(?:\s?-\s?\d{2})?\b"
)
_IDENT = re.compile(
    r"\b(?:[A-Za-z]+-\d+(?![.\d])(?!\s?%|x\b)[A-Za-z][A-Za-z0-9-]*"
    r"|[A-Z][A-Za-z]*-\d+(?![.\d])(?!\s?%|x\b))\b"
)
_SCALE = re.compile(r"\b\d+\s*-?\s*points?\s+scale\b", re.I)
_NUM = re.compile(r"(?<![\w.])([-+]?)((?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)(\s?%|x\b)?")


@dataclass(frozen=True)
class Number:
    text: str
    value: float
    decimals: int
    percent: bool
    multiple: bool
    signed: bool = False


_WORDS = {w: i for i, w in enumerate((
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty"))}
_WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
               "eighty": 80, "ninety": 90, "hundred": 100})
_WORD_NUM = re.compile(
    r"\b(" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")\b"
    r"(?!(?:[\s-]*(?:year|month|day|week|quarter|fifth|half|third)s?\b"
    r"|-\s*point\b|\s+points?\s+scale\b))",
    re.I,
)


def extract_numbers(sentence: str) -> list[Number]:
    s = sentence.translate(_DASHES)
    s = _CITE_WORD.sub(" ", s)
    s = _ID.sub(" ", s)
    s = _DATE.sub(" ", s)
    s = _YEAR_N.sub(" ", s)
    s = _CONF.sub(" ", s)
    s = _PERIOD.sub(" ", s)
    s = _YEAR.sub(" ", s)
    s = _IDENT.sub(" ", s)
    s = _SCALE.sub(" ", s)
    out: list[Number] = []
    for m in _NUM.finditer(s):
        sign, digits, suffix = m.group(1), m.group(2), (m.group(3) or "").strip()
        raw = digits.replace(",", "")
        v = float(raw) * (-1 if sign == "-" else 1)
        dec = len(raw.split(".")[1]) if "." in raw else 0
        out.append(Number(m.group(0).strip(), v, dec, suffix == "%", suffix == "x",
                          bool(sign)))
    # Numbers written as words ("twelve headlines") are claims too. "one" is skipped
    # because it is mostly a pronoun ("one of the peers").
    for m in _WORD_NUM.finditer(s):
        w = m.group(1).lower()
        if w != "one":
            out.append(Number(m.group(0), float(_WORDS[w]), 0, False, False))
    return out


def candidates(e: Entry) -> list[float]:
    """Values a sentence may legitimately show for an entry."""
    if e.value is None:
        return []
    v = e.value
    if e.unit == "ratio":
        return [v * 100, v]
    return [v]


def matches(n: Number, e: Entry) -> bool:
    for c in candidates(e):
        if c == 0:
            if n.value == 0:
                return True
            continue
        # A sign written in the text must match; otherwise the sign is carried by words
        # ("a drawdown of 51%", "a discount of 31%") and magnitudes are compared.
        a, b = (n.value, c) if n.signed else (abs(n.value), abs(c))
        if abs(a - b) / abs(b) <= TOL:
            return True
        if round(b, n.decimals) == round(a, n.decimals):
            return True
    return False


@dataclass
class SentenceCheck:
    text: str
    cites: list[str]
    ok: bool
    problems: list[str] = field(default_factory=list)


@dataclass
class CheckResult:
    sentences: list[SentenceCheck]

    @property
    def passed(self) -> bool:
        return all(s.ok for s in self.sentences)

    @property
    def failures(self) -> list[SentenceCheck]:
        return [s for s in self.sentences if not s.ok]

    def numbers_checked(self) -> int:
        return sum(len(extract_numbers(s.text)) for s in self.sentences)


def check_sentence(text: str, cites: list[str], ledger: Ledger) -> SentenceCheck:
    problems: list[str] = []
    for c in cites:
        if c not in ledger.entries:
            problems.append(f"unknown evidence ID {c}")
    cited = [ledger.entries[c] for c in cites if c in ledger.entries]
    for n in extract_numbers(text):
        if not any(matches(n, e) for e in cited):
            problems.append(f"number {n.text} matches no cited entry")
    return SentenceCheck(text, cites, not problems, problems)


def check(sentences: list[tuple[str, list[str]]], ledger: Ledger) -> CheckResult:
    return CheckResult([check_sentence(t, c, ledger) for t, c in sentences])


def feedback(result: CheckResult) -> str:
    """Failure list sent back to the writer for the single regeneration."""
    return "\n".join(f"- \"{s.text}\": {'; '.join(s.problems)}" for s in result.failures)
