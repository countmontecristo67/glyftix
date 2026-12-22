import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from glyftix import replies
from glyftix.documents import DocumentError

from openpyxl import Workbook, load_workbook  # isort: skip

KEY = "[EMAIL_1_abcdefghijkl]"


def workbook(text):
    stream = io.BytesIO()
    book = Workbook()
    book.active["B3"] = text
    book.save(stream)
    return stream.getvalue()


class Replies(unittest.TestCase):
    def test_literal_and_repeat(self):
        for value in ["=1+1", "user@example.test"]:
            out, count = replies.restore(workbook(KEY), {KEY: value})
            cell = load_workbook(io.BytesIO(out)).active["B3"]
            self.assertEqual((cell.value, cell.data_type, count), (value, "s", 1))
        out, count = replies.restore(workbook(KEY + " + " + KEY), {KEY: "test"})
        self.assertEqual(count, 2)
        self.assertEqual(
            load_workbook(io.BytesIO(out)).active["B3"].value, "test + test"
        )

    def test_reject_unknown_and_formula(self):
        for value in [KEY + " [EMAIL_2_abcdefghijkl]", "=1+1", "empty"]:
            with self.assertRaises(DocumentError):
                replies.restore(workbook(value), {KEY: "example"})

    def test_local_files(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(Path, "home", return_value=Path(td)),
        ):
            folder = Path(td) / "Downloads"
            folder.mkdir()
            path = folder / "sample.xlsx"
            path.write_bytes(workbook(KEY))
            for bad in ["../sample.xlsx", "/sample.xlsx", "sample.xlsm"]:
                with self.assertRaises(DocumentError):
                    replies.check_name(bad)
            with self.assertRaises(DocumentError):
                replies.process(
                    {
                        "op": "save-reply",
                        "name": path.name,
                        "digest": "changed",
                        "pairs": {KEY: "test"},
                    }
                )
            link = folder / "link.xlsx"
            link.symlink_to(path)
            with self.assertRaises(OSError):
                replies.read_file(link)
            first = replies.publish(path, b"1")
            second = replies.publish(path, b"2")
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_bytes(), b"1")
            self.assertEqual(os.stat(first).st_mode & 0o777, 0o600)

    def test_match_new_download_by_keys_only(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(Path, "home", return_value=Path(td)),
        ):
            folder = Path(td) / "Downloads"
            folder.mkdir()
            (folder / "old.xlsx").write_bytes(workbook(KEY))
            time.sleep(0.025)
            start = time.time() * 1000
            time.sleep(0.025)
            (folder / "Контакты.xlsx").write_bytes(workbook("[EMAIL_2_abcdefghijkl]"))
            (folder / "contacts (1).xlsx").write_bytes(workbook(KEY))
            result = replies.process(
                {"op": "wait-reply", "keys": [KEY], "start": start}
            )
            self.assertEqual(result["name"], "contacts (1).xlsx")
            saved = replies.process(
                {"op": "save-reply", **result, "pairs": {KEY: "test@example.org"}}
            )
            self.assertEqual(saved["saved"], "contacts (1).xlsx")
            self.assertEqual(len(list(folder.iterdir())), 3)
            self.assertIn(KEY, saved["preview"])
            self.assertNotIn("test@example.org", saved["preview"])
            self.assertEqual(
                load_workbook(folder / saved["saved"]).active["B3"].value,
                "test@example.org",
            )

    def test_interrupted_publish(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test.xlsx"
            path.write_bytes(b"old")
            expected = replies.identity(path)
            with (
                patch("glyftix.replies.os.replace", side_effect=OSError()),
                self.assertRaises(OSError),
            ):
                replies.publish(path, b"new", expected=expected)
            self.assertEqual(path.read_bytes(), b"old")
            path.write_bytes(b"newer")
            with self.assertRaises(DocumentError):
                replies.publish(path, b"new", expected=expected)
            self.assertEqual(path.read_bytes(), b"newer")
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_edited_file_is_not_a_new_download(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "old.xlsx"
            path.write_bytes(b"before")
            time.sleep(0.025)
            start = time.time()
            path.write_bytes(workbook(KEY))
            self.assertFalse(replies.born_after(path, start))
