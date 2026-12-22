"""Experimental, bounded Russian clause detectors for the Personal policy."""

import re

from .business import _MONEY, _PAY, _PUBLIC

# No match may cross a paragraph. Decimal separators stay in numeric phrases.
_SENTENCE = re.compile(r"[.!?](?=\s|$)|[\n;]|\Z")
_DIAGNOSIS = re.compile(
    r"\b(?:диагностирован[аоы]?|(?:установлен|поставлен|подтвержд[её]н)\s+диагноз|"
    r"поставили\s+диагноз|диагноз\s*(?=:)|выявлен[аоы]?(?=\s+(?:заболевание|[а-яё-]+\s+(?:астма|недостаточность|гипертензия|инфекция|диабет)\b)))"
    r"\s*[:—-]?\s*(?!не\b|нет\b|отсутств\w*|неизвест\w*|пуст\w*|пример\b)"
    r"[а-яёa-z][\w-]*(?:\s+(?!и\b|но\b|при\b|у\b|сотрудник\w*\b)[\w-]+){0,7}",
    re.IGNORECASE,
)
_MEDICAL = re.compile(
    r"\b(?:пациент\w*|сотрудни\w*|врач\w*|справк\w*|медицинск\w*|больн\w*|карт\w*|работник\w*|заключени\w*|лечени\w*)\b",
    re.IGNORECASE,
)
_PAY_START = re.compile(
    r"(?:(?:нов\w*|ежемесячн\w*|месячн\w*|должностн\w*|базов\w*|годов\w*|личн\w*)\s+){1,3}$",
    re.IGNORECASE,
)
_TAX = re.compile(
    r"[ \t]+(?:до|после)[ \t]+(?:вычета|удержания|уплаты)[ \t]+(?:налог\w*|ндфл)\b",
    re.IGNORECASE,
)
_BONUS = re.compile(
    r"\b(?:вознаграждени\w*|бонус\w*|выплат\w*)\s+(?:(?:наш\w*|старш\w*)\s+)?(?:сотрудник\w*|менеджер\w*|работник\w*|директор\w*|руководител\w*|специалист\w*)\b",
    re.IGNORECASE,
)
# Require both a business subject and a second signal of a private decision.
_TRANSACTION = re.compile(
    r"\b(?:мы\s+)?(?:(?:предлагаем|планируем|готовы|согласовали)\s+)?(?:выкуп\w*|приобретени\w*|покупк\w*|поглощени\w*)\s+(?=.{0,65}\b(?:прав\w*|команд\w*|дол[ию]|акци\w*|компани\w*|патент\w*)\b)",
    re.IGNORECASE,
)
_LIMIT = re.compile(
    r"\b(?:наш\w*\s+)?(?:предельн\w*|максимальн\w*|минимальн\w*)\s+(?:бюджет\w*|(?:размер|сумм\w*|цен\w*)\s+сделк\w*)\b",
    re.IGNORECASE,
)
_FORECAST = re.compile(
    r"\b(?:план|прогноз)\s+(?:выручки|прибыли|продаж)\b", re.IGNORECASE
)
_NEGOTIATE = re.compile(
    r"\b(?:для\s+(?:партн[её]р\w*|клиент\w*|заказчик\w*)\b.{0,55}?)?(?:готовы|можем|согласны)\s+(?:опустить|снизить|уменьшить|поднять)\s+(?:ставку|цену|тариф)\b",
    re.IGNORECASE,
)
_EXIT = re.compile(
    r"\b(?:переговоры\s+(?:прекращаем|останавливаем)|(?:прекращаем|останавливаем)\s+переговоры|выходим из сделки)\b",
    re.IGNORECASE,
)
_REORG = re.compile(
    r"\b(?:мы\s+)?(?:закрываем|сворачиваем|ликвидируем)\s+(?:направление|подразделение|филиал|отдел)\b",
    re.IGNORECASE,
)
_EMBARGO = re.compile(
    r"\b(?:мы\s+)?(?:запускаем|выпускаем|открываем)\s+(?:проект|продукт|сервис|филиал)\b",
    re.IGNORECASE,
)
_PRIVATE = re.compile(
    r"\b(?:внутренн\w*|непубличн\w*|закрыт\w*|не\s+(?:опубликован\w*|раскры\w*)|нигде\s+не)\b",
    re.IGNORECASE,
)
_FORMULA = re.compile(
    r"\b(?:алгоритм\w*|формул\w*|расч[её]т\w*|методик\w*)\b", re.IGNORECASE
)
_OPERATION = re.compile(
    r"\b(?:вычитаем|делим|умножаем|прибавляем|суммируем|делится|вычитается|коэффициент\w*|медиан\w*)\b|[+*/=]\s*\d",
    re.IGNORECASE,
)


def compensation(text, start, end):
    """Expand a salary amount to the nearby pay phrase, preserving its offsets."""
    left = text[max(0, start - 120) : start]
    matches = list(_PAY.finditer(left))
    if not matches:
        return start, end
    index = matches[-1].start()
    prefix = _PAY_START.search(left[:index])
    a = start - len(left) + (prefix.start() if prefix else index)
    if re.search(r"[;.!?\n]", text[a:start]):
        return start, end
    tax = _TAX.match(text, end)
    return a, tax.end() if tax else end


def clauses(text):
    pos = 0
    for sep in _SENTENCE.finditer(text):
        start = pos
        pos = sep.end()
        if not 0 < sep.start() - start <= 500:
            continue
        clause = text[start : sep.start()].strip()
        if clause:
            start += len(text[start : sep.start()]) - len(
                text[start : sep.start()].lstrip()
            )
            yield start, clause, sep[0]


def sensitive_phrases(text):
    limit_end = -1
    for offset, s, stop in clauses(text):
        end = offset + len(s)
        if _MEDICAL.search(s) and not re.search(
            r"\b(?:учебн\w*|шаблон\w*|вымышленн\w*)\b", s, re.IGNORECASE
        ):
            for m in _DIAGNOSIS.finditer(s):
                yield (
                    offset + m.start(),
                    offset + m.end(),
                    "HEALTH_INFO",
                    "Сведения о диагнозе",
                )
        if (
            limit_end >= 0
            and offset - limit_end < 4
            and re.match(r"если\b", s, re.IGNORECASE)
            and _EXIT.search(s)
        ):
            yield (
                offset,
                end + int(stop == "." and text[end : end + 1] == "."),
                "CORPORATE_SECRET",
                "Условие прекращения переговоров",
            )
        limit_end = -1
        # A future public announcement is itself a possible embargo.
        embargo = _EMBARGO.search(s)
        if embargo and re.search(
            r"\b(?:объявим|опубликуем|анонсируем|расскажем)\b",
            s[embargo.end() :],
            re.IGNORECASE,
        ):
            yield (
                offset + embargo.start(),
                end,
                "CORPORATE_SECRET",
                "План до объявления",
            )
        if (
            _PUBLIC.search(s)
            and not _PRIVATE.search(s)
            and not re.search(
                r"\b(?:но|пока|формально|при публичной)\b", s, re.IGNORECASE
            )
        ):
            continue
        reorg = _REORG.search(s)
        if reorg and re.search(
            r"\b(?:переводим|сокращаем|увольняем|перемещаем)\b",
            s[reorg.end() :],
            re.IGNORECASE,
        ):
            yield offset + reorg.start(), end, "CORPORATE_SECRET", "План реорганизации"
        tail = text[end : end + 108].split("\n")[0]
        if (
            _OPERATION.search(s)
            or re.search(r"\bприоритет\w*\b", s, re.IGNORECASE)
            and re.search(r"\d", s)
        ) and any(
            _FORMULA.search(part) and _PRIVATE.search(part) for part in (s, tail)
        ):
            yield (
                offset,
                end + int(stop == "." and text[end : end + 1] == "."),
                "PROPRIETARY_LOGIC",
                "Закрытая методика расчёта",
            )
        if not _MONEY.search(s):
            continue
        bonus = _BONUS.search(s)
        if bonus and _MONEY.search(s, bonus.end()):
            yield (
                offset + bonus.start(),
                end,
                "PERSONAL_COMPENSATION",
                "Индивидуальная выплата",
            )
        for pattern, label in (
            (_LIMIT, "Лимит сделки"),
            (_NEGOTIATE, "Условия переговоров"),
            (_TRANSACTION, "Приобретение активов"),
            (_FORECAST, "Прогноз и маржа"),
        ):
            m = pattern.search(s)
            if not m or not _MONEY.search(s, m.end()):
                continue
            if pattern is _FORECAST and not re.search(
                r"\b(?:марж|рентабельност)\w*", s[m.end() :], re.IGNORECASE
            ):
                continue
            if pattern is _LIMIT:
                limit_end = end
            yield offset + m.start(), end, "CORPORATE_SECRET", label
            break
