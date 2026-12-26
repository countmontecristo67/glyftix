"""Synthetic source records. Assign families before generating any variants."""

from dataclasses import dataclass
from random import Random

from glyftix.detectors.structured import luhn, valid_inn, valid_snils

# Each layout has its own source numbers, shared only inside a contrast pair.
TYPES = {
    "PASSPORT": (10, "паспорт", "удостоверение личности", "дата выдачи", "выдан МВД"),
    "INN": (
        10,
        "ИНН",
        "налогоплательщик",
        "налоговый номер",
        "постановка на налоговый учёт",
    ),
    "SNILS": (
        11,
        "СНИЛС",
        "пенсионное страхование",
        "страховой номер",
        "лицевой счёт в СФР",
    ),
    "OMS": (
        16,
        "полис ОМС",
        "медицинский полис",
        "страхование пациента",
        "обязательное медицинское страхование",
    ),
    "BANK_CARD": (
        16,
        "номер карты",
        "карта держателя",
        "срок действия карты",
        "платёжная карта",
    ),
    "BANK_ACCOUNT": (
        20,
        "р/с",
        "банковские реквизиты",
        "счёт получателя",
        "реквизиты для перевода",
    ),
}
SPLITS = {"train": range(6), "dev": range(6, 9), "test": range(9, 12)}


@dataclass(frozen=True)
class Case:
    uid: str
    family: int
    source: str
    text: str
    start: int
    end: int
    kind: str | None
    # Synthetic layout of OCR words on the source raster.
    regions: tuple = ()

    @property
    def action(self):
        return "MASK" if self.kind else "ALLOW"

    @property
    def readable(self):
        if not self.kind:
            return ((0, len(self.text)),)
        return ((0, self.start), (self.end, len(self.text)))

    @property
    def repeats(self):
        return ()  # Repeated values are a separate family in layouts.py.

    @property
    def cell(self):
        if self.source != "table":
            return None
        row = self.text.count("\n", 0, self.start)
        before = self.text[self.text.rfind("\n", 0, self.start) + 1 : self.start]
        return row, sum(before.count(sep) for sep in ("\t", ",", ";"))


def number(rng, kind, i):
    size = TYPES[kind][0] + (2 if kind == "INN" and i % 2 else 0)
    value = "0" + "".join(str(rng.randrange(10)) for _ in range(size - 1))
    check = {"INN": valid_inn, "BANK_CARD": luhn, "SNILS": valid_snils}.get(kind)
    if check:
        width = 2 if kind == "SNILS" or size == 12 else 1
        for n in range(10**width):
            option = value[:-width] + str(n).zfill(width)
            if check(option) == (i % 2 == 0):
                value = option
                break
    if i in (2, 5):
        value = value[:3] + "О" + value[4:]
    if i in (3, 6):
        return " ".join(value[k : k + 4] for k in range(0, len(value), 4))
    return value


def render(f, labels, v, negative):
    direct, a, b, c = labels
    neutral = (
        "артикул",
        "номер партии",
        "индекс товара",
        "код товара",
        "номер заявки",
        "складской код",
    )[f % 6]
    marker = neutral if negative else (direct, a, b, c)[f % 4]
    # Regions include a neighboring header and a deliberately unrelated column.
    if f in (4, 8, 11):
        title = neutral if negative else (a if f == 4 else b if f == 8 else c)
        first = "Код" if f != 8 else "Категория"
        gap = " " if f == 4 else "   "
        line = first + gap + title
        t = line + "\nА " + v
        x = 200 + f * 10
        regions = (
            (0, len(first), (10, 10, 90, 30)),
            (len(first + gap), len(line), (x, 10, x + 210, 30)),
            (len(line) + 1, len(line) + 2, (10, 45, 22, 65)),
            (len(t) - len(v), len(t), (x, 45, x + 205, 65)),
        )
        return t, "ocr", regions
    layouts = {
        0: f"{marker}: {v}",
        1: f"📎 {marker} — {v}.",
        2: f"Поле\t{marker}\tСтатус\nА\t{v}\tготово",
        3: f"{marker}\n{v}",
        5: f"{a}, {neutral if negative else 'значение'}: {v}",
        6: f"Сверка данных. {marker} | {v} | конец",
        7: f"Код;{marker};Сумма\nА;{v};125",
        9: f"Анкета — {v} ({marker})",
        10: f"Строка,Сумма,{marker}\nА,10,{v}",
    }
    return layouts[f], "table" if f in (2, 7, 10) else "text", ()


def cases(split):
    for f in SPLITS[split]:
        rng = Random(1700 + f)
        for k, (_, *labels) in TYPES.items():
            for i in range(8):
                v = number(rng, k, i)
                for neg in (False, True):
                    text, src, regions = render(f, labels, v, neg)
                    a = text.index(v)
                    yield Case(
                        f"{f}-{k}-{i}-{int(neg)}",
                        f,
                        src,
                        text,
                        a,
                        a + len(v),
                        None if neg else k,
                        regions,
                    )
        for j, t in enumerate(
            (
                f"Бюджет {f + 1} 000 руб. Встреча 12.02.2026",
                f"Версия 4.{f}.0 [PHONE_1_abcdefghijkl]",
                f"Оклад\tПремия\n120 000\t{f + 10} 000",
                f"{f:02d}12345678",
            )
        ):
            yield Case(f"{f}-ctrl-{j}", f, "text", t, 0, len(t), None)
