import unittest
from unittest.mock import patch

from glyftix import redact, scan
from glyftix.personal.policy import default, evaluate


class Quality(unittest.TestCase):
    def test_tally_not_organization(self):
        for label in ("Загружено", "Обработано"):
            with patch(
                "glyftix.core.entities", return_value=[("ORGANIZATION", 0, len(label))]
            ):
                self.assertFalse(scan(label + " 120 записей", ner=True))
                self.assertTrue(scan(label + " сегодня", ner=True))
        with patch("glyftix.core.entities", return_value=[("ORGANIZATION", 0, 6)]):
            self.assertTrue(scan("Яндекс 120 записей", ner=True))

    def test_exact_names(self):
        for name in (
            "Иванову Ивану Ивановичу",
            "Анной Петровной Ивановой",
            "Петровой Анне Викторовне",
        ):
            with self.subTest(name=name):
                text = "Напиши " + name + " сегодня"
                self.assertEqual(redact(text, scan(text)), "Напиши [PERSON] сегодня")
        for value in (
            "Вот Так Пишут",
            "Петровой Анне Ивановичу",
            "Иванову\nИвану Ивановичу",
        ):
            self.assertFalse(scan(value))

    def test_agreement_overrides_fragmentation(self):
        text = "Петровой Анне Викторовне"
        with patch(
            "glyftix.core.entities",
            return_value=[("PERSON", 0, 8), ("PERSON", 9, len(text))],
        ):
            self.assertEqual(redact(text, scan(text, ner=True)), "[PERSON]")

    def test_issued_tokens_only(self):
        token = "[PHONE_1_abcdefghijkl]"
        p = dict(default(), ner=True)
        for command in ("Перезвони", "Отправь"):
            text = f"{command} {token}"
            with patch("glyftix.core.entities", return_value=[]) as model:
                evaluate(p, text, aliases=[token])
                model.assert_called_once_with(command + " " + " " * len(token))
                evaluate(p, text)
                self.assertEqual(model.call_args.args[0], text)
        with patch("glyftix.core.entities", return_value=[]):
            r = evaluate(p, f"Перезвони {token} и a@example.test", aliases=[token])
            self.assertEqual(r["masked"], f"Перезвони {token} и [EMAIL]")
            self.assertEqual(
                evaluate(p, "password=" + token, aliases=[token])["action"], "BLOCK"
            )

    def test_contacts(self):
        for contact, kind in [
            ("+44 20 7946 0001", "PHONE"),
            ("+33 1 98 76 54 32", "PHONE"),
            ("guest (at) example (dot) org", "EMAIL"),
            ("client [AT] example.net", "EMAIL"),
            ("team@work.example [dot] org", "EMAIL"),
            ("a [собака] example [точка] ru", "EMAIL"),
        ]:
            with self.subTest(contact=contact):
                text = f"📩 {contact}."
                hits = scan(text)
                self.assertEqual(len(hits), 1)
                self.assertEqual(redact(text, hits), f"📩 [{kind}].")
        for negative in (
            "a [at] b",
            "x[at]d[dot]1",
            "a [at]\nexample.org",
            "+44 123",
            "+++44 20 7946 0999",
        ):
            self.assertFalse(scan(negative), negative)

    def test_public_and_private(self):
        p = dict(default(), context=True)
        for public in (
            "Средний оклад 60000 рублей",
            "В вакансии зарплата от 55 до 80 тысяч рублей",
            "Обсудим бюджет нашей семьи в 65000 рублей",
            "Зарплата неизвестна, доставка 450 рублей",
        ):
            self.assertEqual(evaluate(p, public)["action"], "ALLOW")
            self.assertEqual(
                evaluate(p, public + "; password=synthetic")["action"], "BLOCK"
            )
        self.assertEqual(
            evaluate(p, "Оклад по ведомости — 72000 рублей")["action"], "BLOCK"
        )
