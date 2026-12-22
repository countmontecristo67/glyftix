import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from glyftix.browser import handle
from glyftix.personal.incidents import Journal
from glyftix.personal.policy import default
from glyftix.personal.service import Admin, Agent, encode, save


class Investigation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        self.msg = {
            "op": "scan",
            "site": "chatgpt.com",
            "text": "Не сохраняй контекст. first@example.org и second@example.org",
        }
        self.staged = {}

    def publish(self, enabled=True):
        policy = default()
        if enabled:
            policy["evidenceKey"] = self.admin.request("state", {})["evidencePublic"]
        self.admin.request(
            "publish", {"version": self.admin.data["version"], "policy": policy}
        )

    def call(self, msg, device=None):
        return handle(msg, self.root, device, staged=self.staged)

    def mark(self, event, device=None):
        self.assertTrue(
            self.call(
                {
                    "op": "incident",
                    "site": "chatgpt.com",
                    "event": event,
                    "flag": "masked",
                },
                device,
            )["ok"]
        )

    def test_only_confirmed_and_opted_in(self):
        self.mark(self.call(self.msg)["event"])
        self.assertFalse(self.staged)
        self.publish()
        event = self.call(self.msg)["event"]
        ref = {"device": "local", "id": event}
        with self.assertRaises(ValueError):
            self.admin.request("reveal", ref)
        self.mark(event)
        self.assertFalse(self.staged)
        for data in [
            encode(self.admin.request("incidents", {})),
            self.admin.journal.path.read_bytes(),
            encode(self.admin.snapshot()),
        ]:
            self.assertNotIn(b"first@", data)
            self.assertNotIn(b"evidenceSecret", data)
        reboot = Admin(self.admin.path, self.admin.url)
        self.assertEqual(
            reboot.request("reveal", ref)["values"],
            [["EMAIL", "first@example.org"], ["EMAIL", "second@example.org"]],
        )
        self.assertEqual(reboot.journal.rows()[0]["views"], 1)
        with (
            patch("time.time", return_value=time.time() + 31 * 86400),
            self.assertRaises(ValueError),
        ):
            reboot.request("reveal", ref)

    def test_block_secret_and_draft(self):
        self.publish()
        self.call(dict(self.msg, text="password=private-value first@example.org"))
        self.call({"op": "scan", "text": self.msg["text"]})
        self.assertFalse(self.staged)
        policy = self.admin.data["policy"]
        next(r for r in policy["rules"] if r["id"] == "CREDENTIAL")["enabled"] = False
        self.admin.request("publish", {"version": 2, "policy": policy})
        self.call(dict(self.msg, text="password=private-value first@example.org"))
        self.assertFalse(self.staged)

    def test_disabled_before_mask(self):
        self.publish()
        event = self.call(self.msg)["event"]
        self.publish(False)
        self.mark(event)
        self.assertIsNone(self.admin.journal.rows()[0]["views"])

    def test_device_and_access(self):
        self.publish()
        cfg = self.admin.request("register", {"name": "PC"})
        device = self.root / "web.device.json"
        save(device, cfg)
        agent = Agent(cfg, self.root / (cfg["device"] + ".cache"))
        agent.install(self.admin.snapshot())
        event = self.call(self.msg, device)["event"]
        first = agent.journal.pending()
        self.assertNotIn("sealed", first[0])
        body = {"device": cfg["device"], "version": 2}
        self.admin.sync({**body, "events": first}, cfg["token"])
        self.mark(event, device)
        agent.journal.acknowledge(first)
        batch = agent.journal.pending()
        self.assertIn("sealed", batch[0])
        self.assertNotIn(b"first@", encode(batch))
        self.admin.sync({**body, "events": batch}, cfg["token"])
        agent.journal.acknowledge(batch)
        ref = {"device": cfg["device"], "id": event}
        with self.assertRaises(PermissionError):
            agent.request("reveal", ref)
        with self.assertRaises(ValueError):
            agent.journal.fetch_evidence(cfg["device"], event)
        self.assertEqual(
            self.admin.request("reveal", ref)["values"][0][1], "first@example.org"
        )
        self.assertNotIn("sealed", self.admin.journal.rows()[0])
        self.assertNotIn(b"first@", self.admin.journal.path.read_bytes())

    def test_batch_size(self):
        self.publish()
        event = self.call(self.msg)["event"]
        self.mark(event)
        journal = Journal(self.root, "a" * 16)
        row = self.admin.journal.rows()[0]
        for k in ["device", "views", "last_view"]:
            del row[k]
        journal.insert(
            journal.device,
            [dict(row, id=f"{i:032x}", sealed="A" * 40000) for i in [1, 2]],
        )
        batch = journal.pending()
        self.assertEqual(len(batch), 1)
        journal.acknowledge(batch)
        self.assertEqual(len(journal.pending()), 1)
