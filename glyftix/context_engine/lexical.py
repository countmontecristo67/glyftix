"""Small local classifier. Only features in the synthetic vocabulary are scored."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

CLASSES = ("PASSPORT", "SNILS", "INN", "OMS", "BANK_CARD", "BANK_ACCOUNT", "OTHER")
PATH = Path(__file__).with_name("lexical.json")


def terms(label):
    words = re.findall("[a-zа-я]{3,}", label.lower().replace("ё", "е"))
    return {
        word[:n]
        for word in words
        if word[:5]
        not in {
            "номер",
            "код",
            "данны",
            "идент",
            "докум",
            "учет",
            "сведе",
            "для",
            "указа",
            "перед",
            "нужен",
            "базе",
        }
        for n in (5, 8)
    }


@lru_cache(maxsize=1)
def load():
    data = json.loads(PATH.read_text(encoding="utf-8"))

    def finite(value):
        return type(value) is int or (type(value) is float and math.isfinite(value))

    if (
        not isinstance(data, dict)
        or data.get("format") != 1
        or data.get("classes") != list(CLASSES)
        or not finite(data.get("margin"))
        or data["margin"] <= 0
        or not isinstance(data.get("weights"), dict)
        or not data["weights"]
        or any(
            not isinstance(row, list)
            or len(row) != len(CLASSES)
            or not all(finite(value) for value in row)
            for row in data["weights"].values()
        )
    ):
        raise ValueError("Несовместимая модель Context Engine")
    return data


def classify(label, data=None):
    if not label.strip():
        return None
    data = load() if data is None else data
    weights = data["weights"]
    known = terms(label).intersection(weights)
    # A generic standalone field name is insufficient even with a strong margin.
    if known <= {
        "счет",
        "счета",
        "лицев",
        "лицевой",
        "рекви",
        "реквизит",
        "налог",
        "лично",
        "личность",
        "пласт",
        "пластик",
    }:
        return None
    rows = [weights[t] for t in sorted(known)]
    if not rows:
        return None
    logits = [sum(column) / len(rows) ** 0.5 for column in zip(*rows, strict=True)]
    best, second = sorted(range(len(CLASSES)), key=logits.__getitem__, reverse=True)[:2]
    gap = logits[best] - logits[second]
    if CLASSES[best] != "OTHER" and gap >= data["margin"]:
        return CLASSES[best], gap
    return None
