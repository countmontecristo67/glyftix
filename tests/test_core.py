import json
import subprocess
import sys
import unittest

from glyftix import Finding, redact, scan


class Scanner(unittest.TestCase):
    def test_credentials(self):
        for label in (
            "password",
            "pаsswоrd",
            "ПАРОЛЬ",
            "API_KEY",
            "to\u200bken",
            "parol",
        ):
            with self.subTest(label=label):
                text = label + ' = "demo value"'
                self.assertEqual(redact(text, scan(text)), label + " = [CREDENTIAL]")

    def test_unclosed(self):
        text = 'token: "abc def'
        self.assertEqual(redact(text, scan(text)), "token: [CREDENTIAL]")

    def test_phrases(self):
        for word in ("МАЯК", "mayak", "мaяк", "ма\u200bяк"):
            text = "📎 «" + word + "»."
            self.assertEqual(redact(text, scan(text, ["маяк"])), "📎 «[TERM]».")

    def test_positions(self):
        text = "🙂 Ａ＠example.org!"
        self.assertEqual(scan(text), [Finding(2, len(text) - 1, "EMAIL")])
        self.assertEqual(redact(text, scan(text)), "🙂 [EMAIL]!")

    def test_overlapping(self):
        text = "one two three."
        self.assertEqual(redact(text, scan(text, ["one two", "two three"])), "[TERM].")

    def test_nested(self):
        text = 'token="a@example.org"'
        self.assertEqual(redact(text, scan(text)), "token=[CREDENTIAL]")

    def test_negative(self):
        self.assertFalse(scan("Как поменять пароль? Маячок и маячки.", ["маяк", ""]))

    def test_report(self):
        for mode in ([], ["--json"]):
            p = subprocess.run(
                [sys.executable, "-m", "glyftix", *mode],
                input=b"token=demo-value",
                capture_output=True,
                check=False,
            )
            self.assertEqual(p.returncode, 1)
            self.assertNotIn(b"demo-value", p.stdout + p.stderr)
            if mode:
                self.assertEqual(json.loads(p.stdout)["count"], 1)

    def test_invalid_utf8(self):
        p = subprocess.run(
            [sys.executable, "-m", "glyftix"],
            input=b"\xff",
            capture_output=True,
            check=False,
        )
        self.assertEqual(p.returncode, 2)
