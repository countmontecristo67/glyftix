import unittest
from unittest.mock import patch

from benchmarks.context_engine.audit import PROBES
from glyftix.context_engine import analyze
from glyftix.context_engine.lexical import classify, load
from glyftix.personal.policy import default, evaluate


class LexicalTests(unittest.TestCase):
    def test_numeric_scope_and_offsets(self):
        for kind, label, size in [
            ("PASSPORT", "Загранпаспорт", 10),
            ("SNILS", "АДИ-РЕГ", 11),
            ("INN", "ФНС", 12),
            ("OMS", "ЕНП", 16),
            ("BANK_CARD", "Кредитка", 16),
            ("BANK_ACCOUNT", "Для перечисления средств", 20),
        ]:
            with self.subTest(kind=kind):
                value = "00123456789012345678"[:size]
                for text in (
                    f"📄 {label} — {value}",
                    f"ID;{label};Артикул\n1;{value};{value}",
                    f"{label}\n{value}",
                ):
                    (hit,) = analyze(text)
                    self.assertEqual(
                        (hit.kind, hit.start, hit.end, hit.reasons),
                        (
                            kind,
                            text.index(value),
                            text.index(value) + size,
                            ("lexical",),
                        ),
                    )
                    self.assertNotIn(value, repr(hit))

    def test_abstain(self):
        for label in (
            "Счёт",
            "Налоговая декларация",
            "Код отделения СФР",
            "Лицевой счет",
            "Задолженность ФНС",
            "Номер обращения в ФНС",
            "Произвольное поле",
            "Артикул кредитки",
            "ID операции Visa",
        ):
            for n in (10, 11, 12, 16, 20):
                self.assertFalse(
                    list(analyze(label + " " + "00123456789012345678"[:n])), label
                )
        self.assertFalse(list(analyze("ЕНП 0012345678")))

    def test_policy_isolation(self):
        with patch("glyftix.context_engine.lexical.load", side_effect=RuntimeError):
            self.assertEqual(evaluate(default(), "ЕНП 0012345678901234")["count"], 0)
        for k, text in PROBES:
            hits = evaluate(dict(default(), contextEngine=True), text)["findings"]
            self.assertEqual([h["kind"] for h in hits], [k] if k else [])

    def test_artifact(self):
        self.assertTrue(all(len(v) == 7 for v in load()["weights"].values()))
        self.assertIsNone(classify("1234567890"))
        with patch("glyftix.context_engine.lexical.PATH") as path:
            path.read_text.return_value = '{"format":0}'
            load.cache_clear()
            with self.assertRaises(ValueError):
                load()
