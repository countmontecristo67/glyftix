"""Cross-cell and OCR regressions on small synthetic, unmarked tables."""

import unittest
from unittest.mock import Mock

from glyftix import browser, gateway, scan, vision
from glyftix.personal.policy import default, evaluate
from glyftix.vision_columns import aligned_hints


def ledger(header, values, *, spacing=38):
    records = ["header"]
    for row, (name, code) in enumerate(
        [(header, "Артикул")] + [(v, "0005721694") for v in values]
    ):
        for j, (word, x) in enumerate(((name, 30), (code, 380))):
            records.append(
                f"5\t1\t1\t1\t{row + 1}\t{j}\t{x}\t{20 + row * spacing}\t140\t16\t94\t{word}"
            )
    return vision.layout("\n".join(records), (630, 1400))


class VisionColumns(unittest.TestCase):
    def test_phone_boundaries(self):
        for text in ("7\t0048636334", "8\t0092130801", "7\t123\t456\t78\t90"):
            self.assertFalse(scan(text))
        for value in ("+7 (900) 123-45-67", "+1 202 555 0142", "+44 20 7946 0001"):
            text = f"📑\t7\t{value}\t8"
            phones = [text[h.start : h.end] for h in scan(text) if h.kind == "PHONE"]
            self.assertEqual(phones, [value])

    def test_header_continues_but_not_across_new_section(self):
        values = ["0045917304", "0006123509", "0008537128", "Артикул", "0003562781"]
        text, regions = ledger("Удостоверение личности", values)
        self.assertFalse(list(aligned_hints(text, regions, False)))
        hints = list(aligned_hints(text, regions, True))
        self.assertEqual(
            [(text[a:b], kind) for a, b, kind, _ in hints],
            [(v, "PASSPORT") for v in values[:3]],
        )
        text, regions = ledger("Паспорт", values, spacing=200)
        self.assertFalse(list(aligned_hints(text, regions, True)))

    def test_uncertain_cell_stays_masked(self):
        values = ["0015340986", "0008134175", "001790412", "0018356400"]
        text, regions = ledger("Паспорт РФ", values)
        hints = list(aligned_hints(text, regions, False))
        self.assertEqual([valid for *_, valid in hints], [True, True, False, True])
        self.assertEqual([text[a:b] for a, b, _, _ in hints], values)

    def test_retry_uses_only_label_and_keeps_source_offsets(self):
        text, regions = ledger("PaccpT", ["0045917304", "0006123509"])
        read = Mock(return_value="Паспорт РФ")
        hints = list(aligned_hints(text, regions, False, read))
        read.assert_called_once()
        header = read.call_args.args[0]
        self.assertEqual(text[header.start : header.end], "PaccpT")
        self.assertEqual(
            [(text[a:b], kind) for a, b, kind, _ in hints],
            [("0045917304", "PASSPORT"), ("0006123509", "PASSPORT")],
        )
        for title in (
            "Код партии",
            "Номер анкеты на паспорт",
            "Номер операции по карте",
        ):
            text, regions = ledger(title, ["0045917304", "0006123509"])
            self.assertFalse(list(aligned_hints(text, regions, True, read)))

    def test_never_restore_document_when_policy_excludes_it(self):
        p = default()
        rule = next(r for r in p["rules"] if r["id"] == "PASSPORT")
        rule["enabled"] = False
        text, regions = ledger("Паспорт РФ", ["9001234567", "9007654321"])
        hints = list(aligned_hints(text, regions, False))
        cases = [
            evaluate(p, "Паспорт: 9001234567"),
            evaluate(p, text, ocr=True, regions=regions, grid_hits=hints),
        ]
        for result in cases:
            self.assertTrue(result["findings"])
            self.assertTrue(all(h.get("non_reversible") for h in result["findings"]))
            self.assertFalse(browser.reversible_ranges(result))
        self.assertFalse(vision.label_fields(text, regions, cases[1]))
        aliases = {}
        gateway.mask(text, cases[1], aliases)
        self.assertFalse(aliases)
        rule.update(enabled=True, action="BLOCK")
        self.assertEqual(
            evaluate(p, text, ocr=True, regions=regions, grid_hits=hints)["action"],
            "BLOCK",
        )

    def test_name_cells_never_include_neighbor(self):
        text, regions = ledger("Full name", ["Marta Pérez", "Nina Young"])
        hints = list(aligned_hints(text, regions, False))
        self.assertEqual(
            [(text[a:b], kind) for a, b, kind, _ in hints],
            [("Marta Pérez", "PERSON"), ("Nina Young", "PERSON")],
        )

    def test_scoped_bilingual_labels(self):
        for label in ("Health policy", "Health insurance policy number"):
            text = f"{label}: 0023927816466765"
            self.assertIn("OMS", [h.kind for h in scan(text)])
        for label in ("Policy", "Order", "Health policy status"):
            self.assertNotIn(
                "OMS", [h.kind for h in scan(f"{label}: 0023927816466765")]
            )
        self.assertIn("PERSON", [h.kind for h in scan("Контакт: Jorge Pérez")])
        self.assertNotIn("PERSON", [h.kind for h in scan("Контакт: отдел продаж")])

    def test_colon_in_column_header(self):
        for label, kind, value in [
            ("Паспорт РФ:", "PASSPORT", "0008172645"),
            ("Медкарта:", "MEDICAL_RECORD", "00468"),
        ]:
            text, regions = ledger(label, [value, value])
            self.assertEqual(
                [(text[a:b], k) for a, b, k, _ in aligned_hints(text, regions, False)],
                [(value, kind)] * 2,
            )

    def test_uncertain_name_and_mask_artifact(self):
        text = "Full name: chen Wei"
        regions = [
            (0, 10, (20, 12, 120, 31)),
            (11, 15, (235, 12, 300, 30)),
            (16, 19, (310, 12, 353, 30)),
        ]
        self.assertEqual(
            list(aligned_hints(text, regions, False)), [(11, 19, "PERSON", False)]
        )
        records = ["header"]
        for j, (word, x) in enumerate([("Full name:", 20), ("Ft", 235), ("OK", 580)]):
            records.append(f"5\t1\t1\t1\t1\t{j}\t{x}\t10\t120\t20\t94\t{word}")
        second, _ = vision.layout(
            "\n".join(records), (750, 60), masks=[(230, 8, 355, 36)]
        )
        self.assertIn("Ft\tOK", second)
        self.assertFalse(scan(second))

    def test_identity_column_in_standalone_tables(self):
        for sep in ("\t", ";", ","):
            for label in (
                "Из документа гражданина РФ",
                "По удостоверению личности",
                "Номер удостоверения личности",
            ):
                table = "\n".join(
                    sep.join(row)
                    for row in [
                        ("ID", label, "Артикул"),
                        ("7", "0006108192", "0006108192"),
                        ("8", "0009527016", "0009527016"),
                    ]
                )
                self.assertEqual(
                    [(h.kind, table[h.start : h.end]) for h in scan(table)],
                    [("PASSPORT", "0006108192"), ("PASSPORT", "0009527016")],
                )
                self.assertFalse(
                    scan(table.replace(label, "Код заявки по удостоверению личности"))
                )
