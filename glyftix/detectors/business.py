"""Local monetary disclosures. Return offsets in the original message."""

import re

# Keep matches bounded and local. Never use public/fictional cues to dismiss
# existing credential, PII or explicit corporate-secret findings.
_MONEY = re.compile(
    r"(?<![\w.,])\d{1,12}(?:[ \u00a0\u202f]\d{3}){0,3}(?:[.,]\d{1,2})?[ \t\u00a0\u202f]*"
    r"(?:(?:тыс\.?|тысяч[аи]?|млн\.?|миллион(?:а|ов)?|млрд\.?|миллиард(?:а|ов)?)[ \t\u00a0\u202f]*)?"
    r"(?:₽|€|\$|руб(?:ль|ля|лей)?\b|(?:eur|rub|usd)\b|евро\b|доллар(?:а|ов)?\b|%)",
    re.IGNORECASE,
)
_METRIC = re.compile(
    r"\b(?:бюджет\w*|выручк\w*|прибыл\w*|убыт\w*|себестоимост\w*|марж\w*|план\w*\s+(?:расходов|продаж)|фонд\w*\s+оплаты\s+труда|ebitda)\b",
    re.IGNORECASE,
)
_PAY = re.compile(
    r"\b(?:оклад\w*|зарплат\w*|заработн\w*\s+плат\w*|преми(?:я|ю|и|ей|ям|ями|ях|й))\b",
    re.IGNORECASE,
)
_OWNER = re.compile(
    r"\b(?:наш\w*|мо[йяеё]|его|е[её]|внутренн\w*|закрыт\w*|не для публикации|компани\w*|отдел\w*|филиал\w*|директор\w*|конфиденциальн\w*|секретно)\b",
    re.IGNORECASE,
)
_PERSONAL = re.compile(
    r"\b(?:отпуск\w*|семейн\w*|личн\w*|покупк\w*|поездк\w*|свадьб\w*|игр[аеуы]|двор[аеу]|каникул\w*|ремонт\s+(?:квартир\w*|кухн\w*|дом\w*)|семь[яиею])\b",
    re.IGNORECASE,
)
_PUBLIC = re.compile(
    r"\b(?:опубликован\w*|публичн\w*|пресс-релиз\w*|ваканси\w*|реклам[аеы]|объявлени\w*|найм\w*|пресс[ыае]|общедоступн\w*|средн\w*\s+(?:зарплат\w*|оклад\w*)|упражнени\w*|учебн\w*|вымышленн\w*|допустим|если|для теста|реши задач\w*|переведи фраз\w*)\b",
    re.IGNORECASE,
)
_OTHER_AMOUNT = re.compile(
    r"\b(?:доставк\w*|проезд\w*|гостиниц\w*|стоимост\w*|цен[аыуе]|стоит|билет\w*|покупк\w*)\b",
    re.IGNORECASE,
)
_RANGE = re.compile(r"\bот\s+[\d \u00a0\u202f]+до\s*$", re.IGNORECASE)
_BREAK = re.compile(r"[;!?\n]|\.(?!\d)")


def disclosures(text):
    end = 0
    for m in _MONEY.finditer(text):
        left = text[max(end, m.start() - 120) : m.start()]
        end = m.end()
        for boundary in _BREAK.finditer(left):
            left = left[boundary.end() :]
        if _PUBLIC.search(left):
            continue
        salary = _PAY.search(left)
        metric = _METRIC.search(left)
        # Do not associate transport, lodging or product prices with a
        # preceding payroll or budget term in the same sentence.
        anchor = salary or metric
        if not anchor or _OTHER_AMOUNT.search(left, anchor.end()):
            continue
        if salary and _RANGE.search(left) and not _OWNER.search(left):
            continue
        if salary and not m[0].endswith("%"):
            yield *m.span(), "PERSONAL_COMPENSATION"
        elif metric and _OWNER.search(left) and not _PERSONAL.search(left):
            yield *m.span(), "CORPORATE_SECRET"
