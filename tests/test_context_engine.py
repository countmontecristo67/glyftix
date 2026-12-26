import unittest
from unittest.mock import patch

from benchmarks.context_engine.corpus import SPLITS, cases
from glyftix import browser, gateway, vision
from glyftix.context_engine import analyze, candidates
from glyftix.personal.policy import default, evaluate


class ContextEngine(unittest.TestCase):
    def setUp(self):
        self.p = dict(default(), contextEngine=True)

    def test_reference_fields(self):
        for text in (
            "Номер талона 0012345678, дата выдачи неизвестна.",
            "ПФР прислал номер обращения 00123456789",
            "Счёт банка в архиве, ID файла 00123456789012345678",
            "ИФНС прислала код операции № 0012345678",
        ):
            self.assertFalse(list(analyze(text)), text)
        self.assertTrue(list(analyze("ID файла известен, паспорт 0012345678")))

    def test_isolation(self):
        seen = set()
        for split in SPLITS:
            values = set()
            samples = list(cases(split))
            self.assertEqual(len(samples), 100 * len(SPLITS[split]))
            for c in samples:
                if c.kind:
                    self.assertTrue(
                        any(
                            (v.start, v.end) == (c.start, c.end)
                            for v in candidates(c.text, c.regions)
                        )
                    )
                    values.add(c.text[c.start : c.end])
            self.assertFalse(values & seen)
            seen.update(values)

    def test_contrasts(self):
        for kind, text in [
            ("PASSPORT", "📎 0001234567, выдан МВД"),
            ("INN", "Налогоплательщик — 0012345678"),
            ("OMS", "Медицинский полис — 0000123456789012"),
            ("SNILS", "Пенсионное страхование — 00123456789"),
            ("BANK_CARD", "Карта держателя — 0012345678901234"),
            ("BANK_ACCOUNT", "Банковские реквизиты — 00123456789012345678"),
        ]:
            with self.subTest(kind=kind):
                (p,) = analyze(text)
                self.assertEqual(p.kind, kind)
                self.assertNotIn(text[p.start : p.end], repr(p))
                self.assertIn("[" + kind + "]", evaluate(self.p, text)["masked"])
        for text in [
            "0001234567",
            "Анкета. Номер заказа 0001234567",
            "Дата выдачи 0001234567 ИНН",
            "Сумма 0001234567 руб.",
            "[PHONE_1_abcdefghijkl]",
            "Счётчик 12345\t67890",
        ]:
            self.assertFalse(list(analyze(text)), text)

    def test_table(self):
        text = "Код\tСтраховой номер\tПартия\nA\t00012345678\t00012345678"
        self.assertEqual(
            evaluate(self.p, text)["masked"], text.replace("00012345678", "[SNILS]", 1)
        )
        self.assertEqual(
            evaluate(self.p, "Карта держателя 4242 4242 4242 4242")["count"], 1
        )

    def test_policy(self):
        text = "Дата выдачи 0001234567"
        self.assertEqual(evaluate(default(), text)["action"], "ALLOW")
        self.assertEqual(evaluate(self.p, text)["action"], "MASK")
        self.assertEqual(
            evaluate(self.p, "ФИО: Иван Примеров; " + text)["action"], "BLOCK"
        )
        rule = next(r for r in self.p["rules"] if r["id"] == "PASSPORT")
        rule["exceptions"] = ["0001234567"]
        self.assertEqual(evaluate(self.p, text)["count"], 0)
        rule["enabled"] = False
        self.assertEqual(evaluate(self.p, "Дата выдачи 0001234568")["count"], 0)
        with self.assertRaises(ValueError):
            evaluate(dict(self.p, contextEngine="yes"), text)

    def test_protected_overlap(self):
        text = "9001234567, выдан МВД"
        for enabled in (True, False):
            next(r for r in self.p["rules"] if r["id"] == "PASSPORT")["enabled"] = (
                enabled
            )
            result = evaluate(self.p, text)
            self.assertEqual(browser.reversible_ranges(result), [])
            self.assertEqual(
                vision.label_fields(text, [(0, 10, (0, 0, 50, 20))], result), []
            )
            aliases = {}
            gateway.mask(text, result, aliases)
            self.assertFalse(aliases)

    def test_ocr_header(self):
        text = "Страховой номер\nA 00012345678"
        regions = [
            (0, 15, (150, 10, 300, 30)),
            (16, 17, (10, 40, 25, 60)),
            (18, 29, (150, 40, 300, 60)),
        ]
        self.assertIn(
            "[SNILS]", evaluate(self.p, text, regions=regions, ocr=True)["masked"]
        )
        self.assertFalse(list(analyze(text)))
        with patch(
            "glyftix.context_engine.additions", side_effect=RuntimeError("test")
        ):
            self.assertEqual(evaluate(default(), "password=secret")["action"], "BLOCK")
            with self.assertRaises(RuntimeError):
                evaluate(self.p, text)

    def test_adjacent_repeated_values(self):
        from benchmarks.context_engine.layouts import forms

        for form in forms():
            if form.source != "table":
                continue
            with self.subTest(case=form.uid):
                result = evaluate(self.p, form.text)
                self.assertEqual(result["action"], form.action)
                self.assertEqual(result["masked"], form.expected)
                self.assertEqual(evaluate(self.p, form.expected)["count"], 0)
                self.assertEqual(len(form.cells), len(form.targets))

    def test_indirect_labels_and_service_ids(self):
        for kind, title, size in [
            ("PASSPORT", "Внутренний документ гражданина РФ", 10),
            ("BANK_CARD", "Цифры с лицевой стороны карты", 16),
            ("BANK_ACCOUNT", "На зарплатный счет", 20),
        ]:
            number = "00086954321018721943"[:size]
            self.assertEqual(
                evaluate(self.p, f"{title}: {number}")["masked"], f"{title}: [{kind}]"
            )
        for label in ["Код заявления на выдачу паспорта", "Номер анкеты на паспорт"]:
            self.assertFalse(list(analyze(f"{label}\n0012345678")))
        self.assertTrue(list(analyze("Код анкеты известен, выдан МВД 0012345678")))

    def test_split_passport_columns(self):
        text = '📋,Номер паспорта,Серия,Сумма\r\n"а, б","000012","00 12",500\r\nВ,123456,0012,350'
        result = evaluate(default(), text)
        self.assertEqual(
            result["masked"],
            '📋,Номер паспорта,Серия,Сумма\r\n"а, б","[PASSPORT]","[PASSPORT]",500\r\nВ,[PASSPORT],[PASSPORT],350',
        )
        self.assertEqual(result["count"], 4)
        self.assertEqual(browser.reversible_ranges(result), [])
        for row in ["0012;000123", "0012;0012345;2", "001;123456;2"]:
            self.assertFalse(
                evaluate(self.p, "Серия паспорта РФ;Номер;ID\n" + row)["count"]
            )
        next(rule for rule in self.p["rules"] if rule["id"] == "PASSPORT")["action"] = (
            "BLOCK"
        )
        self.assertEqual(evaluate(self.p, text)["action"], "BLOCK")
