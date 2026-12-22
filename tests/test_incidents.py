import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from glyftix.browser import handle
from glyftix.personal.__main__ import server
from glyftix.personal.incidents import Journal
from glyftix.personal.policy import default, rule
from glyftix.personal.service import Admin, Agent, save
from glyftix.risk import Risk


class IncidentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        self.msg = {
            "op": "scan",
            "site": "chatgpt.com",
            "text": "password=private-value",
        }

    def rows(self):
        return self.admin.request("incidents", {})["events"]

    def test_scopes_and_data_minimization(self):
        for msg in (
            {"op": "scan", "text": "password=secret"},
            dict(self.msg, text="hello"),
        ):
            handle(msg, self.root)
        self.admin.request("test", {"text": "password=secret", "policy": default()})
        self.assertEqual(self.rows(), [])
        policy = default()
        policy["rules"].append(
            rule("USR_X", "Confidential", Risk.HIGH, "dictionary", "projectname")
        )
        self.admin.request("publish", {"policy": policy, "version": 1})
        r = handle(dict(self.msg, text="projectname password=private-value"), self.root)
        for _ in range(2):
            handle(
                {
                    "op": "incident",
                    "site": "chatgpt.com",
                    "event": r["event"],
                    "flag": "stopped",
                },
                self.root,
            )
        (row,) = self.rows()
        self.assertEqual(row["categories"], "CUSTOM,PASSWORD")
        self.assertEqual(row["stopped"], 1)
        self.assertEqual(row["version"], 2)
        for value in (b"private-value", b"projectname", b"Confidential", b"USR_X"):
            self.assertNotIn(value, self.admin.journal.path.read_bytes())

    def test_restoration_metadata_sync(self):
        http = server(self.admin, 0, True)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        self.admin.url = http.url.split("/#")[0]
        cfg = self.admin.request("register", {"name": "Browser"})
        device = self.root / "browser.device.json"
        save(device, cfg)
        # Native host reads the cached policy for an enrolled browser.
        agent = Agent(cfg, self.root / (cfg["device"] + ".cache"))
        agent.refresh()
        msg = {
            "op": "restored",
            "site": "chat.deepseek.com",
            "kinds": ["PHONE", "PERSON", "PHONE"],
        }
        for kinds in ([], ["TOKEN"], ["[PHONE_1_abcdefghijkl]"], ["PHONE"] * 41):
            self.assertIn("error", handle(dict(msg, kinds=kinds), self.root, device))
        self.assertEqual(agent.journal.pending(), [])
        self.assertIn("event", handle(msg, self.root, device))
        batch = agent.journal.pending()
        self.assertEqual(len(batch), 1)
        agent.refresh()
        self.assertFalse(agent.journal.pending())
        (row,) = self.rows()
        self.assertEqual(
            (row["device"], row["action"], row["categories"], row["hits"]),
            (cfg["device"], "RESTORE", "PERSON,PHONE", 3),
        )
        self.assertNotIn("abcdefghijkl", str(row))

    def test_limit_and_expiry(self):
        with patch("glyftix.personal.incidents.CAP", 2):
            for _ in range(3):
                handle(self.msg, self.root)
        self.assertEqual(len(self.rows()), 2)
        with patch("time.time", return_value=time.time() + 31 * 86400):
            self.assertEqual(self.rows(), [])

    def test_bad_store_does_not_weaken_decision(self):
        with patch.object(Journal, "record", side_effect=sqlite3.OperationalError):
            r = handle(self.msg, self.root)
            self.assertEqual(r["action"], "BLOCK")
            self.assertTrue(r["auditError"])

    def test_queue_and_auth(self):
        http = server(self.admin, 0, True)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        self.admin.url = http.url.split("/#")[0]
        cfg = self.admin.request("register", {"name": "PC"})
        file = self.root / "device.json"
        save(file, cfg)
        agent = Agent(cfg, self.root / (cfg["device"] + ".cache"))
        agent.refresh()
        r = handle(self.msg, self.root, file)
        batch = agent.journal.pending()
        self.assertEqual(len(batch), 1)
        self.assertEqual(self.rows(), [])
        with self.assertRaises(PermissionError):
            agent.request("incidents", {})
        body = {"device": cfg["device"], "version": 1, "events": batch}
        with self.assertRaises(PermissionError):
            self.admin.sync(body, "wrong")
        for extra in (
            {"text": "secret"},
            {"categories": "=formula"},
            {"site": "unlisted.test"},
            {"device": "local"},
        ):
            with self.assertRaises(ValueError):
                self.admin.sync(
                    dict(body, events=[{**batch[0], **extra}]), cfg["token"]
                )
        self.assertEqual(self.rows(), [])
        with patch.object(
            self.admin.journal, "insert", side_effect=sqlite3.OperationalError
        ):
            agent.refresh()
            self.assertTrue(agent.online)
            self.assertTrue(agent.journal.pending())
        self.admin.sync(body, cfg["token"])
        handle(
            {
                "op": "incident",
                "site": "chatgpt.com",
                "event": r["event"],
                "flag": "stopped",
            },
            self.root,
            file,
        )
        agent.journal.acknowledge(batch)
        self.assertEqual(len(agent.journal.pending()), 1)
        agent.refresh()
        self.assertTrue(agent.online)
        self.assertFalse(agent.journal.pending())
        (row,) = self.rows()
        self.assertEqual(row["device"], cfg["device"])
        self.assertEqual(row["stopped"], 1)
        self.admin.request("revoke", cfg)
        handle(self.msg, self.root, file)
        agent.refresh()
        self.assertTrue(agent.journal.pending())
        self.assertTrue(agent.request("state", {})["denied"])
        self.assertEqual(len(self.rows()), 1)
