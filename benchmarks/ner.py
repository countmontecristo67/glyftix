"""Small synthetic smoke comparison, not a held-out evaluation."""

from glyftix import scan

CASES = [
    (
        "Отправь договор Ивану Петрову на почту demo@example.org.",
        [("PERSON", "Ивану Петрову")],
    ),
    (
        "Мария Соколова работает в компании Яндекс в Москве.",
        [
            ("PERSON", "Мария Соколова"),
            ("ORGANIZATION", "Яндекс"),
            ("LOCATION", "Москве"),
        ],
    ),
    ("Созвонись с Анной Смирновой завтра.", [("PERSON", "Анной Смирновой")]),
    (
        "Иван Петров передал отчёт Анне Соколовой.",
        [("PERSON", "Иван Петров"), ("PERSON", "Анне Соколовой")],
    ),
    ("У меня встреча с Алексеем Ивановым.", [("PERSON", "Алексеем Ивановым")]),
    ("ФИО: Иван Примеров", [("PERSON", "Иван Примеров")]),
    ("Пётр живёт в Казани.", [("PERSON", "Пётр"), ("LOCATION", "Казани")]),
    ("Составь письмо для ивана петрова.", [("PERSON", "ивана петрова")]),
    ("Нужно отправить договор клиенту.", []),
    ("📨 Позвони Ивану Петрову.", [("PERSON", "Ивану Петрову")]),
    ("привет", []),
]


def evaluate(**options):
    tp = fp = fn = 0
    for text, labels in CASES:
        expected = {
            (kind, text.index(word), text.index(word) + len(word))
            for kind, word in labels
        }
        actual = {
            (h.kind, h.start, h.end)
            for h in scan(text, **options)
            if h.kind in {"PERSON", "LOCATION", "ORGANIZATION"}
        }
        tp += len(expected & actual)
        fp += len(actual - expected)
        fn += len(expected - actual)
    print(
        f"TP={tp} FP={fp} FN={fn} precision={tp / (tp + fp) if tp + fp else 0:.1%} recall={tp / (tp + fn):.1%}"
    )


if __name__ == "__main__":
    evaluate()
    evaluate(ner=True)
