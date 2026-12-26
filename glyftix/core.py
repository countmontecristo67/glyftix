"""Offline detectors. Offsets always refer to the original Python string."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .detectors.email import disguised_emails
from .detectors.labels import _EMAIL, contextual, labelled
from .detectors.ner import entities
from .detectors.numeric import documents
from .detectors.people import contacts, pairs
from .detectors.structured import international, structured
from .morphology import count_predicate, full_names, is_command, name_pairs, person_span
from .normalizer import _phrase, _view


@dataclass(frozen=True, order=True)
class Finding:
    start: int
    end: int
    kind: str
    subtype: str | None = None
    source: str = "rules"


def scan(
    text: str, terms: Iterable[str] = (), *, ner: bool = False, ner_spans=(), ocr=False
) -> list[Finding]:
    """Detect email addresses, labelled credentials and configured phrases."""
    hits = {Finding(a, b, kind, subtype) for kind, a, b, subtype in contextual(text)}
    for kind, start, end in documents(text, ocr=ocr):
        hits.add(Finding(start, end, kind))
    hidden_mail = list(disguised_emails(text))
    for start, end in hidden_mail:
        hits.add(Finding(start, end, "EMAIL"))
    terms = tuple(terms)
    for latin in (False, True):
        view, offsets = _view(text, latin)

        def add(kind, a, b, subtype=None, offsets=offsets):
            start, end = offsets[a], offsets[b - 1] + 1
            if kind == "ADDRESS":
                boundary = re.search(
                    r"(?<=\d)\.[ \t]+(?=[А-ЯЁA-Z][а-яёa-z]{2,}\b)", text[start:end]
                )
                if boundary:
                    end = start + boundary.start()
            hits.add(Finding(start, end, kind, subtype))

        if not latin:
            for match in _EMAIL.finditer(view):
                if not any(
                    a <= offsets[match.start()] and offsets[match.end() - 1] < b
                    for a, b in hidden_mail
                ):
                    add("EMAIL", *match.span())
            numbers = list(international(view))
            for a, b in numbers:
                add("PHONE", a, b)
            for kind, a, b in structured(view):
                if kind != "PHONE" or not any(i <= a and b <= j for i, j in numbers):
                    add(kind, a, b)
        for kind, a, b, subtype in labelled(view, latin):
            add(kind, a, b, subtype)
        for term in terms:
            needle = _phrase(term.strip(), latin)
            if not needle:
                continue
            # Include overlapping phrases to avoid exposing a shared suffix.
            pattern = r"(?=(?<!\w)(" + needle + r")(?!\w))"
            for match in re.finditer(pattern, view):
                add("TERM", *match.span(1))
    for start, end, kind in contacts(text):
        hits = {
            h
            for h in hits
            if not (h.kind == kind and start <= h.start and h.end <= end)
        }
        hits.add(Finding(start, end, kind))
    for start, end in (*full_names(text), *pairs(text)):
        if not any(
            h.kind in {"ADDRESS", "PERSON", "EMAIL"} and h.start < end and start < h.end
            for h in hits
        ):
            hits.add(Finding(start, end, "PERSON"))
    if ner:
        # Keep offsets stable. Only the neural model sees placeholders as spaces.
        model_text = text
        if ner_spans:
            chars = list(text)
            for a, b in ner_spans:
                chars[a:b] = " " * (b - a)
            model_text = "".join(chars)
        # Keep the more specific labelled field when it covers the same entity.
        fields = [h for h in hits if h.kind in {"PERSON", "ADDRESS"}]
        first = len(text) - len(text.lstrip())
        for kind, start, end in entities(model_text):
            if (
                kind == "ORGANIZATION"
                and start == first
                and count_predicate(text[start:end], text[end : end + 64])
            ):
                continue
            if start == first and is_command(text[start:end]):
                continue
            if kind == "ORGANIZATION" and (
                re.fullmatch(r"[XХxх]{3,}", text[start:end])
                or re.fullmatch(r"[A-Z]{2,8}", text[start:end])
                and re.match(
                    r"\s+(?:означает|расшифровывается)\s+",
                    text[end : end + 40],
                    re.IGNORECASE,
                )
                or re.fullmatch(r"[A-Z]{2,8}-\d{3,12}", text[start:end])
                and re.search(
                    r"\b(?:заказ[ауе]?|заявк[еаи])\s*№?\s*$",
                    text[max(0, start - 24) : start],
                    re.IGNORECASE,
                )
            ):
                continue
            if kind == "PERSON":
                refined = person_span(text, start, end)
                if refined is None:
                    continue
                start, end = refined
            if any(
                h.start <= start
                and end <= h.end
                and (h.kind == kind or (h.kind == "ADDRESS" and kind == "LOCATION"))
                for h in fields
            ):
                continue
            hits.add(Finding(start, end, kind, source="ner"))
        for start, end in name_pairs(text):
            if not any(h.start < end and start < h.end for h in hits):
                hits.add(Finding(start, end, "PERSON"))
    return sorted(hits)


def context_findings(
    text, existing, *, regions=(), ocr=False, model=None, explanations=None
):
    """Optional second pass. Keep baseline findings available to policy."""
    from .context_engine import additions
    from .context_engine.names import contextual_names

    extra = []
    for p in additions(text, existing, regions, ocr, model):
        hit = Finding(p.start, p.end, p.kind, source="context_engine")
        extra.append(hit)
        if explanations is not None:
            explanations[hit] = p.reasons
    if not ocr and not regions:
        for start, end in contextual_names(text):
            if not any(h.start < end and start < h.end for h in existing):
                extra.append(Finding(start, end, "PERSON", source="context_engine"))
    return extra


def redact(text: str, findings: Iterable[Finding]) -> str:
    pieces, cursor = [], 0
    for hit in sorted(findings):
        if hit.start >= cursor:
            pieces.extend((text[cursor : hit.start], f"[{hit.kind}]"))
        cursor = max(cursor, hit.end)
    return "".join(pieces) + text[cursor:]
