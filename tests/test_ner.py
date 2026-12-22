import json
import subprocess
import sys
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from glyftix import assess, redact, scan
from glyftix.detectors.ner import NERError


class OptionalTests(unittest.TestCase):
    def test_default_does_not_load_model(self):
        with patch("glyftix.detectors.ner._load") as load:
            self.assertFalse(scan("Иван Петров"))
            load.assert_not_called()

    def test_title_case_filter(self):
        for phrase in (
            "Вот Так",
            "Очень Важно",
            "Добрый День",
            "Мой Друг",
            "Большое Спасибо",
            "Вот",
            "Так",
        ):
            with (
                self.subTest(phrase=phrase),
                patch(
                    "glyftix.core.entities",
                    return_value=[("PERSON", 2, len(phrase) + 2)],
                ),
            ):
                self.assertFalse(scan("я " + phrase, ner=True))

    def test_name_evidence(self):
        for name in (
            "Вера",
            "Роман Белый",
            "Ян Ли",
            "Ли Вэй",
            "Анна-Мария",
            "Пётр Тихолесов",
            "Н. В. Гоголь",
            "John Smith",
        ):
            with (
                self.subTest(name=name),
                patch("glyftix.core.entities", return_value=[("PERSON", 0, len(name))]),
            ):
                self.assertEqual(redact(name, scan(name, ner=True)), "[PERSON]")

    def test_unavailable_model(self):
        with (
            patch("glyftix.detectors.ner._load", side_effect=ImportError),
            self.assertRaises(NERError),
        ):
            scan("Иван Петров", ner=True)


@unittest.skipUnless(find_spec("natasha"), "install requirements-ner.txt")
class ModelTests(unittest.TestCase):
    def test_title_case_draft(self):
        text = "я напишу Вот Так"
        self.assertEqual(redact(text, scan(text, ner=True)), text)
        sentence = text + " и отправлю Ивану Петрову"
        self.assertEqual(
            redact(sentence, scan(sentence, ner=True)), text + " и отправлю [PERSON]"
        )
        email = text + " demo@example.test"
        self.assertEqual(redact(email, scan(email, ner=True)), text + " [EMAIL]")
        command = "Напиши Иван Петров в середине предложения"
        self.assertEqual(
            redact(command, scan(command, ner=True)),
            "Напиши [PERSON] в середине предложения",
        )

    def test_combined(self):
        text = "Отправь договор Ивану Петрову на почту demo@example.org."
        hits = scan(text, ner=True)
        self.assertEqual([h.source for h in hits], ["ner", "rules"])
        self.assertEqual(assess(hits).risk, "HIGH")
        self.assertEqual(
            redact(text, hits), "Отправь договор [PERSON] на почту [EMAIL]."
        )

    def test_deduplication(self):
        text = "ФИО: Иван Примеров"
        self.assertEqual(scan(text, ner=True), scan(text))

    def test_window(self):
        text = "📨 Позвони Ивану Петрову."
        self.assertEqual(redact(text, scan(text, ner=True)), "📨 Позвони [PERSON].")
        self.assertFalse(scan("  ", ner=True))

    def test_cli(self):
        result = subprocess.run(
            [sys.executable, "-m", "glyftix", "--ner", "--json"],
            input="Мария Соколова работает в компании Яндекс в Москве.",
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Мария", result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["ner"])
        self.assertEqual(
            [h["kind"] for h in report["findings"]],
            ["PERSON", "ORGANIZATION", "LOCATION"],
        )
