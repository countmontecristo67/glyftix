"""Frozen synthetic paragraph checks. Each layout uses separate records."""

from collections import Counter

from glyftix.personal.policy import default, evaluate

SUBJECTS = (
    ("PASSPORT", "После переезда мне в МВД заменили документ гражданина", 10),
    ("PASSPORT", "Вчера получил новый документ в МВД", 10),
    ("SNILS", "Уточнил в пенсионном фонде данные страхового свидетельства", 11),
    ("SNILS", "В личном кабинете доступно извещение АДИ-РЕГ", 11),
    ("INN", "В инспекции мне оформили свидетельство налогоплательщика", 12),
    ("INN", "В налоговой подтверждена постановка физлица на учёт", 12),
    (
        "OMS",
        "В страховой переоформили полис обязательного медицинского страхования",
        16,
    ),
    ("OMS", "Из поликлиники забрала медицинскую страховку", 16),
    ("BANK_CARD", "На днях перевыпустили дебетовую карточку", 16),
    ("BANK_CARD", "Курьер доставил банковский пластик для покупок", 16),
    ("BANK_ACCOUNT", "В отделении открыли расчётный счёт для фирмы", 20),
    ("BANK_ACCOUNT", "Для перечисления зарплаты банк завёл отдельный счёт", 20),
)
LAYOUTS = (
    ("Вот его реквизиты", "Номер почтового отправления"),
    ("Всё готово. Переписываю номер", "Заодно оплатил заказ. Его номер"),
    ("Вот номер из этого документа", "Код записи в очередь"),
    ("Вношу его номер", "ID обращения"),
)


def cases():
    for i, (kind, subject, length) in enumerate(SUBJECTS):
        for j, (positive, control) in enumerate(LAYOUTS):
            number = f"000{50000 + i * 10 + j}684193527046"[:length]
            for label, expected in ((positive, kind), (control, None)):
                yield f"{subject}. {label}: {number}.", number, expected


def run():
    result = Counter()
    policy = dict(default(), contextEngine=True)
    for text, value, kind in cases():
        r = evaluate(policy, text)
        if kind:
            result["targets"] += 1
            result["exact"] += (
                len(r["findings"]) == 1
                and r["findings"][0]["kind"] == kind
                and r["masked"] == text.replace(value, f"[{kind}]")
            )
            result["miss"] += not r["count"]
        else:
            result["controls"] += 1
            result["alarms"] += bool(r["count"])
    return dict(result)


if __name__ == "__main__":
    print(run())
