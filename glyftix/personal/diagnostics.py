"""Bounded, closed vocabulary for incident explanations, never the source text."""

from collections import Counter

from .policy import require

CHANNELS = {"message", "table", "image", "document", "gateway", "restore"}
SOURCES = {
    "rules",
    "context_engine",
    "ner",
    "context",
    "grid",
    "uncertain",
    "regex",
    "dictionary",
    "fingerprint",
    "restore",
}
BASIS = {
    "paragraph",
    "near",
    "column",
    "above",
    "checksum",
    "identity",
    "date",
    "noisy",
    "grouped",
    "low_confidence",
    "lexical",
    "insurance",
    "name",
}
MAX_GROUPS = 16


def build(channel, result, kinds):
    groups = Counter()
    for hit, kind in zip(result["findings"], kinds, strict=True):
        source = "restore" if channel == "restore" else hit.get("source", "rules")
        basis = tuple(sorted(set(hit.get("basis", ())) & BASIS))
        groups[kind, source, basis] += 1
    # Images may include multiple OCR passes with different scores.
    return {
        "channel": channel,
        "score": None if channel in ("restore", "image") else result.get("score"),
        "groups": [
            [kind, source, list(basis), n]
            for (kind, source, basis), n in groups.most_common(MAX_GROUPS)
        ],
    }


def validate(details, event):
    require(type(details) is dict and details.keys() == {"channel", "score", "groups"})
    channel, score, groups = details["channel"], details["score"], details["groups"]
    require(type(channel) is str and channel in CHANNELS)
    require((channel == "restore") == (event["action"] == "RESTORE"))
    require(score is None or type(score) is int and 0 <= score <= 100)
    require(type(groups) is list and 1 <= len(groups) <= MAX_GROUPS)
    total = 0
    for group in groups:
        require(type(group) is list and len(group) == 4)
        kind, source, basis, n = group
        require(type(kind) is str and kind in event["categories"].split(","))
        require(type(source) is str and source in SOURCES)
        require((source == "restore") == (channel == "restore"))
        require(
            type(basis) is list
            and len(basis) <= len(BASIS)
            and all(type(b) is str and b in BASIS for b in basis)
        )
        require(basis == sorted(set(basis)))
        require(type(n) is int and n > 0)
        total += n
    require(
        total == event["hits"] or len(groups) == MAX_GROUPS and total < event["hits"]
    )


def confidence(source, basis):
    """Strength of evidence, not a probability or policy risk score."""
    if source == "restore":
        return None
    if source == "uncertain" or {"noisy", "low_confidence"}.intersection(basis):
        return "low"
    if source in {"ner", "context"} or {"paragraph", "lexical", "name"}.intersection(
        basis
    ):
        return "medium"
    if source == "context_engine" and not {
        "checksum",
        "insurance",
        "column",
        "above",
    }.intersection(basis):
        return "medium"
    return "high"
