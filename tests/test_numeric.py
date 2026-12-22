import base64
import unittest
from unittest.mock import patch

from PIL import Image

from glyftix import redact, scan, vision
from glyftix.personal.policy import NUMERIC_NAMES, default, evaluate


class Numeric(unittest.TestCase):
    def test_context_and_offsets(self):
        for kind, before, value in [
            ("PASSPORT", "по паспорту:|", "00 01 000002"),
            ("PASSPORT", "Паспорт РФ № ", "0001-000002"),
            ("PASSPORT", "паспорт:\r\n  ", "O001 0000O2"),
            ("PASSPORT", "код подразделения: ", "000-111"),
            ("PASSPORT", "", "00 01 000002"),
            ("SNILS", "Страховой номер (СНИЛС): ", "112-233-445 94"),
            ("SNILS", "СНИЛС: ", "11223344594"),
            ("OMS", "полис ОМС: ", "1234 5678 9012 3456"),
            ("MEDICAL_RECORD", "Номер медицинской карты: ", "МК-00012345"),
            ("REGISTRATION_ID", "КПП] ", "000001234"),
            ("REGISTRATION_ID", "ОГРН: ", "0000000001234"),
            ("REGISTRATION_ID", "ОГРНИП: ", "000000000001234"),
            ("BANK_ACCOUNT", "к/с: ", "00000 000 0 0000 0000000"),
            ("BANK_CARD", "номер карты: ", "1234 5678 9012 3456"),
            ("CREDENTIAL", "Секретный код: | ", "AA-00CB-12"),
            ("CREDENTIAL", "Код из СМС: ", "000321"),
        ]:
            with self.subTest(kind=kind, before=before):
                text = "📎 " + before + value + "; ещё текст"
                hits = scan(text)
                self.assertEqual(
                    [(h.kind, text[h.start : h.end]) for h in hits], [(kind, value)]
                )
                safe = redact(text, hits)
                self.assertFalse(scan(safe))

    def test_parts_and_columns(self):
        for text, expected in [
            (
                "Паспорт: серия 00 01, номер 123456 выдан",
                "Паспорт: серия [PASSPORT], номер [PASSPORT] выдан",
            ),
            ("Паспорт: 0001 № 123456", "Паспорт: [PASSPORT] № [PASSPORT]"),
            (
                "Серия паспорта;Номер паспорта;Год\n00 01;000002;2026",
                "Серия паспорта;Номер паспорта;Год\n[PASSPORT];[PASSPORT];2026",
            ),
            (
                "ID\tПаспорт\tОМС\tДата рождения\n42\t0001 000002\t1234567890123456\t01.02.1999",
                "ID\tПаспорт\tОМС\tДата рождения\n42\t[PASSPORT]\t[OMS]\t[BIRTH_DATE]",
            ),
        ]:
            self.assertEqual(redact(text, scan(text)), expected)

    def test_no_guessing(self):
        for s in [
            "Счёт за обед 2450 ₽",
            "112-233-445 94",
            "Код 123456",
            "Артикул: 00 01 000002",
            "Паспорт: 12345678901",
            "Версия 2026.1",
            "номер заказа 1234567890",
            "2026 123456",
            "ИНН: 1234567895",
            "Секретный код отсутствует",
        ]:
            self.assertFalse({h.kind for h in scan(s)} - {"ORDER_ID"}, s)
        self.assertEqual([h.kind for h in scan("ИНН] 1234567895", ocr=True)], ["INN"])

    def test_admin_and_legacy_rules(self):
        p = default()
        old = dict(p, rules=[r for r in p["rules"] if r["id"] not in NUMERIC_NAMES])
        text = "ОМС: 1234567890123456"
        self.assertEqual(evaluate(old, text)["masked"], "ОМС: [OMS]")
        rule = next(r for r in p["rules"] if r["id"] == "OMS")
        rule["enabled"] = False
        self.assertEqual(evaluate(p, text)["count"], 0)
        rule.update(enabled=True, action="BLOCK")
        self.assertEqual(evaluate(p, text)["action"], "BLOCK")

    def test_vision_does_not_restore_document(self):
        image = Image.new("RGB", (500, 100), "white")
        encoded = base64.b64encode(vision.raster(image))
        rows = "header\n" + "\n".join(
            f"5\t1\t1\t1\t1\t{i}\t{20 + 100 * i}\t20\t85\t20\t95\t{word}"
            for i, word in enumerate(["Паспорт:|0001", "000002]", "выдан"])
        )
        with patch.object(vision, "recognize", side_effect=[rows, "header"]):
            result = vision.prepare(
                encoded,
                {"policy": default(), "version": 0},
                None,
                None,
                reversible=True,
            )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["fields"], [])
        copy = vision.image_copy(base64.b64decode(result["encoded"]))
        for x in (45, 140):
            self.assertEqual(copy.getpixel((x, 30)), (0, 0, 0))
        self.assertEqual(copy.getpixel((240, 30)), (255, 255, 255))

    def test_aligned_amounts(self):
        rows = "header\n"
        for i, values in enumerate(
            [
                ("ФИО", "Оклад", "Премия", "Дата рождения"),
                ("X", "123 000", "15 000", "01.03.1998"),
                ("Y", "123 000", "15 000", "01.03.1998"),
            ]
        ):
            for j, value in enumerate(values):
                rows += f"5\t1\t1\t1\t{i}\t{j}\t{20 + 140 * j}\t{20 + 30 * i}\t80\t16\t90\t{value}\n"
        text, regions = vision.layout(rows, (600, 120))
        hints = vision.numeric_hints(text, regions)
        for enabled in (False, True):
            result = evaluate(
                dict(default(), context=enabled), text, ocr=True, grid_hits=hints
            )
            kinds = [h["kind"] for h in result["findings"]]
            self.assertEqual(kinds.count("BIRTH_DATE"), 2)
            self.assertEqual(kinds.count("PERSONAL_COMPENSATION"), 4 if enabled else 0)
            self.assertNotIn("BANK_CARD", kinds)
