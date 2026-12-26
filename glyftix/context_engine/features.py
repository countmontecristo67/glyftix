"""Ephemeral features only. No raw identifiers in candidates or diagnostics."""

import re
from bisect import bisect_left
from dataclasses import dataclass

from ..detectors.numeric import _LENGTHS
from ..detectors.passport_csv import cells
from ..detectors.structured import luhn, valid_inn, valid_snils
from ..normalizer import _view
from .lexical import classify

KIND_WORDS = {
    "PASSPORT": r"паспорт\w*|удостоверени\w* личности|выдан\w* (?:мвд|уфмс|овд)|код подразделения|дата выдачи|passport",
    "SNILS": r"снилс|пенсионн\w* страхован\w*|страхов\w* номер|сфр|пфр|snils",
    "INN": r"инн|налогоплательщик\w*|налогов\w* (?:номер|уч[её]т)|ифнс|tax id",
    "OMS": r"омс|медицинск\w* полис\w*|страховани\w* пациент\w*|медицинск\w* страховани\w*",
    "BANK_CARD": r"банковск\w* карт\w*|плат[её]жн\w* карт\w*|карт\w* держател\w*|держател\w* карт\w*|срок действия карты|пан карты|card number|номер карты",
    "BANK_ACCOUNT": r"сч[её]т\w* (?:получателя|банка|поставщика)|банковск\w* реквизит\w*|реквизит\w* для перевода|расч[её]тн\w* сч[её]т\w*|бик|account number",
}
# Specific combinations can outweigh an unrelated word in the statistical
# vocabulary. Avoid relying on generic "document", "ID" or "payment" alone.
PHRASES = {
    "PASSPORT": (
        r"загранпаспорт(?:а|ом|е|у|ов|ы)|общегражданск\w* документ\w*|"
        r"документ\w* (?:гражданин\w* (?:рф|россии)|россиянин\w*)|"
        r"документ\w*[, ]+удостоверяющ\w* личность"
    ),
    "SNILS": r"страхов\w* идентификатор\w* (?:работник\w*|сотрудник\w*|застрахованн\w*)",
    "INN": r"(?:постановк\w* на уч[её]т|регистрационн\w* (?:ключ|номер)) в фнс",
    "OMS": r"енп застрахованн\w*|единый номер полиса",
    "BANK_CARD": (
        r"(?:дебетов\w*|кредитн\w*) карт(?:очк)?(?:а|у|е|ой|и|ы)|"
        r"(?:номер|реквизит\w*) кредитк\w*|"
        r"(?:номер|цифр\w*) (?:на|с) лицев\w* сторон\w* (?:карт\w*|visa|mastercard)"
    ),
    "BANK_ACCOUNT": (
        r"зарплатн\w* сч[её]т\w*|сч[её]т\w* в банке|"
        r"(?:для|на) зачислени\w* (?:зарплат\w*|заработной платы)"
    ),
}
CUES = {
    k: re.compile(r"\b(?:" + s + "|" + PHRASES[k] + r")\b", re.IGNORECASE)
    for k, s in KIND_WORDS.items()
}
OTHER = re.compile(
    r"\b(?:артикул\w*|заказ\w*|договор\w*|парти[ияю]|товар\w*|заявк\w*|склад\w*|телефон\w*|мобильн\w*|трек\w*|руб\w*|сумма|цена|задач\w*|код изделия|invoice|order|sku)\b|[₽$€]",
    re.IGNORECASE,
)
ADMIN = re.compile(
    r"\b(?:талон|обращени|файл|билет|бонус|скидоч|дисконт|посыл|операци|транзакц|брони|штрихкод|поручени|реестр|отделени|очеред|сумм|доставк|заявлен|заявк|платеж|платёж|справоч|стоимост|конверт|архив|сч[её]тчик|запис|взнос|жкх|задолжен|декларац|прибыл|квитанц|имуществ|начислен|пропуск|абонент|квартир|принтер)\w*\b",
    re.IGNORECASE,
)
# A service reference can contain the very name of the requested document.
# Scope it to the label. An explicit second field after punctuation still wins.
SERVICE_ID = re.compile(
    r"\b(?:(?:номер\w*|код\w*|идентификатор\w*|id) +"
    r"(?:анкет|заявлени|обращени|талон|запрос|заявк|операци|транзакци)\w*|"
    r"(?:заявлени|талон)\w* +(?:на|для|выдачи))\b"
    r"[^\d,:;.!?\n\t]{0,48}[:№# —–-]*$",
    re.IGNORECASE,
)
DEPARTMENT = re.compile(r"\bкод отделения (?:пфр|сфр)\b", re.IGNORECASE)
REFERENCE = re.compile(
    r"\b(?:номер\w*|код\w*|идентификатор\w*|id)\s+"
    r"(?:файл|обращени|талон|пропуск|событи|письм|билет|отправлени|плат[её]ж|операци)\w*[\s:№#—–-]*$",
    re.IGNORECASE,
)
PERSON = re.compile(
    r"\b(?:фио|фамилия|заявитель|сотрудник|анкет[аеы]|пациент)\b", re.IGNORECASE
)
DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{4}\b")
D = r"[\dОоOoIlЗзSs]"
NUMBER = re.compile(
    rf"(?<![\w+]){D}{{1,20}}(?:[ \u00a0\u202f\-‑–]{{1,2}}{D}{{1,20}}){{0,9}}(?!\w)"
)
Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Candidate:
    start: int
    end: int
    row: int
    column: int
    source: str
    boxes: tuple[Box, ...]
    length: int
    groups: tuple[int, ...]
    noisy: bool
    low_confidence: bool
    checks: frozenset[str]
    local: frozenset[str]
    header: frozenset[str]
    above: frozenset[str]
    competing: bool
    identity: bool
    dated: bool
    learned: tuple[str, float] | None = None


def cues(text):
    return frozenset(k for k, pattern in CUES.items() if pattern.search(text))


def above_label(text, regions, boxes):
    if not boxes:
        return ""
    left, top, _, bottom = boxes[0]
    h = max(8, bottom - top)
    # Search only a nearby line with matching left edge. Do not mix columns.
    nearby = [
        (a, b, box)
        for a, b, box in regions
        if 0 <= top - box[3] <= 5 * h and abs(box[0] - left) < 2 * h
    ]
    if not nearby:
        return ""
    a, b, base = max(nearby, key=lambda w: w[2][3])
    line = text[a:b]
    for start, end, box in regions:
        if start < b or abs(box[1] - base[1]) > h / 2:
            continue
        if box[0] - base[2] > h or len(line) > 60:
            break
        line += " " + text[start:end]
        base = box
    return line


def candidates(text, regions=(), ocr=False):
    if not any(ch.isdecimal() for ch in text):
        return
    ends = [b for _, b, _ in regions]
    previous = ""
    headers = []
    separator = None
    for row, line in enumerate(re.finditer(r"[^\r\n]+", text)):
        raw = line[0]
        sep = next((d for d in ("\t", ";", ",") if d in raw), None)
        # A comma in prose often separates the value from the issuing authority.
        if sep == "," and not headers and any(ch.isdecimal() for ch in raw):
            sep = None
        spans = list(cells(raw, sep)) if sep else [(0, len(raw))]
        if not spans:
            continue
        if sep != separator or len(headers) != len(spans):
            headers = []
        separator = sep
        if (
            sep
            and not any(ch.isdecimal() for ch in raw)
            and (cues(raw) or any(classify(raw[a:b]) for a, b in spans))
        ):
            headers = [raw[a:b] for a, b in spans]
        for col, (a, b) in enumerate(spans):
            field = raw[a:b]
            # Preserve offsets while preventing the first component of a date
            # from extending a preceding ID into a different length class.
            without_dates = DATE.sub(lambda m: "." * len(m[0]), field)
            for m in NUMBER.finditer(without_dates):
                if len(m[0]) < 10:
                    continue
                view, _ = _view(m[0])
                groups = re.split(r"[ \-‐–]+", view)
                compact = "".join(groups)
                if not 10 <= len(compact) <= 20:
                    continue
                errors = sum(not ch.isdecimal() for ch in compact)
                if errors > 2:
                    continue
                checks = set()
                if not errors:
                    if valid_inn(compact):
                        checks.add("INN")
                    if valid_snils(compact):
                        checks.add("SNILS")
                    if 13 <= len(compact) <= 19 and luhn(compact):
                        checks.add("BANK_CARD")
                start = line.start() + a + m.start()
                end = start + len(m[0])
                boxes = []
                for idx in range(bisect_left(ends, start + 1), len(ends)):
                    left, _, box = regions[idx]
                    if left >= end:
                        break
                    boxes.append(box)
                before = field[max(0, m.start() - 64) : m.start()]
                after = field[m.end() : m.end() + 48]
                context = before + " " + after
                if (
                    not sep
                    and not before.strip()
                    and not regions
                    and not any(c.isdigit() for c in previous)
                ):
                    before = previous[-60:]
                    context = before + " " + context
                header = headers[col] if headers else ""
                above = above_label(text, regions, boxes)
                confidence = getattr(regions, "confidence", {})
                low = any(0 <= confidence.get(box, -1) < 50 for box in boxes)
                local, column, upper = cues(context), cues(header), cues(above)
                learned = None
                if not (local or column or upper):
                    # Prefer the column's own label over incidental neighboring prose.
                    label = header or above or context
                    if not ADMIN.search(label):
                        learned = classify(label)
                yield Candidate(
                    start,
                    end,
                    row,
                    col,
                    "ocr" if ocr else "table" if sep else "text",
                    tuple(boxes),
                    len(compact),
                    tuple(map(len, groups)),
                    bool(errors),
                    low,
                    frozenset(checks),
                    local,
                    column,
                    upper,
                    bool(
                        OTHER.search(f"{context} {header} {above}")
                        or DEPARTMENT.search(f"{context} {header} {above}")
                        or any(
                            REFERENCE.search(label) or SERVICE_ID.search(label)
                            for label in (before, header, above)
                        )
                    ),
                    bool(PERSON.search(context)),
                    bool(DATE.search(context)),
                    learned,
                )
        previous = raw


def options(candidate):
    return [k for k in CUES if candidate.length in _LENGTHS[k]]
