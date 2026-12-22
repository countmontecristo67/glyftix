import unittest

from glyftix.personal.policy import default, evaluate, validate


class Context(unittest.TestCase):
    def test_legacy_and_limits(self):
        p = default()
        del p["context"], p["thresholds"]
        text = "Наш бюджет — 4 млн руб."
        self.assertEqual(evaluate(p, text)["action"], "ALLOW")
        for limits in ([90, 50], [1, 1], [0, 60], [10, 101], [True, 10], [], {}, False):
            with self.assertRaises(ValueError):
                validate(dict(p, thresholds=limits))
        with self.assertRaises(ValueError):
            validate(dict(p, context=1))

    def test_semantics(self):
        text = "📝 Наш бюджет — 4 млн руб."
        p = default()
        self.assertEqual(evaluate(p, text)["action"], "ALLOW")
        p["context"] = True
        r = evaluate(p, text)
        self.assertEqual((r["score"], r["action"], r["masked"]), (90, "BLOCK", None))
        (hit,) = r["findings"]
        self.assertEqual(text[hit["start"] : hit["end"]], "4 млн руб")
        self.assertEqual(evaluate(p, "Учебный пример: " + text)["score"], 0)
        self.assertEqual(
            evaluate(p, "Учебный пример: password=demo")["action"], "BLOCK"
        )
        rule = next(r for r in p["rules"] if r["id"] == "CORPORATE_SECRET")
        rule["exceptions"] = ["4 млн руб"]
        self.assertEqual(evaluate(p, text)["count"], 0)
        rule["enabled"] = False
        self.assertEqual(evaluate(p, "Наш бюджет 58000 рублей")["score"], 0)
        self.assertEqual(evaluate(p, "Оклад специалиста 58000 рублей")["score"], 90)

    def test_thresholds(self):
        p = default()
        text = "qa@example.test +7 (000) 555-01-02"
        r = evaluate(p, text)
        self.assertEqual((r["score"], r["action"]), (50, "MASK"))
        self.assertEqual(evaluate(dict(p, thresholds=None), text)["action"], "WARN")
        self.assertEqual(
            evaluate(dict(p, thresholds=[25, 50]), text)["action"], "BLOCK"
        )
        self.assertEqual(evaluate(p, "qa@example.test " * 9)["score"], 35)
        self.assertEqual(
            evaluate(dict(p, context=True, thresholds=[98, 99]), "Оклад 45000 рублей")[
                "action"
            ],
            "BLOCK",
        )
        self.assertEqual(evaluate(p, "password=synthetic")["score"], 100)

    def test_combination_ceiling(self):
        r = evaluate(
            default(), "ФИО: Иванов Пётр Сергеевич\nqa@example.org +7 (000) 555-01-02"
        )
        self.assertEqual((r["action"], r["score"]), ("MASK", 85))
