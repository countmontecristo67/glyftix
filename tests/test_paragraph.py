"""Cross-sentence identifiers, abstention and conflict resolution."""

import json
import unittest
from unittest.mock import patch

from benchmarks.context_engine.fit_paragraph import fit
from glyftix import browser
from glyftix.context_engine import analyze, paragraph
from glyftix.personal.policy import default, evaluate


class ParagraphTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(default(), contextEngine=True)

    def test_artifact(self):
        data = json.loads(paragraph.PATH.read_text())
        self.assertEqual(fit(), data)
        self.addCleanup(paragraph.load.cache_clear)
        for field in (
            {"format": 99},
            {"classes": []},
            {"weights": {}},
            {"weights": dict(data["weights"], bias=[float("nan")] * 7)},
        ):
            paragraph.load.cache_clear()
            with patch.object(paragraph, "PATH") as f:
                f.read_text.return_value = json.dumps({**data, **field})
                with self.assertRaises(ValueError):
                    paragraph.load()

    def test_offsets_and_activation(self):
        value = "0000123456"
        text = (
            "📁 Вчера получил новый документ в МВД. Вот его реквизиты — " + value + "."
        )
        with patch.object(paragraph, "load", side_effect=AssertionError):
            self.assertFalse(evaluate(default(), text)["count"])
        r = evaluate(self.p, text)
        self.assertEqual(r["masked"], text.replace(value, "[PASSPORT]"))
        self.assertEqual(r["findings"][0]["basis"], ["paragraph"])
        self.assertFalse(browser.reversible_ranges(r))
        self.assertFalse(list(analyze(text, ocr=True)))
        self.assertTrue(
            list(analyze("В МВД выдали документ. Он готов. Вот номер 0000123456"))
        )

    def test_unrelated_or_conflicting(self):
        for text in (
            "Оформил документ. Его номер 0000123456",
            "Получил паспорт и ИНН. Его номер 0000123456",
            "У меня паспорт. Номер письма 0000123456",
            "Мой паспорт. Номер пациента 0000123456",
            "Паспорт получен. Номер заказа 0000123456",
            "Паспорт получен.\n\nЕго реквизиты 0000123456",
            "В МВД оформили документ. Поменял тему. Его номер 0000123456",
            "Паспорт получен. Его номер 00001234567890123456",
            "Мне не выдавали паспорт. Его номер 0000123456",
            "Я забрал паспорт.\tЕго реквизиты 0000123456",
        ):
            with self.subTest(text=text):
                self.assertFalse(list(analyze(text)))

    def test_luhn_collision_and_protection(self):
        value = "0070094786915312"
        text = f"Медицинский полис: {value}"
        self.assertEqual(evaluate(self.p, text)["masked"], "Медицинский полис: [OMS]")
        r = evaluate(self.p, f"В клинике выдали полис. Вот его номер {value}")
        self.assertEqual([h["kind"] for h in r["findings"]], ["OMS"])
        self.assertIn("insurance", r["findings"][0]["basis"])
        self.assertEqual(
            evaluate(self.p, f"Номер карты: {value}")["masked"],
            "Номер карты: [BANK_CARD]",
        )
        self.assertEqual(evaluate(self.p, "Иван Петров; " + text)["action"], "BLOCK")
        self.assertEqual(
            evaluate(dict(self.p, thresholds=[45, 75]), text)["action"], "BLOCK"
        )
        card = next(r for r in self.p["rules"] if r["id"] == "BANK_CARD")
        card["action"] = "BLOCK"
        self.assertEqual(evaluate(self.p, text)["action"], "BLOCK")
        card["action"] = "MASK"
        oms = next(r for r in self.p["rules"] if r["id"] == "OMS")
        oms["enabled"] = False
        self.assertEqual(
            evaluate(self.p, text)["masked"], "Медицинский полис: [BANK_CARD]"
        )

    def test_scoped_service_ref(self):
        value = "0006155732"
        for label in (
            "Код центра оформления паспортов",
            "Номер уведомления о готовности паспорта",
            "ID талона на оформление паспорта",
        ):
            text = f"{label}: {value}"
            self.assertFalse(evaluate(self.p, text)["count"])
            self.assertEqual(evaluate(default(), text)["action"], "MASK")
            self.assertEqual(
                evaluate(dict(self.p, thresholds=[40, 60]), text)["action"], "BLOCK"
            )
            self.assertTrue(evaluate(self.p, text, ocr=True)["count"])
        text = f"Код офиса выдачи паспортов: {value}"
        self.assertTrue(evaluate(self.p, text + ". Выдан МВД.")["count"])
        self.assertTrue(evaluate(self.p, text.replace(value, "00 06 155732"))["count"])
        self.assertTrue(evaluate(self.p, "Номер паспорта: " + value)["count"])
        next(r for r in self.p["rules"] if r["id"] == "PASSPORT")["action"] = "BLOCK"
        self.assertEqual(evaluate(self.p, text)["action"], "BLOCK")
