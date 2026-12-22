import json
import subprocess
import sys
import unittest

from glyftix import assess, redact, scan


class Detection(unittest.TestCase):
    def test_examples(self):
        for kind, prefix, value in [
            ("PERSON", "ФИО: ", "Иван Примеров"),
            ("PHONE", "", "+7 (000) 123-45-67"),
            ("PASSPORT", "паспорт: ", "00 00 123456"),
            ("INN", "ИНН: ", "1234567894"),
            ("INN", "ИНН ", "123456789047"),
            ("SNILS", "", "112-233-445 95"),
            ("SNILS", "СНИЛС: ", "11223344595"),
            ("BANK_CARD", "", "4242 4242 4242 4242"),
            ("BANK_ACCOUNT", "счёт: ", "12345678901234567890"),
            ("IP_ADDRESS", "", "192.0.2.10"),
            ("IP_ADDRESS", "", "2001:db8::1"),
            ("MAC_ADDRESS", "", "02:00:00:00:00:01"),
            ("ADDRESS", "адрес проживания: ", "ул. Примерная 2"),
            ("BIRTH_DATE", "дата рождения: ", "29.02.2024"),
            ("CONTRACT_ID", "по номеру договора №", "А-123/45"),
            ("CORPORATE_SECRET", "коммерческая тайна: ", "проект"),
        ]:
            with self.subTest(kind=kind, value=value):
                text = "📎 " + prefix + value
                hits = scan(text)
                self.assertEqual([h.kind for h in hits], [kind])
                self.assertEqual(redact(text, hits), "📎 " + prefix + "[" + kind + "]")

    def test_russian_phones(self):
        for number in (
            "79001234567",
            "9001234567",
            "8 (900) 123 45 67",
            "+7 (900) 123‑45‑67",
            "7 900 123–45–67",
            "(900) 123.45.67",
            "+7 900 123‑45‑67",
            "9\u200b001234567",
        ):
            with self.subTest(number=number):
                text = f"Телефон: {number}."
                self.assertEqual(redact(text, scan(text)), "Телефон: [PHONE].")
        for text in ("19001234567", "790012345678", "1234567890", "900123456"):
            self.assertNotIn("PHONE", [h.kind for h in scan(text)])

    def test_invalid(self):
        for text in [
            "ИНН: 1234567895",
            "ИНН: 123456789048",
            "112-233-445 94",
            "1234 5678 9012 3456",
            "0000000000000000",
            "999.1.1.1",
            "дата рождения: 29.02.2023",
            "Как узнать номер паспорта?",
            "У меня договор с компанией",
            "Заказ 123",
            "Версия 1.2.3",
        ]:
            with self.subTest(text=text):
                self.assertFalse(scan(text))

    def test_subtypes(self):
        for label, subtype in [
            ("API_KEY", "API_KEY"),
            ("пароля", "PASSWORD"),
            ("token", "TOKEN"),
        ]:
            (hit,) = scan(label + "=demo")
            self.assertEqual((hit.kind, hit.subtype), ("CREDENTIAL", subtype))

    def test_risk(self):
        for text, risk, action in [
            ("привет", "NONE", "ALLOW"),
            ("192.0.2.1", "LOW", "INFORM"),
            ("demo@example.org", "MEDIUM", "WARN"),
            ("ФИО: Иван Примеров; demo@example.org", "HIGH", "MASK"),
            ("ФИО: Иван Примеров; паспорт: 0000 123456", "CRITICAL", "BLOCK"),
            ("API_KEY=demo", "CRITICAL", "BLOCK"),
        ]:
            with self.subTest(risk=risk):
                result = assess(scan(text))
                self.assertEqual((result.risk, result.recommendation), (risk, action))

    def test_json(self):
        result = subprocess.run(
            [sys.executable, "-m", "glyftix", "--json"],
            input=b"api_key=synthetic",
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(b"synthetic", result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["recommendation"], "BLOCK")
        self.assertEqual(report["findings"][0]["subtype"], "API_KEY")
