"""Regression cases for ambiguous labels, local context and policy boundaries."""

import unittest
from unittest.mock import patch

from glyftix.browser import reversible_ranges
from glyftix.context_engine import analyze
from glyftix.personal.policy import default, evaluate


class ContextFields(unittest.TestCase):
    def setUp(self):
        self.policy = dict(default(), contextEngine=True)

    def test_scoped_labels_and_offsets(self):
        for text, expected in [
            (
                "Артикул 0000000000, по удостоверению личности 0001183417",
                "Артикул 0000000000, по удостоверению личности [PASSPORT]",
            ),
            (
                "📌 Удостоверение личности 0001183417, артикул 0000000000",
                "📌 Удостоверение личности [PASSPORT], артикул 0000000000",
            ),
            (
                "ПФР прислал номер обращения 00082463107, страховой номер 00078943316",
                "ПФР прислал номер обращения 00082463107, страховой номер [SNILS]",
            ),
            (
                "Страховой номер 00012469027, 00011261257",
                "Страховой номер [SNILS], [SNILS]",
            ),
            ("0004678921, выдан ОВД", "[PASSPORT], выдан ОВД"),
            (
                "ИФНС: номер письма 000567021388. Налоговый идентификатор 000567021388",
                "ИФНС: номер письма 000567021388. Налоговый идентификатор [INN]",
            ),
        ]:
            with self.subTest(text=text):
                self.assertEqual(evaluate(self.policy, text)["masked"], expected)

    def test_local_reference_evidence(self):
        for label in (
            "Талон СФР",
            "Код запроса в ПФР",
            "ID письма из ПФР",
            "Номер почтового отправления СФР",
        ):
            with self.subTest(label=label):
                self.assertFalse(list(analyze(label + ": 00071498361")))
                s = f"{label}\tПенсионный идентификатор\n00071498361\t00071498361"
                self.assertEqual(
                    evaluate(self.policy, s)["masked"], s[:-11] + "[SNILS]"
                )

    def test_keep_explicit_protections(self):
        for kind, text in [
            ("PASSPORT", "Номер заявления на выдачу паспорта: 0041297605"),
            ("BANK_CARD", "Штрихкод: 4242 4242 4242 4242"),
        ]:
            rule = next(r for r in self.policy["rules"] if r["id"] == kind)
            rule["action"] = "BLOCK"
            self.assertEqual(evaluate(self.policy, text)["action"], "BLOCK")
        text = "Код письма: 00000000000. Пенсионный идентификатор: 00014537649"
        rule = next(r for r in self.policy["rules"] if r["id"] == "SNILS")
        rule["action"] = "BLOCK"
        self.assertEqual(evaluate(self.policy, text)["action"], "BLOCK")
        rule["exceptions"] = ["00014537649"]
        self.assertFalse(evaluate(self.policy, text)["count"])

    def test_name_pairs_without_neural_model(self):
        with patch("glyftix.core.entities", side_effect=AssertionError):
            for lead, name in [
                ("Отправь ", "Ивану Егорову"),
                ("Проверил: ", "Роман Седов"),
                ("Reviewer: ", "Tariq Saeed"),
                ("📋 Контакт для связи\n", "Bianca Martínez"),
            ]:
                text = lead + name
                result = evaluate(self.policy, text)
                self.assertEqual(result["masked"], lead + "[PERSON]")
                self.assertEqual(
                    reversible_ranges(result), [[len(lead), len(text), "PERSON"]]
                )
            self.assertFalse(evaluate(default(), "Ивану Егорову")["count"])

    def test_ordinary_phrases_and_cell_boundaries(self):
        for text in (
            "Вот Так",
            "Reviewer: Product Design",
            "Проверил: Sales Manager",
            "Куратор — Отдел Продаж",
            "Ивану\tЕгорову",
            "Ивану Егоровой",
            "Ивану\nЕгорову",
            "Контакт: Служба Поддержки",
        ):
            with self.subTest(text=text):
                self.assertFalse(evaluate(self.policy, text)["count"])

    def test_name_respects_policy(self):
        name = "Ивану Егорову"
        rule = next(r for r in self.policy["rules"] if r["id"] == "PERSON")
        rule["enabled"] = False
        self.assertFalse(evaluate(self.policy, name)["count"])
        rule["enabled"] = True
        self.assertEqual(
            evaluate(self.policy, name + "; паспорт 0045890123")["action"], "BLOCK"
        )
