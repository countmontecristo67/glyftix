import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from glyftix.browser import handle
from glyftix.personal import cases
from glyftix.personal.policy import default
from glyftix.personal.service import Admin


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        self.request = self.admin.request
        self.call = self.admin.delegated
        self.reader = self.issue("observer")["token"]
        self.writer = self.issue("analyst")["token"]

    def issue(self, role):
        return self.request("issue", {"name": "Тест", "role": role})

    def event(self, text="demo@example.org"):
        staged = {}
        event = handle(
            {"op": "scan", "site": "chatgpt.com", "text": text},
            self.root,
            staged=staged,
        )["event"]
        handle(
            {"op": "incident", "site": "chatgpt.com", "event": event, "flag": "masked"},
            self.root,
            staged=staged,
        )
        return {"id": event, "device": "local"}

    def test_scopes_and_expiry(self):
        with self.assertRaises(ValueError):
            self.issue("admin")
        for token in [self.reader, self.writer]:
            state = self.call(token, "state", {})
            self.assertNotIn("policy", state)
            for route in [
                "publish",
                "register",
                "issue",
                "access",
                "withdraw",
                "test",
                "sync",
            ]:
                with self.assertRaises(PermissionError):
                    self.call(token, route, {"role": "admin"})
        for route in ["review", "reveal"]:
            with self.assertRaises(PermissionError):
                self.call(self.reader, route, {"role": "analyst"})
        link = self.issue("analyst")
        self.assertTrue(
            all("token" not in entry for entry in self.request("access", {}))
        )
        self.request("withdraw", {"id": link["id"]})
        with self.assertRaises(PermissionError):
            self.call(link["token"], "state", {})
        with patch("time.time", return_value=time.time() + cases.TTL + 1):
            with self.assertRaises(PermissionError):
                self.call(self.writer, "incidents", {})
            self.assertEqual(self.request("access", {}), [])

    def test_history_and_retention(self):
        ref = self.event()
        update = dict(ref, revision=0, status="false_positive", note="")
        with self.assertRaises(ValueError):
            self.call(self.writer, "review", update)
        update["note"] = "Проверка"
        data = self.call(self.writer, "review", update)
        self.assertEqual(data["history"][0]["role"], "analyst")
        with self.assertRaises(ValueError):
            self.request("review", update)
        update.update(revision=data["revision"], status="closed")
        self.request("review", update)
        self.assertEqual(self.call(self.reader, "case", ref)["history"], [])
        reboot = Admin(self.admin.path, self.admin.url)
        with self.assertRaises(PermissionError):
            reboot.delegated(self.writer, "state", {})
        self.assertEqual(len(reboot.request("case", ref)["history"]), 2)
        self.assertEqual(
            reboot.request("incidents", {})["events"][0]["review"], "closed"
        )
        with (
            patch("time.time", return_value=time.time() + 31 * 86400),
            reboot.journal.open() as db,
        ):
            self.assertEqual(
                db.execute("SELECT count(*) FROM reviews").fetchone()[0], 0
            )

    def test_reveal_reason(self):
        self.request(
            "publish",
            {
                "version": 1,
                "policy": dict(default(), evidenceKey=self.admin.evidence_public),
            },
        )
        ref = self.event()
        with self.assertRaises(ValueError):
            self.call(self.writer, "reveal", ref)
        values = self.call(self.writer, "reveal", dict(ref, reason="Проверка"))
        self.assertEqual(values["values"], [["EMAIL", "demo@example.org"]])
        data = self.request("case", ref)
        self.assertEqual(data["history"][0]["note"], "Проверка")
        self.assertEqual(data["revision"], 0)
        self.assertNotIn("demo@", str(data))
        self.assertNotIn("views", self.call(self.reader, "incidents", {})["events"][0])

    def test_related_and_historical_rules(self):
        prior = [self.event() for _ in range(6)]
        self.event("+7 999 123 45 67")
        ref = self.event()
        policy = default()
        next(r for r in policy["rules"] if r["id"] == "EMAIL")["enabled"] = False
        self.request("publish", {"version": 1, "policy": policy})
        data = self.request("case", ref)
        self.assertIn("Электронная почта", data["rules"])
        self.assertEqual(
            [r["id"] for r in data["related"]], [r["id"] for r in prior[:0:-1]]
        )
        self.assertFalse(self.request("case", prior[0])["related"])
