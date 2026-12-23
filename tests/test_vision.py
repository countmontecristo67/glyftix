import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from glyftix import browser, vision
from glyftix.personal.policy import default
from glyftix.personal.service import Admin


def words(*items):
    return "header\n" + "\n".join(
        f"5\t1\t1\t1\t1\t{i}\t{20 + 100 * i}\t20\t80\t20\t90\t{item}"
        for i, item in enumerate(items)
    )


class Vision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        buf = io.BytesIO()
        meta = PngImagePlugin.PngInfo()
        meta.add_text("secret", "no metadata")
        Image.new("RGBA", (610, 100), "gray").save(buf, "PNG", pnginfo=meta)
        self.req = {
            "op": "vision",
            "encoded": base64.b64encode(buf.getvalue()).decode(),
            "site": "chatgpt.com",
        }

    def process(self, *passes):
        with patch.object(vision, "recognize", side_effect=passes):
            return browser.handle(self.req, self.root)

    def test_image_fields_are_opt_in_and_only_from_source(self):
        original = words("demo@example.org", "письмо")
        self.assertNotIn("fields", self.process(original, words("письмо")))
        self.req["reversible"] = True
        r = self.process(original, words("поле", "false@example.org"), words())
        self.assertEqual(
            r["fields"],
            [{"value": "demo@example.org", "kind": "EMAIL", "box": (20, 20, 100, 40)}],
        )
        self.assertNotIn("demo@", str(self.admin.journal.rows()))

    def test_image_fields_exclude_sensitive_and_ambiguous_values(self):
        self.req["reversible"] = True
        r = self.process(words("password=synthetic"))
        self.assertNotIn("fields", r)
        text, regions = vision.layout(words("demo@example.org"), (610, 100))
        hit = {"start": 0, "end": len(text), "kind": "EMAIL", "source": "rules"}
        for hits in [
            [dict(hit, kind="BANK_CARD")],
            [hit, dict(hit, kind="USR_PRIVATE")],
        ]:
            result = {"action": "MASK", "count": len(hits), "findings": hits}
            self.assertEqual(vision.label_fields(text, regions, result), [])

    def test_printed_names_require_confident_whole_words(self):
        text = "СНИЛС\nФамилия ИВАНОВ\nИмя ИВАН\nОтчество ИВАНОВИЧ"
        regions = vision.WordRegions()
        for i, match in enumerate(vision.printed_names(text)):
            box = (100, 40 * i, 200, 40 * i + 20)
            regions.append((*match.span(2), box))
            regions.confidence[box] = [95, 55, 93][i]

        def labels(source):
            result = vision.evaluate(
                default(),
                source,
                ocr=True,
                grid_hits=vision.image_hints(source, regions),
            )
            return [f["value"] for f in vision.label_fields(source, regions, result)]

        self.assertEqual(labels(text), ["ИВАНОВ", "ИВАНОВИЧ"])
        self.assertEqual(labels(text + "-123"), ["ИВАНОВ"])
        self.assertEqual(labels(text + "\n112-233-445 95"), [])
        regions.confidence.clear()
        self.assertEqual(labels(text), [])

    def test_single_name_label_stays_on_its_line(self):
        first = (10, 10, 90, 30)
        self.assertEqual(vision.name_box([first, (95, 10, 150, 30)]), (10, 10, 150, 30))
        self.assertEqual(vision.name_box([first, (95, 40, 150, 60)]), first)
        self.assertEqual(vision.name_box([first, (195, 10, 250, 30)]), first)

    def test_multiple_boxes_and_no_metadata(self):
        r = self.process(
            words("Телефон", "+7", "900", "123", "45", "67"), words("Телефон")
        )
        self.assertEqual(r["count"], 1)
        with Image.open(io.BytesIO(base64.b64decode(r["encoded"]))) as img:
            self.assertFalse(img.info)
            self.assertEqual(img.getpixel((40, 30)), (128, 128, 128))
            for x in range(140, 541, 100):
                self.assertEqual(img.getpixel((x, 30)), (0, 0, 0))
        self.assertNotIn("text", r)
        self.assertEqual(self.admin.journal.rows()[0]["masked"], 0)
        browser.handle(
            {
                "op": "incident",
                "site": "chatgpt.com",
                "flag": "masked",
                "event": r["event"],
            },
            self.root,
        )
        self.assertEqual(self.admin.journal.rows()[0]["masked"], 1)

    def test_card_layout(self):
        text = "БАНК\n0000 1234 5678 9/000\n12/30\nTEST HOLDER"
        hints = list(vision.document_hints(text))
        self.assertEqual(
            [(text[a:b], kind) for a, b, kind, _ in hints],
            [
                ("0000 1234 5678 9/000", "BANK_CARD"),
                ("12/30", "BANK_CARD"),
                ("TEST HOLDER", "PERSON"),
            ],
        )
        result = vision.evaluate(default(), text, ocr=True, grid_hits=hints)
        self.assertEqual(result["action"], "BLOCK")
        message = vision.block_message(result, default())
        self.assertIn("Имя + банковские карты", message)
        self.assertNotIn("TEST", message)
        self.assertFalse(list(vision.document_hints(text.replace("12/30", ""))))
        self.assertFalse(list(vision.document_hints(text.replace("БАНК", "СКЛАД"))))

    def test_account_prefix(self):
        text = "Номер счёта: 40000 000 0 0006 1111111"
        p = default()

        def kinds():
            return {h["kind"] for h in vision.evaluate(p, text, ocr=True)["findings"]}

        self.assertEqual(kinds(), {"BANK_ACCOUNT"})
        next(r for r in p["rules"] if r["id"] == "BANK_ACCOUNT")["enabled"] = False
        self.assertIn("BANK_CARD", kinds())

    def test_printed_policy(self):
        text = "Медицинское страхование\nФамилия Примеров\nИмя Тест\nНомер полиса ОМС 4111 1111 1111 1111"
        p = default()

        def check(value):
            return vision.evaluate(
                p, value, ocr=True, grid_hits=list(vision.document_hints(value))
            )

        result = check(text)
        self.assertEqual(result["action"], "MASK")
        self.assertIn("[OMS]", result["masked"])
        self.assertNotIn("Примеров", result["masked"])
        self.assertNotIn("1111", result["masked"])
        self.assertEqual(check(text + "\nКарта 4111 1111 1111 1111")["action"], "BLOCK")
        next(rule for rule in p["rules"] if rule["id"] == "BANK_CARD")["action"] = (
            "BLOCK"
        )
        self.assertEqual(check(text)["action"], "BLOCK")

    def test_block(self):
        p = default()
        next(r for r in p["rules"] if r["id"] == "EMAIL")["action"] = "BLOCK"
        self.admin.request("publish", {"version": 1, "policy": p})
        r = self.process(words("demo@example.org"))
        self.assertNotIn("encoded", r)
        self.assertEqual(self.admin.journal.rows()[0]["stopped"], 1)

    def test_new_words_are_covered_and_checked_again(self):
        r = self.process(
            words("demo@example.org"), words("ок", "test@example.org"), words("ок")
        )
        self.assertEqual(r["count"], 2)
        with Image.open(io.BytesIO(base64.b64decode(r["encoded"]))) as img:
            for x in (40, 140):
                self.assertEqual(img.getpixel((x, 30)), (255, 255, 255))
        self.assertEqual(self.admin.journal.rows()[0]["hits"], 2)

    def test_block_during_recheck(self):
        r = self.process(words("demo@example.org"), words("password=synthetic"))
        self.assertNotIn("encoded", r)
        event = self.admin.journal.rows()[0]
        self.assertEqual((event["stopped"], event["action"]), (1, "BLOCK"))

    def test_persistent_hit_stays_blocked(self):
        same = words("demo@example.org")
        r = self.process(same, same, same)
        self.assertIn("остались", r["error"])
        self.assertNotIn("encoded", r)
        self.assertEqual(self.admin.journal.rows()[0]["stopped"], 1)

    def test_large_native_reply(self):
        request = {"op": "vision", "id": 9, "chunks": True}
        encoded = base64.b64encode(b"a" * 4194304).decode()
        result = {"encoded": encoded, "count": 3}
        frames = list(browser.response_frames(request, result))
        self.assertTrue(
            all(f["id"] == 9 and len(browser.encode(f)) < 1048576 for f in frames)
        )
        self.assertEqual("".join(f["piece"] for f in frames[:-1]), encoded)
        self.assertEqual(frames[-1]["total"], len(encoded))
        self.assertEqual(frames[-1]["count"], 3)
        request.pop("chunks")
        self.assertIn("error", next(browser.response_frames(request, result)))

    def test_fail_closed(self):
        tsv = words("demo@example.org")
        for r in (
            self.process(tsv, tsv, OSError("secret")),
            self.process(words()),
            self.process(tsv.replace("80", "9999")),
            self.process(OSError("secret")),
        ):
            self.assertIn("error", r)
            self.assertNotIn("encoded", r)
            self.assertNotIn("secret", str(r))
