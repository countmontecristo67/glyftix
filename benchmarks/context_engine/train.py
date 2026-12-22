"""Fit an offline binary ranker per (candidate, possible class) pair.
Only the benchmark needs NumPy. Weights never enter an active policy.
"""

from dataclasses import dataclass
from math import exp

import numpy as np

from glyftix.context_engine import FEATURES, candidates, features, options

from .corpus import TYPES, cases


@dataclass
class Ranker:
    weights: tuple
    thresholds: dict

    def score(self, x):
        z = sum(v * w for v, w in zip((1, *x), self.weights, strict=True))
        return 1 / (1 + exp(-z))


def samples(split):
    for case in cases(split):
        for c in candidates(case.text, case.regions, case.source == "ocr"):
            for k in options(c):
                yield (
                    k,
                    features(c, k),
                    (c.start, c.end, k) == (case.start, case.end, case.kind),
                )


def train():
    rows = list(samples("train"))
    x = np.array([[1, *v] for _, v, _ in rows], dtype=float)
    y = np.array([int(y) for _, _, y in rows])
    w = np.zeros(1 + len(FEATURES))
    for _ in range(500):
        gradient = x.T @ (1 / (1 + np.exp(-x @ w)) - y) / len(y)
        gradient[1:] += 0.003 * w[1:]
        w -= 0.6 * gradient
    ranker = Ranker(tuple(map(float, w)), {})
    dev = list(samples("dev"))
    for kind in TYPES:
        scored = [(ranker.score(x), gold) for k, x, gold in dev if k == kind]
        # Maximize recall with no extra false positives on validation.
        ranker.thresholds[kind] = max(
            0.5, max((s for s, g in scored if not g), default=0) + 1e-6
        )
    return ranker
