"""Opt-in local evidence for ambiguous numeric identifiers."""

from dataclasses import dataclass

from .features import CUES, candidates, options


@dataclass(frozen=True)
class Prediction:
    start: int
    end: int
    kind: str
    score: float
    reasons: tuple[str, ...]


FEATURES = (
    "near",
    "column",
    "above",
    "checksum",
    "competing",
    "ambiguous",
    "identity",
    "date",
    "noisy",
    "grouped",
    "low_confidence",
)


def features(c, kind, omit=""):
    near = c.local if omit != "words" else frozenset()
    header = c.header if omit != "words" else frozenset()
    above = c.above if omit != "geometry" else frozenset()
    relevant = (near | header | above).intersection(options(c))
    return (
        kind in near,
        kind in header,
        kind in above,
        kind in c.checks and omit != "checksum",
        c.competing,
        len(relevant) > 1,
        c.identity,
        c.dated,
        c.noisy,
        len(c.groups) > 1,
        c.low_confidence,
    )


def predict(c, model=None, omit=""):
    if c.linked and model is None and not omit and not c.competing:
        kind, margin = c.linked
        if kind in options(c):
            return Prediction(c.start, c.end, kind, margin, ("paragraph",))
    if c.learned and model is None and not omit and not c.competing:
        kind, margin = c.learned
        if kind in options(c):
            return Prediction(c.start, c.end, kind, margin, ("lexical",))
    decisions = []
    for kind in options(c):
        x = features(c, kind, omit)
        # No new classification on shape alone or on conflicting evidence.
        if not any(x[:3]) or x[4] or x[5]:
            continue
        if model is not None:
            score = model.score(x)
            if score < model.thresholds[kind]:
                continue
        else:
            score = 3 * sum(x[:3]) + 2 * x[3] + x[6] + x[7] - x[8] - x[10]
            if score < 2:
                continue
        reasons = tuple(key for key, active in zip(FEATURES, x) if active)
        decisions.append(Prediction(c.start, c.end, kind, score, reasons))
    return decisions[0] if len(decisions) == 1 else None


def analyze(text, regions=(), ocr=False, model=None, omit=""):
    for c in candidates(text, regions, ocr):
        p = predict(c, model, omit)
        if p:
            yield p


def additions(text, existing, regions=(), ocr=False, model=None, omit=""):
    """Keep confirmed types but cover partial matches through the last digit."""
    for p in analyze(text, regions, ocr, model, omit):
        if not any(
            h.kind in CUES
            and h.start <= p.start
            and p.end <= h.end
            and not (
                h.kind == "BANK_CARD"
                and p.kind == "OMS"
                and (h.start, h.end) == (p.start, p.end)
            )
            for h in existing
        ):
            yield p
