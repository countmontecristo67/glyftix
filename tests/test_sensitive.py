import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glyftix import scan
from glyftix.personal.incidents import Journal
from glyftix.personal.policy import CONTEXT_NAMES, default, evaluate, validate


class Sensitive(unittest.TestCase):
    def setUp(self):
        self.p = dict(default(), context=True)

    def test_phrase_boundaries(self):
        examples = [
            (
                "HEALTH_INFO",
                "По справке ",
                "установлен диагноз: анемия",
                ", отпуск продлён.",
            ),
            (
                "PERSONAL_COMPENSATION",
                "С апреля ",
                "должностной оклад 135000 ₽ после уплаты налогов",
                ".",
            ),
            (
                "CORPORATE_SECRET",
                "Решили, что ",
                "мы ликвидируем филиал и переводим инженеров в другой отдел",
                ".",
            ),
            (
                "PROPRIETARY_LOGIC",
                "",
                "Внутренняя формула: умножаем оклад на коэффициент.",
                " Перепиши.",
            ),
        ]
        for kind, before, body, after in examples:
            with self.subTest(kind=kind):
                text = before + body + after
                r = evaluate(self.p, text)
                self.assertEqual(r["action"], "BLOCK")
                self.assertIsNone(r["masked"])
                self.assertIn(
                    (kind, body),
                    [(h["kind"], text[h["start"] : h["end"]]) for h in r["findings"]],
                )
                self.assertEqual(evaluate(default(), text)["action"], "ALLOW")

    def test_legacy_and_independent_rules(self):
        legacy = dict(
            self.p, rules=[r for r in self.p["rules"] if r["id"] not in CONTEXT_NAMES]
        )
        self.assertEqual(
            evaluate(legacy, "Оклад 67000 руб.")["findings"][0]["kind"],
            "CORPORATE_SECRET",
        )
        with self.assertRaises(ValueError):
            validate(dict(self.p, rules=self.p["rules"][1:]))
        self.assertEqual(
            evaluate(legacy, "В справке установлен диагноз: анемия.")["count"], 0
        )
        rule = next(r for r in self.p["rules"] if r["id"] == "HEALTH_INFO")
        rule["enabled"] = False
        self.assertEqual(
            evaluate(self.p, "В справке установлен диагноз: анемия.")["count"], 0
        )

    def test_closed_and_public(self):
        for text in (
            "Врач не подтвердил диагноз.",
            "В справке диагноз: не установлен.",
            "Публичная вакансия: оклад 90000 руб.",
            "Переведи термин «внутренний алгоритм».",
            "Мы открываем филиал в марте.",
        ):
            with self.subTest(text=text):
                self.assertEqual(evaluate(self.p, text)["action"], "ALLOW")
                self.assertEqual(
                    evaluate(self.p, text + " password=example")["action"], "BLOCK"
                )
        for text in (
            "Общий адрес info@example.test",
            "Артикул SKU-4242 4242 4242 4242",
            "Телефон общей линии +7 000 123 45 67",
        ):
            self.assertGreater(evaluate(self.p, text)["count"], 0)

    def test_definitions_and_placeholders(self):
        for token, tail in [("ABC", " означает набор букв"), ("XXXX", "")]:
            with patch(
                "glyftix.core.entities", return_value=[("ORGANIZATION", 0, len(token))]
            ):
                self.assertFalse(scan(token + tail, ner=True))
        with patch("glyftix.core.entities", return_value=[("ORGANIZATION", 0, 3)]):
            self.assertTrue(scan("ABC подписала контракт", ner=True))

    def test_journal(self):
        r = evaluate(self.p, "По справке установлен диагноз: анемия.")
        with tempfile.TemporaryDirectory() as td:
            journal = Journal(Path(td))
            journal.record("chatgpt.com", 1, r)
            (event,) = journal.rows()
            self.assertEqual(event["categories"], "HEALTH_INFO")
            self.assertNotIn("анемия", str(event))
