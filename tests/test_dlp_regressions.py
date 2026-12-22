import json
import unittest
from unittest.mock import patch

from glyftix import assess, redact, scan


class RegressionTests(unittest.TestCase):
    def test_prefixed_password_and_json(self):
        text = 'SERVICE_DB_PASSWORD="abc123 test"\r\nMODE=dev'
        self.assertEqual(
            redact(text, scan(text)), 'SERVICE_DB_PASSWORD="[CREDENTIAL]"\r\nMODE=dev'
        )
        data = json.dumps({"api_key": 'test\\"key123', "mode": "dev"})
        self.assertEqual(
            json.loads(redact(data, scan(data))),
            {"api_key": "[CREDENTIAL]", "mode": "dev"},
        )

    def test_templates_only(self):
        for text in (
            "password=<PASSWORD>.",
            "api_key=<YOUR_API_KEY>",
            "DB_PASSWORD=${DB_PASSWORD}",
        ):
            self.assertFalse(scan(text))
        for value in (
            "<PASSWORD>123",
            "${PASSWORD}-suffix",
            "${VAR:-abc123}",
            "test123",
        ):
            self.assertEqual(
                assess(scan("SVC_PASSWORD=" + value)).recommendation, "BLOCK"
            )

    def test_bearer(self):
        text = "Authorization: Bearer xyZaBc.def_5-444==\r\nHost: demo.test"
        (hit,) = scan(text)
        self.assertEqual(hit.subtype, "TOKEN")
        self.assertEqual(
            redact(text, [hit]), "Authorization: Bearer [CREDENTIAL]\r\nHost: demo.test"
        )

    def test_login_code(self):
        for prefix in ("OTP: ", "Одноразовый код для входа — ", "код подтверждения "):
            (hit,) = scan(prefix + "001234.")
            self.assertEqual(hit.subtype, "ONE_TIME_CODE")
            self.assertEqual(hit.start, len(prefix))
            self.assertEqual(hit.end, len(prefix) + 6)
        self.assertFalse(scan("Код товара 001234. OTP: 123456789"))

    def test_password_in_sentence(self):
        text = "Пароль нового пользователя — sample123!xx. Следующая строка."
        self.assertEqual(
            redact(text, scan(text)),
            "Пароль нового пользователя — [CREDENTIAL]. Следующая строка.",
        )
        self.assertFalse(scan("Пароль — конфиденциальная информация."))

    def test_phone(self):
        for phone in ("+1 (650) 555-0101", "+16505550101", "+1 650 555 0101"):
            self.assertEqual(redact(phone, scan(phone)), "[PHONE]")
        for phone in ("+1 650 555 01011", "+1 650 055 0101"):
            self.assertFalse(scan(phone))

    def test_csv_offsets(self):
        text = (
            "📎\r\nname,passport_number,passport_series\r\n"
            '"Иван, ""И.""","000001",50 20\r\n'
            "Пётр,000002,5020"
        )
        self.assertEqual(
            redact(text, scan(text)),
            "📎\r\nname,passport_number,passport_series\r\n"
            '"Иван, ""И.""","[PASSPORT]",[PASSPORT]\r\n'
            "Пётр,[PASSPORT],[PASSPORT]",
        )
        self.assertFalse(scan("id,number\n5020,000002"))
        self.assertEqual(len(scan("passport_series;passport_number\n1234;000123")), 2)

    def test_masked_fields_are_stable(self):
        for text in ("ФИО: Иван Иванов", "Адрес проживания: г. Тверь, д. 4"):
            masked = redact(text, scan(text))
            self.assertNotEqual(masked, text)
            self.assertFalse(scan(masked))
            self.assertTrue(scan(masked + " Иванов"))
            self.assertTrue(scan(masked + "; token=synthetic"))

    def test_address_end(self):
        text = "Домашний адрес: г. Тверь, ул. Садовая, д. 4, кв. 6. Потом уточним."
        self.assertEqual(
            redact(text, scan(text)), "Домашний адрес: [ADDRESS]. Потом уточним."
        )

    def test_command_and_name(self):
        text = "Переведи Ивану Иванову"
        with patch(
            "glyftix.core.entities",
            return_value=[("PERSON", 0, 8), ("PERSON", 9, len(text))],
        ):
            self.assertEqual(redact(text, scan(text, ner=True)), "Переведи [PERSON]")
        with patch("glyftix.core.entities", return_value=[("PERSON", 0, 5)]):
            self.assertEqual(scan("Роман пишет", ner=True)[0].kind, "PERSON")

    def test_role_does_not_escalate_account(self):
        text = "Менеджер просит счёт получателя 12345678901234567890"
        with patch("glyftix.core.entities", return_value=[("PERSON", 0, 8)]):
            hits = scan(text, ner=True)
        self.assertEqual(assess(hits).recommendation, "MASK")
        self.assertEqual(
            redact(text, hits), "Менеджер просит счёт получателя [BANK_ACCOUNT]"
        )
