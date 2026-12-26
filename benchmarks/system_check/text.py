"""Generate synthetic matched cases. Score exact type, coverage and preservation."""

import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from random import Random
from time import perf_counter

from glyftix.browser import reversible_ranges
from glyftix.detectors.structured import luhn, valid_inn, valid_snils
from glyftix.personal.policy import default, evaluate

OUT = Path(os.environ["OUT"])
CUES = {
    "PASSPORT": (
        10,
        "Паспорт РФ",
        "Серия и номер паспорта",
        "Из документа гражданина РФ",
        "По удостоверению личности",
        "Заявление на выдачу паспорта",
        "Код брони",
    ),
    "SNILS": (
        11,
        "СНИЛС",
        "Страховой номер",
        "Индивидуальный лицевой счёт застрахованного",
        "В выписке из СФР",
        "Номер обращения в СФР",
        "Номер партии",
    ),
    "INN": (
        12,
        "ИНН",
        "Идентификатор налогоплательщика",
        "При постановке на учёт в ФНС",
        "По налоговому номеру",
        "Код отделения ФНС",
        "Артикул",
    ),
    "OMS": (
        16,
        "Полис ОМС",
        "Медицинский полис",
        "Единый номер полиса",
        "По медицинскому полису",
        "Пропуск в поликлинику",
        "Код продукции",
    ),
    "BANK_CARD": (
        16,
        "Номер карты",
        "Карта держателя",
        "Реквизиты дебетовой карты",
        "Цифры на лицевой стороне карты",
        "Номер операции по карте",
        "Штрихкод товара",
    ),
    "BANK_ACCOUNT": (
        20,
        "Расчётный счёт",
        "Банковские реквизиты",
        "Зарплатный счёт работника",
        "Для зачисления зарплаты",
        "Код банковского перевода",
        "Счёт на оплату ремонта",
    ),
}
PROFILES = {
    "base": default(),
    "engine": dict(default(), contextEngine=True),
    "ner": dict(default(), contextEngine=True, ner=True),
}


def number(kind, seed):
    size = CUES[kind][0]
    rng = Random(seed + size * 137)
    check = {"SNILS": valid_snils, "INN": valid_inn, "BANK_CARD": luhn}.get(kind)
    while True:
        v = "00" + "".join(str(rng.randrange(10)) for _ in range(size - 2))
        if not check or check(v) == (seed % 2 == 0):
            return v


def example(uid, family, group, parts, **attrs):
    text = ""
    targets = []
    for part in parts:
        if isinstance(part, str):
            text += part
        else:
            k, v = part
            targets.append((len(text), len(text) + len(v), k))
            text += v
    return dict(id=uid, family=family, group=group, text=text, gold=targets, **attrs)


def cases():
    for index, (kind, (_, *labels)) in enumerate(CUES.items()):
        for i in range(24):
            v = number(kind, i + index * 100)
            val = (kind, v)
            uid = f"{kind}-{i:02}-"
            variants = {
                "direct": [labels[0] + ": ", val],
                "indirect": ["📎 " + labels[2 + i % 2] + " — ", val, "."],
                "newline": [labels[1 + i % 3] + "\n", val],
                "inflected": [
                    "Для проверки. " + labels[3] + ": ",
                    val,
                    ", статус подтверждён.",
                ],
                "damaged": [labels[0] + ": ", (kind, v[0] + "О" + v[2:])],
                "adjacent": [
                    f"ID\t{labels[1 + i % 3]}\t{labels[4 + i % 2]}\nA\t",
                    val,
                    "\t" + v,
                ],
                "reverse": [
                    f"🗂;{labels[4 + i % 2]};{labels[1 + i % 3]}\nТест;{v};",
                    val,
                ],
                "repeat": [labels[0] + ": ", val, "\n" + labels[1] + ": ", val],
                "control_service": [labels[4] + ": " + v],
                "control_product": [labels[5] + ": " + v],
                "control_plain": ["Версия сборки — " + v],
            }
            for f, parts in variants.items():
                yield example(
                    uid + f, f, kind, parts, source=uid[:-1], ocr=f == "damaged"
                )
    for i in range(32):
        email = f"team.{i:02}@example.org"
        phone = f"+1 (202) 555-01{i:02}"
        ru = f"+7 (000) 555-01-{i:02}"
        name = [
            "Иванов Иван Иванович",
            "Петрова Анна Сергеевна",
            "Соколова Дарья Олеговна",
            "Новиков Максим Петрович",
        ][i % 4]
        en = [
            "Olivia Bennett",
            "Gabriel Laurent",
            "Luis García",
            "Emma Smith",
            "Aisha Rahman",
            "Hana Tanaka",
            "Mei Chen",
            "Alexander de Vries",
        ][i % 8]
        for kind, prefix, v in [
            ("EMAIL", "Email: ", email),
            ("PHONE", "Телефон: ", phone),
            ("PHONE", "Контакты РФ: ", ru),
            ("PERSON", "ФИО: ", name),
            ("PERSON", "Full name: ", en),
            (
                "ADDRESS",
                "Адрес проживания: ",
                f"г. Тестов, ул. Синтетическая, д. {i + 1}",
            ),
            ("ORDER_ID", "По номеру заказа ", str(380001 + i)),
            ("CONTRACT_ID", "Номер договора: ", str(160220 + i)),
            ("IP_ADDRESS", "Тестовый адрес ", f"192.0.2.{i + 1}"),
            ("CREDENTIAL", "password=", f"synthetic_fixture_{i:03}_only"),
            ("BIRTH_DATE", "Дата рождения: ", f"{1 + i % 27:02}.{1 + i % 12:02}.1991"),
        ]:
            group = {"Full name: ": "PERSON_INT", "Контакты РФ: ": "PHONE_RU"}.get(
                prefix, kind
            )
            yield example(
                f"fields-{group}-{i}", "fields", group, ["🧾 ", prefix, (kind, v)]
            )
        yield example(
            f"mix-{i}",
            "mixed",
            "MIX",
            [
                "ФИО: ",
                ("PERSON", name),
                "\nТелефон: ",
                ("PHONE", ru),
                "\nПочта: ",
                ("EMAIL", email),
                "\nСНИЛС: ",
                ("SNILS", number("SNILS", 500 + i)),
            ],
        )
        yield example(
            f"rep-{i}",
            "aliases",
            "MIX",
            [
                "✉ ",
                ("EMAIL", email),
                "\nПовтор: ",
                ("EMAIL", email),
                "\nКонтакт: ",
                ("PHONE", phone),
            ],
        )
        for j, t in enumerate(
            [
                f"Смета {i + 2} 050 руб. Дата отчёта 12.02.2026.",
                f"Проверка {i}. Вот Так принято оформлять таблицы.",
                f"Выпуск {i}.4.2, файл SUMMARY.txt, время 14:25.",
                f"Таблица {i}. Total Amount, Project Manager, Test Data.",
                f"Проверка {i}: [PERSON_1_abcdefghijkl] и [PHONE_1_abcdefghijkl]",
            ]
        ):
            yield example(f"clean-{j}-{i}", "neutral", "CLEAN", [t])
    for i in range(24):
        parts = []
        for j in range(60):
            parts.extend(
                [
                    f"Строка {j + 1}. Комментарий к поставке. Статус согласован. Оплата по графику, дата сверки 23.12.2026. Сохраните заголовки.\n"
                ]
            )
            if j % 10 == 0:
                kind = list(CUES)[j // 10]
                parts.extend(
                    [
                        CUES[kind][i % 3 + 1] + ": ",
                        (kind, number(kind, i + 700 + j * 100)),
                        "\n",
                    ]
                )
        yield example(f"long-{i}", "long", "MIX", parts)


def score(case, policy, vault=None):
    text = case["text"]
    start = perf_counter()
    r = evaluate(policy, text, ocr=case.get("ocr", False))
    ms = round((perf_counter() - start) * 1000, 3)
    gold = {tuple(v) for v in case["gold"]}
    found = {(h["start"], h["end"], h["kind"]) for h in r["findings"]}
    protected = set()
    for a, b, _ in found:
        protected.update(range(a, b))
    expected = set()
    cover = Counter()
    for a, b, _ in gold:
        s = set(range(a, b))
        expected.update(s)
        cover["full" if s <= protected else "partial" if s & protected else "miss"] += 1
    row = {
        "id": case["id"],
        "family": case["family"],
        "group": case["group"],
        "ms": ms,
        "action": r["action"],
        "gold": len(gold),
        "tp": len(gold & found),
        "fp": len(found - gold),
        "extra": len(protected - expected),
        "full": cover["full"],
        "partial": cover["partial"],
        "miss": cover["miss"],
        "observed": sorted(found),
    }
    if vault and (ranges := reversible_ranges(r)):
        vault.stdin.write(json.dumps([text, dict(r, ranges=ranges)]) + "\n")
        vault.stdin.flush()
        out = json.loads(vault.stdout.readline())
        row["restore"] = all(out[k] for k in ("repeat", "isolated", "exact"))
        row["alias_count"] = len(out["aliases"])
    return row


def main():
    dataset = list(cases())
    assert len({c["id"] for c in dataset}) == len(dataset)
    (OUT / "cases/long").mkdir(exist_ok=True)
    with (OUT / "cases/text.jsonl").open("w") as out:
        for c in dataset:
            if c["family"] == "long":
                (OUT / f"cases/long/{c['id']}.txt").write_text(c["text"])
            print(json.dumps(c, ensure_ascii=False), file=out)
    with (
        subprocess.Popen(
            ["node", "benchmarks/roundtrip.cjs"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as vault,
        (OUT / "results/text.jsonl").open("w") as out,
    ):
        for key, p in PROFILES.items():
            evaluate(p, "Прогрев 0001234567")
            for c in dataset:
                result = score(c, p, vault if key == "engine" else None)
                print(json.dumps(dict(profile=key, **result)), file=out)
            out.flush()
            print(key, len(dataset), flush=True)


if __name__ == "__main__":
    main()
