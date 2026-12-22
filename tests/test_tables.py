import base64
import io
import unittest

from glyftix import documents
from glyftix.browser import handle


class Uploads(unittest.TestCase):
    def read(self, kind, data):
        return handle(
            {
                "op": "read-table",
                "kind": kind,
                "encoded": base64.b64encode(data).decode(),
            },
            None,
        )

    def test_csv_quotes(self):
        row = self.read("csv", b'Id;Name;City\r\n1;"a;b";"c,d"\r\n')
        self.assertEqual(row["text"], "Id\tName\tCity\n1\ta;b\tc,d")
        output = handle({"op": "write-table", "kind": "csv", **row}, None)
        self.assertEqual(self.read("csv", base64.b64decode(output["encoded"])), row)

    def test_unsafe_csv(self):
        for text in ["name\n=1+1", "name\n @formula", "name\n-2+2", "abc\rdef"]:
            self.assertIn(
                "error",
                handle(
                    {
                        "op": "write-table",
                        "kind": "csv",
                        "text": text,
                        "delimiter": ",",
                    },
                    None,
                ),
            )

    def test_hidden_and_formulas(self):
        import xlsxwriter

        for mode in ["row", "column", "formula", "extra"]:
            buf = io.BytesIO()
            with xlsxwriter.Workbook(buf, {"in_memory": True}) as book:
                sheet = book.add_worksheet()
                sheet.write_string(0, 0, "synthetic")
                if mode == "row":
                    sheet.set_row(0, None, None, {"hidden": True})
                elif mode == "column":
                    sheet.set_column(0, 0, None, None, {"hidden": True})
                elif mode == "formula":
                    sheet.write_formula(1, 0, "=1+1")
                else:
                    book.add_worksheet()
            self.assertIn("error", self.read("xlsx", buf.getvalue()), mode)

    def test_xlsx_strings(self):
        text = "Name\tValue\nID\t001234\nText\t=1+1"
        result = handle(
            {"op": "write-table", "kind": "xlsx", "text": text, "delimiter": "\t"}, None
        )
        self.assertEqual(documents.extract("xlsx", result["encoded"])["text"], text)
