import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glyftix import Finding
from glyftix.browser import handle, reversible_ranges
from glyftix.personal.policy import default, evaluate


class ReversibleTests(unittest.TestCase):
    def test_ranges_are_opt_in_and_use_code_points(self):
        with tempfile.TemporaryDirectory() as td:
            request = {"op": "scan", "text": "📨 demo@example.test"}
            root = Path(td)
            self.assertNotIn("ranges", handle(request, root))
            answer = handle(dict(request, reversible=True), root)
            self.assertEqual(answer["ranges"], [[2, len(request["text"]), "EMAIL"]])
            self.assertNotIn("demo@", str(answer))

    def test_mixed_and_blocked(self):
        for text in (
            "password=demo",
            "demo@example.org 4242424242424242",
            "OTP: 900888",
            "паспорт: 00 00 123456",
        ):
            self.assertEqual(reversible_ranges(evaluate(default(), text)), [])
        overlapping = {
            "action": "MASK",
            "masked": "[PERSON]",
            "findings": [
                {"kind": "PERSON", "start": 0, "end": 10},
                {"kind": "EMAIL", "start": 3, "end": 8},
            ],
        }
        self.assertEqual(reversible_ranges(overlapping), [])

    def test_crm_boundaries_and_new_alias_types(self):
        from glyftix.morphology import person_span

        text = "Новиков Артём Михайлович\nТелефон: 123"
        self.assertEqual(person_span(text, 0, text.index(":")), (0, text.index("\n")))
        result = evaluate(
            default(), "Адрес: г. Казань, ул. Тестовая, д. 5. Заказ № 12345678."
        )
        self.assertEqual(result["masked"], "Адрес: [ADDRESS]. Заказ № [ORDER_ID].")
        self.assertEqual(
            evaluate(default(), "Электронный адрес: demo@example.test")["masked"],
            "Электронный адрес: [EMAIL]",
        )
        for kind in ("LOCATION", "ORGANIZATION"):
            alias = f"[{kind}_1_abcdefghijkl]"
            with patch(
                "glyftix.personal.policy.scan",
                return_value=[Finding(1, 8, kind, source="ner")],
            ):
                self.assertEqual(
                    evaluate(default(), alias, aliases=[alias])["count"], 0
                )
                self.assertEqual(evaluate(default(), alias)["count"], 1)

    def test_only_exact_known_aliases(self):
        alias = "[PERSON_1_abcdefghijkl]"
        field = "ФИО: " + alias
        self.assertEqual(evaluate(default(), field, aliases=[alias])["count"], 0)
        self.assertEqual(evaluate(default(), field)["count"], 1)
        self.assertEqual(
            evaluate(default(), field + " Иванов", aliases=[alias])["count"], 1
        )
        self.assertEqual(
            evaluate(default(), "token=" + alias, aliases=[alias])["action"], "BLOCK"
        )
        with patch(
            "glyftix.personal.policy.scan",
            return_value=[Finding(1, 8, "ORGANIZATION", source="ner")],
        ):
            self.assertEqual(evaluate(default(), alias, aliases=[alias])["count"], 0)
            self.assertEqual(evaluate(default(), alias)["count"], 1)
