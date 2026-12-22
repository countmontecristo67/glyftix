import base64
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from glyftix import browser
from glyftix import documents as docs
from glyftix.personal.incidents import Journal


def read(kind, data):
    return browser.handle(
        {"op": "extract", "kind": kind, "encoded": base64.b64encode(data).decode()},
        None,
    )


def office(files):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for name, value in files.items():
            z.writestr(name, value)
    return out.getvalue()


class Documents(unittest.TestCase):
    def test_profile(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            base = home / ".local/share/glyftix"
            binding = base / "browser-profile.json"
            browser.install(home)

            def scan():
                return browser.handle(
                    {"op": "scan", "site": "documents", "text": "demo@example.org"},
                    base,
                    binding=binding,
                )

            self.assertFalse(scan()["logging"])
            self.assertFalse(Journal(base).path.exists())
            browser.install(home, local_personal=True)
            browser.install(home)
            self.assertTrue(scan()["logging"])
            rows = Journal(base).rows()
            self.assertIn("documents", str(rows))
            self.assertNotIn("demo@example.org", str(rows))
            browser.install(home, standalone=True)
            self.assertFalse(scan()["logging"])
            self.assertEqual(Journal(base).rows(), rows)

    def test_roundtrip(self):
        value = "Имя <&>\t[EMAIL_1_abcdefghijkl]\n\nТест\n"
        data = base64.b64decode(docs.export_docx(value)["encoded"])
        self.assertEqual(read("docx", data)["text"], value)
        with ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(len(z.namelist()), 3)
        self.assertEqual(read("csv", value.encode("utf-8-sig"))["text"], value)

    def test_table(self):
        sheet = "xl/worksheets/sheet1.xml"
        files = {
            sheet: f'<worksheet xmlns="{docs.X[1:-1]}"><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>test@example.org</t></is></c></row></sheetData></worksheet>',
            "xl/sharedStrings.xml": f'<sst xmlns="{docs.X[1:-1]}"><si><t>А</t></si></sst>',
        }
        self.assertEqual(read("xlsx", office(files))["text"], "А\t\ttest@example.org")
        files[sheet] = files[sheet].replace("<v>", "<f>1</f><v>")
        self.assertIn("формул", read("xlsx", office(files))["error"])

    def test_reject(self):
        for kind, data in [
            ("docx", b"bad"),
            ("docx", office({"word/document.xml": "<!DOCTYPE a><a/>"})),
            ("txt", b"a" * 12001),
            ("xls", b"abc"),
            ("txt", b"\x00"),
        ]:
            self.assertEqual(list(read(kind, data)), ["error"])

    def test_large_native_frame(self):
        import struct

        raw = browser.encode(
            {
                "op": "extract",
                "kind": "txt",
                "encoded": base64.b64encode(b"a" * 150000).decode(),
            }
        )
        dst = io.BytesIO()
        with patch("glyftix.browser.threading.Thread") as thread:
            browser.serve(
                io.BytesIO(struct.pack("=I", len(raw)) + raw),
                dst,
                None,
                binding=Path("unused"),
            )
            thread.assert_not_called()
        self.assertIn(b"error", dst.getvalue())

    @unittest.skipUnless(
        (docs.OCR_ROOT / "bin/tesseract").exists() or shutil.which("tesseract"),
        "OCR not installed",
    )
    def test_ocr(self):
        from PIL import Image, ImageDraw, ImageFont

        im = Image.new("RGB", (900, 180), "white")
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 48)
        except OSError:
            self.skipTest("DejaVu Sans missing")
        ImageDraw.Draw(im).text(
            (40, 50), "Телефон +7 900 123 45 67", font=font, fill="black"
        )
        for fmt in ["png", "pdf"]:
            if fmt == "pdf" and not shutil.which("pdftoppm"):
                continue
            buf = io.BytesIO()
            im.save(buf, format=fmt)
            r = read(fmt, buf.getvalue())
            self.assertTrue(r.get("ocr"), r)
            self.assertIn("Телефон", r["text"])
            self.assertIn("9001234567", r["text"].replace(" ", ""))
            self.assertGreater(
                browser.handle({"op": "scan", "text": r["text"]}, Path("."))["count"], 0
            )
