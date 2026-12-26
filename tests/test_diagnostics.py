"""Incident metadata is bounded, validated and independent of value collection."""

import json
import tempfile
import time
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from glyftix.browser import handle
from glyftix.personal.incidents import Journal, validate_event
from glyftix.personal.policy import default, evaluate
from glyftix.personal.service import Admin


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        self.policy = dict(default(), contextEngine=True)
        self.admin.request("publish", {"version": 1, "policy": self.policy})

    def test_private_summary_and_groups(self):
        text = "Анонимный источник получил документ в МВД. Вот его номер 0005312907"
        result = handle({"op": "scan", "site": "chatgpt.com", "text": text}, self.root)
        ref = {"device": "local", "id": result["event"]}
        d = self.admin.request("case", ref)["details"]
        self.assertEqual(d["channel"], "message")
        self.assertEqual(d["score"], 65)
        self.assertEqual(
            d["groups"], [["PASSPORT", "context_engine", ["paragraph"], 1, "medium"]]
        )
        self.assertNotIn("0005312907", json.dumps(d))
        self.assertNotIn("Анонимный".encode(), self.admin.journal.path.read_bytes())
        self.assertNotIn(b"0005312907", self.admin.journal.path.read_bytes())
        result = handle(
            {
                "op": "scan",
                "site": "chatgpt.com",
                "text": "a@example.org\nb@example.org",
                "table": True,
            },
            self.root,
        )
        d = self.admin.request("case", dict(ref, id=result["event"]))["details"]
        self.assertEqual(d["channel"], "table")
        self.assertEqual(d["groups"][0][3], 2)

    def test_queue_and_legacy_events(self):
        device = "a" * 16
        j = Journal(self.root, device)
        result = evaluate(self.policy, "Иван Петров")
        eid = j.record("gateway", 3, result)
        batch = j.pending()
        self.assertEqual(batch[0]["details"]["channel"], "gateway")
        validate_event(batch[0])
        for bad in (
            {"score": 101},
            {"score": True},
            {"groups": [["PERSON", "rules", ["sensitive"], 1]]},
            {"channel": "private text"},
            {"text": "raw"},
            {"groups": []},
        ):
            item = deepcopy(batch[0])
            item["details"].update(bad)
            with self.assertRaises(ValueError):
                validate_event(item)
        self.admin.journal.insert(device, batch)
        j.mark("gateway", eid, "masked")
        self.admin.journal.insert(device, j.pending())
        self.assertEqual(len(self.admin.journal.rows()), 1)
        ref = {"device": device, "id": eid}
        self.assertEqual(
            self.admin.request("case", ref)["details"]["channel"], "gateway"
        )
        old = dict(batch[0], id="b" * 32)
        old.pop("details")
        self.admin.journal.insert(device, [old])
        self.assertIsNone(
            self.admin.request("case", dict(ref, id=old["id"]))["details"]
        )
        with (
            patch("time.time", return_value=time.time() + 31 * 86400),
            self.admin.journal.open() as db,
        ):
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM event_details").fetchone()[0], 0
            )
