"""Bind a printed heading to aligned OCR cells without changing source offsets."""

import re
from dataclasses import dataclass
from itertools import chain, pairwise

from .context_engine.features import ADMIN, OTHER, SERVICE_ID, cues
from .detectors.numeric import _HEADERS, _LENGTHS, _RUN, acceptable
from .detectors.people import plausible
from .normalizer import _view


@dataclass(frozen=True)
class Cell:
    start: int
    end: int
    left: int
    top: int
    right: int
    bottom: int

    @property
    def height(self):
        return max(8, self.bottom - self.top)


def rows(text, regions):
    cells = []
    for a, b, box in regions:
        word = Cell(a, b, *box)
        if cells:
            last = cells[-1]
            gap = text[last.end : a]
            if "\n" in gap or "\r" in gap:
                yield cells
                cells = []
            elif "\t" not in gap and 0 <= word.left - last.right <= 2 * min(
                last.height, word.height
            ):
                cells[-1] = Cell(
                    last.start,
                    b,
                    last.left,
                    min(last.top, word.top),
                    word.right,
                    max(last.bottom, word.bottom),
                )
                continue
        cells.append(word)
    if cells:
        yield cells


def below(lines, index, head):
    """Stop at a section break, missing cell or change of alignment."""
    previous = head
    for row in range(index + 1, len(lines)):
        line = lines[row]
        if len(line) < 2:
            break
        matches = [
            c for c in line if abs(c.left - head.left) <= min(head.height, c.height)
        ]
        if len(matches) != 1:
            break
        cell = matches[0]
        if not 0 <= cell.top - previous.bottom <= 7 * max(previous.height, cell.height):
            break
        yield cell
        previous = cell


def heading(label, context):
    label = label.strip(" :").casefold()
    if label in ("фио", "ф.и.о", "полное имя", "full name", "employee name"):
        return "PERSON"
    kind = _HEADERS.get(label)
    if kind in _LENGTHS:
        return kind
    if context and not (
        OTHER.search(label) or SERVICE_ID.search(label) or ADMIN.search(label)
    ):
        found = cues(label)
        if len(found) == 1:
            return next(iter(found))
    return None


def aligned_hints(text, regions, context, read_header=None):
    lines = list(rows(text, regions))
    retries = 0
    for i, line in enumerate(lines):
        if len(line) < 2 or len(line) > 32:
            continue
        # OCR can lose the initial capital. Only trust the adjacent cell
        # of an explicit name label, and never reconstruct doubtful casing.
        for head, cell in pairwise(line):
            label = text[head.start : head.end]
            if label.endswith(":") and heading(label, False) == "PERSON":
                value = text[cell.start : cell.end]
                parts = value.split()
                if 2 <= len(parts) <= 5 and plausible("PERSON", value):
                    yield (
                        cell.start,
                        cell.end,
                        "PERSON",
                        all(word[0].isupper() for word in parts),
                    )
        for head in line:
            label = text[head.start : head.end]
            if (
                len(label) > 70
                or not any(c.isalpha() for c in label)
                or any(c.isdigit() for c in label)
            ):
                continue
            column = below(lines, i, head)
            first = next(column, None)
            if not first:
                continue
            value = text[first.start : first.end]
            kind = heading(label, context)
            minimum = min(_LENGTHS[kind]) if kind == "MEDICAL_RECORD" else 8
            numeric = sum(c.isdecimal() for c in value) >= minimum
            name = (
                not label.endswith(":")
                and plausible("PERSON", value)
                and 2 <= len(value.split()) <= 5
            )
            if not (numeric or name):
                continue
            if (
                not kind
                and read_header
                and retries < 4
                and head.height <= 80
                and head.right - head.left <= 600
                and not (
                    OTHER.search(label)
                    or ADMIN.search(label)
                    or SERVICE_ID.search(label)
                )
            ):
                # An isolated second pass is restricted to a short heading over
                # repeated values. Never use re-read pixels as original data.
                if (
                    len(label) > 28
                    or (name and " " in label)
                    or not next(below(lines, i + 1, first), None)
                ):
                    continue
                retries += 1
                kind = heading(read_header(head), context)
            if not kind:
                continue
            consistent = 0
            for cell in chain((first,), column):
                value = text[cell.start : cell.end]
                if kind == "PERSON":
                    if not plausible(kind, value) or not 2 <= len(value.split()) <= 5:
                        break
                else:
                    normalized, _ = _view(value)
                    if not _RUN.fullmatch(normalized) or not acceptable(
                        kind, normalized, _LENGTHS[kind], True
                    ):
                        # A single missing or duplicated digit should not release
                        # the remainder of an established document column.
                        digits = re.sub(r"[ -]", "", normalized)
                        if (
                            consistent >= 2
                            and digits.isdecimal()
                            and any(abs(len(digits) - n) == 1 for n in _LENGTHS[kind])
                        ):
                            yield cell.start, cell.end, kind, False
                            consistent = 0
                            continue
                        break
                consistent += 1
                yield cell.start, cell.end, kind, True
