import unittest

from glyftix import redact, scan


class Morphology(unittest.TestCase):
    def test_cases(self):
        for phrase in (
            "номер заказа",
            "номера заказа",
            "номеру заказа",
            "номером заказа",
            "номере заказа",
            "номерам заказов",
            "нoмеру зaказа",
            "nomeru zakaza",
        ):
            with self.subTest(phrase=phrase):
                text = "📦 " + phrase + "!"
                hits = scan(text, ["номер заказа"])
                self.assertEqual(len(hits), 1)
                self.assertEqual(redact(text, hits), "📦 [TERM]!")

    def test_order(self):
        text = "по номеру заказа №123, для номера заказа: 45-67"
        self.assertEqual(
            redact(text, scan(text)),
            "по номеру заказа №[ORDER_ID], для номера заказа: [ORDER_ID]",
        )

    def test_adj(self):
        for phrase in ("Северному маяку", "северных маяков", "severnogo mayaka"):
            text = "«" + phrase + "»"
            self.assertEqual(redact(text, scan(text, ["Северный маяк"])), "«[TERM]»")

    def test_plural(self):
        text = "Маяки и маячки."
        self.assertEqual(redact(text, scan(text, ["маяк"])), "[TERM] и маячки.")

    def test_labels(self):
        for label in ("пароля", "паролем", "паролями", "токена", "токенов"):
            text = label + ": demo"
            self.assertEqual(redact(text, scan(text)), label + ": [CREDENTIAL]")

    def test_no_value(self):
        self.assertFalse(scan("Как узнать номер заказа? Вопрос о пароле."))
        self.assertFalse(scan("Номер телефона 123, заказчик", ["номер заказа"]))
