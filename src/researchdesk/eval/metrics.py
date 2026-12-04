"""Classification metrics written out by hand (no scikit-learn), with bootstrap intervals."""

from __future__ import annotations

import random
from collections.abc import Sequence


def accuracy(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    if len(y_true) != len(y_pred) or not y_true:
        raise ValueError("need two non-empty sequences of equal length")
    return sum(t == p for t, p in zip(y_true, y_pred, strict=True)) / len(y_true)


def confusion(y_true: Sequence[str], y_pred: Sequence[str],
              labels: Sequence[str]) -> list[list[int]]:
    """Rows = true label, columns = predicted label, in the order of `labels`."""
    idx = {lab: i for i, lab in enumerate(labels)}
    m = [[0] * len(labels) for _ in labels]
    for t, p in zip(y_true, y_pred, strict=True):
        if p in idx:
            m[idx[t]][idx[p]] += 1
    return m


def macro_f1(y_true: Sequence[str], y_pred: Sequence[str], labels: Sequence[str]) -> float:
    """Unweighted mean of per-class F1. A class absent from both truth and prediction is
    skipped; a class with no correct predictions scores 0. Invalid predictions count as wrong."""
    scores = []
    for lab in labels:
        tp = sum(t == lab and p == lab for t, p in zip(y_true, y_pred, strict=True))
        fp = sum(t != lab and p == lab for t, p in zip(y_true, y_pred, strict=True))
        fn = sum(t == lab and p != lab for t, p in zip(y_true, y_pred, strict=True))
        if tp + fp + fn == 0:
            continue
        scores.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(scores) / len(scores) if scores else 0.0


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float:
    """Agreement beyond chance between two labellers: (po - pe) / (1 - pe)."""
    n = len(a)
    po = accuracy(a, b)
    labels = set(a) | set(b)
    pe = sum((list(a).count(lab) / n) * (list(b).count(lab) / n) for lab in labels)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def bootstrap_ci(y_true: Sequence[str], y_pred: Sequence[str], metric: str,
                 labels: Sequence[str] = (), n: int = 2000, seed: int = 0,
                 level: float = 0.95) -> tuple[float, float]:
    """Percentile bootstrap interval, resampling items with replacement."""
    rng = random.Random(seed)
    k = len(y_true)
    vals = []
    for _ in range(n):
        ix = [rng.randrange(k) for _ in range(k)]
        t = [y_true[i] for i in ix]
        p = [y_pred[i] for i in ix]
        vals.append(accuracy(t, p) if metric == "accuracy" else macro_f1(t, p, labels))
    vals.sort()
    lo = vals[int((1 - level) / 2 * n)]
    hi = vals[min(n - 1, int((1 + level) / 2 * n))]
    return lo, hi
