"""Typed document numbers. Match on a normalized view, return original spans."""

import re
from functools import lru_cache
from itertools import pairwise

from ..normalizer import _phrase, _view
from .labels import valid_date
from .passport_csv import cells
from .structured import valid_inn

# Keep length, label and checksum requirements independent. A visually damaged
# number must never be "corrected" in the user's text or in incident evidence.
_LABELS = {
    "PASSPORT": (
        "паспорт",
        "паспорт РФ",
        "номер паспорта",
        "паспортные данные",
        "серия и номер паспорта",
        "passport",
        "passport number",
    ),
    "SNILS": ("СНИЛС", "snils"),
    "INN": ("ИНН", "inn"),
    "OMS": (
        "ОМС",
        "полис ОМС",
        "номер полиса ОМС",
        "полис обязательного медицинского страхования",
        "health policy",
        "health insurance policy",
        "health insurance policy number",
    ),
    "MEDICAL_RECORD": (
        "медицинская карта",
        "медкарта",
        "номер медицинской карты",
        "номер медкарты",
    ),
    "BANK_CARD": ("номер карты", "банковская карта", "карта банка", "card number"),
    "BANK_ACCOUNT": (
        "счёт",
        "р/с",
        "к/с",
        "расчётный счёт",
        "корреспондентский счёт",
        "корсчёт",
        "account number",
    ),
    "REGISTRATION_ID": ("ОГРН", "ОГРНИП", "КПП"),
}
_LENGTHS = {
    "PASSPORT": (10,),
    "SNILS": (11,),
    "INN": (10, 12),
    "OMS": (16,),
    "MEDICAL_RECORD": range(5, 13),
    "BANK_CARD": range(13, 20),
    "BANK_ACCOUNT": (20,),
}
_GAP = r"[ :=#|()\[\]«»—–-]{0,8}(?:no[ .]{0,2})?"
# OCR sometimes sees a single border as a pipe and zero as a Latin or Cyrillic O.
_DIGIT = r"[\doilзбs]"
_RUN = re.compile(rf"{_DIGIT}{{1,20}}(?:[ |‑‐–—-]{{1,3}}{_DIGIT}{{1,20}}){{0,9}}(?!\w)")
_SERIES = re.compile(
    r"(?<!\w)(?:серия *[:=]? *)?(\d{2} *\d{2}) *(?:,? *(?:номер|№|no|#) *[:=]? *)(\d{6})(?!\w)",
    re.IGNORECASE,
)
_DIVISION = re.compile(
    r"\bкод +подразделения *[:=]? *(\d{3}[- ]?\d{3})(?!\w)", re.IGNORECASE
)
_DATE = re.compile(r"\d{1,2}[./-]\d{1,2}[./-]\d{4}")


@lru_cache(maxsize=1)
def _prefixes():
    result = []
    for kind, labels in _LABELS.items():
        for label in labels:
            lengths = {"ОГРН": (13,), "ОГРНИП": (15,), "КПП": (9,)}.get(
                label, _LENGTHS.get(kind)
            )
            suffix = r"(?:[a-zа-я]{1,4}-)?" if kind == "MEDICAL_RECORD" else ""
            if kind == "PASSPORT":
                suffix = r"(?:" + _phrase("серия", False) + r" *)?"
            result.append(
                (
                    kind,
                    lengths,
                    re.compile(
                        r"(?<!\w)" + _phrase(label, False) + r"(?!\w)" + _GAP + suffix
                    ),
                )
            )
    return result


def acceptable(kind, value, lengths, ocr):
    chars = re.sub(r"[ |‑‐–—-]", "", value)
    if len(chars) not in lengths or sum(not c.isdecimal() for c in chars) > 2:
        return False
    if kind == "INN" and not ocr:
        return valid_inn(chars) and chars.isdecimal()
    return True


def documents(text, *, ocr=False):
    # A standalone ten-digit sequence can be an order or phone. Require
    # either the distinctive split series, or an issuance cue after it.
    for match in re.finditer(
        r"(?<![\w-])(?:\d{2} \d{2} \d{6}|\d{4} \d{6}(?=,? +выдан))(?![\w-])",
        text,
        re.IGNORECASE,
    ):
        if not re.search(
            r"(?i)\b(?:заказа?|телефон|инн|артикул|сч[её]т) *[:=№]? *$",
            text[max(0, match.start() - 22) : match.start()],
        ):
            yield "PASSPORT", *match.span()
    for match in _DIVISION.finditer(text):
        yield "PASSPORT", *match.span(1)
    for match in _SERIES.finditer(text):
        if (
            "№" in match[0]
            or match[0].lower().startswith("серия")
            or re.search(
                r"паспорт\w*(?: +РФ)? *[:=]? *$",
                text[max(0, match.start() - 24) : match.start()],
                re.IGNORECASE,
            )
        ):
            yield "PASSPORT", *match.span(1)
            yield "PASSPORT", *match.span(2)
    view, offsets = _view(text)
    for kind, lengths, prefix in _prefixes():
        for m in prefix.finditer(view):
            start = m.end()
            linebreak = re.match(r"\r?\n {0,8}", view[start : start + 10])
            if linebreak:
                start += linebreak.end()
            candidate = _RUN.match(view, start)
            if not candidate:
                continue
            value = candidate[0]
            # Do not absorb the day of a following date or an isolated letter.
            tail = re.search(
                r" +(?:\d{1,2}(?=[./-]\d{1,2}[./-]\d{4})|[oilзбs]\b)",
                view[start : candidate.end() + 11],
            )
            if tail and tail.start() < len(value):
                value = value[: tail.start()]
            if acceptable(kind, value, lengths, ocr):
                a = start
                if kind == "MEDICAL_RECORD":
                    code = re.search(r"[a-zа-я]{1,4}-$", m[0])
                    if code:
                        a -= len(code[0])
                yield kind, offsets[a], offsets[start + len(value) - 1] + 1
    yield from columns(text, ocr)


_HEADERS = {
    label.casefold(): kind
    for kind, labels in _LABELS.items()
    for label in labels
    if kind in _LENGTHS
}
_HEADERS.update(
    {
        "дата рождения": "BIRTH_DATE",
        "date of birth": "BIRTH_DATE",
        "серия паспорта": "SERIES",
        "passport series": "SERIES",
    }
)


def passport_pairs(names):
    """Match adjacent, complementary parts only with an explicit passport cue."""
    labels = [re.sub(r"[() .:—-]+", " ", name).strip() for name in names]
    series = {
        "серия паспорта",
        "серия паспорта рф",
        "паспорт серия",
        "паспорт рф серия",
        "passport series",
    }
    numbers = {
        "номер паспорта",
        "номер паспорта рф",
        "паспорт номер",
        "паспорт рф номер",
        "passport number",
    }
    for i, (a, b) in enumerate(pairwise(labels)):
        for left, right, j, k in ((a, b, i, i + 1), (b, a, i + 1, i)):
            if (left in series and right in numbers | {"номер", "number", "№"}) or (
                left in {"серия", "series"} and right in numbers
            ):
                yield j, k


# Only a whole, delimited column title is evidence here. A mention in a
# sentence or in a service reference does not identify a passport number.
_IDENTITY_COLUMN = re.compile(
    r"(?:(?:номер|из|по) +)?(?:удостоверени[еюя] +личности|"
    r"документ[ау]? +гражданина +(?:рф|россии|российской федерации))"
)


def columns(text, ocr):
    schema, parts = {}, []
    for row in re.finditer(r"[^\r\n]+", text):
        line = row[0]
        sep = next((d for d in ("\t", ";", ",") if d in line), None)
        if not sep:
            schema, parts = {}, []
            continue
        fields = list(cells(line, sep))
        names = [line[a:b].strip().casefold().replace("_", " ") for a, b in fields]
        header = {i: _HEADERS[n] for i, n in enumerate(names) if n in _HEADERS}
        for i, name in enumerate(names):
            if _IDENTITY_COLUMN.fullmatch(name.rstrip(":")):
                header[i] = "PASSPORT"
        pairs = (
            list(passport_pairs(names))
            if re.search(r"паспорт|passport", line, re.IGNORECASE)
            else []
        )
        if header or pairs:
            schema, delimiter, width, parts = header, sep, len(fields), pairs
            continue
        if not (schema or parts) or sep != delimiter or len(fields) > width:
            schema, parts = {}, []
            continue
        active = schema
        if parts and len(fields) == width:
            active = schema.copy()
            for i, j in parts:
                series = line[slice(*fields[i])].strip()
                number = line[slice(*fields[j])].strip()
                if re.fullmatch(r"\d{2}[ \u00a0\u202f]?\d{2}", series) and re.fullmatch(
                    r"\d{6}", number
                ):
                    active[i], active[j] = "SERIES", "DOCUMENT_NUMBER"
        for i, kind in active.items():
            if i >= len(fields):
                continue
            a, b = fields[i]
            raw = line[a:b]
            value = raw.strip()
            if not value:
                continue
            v, _ = _view(value)
            if kind == "BIRTH_DATE":
                if not _DATE.fullmatch(v) or not valid_date(v):
                    continue
            elif kind == "SERIES":
                if not re.fullmatch(r"\d{2} ?\d{2}", v):
                    continue
                kind = "PASSPORT"
            elif kind == "DOCUMENT_NUMBER":
                kind = "PASSPORT"
            elif (
                kind == "PASSPORT"
                and "SERIES" in schema.values()
                and re.fullmatch(r"\d{6}", v)
            ):
                pass
            elif not _RUN.fullmatch(v) or not acceptable(kind, v, _LENGTHS[kind], ocr):
                continue
            start = row.start() + a + len(raw) - len(raw.lstrip())
            yield kind, start, start + len(value)
