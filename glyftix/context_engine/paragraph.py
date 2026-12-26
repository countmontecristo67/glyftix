"""Resolve a referenced number inside one paragraph. No message history."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from .lexical import CLASSES

PATH = Path(__file__).with_name("paragraph.json")
# Concept indicators preserve grammatical variants while ignoring actual IDs.
CONCEPTS = {
    "identity": r"паспорт\w*|удостоверени\w* личности|личност\w* граждан\w*",
    "issuer": r"мвд|уфмс|овд|миграционн\w* служб\w*",
    "document": r"документ\w*|удостоверени\w*|бланк\w*",
    "citizen": r"гражданин\w*|гражданк\w*|гражданск\w*",
    "pension": r"пенсионн\w*|пфр|сфр|опс|социальн\w* фонд\w*",
    "personal": r"снилс|ади[ ‐‑–-]рег|индивидуальн\w* лицев\w*",
    "insurance": r"страхов\w*|страхован\w*|застрахован\w*",
    "certificate": r"свидетельств\w*|уведомлени\w*|выписк\w*",
    "tax": r"налогов\w*|и?фнс|налог\w*",
    "taxpayer": r"налогоплательщик\w*|инн|плательщик\w* налог\w*",
    "registration": r"учет\w*|постановк\w*|зарегистрир\w*|присво\w*",
    "clinic": r"медицинск\w*|клиник\w*|поликлиник\w*|больниц\w*|пациент\w*",
    "medical": r"омс|енп|медполис\w*|медстрахов\w*",
    "policy": r"полис\w*",
    "card": r"карт(?:очк)?(?:а|ы|ой|е|у)|пластик\w*",
    "payment": r"кредитн\w*|дебетов\w*|платежн\w*|visa|mastercard|кредитк\w*",
    "bank": r"банк\w*|финансов\w* организаци\w*",
    "account": r"счет(?:а|е|ом|у)?",
    "payroll": r"зарплат\w*|заработн\w* плат\w*|расчетн\w*|перечислен\w*|зачислен\w*",
    "administrative": r"операци\w*|билет\w*|талон\w*|штрихкод\w*|обращени\w*|заявк\w*|письм\w*|квитанци\w*|трек\w*|заявлени\w*|заказ\w*|справк\w*|пропуск\w*|дел[оау]|штраф\w*",
    "unrelated": r"бонус\w*|лояльност\w*|скидочн\w*|автомобил\w*|дисконт\w*|клубн\w*|осаго|каско|имуществ\w*|коммунальн\w*|оплат\w* услуг\w*",
}
_PATTERNS = {
    name: re.compile(r"\b(?:" + expr + r")\b") for name, expr in CONCEPTS.items()
}
_SENTENCE = re.compile(r"[.!?…]+(?:[»”\"])?\s+|\r?\n")
_LINK = re.compile(
    r"\b(?:номер\w*|реквизит\w*|серия\w*|данные|цифр\w*|идентификатор\w*)\b"
    r"|\b(?:вот|укажу|переписал[аи]?|прикладываю|запиши) +(?:его|е[её]|их)\b",
    re.IGNORECASE,
)
_BRIDGE = re.compile(
    r"(?:вс[её] (?:уже )?готово|(?:я )?(?:уже )?(?:получил[аи]?|забрал[аи]?|проверил[аи]?|наш[её]л|нашла)(?: его| е[её])?|он (?:уже )?готов)",
    re.IGNORECASE,
)


def concepts(text):
    text = text.lower().replace("ё", "е")
    return {k for k, p in _PATTERNS.items() if p.search(text)}


@lru_cache(maxsize=1)
def load():
    data = json.loads(PATH.read_text(encoding="utf-8"))
    if not (
        isinstance(data, dict)
        and data.get("format") == 1
        and data.get("classes") == list(CLASSES)
        and isinstance(data.get("weights"), dict)
        and data["weights"].keys() == set(CONCEPTS) | {"bias"}
        and all(
            isinstance(row, list)
            and len(row) == len(CLASSES)
            and all(
                type(x) in (float, int) and -100 < x < 100 and math.isfinite(x)
                for x in row
            )
            for row in data["weights"].values()
        )
    ):
        raise ValueError("Повреждена модель межфразового контекста")
    return data["weights"]


def classify(features, weights):
    if not features or features & {"administrative", "unrelated"}:
        return None
    rows = [weights[k] for k in sorted(features)] + [weights["bias"]]
    scores = list(map(sum, zip(*rows, strict=True)))
    a, b = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:2]
    margin = scores[a] - scores[b]
    if CLASSES[a] != "OTHER" and margin >= 1.5:
        return CLASSES[a], margin
    return None


def sentences(text):
    return _SENTENCE.split(text)


def reference(sentences, cues):
    """Only explicit links to an unambiguous subject, at most two sentences back."""
    if len(sentences) < 2:
        return None
    link = sentences[-1].strip()
    if not _LINK.search(link) or re.search(
        r"\d|[;\t]|\b(?:не|вместо|без)\b", link, re.IGNORECASE
    ):
        return None
    subject = sentences[-2].strip()
    if len(sentences) >= 3 and _BRIDGE.fullmatch(subject):
        subject = sentences[-3].strip()
    if not subject or re.search(
        r"\d|[;\t]|\b(?:не|нет|без|вместо)\b", subject, re.IGNORECASE
    ):
        return None
    signals = concepts(subject)
    direct = cues(subject)
    # "Номер пациента" introduces another subject. "Номер этого документа"
    # still refers to the same entity.
    if len(direct) > 1 or concepts(link) - {"document"}:
        return None
    result = classify(signals, load())
    if result and (not direct or result[0] in direct):
        return result
    return None
