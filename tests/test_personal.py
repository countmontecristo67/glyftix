import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from cryptography.exceptions import InvalidSignature

from glyftix.personal.__main__ import server
from glyftix.personal.policy import default, evaluate, rule, validate
from glyftix.personal.service import Admin, Agent, endpoint
from glyftix.risk import Risk


class Policies(unittest.TestCase):
    def test_dictionary(self):
        p = default()
        p["rules"].append(
            rule("USR_X", "Проект", Risk.HIGH, "dictionary", "Северный маяк")
        )
        for text in ["Северного маяка", "Severnyy mayak"]:
            self.assertEqual(evaluate(p, text)["masked"], "[Проект]")

    def test_regex(self):
        p = default()
        r = rule("USR_T", "Документ", Risk.HIGH, "regex", r"DOC-\d{4}")
        p["rules"].append(r)
        self.assertEqual(evaluate(p, "DOC-1234")["action"], "MASK")
        for value in ["(", ".*", r"(?<=abc)q"]:
            r["value"] = value
            with self.assertRaises(ValueError):
                validate(p)

    def test_overrides(self):
        p = default()
        r = next(r for r in p["rules"] if r["id"] == "EMAIL")
        r["exceptions"] = ["a@example.org"]
        self.assertEqual(evaluate(p, "a@example.org")["action"], "ALLOW")
        self.assertEqual(evaluate(p, "ФИО: Иван; b@example.org")["action"], "MASK")
        r["action"] = "BLOCK"
        self.assertIsNone(evaluate(p, "b@example.org")["masked"])
        r["enabled"] = False
        self.assertEqual(evaluate(p, "b@example.org")["count"], 0)

    def test_validate(self):
        with self.assertRaises(ValueError):
            endpoint("http://example.org")
        p = default()
        p["rules"][0]["id"] = "PHONE"
        with self.assertRaises(ValueError):
            validate(p)


class Distribution(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.admin = Admin(root / "admin.json", "http://127.0.0.1")
        self.http = server(self.admin, 0, True)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.admin.url = self.http.url.split("/#")[0]
        self.cfg = self.admin.request("register", {"name": "PC"})
        self.agent = Agent(self.cfg, root / "cache")

    def test_auth(self):
        for path, token in [("publish", self.cfg["token"]), ("sync", "bad")]:
            req = Request(
                self.admin.url + "/" + path,
                data=json.dumps({"device": self.cfg["device"], "version": 0}).encode(),
                headers={"Authorization": "Bearer " + token},
            )
            with self.assertRaises(HTTPError) as err:
                urlopen(req, timeout=3)
            self.assertEqual(err.exception.code, 403)
        with self.assertRaises(PermissionError):
            self.agent.request("publish", {})
        with self.assertRaises(ValueError):
            self.agent.request("test", {"text": "a"})

    def test_signing(self):
        self.agent.refresh()
        self.assertEqual(self.agent.version, 1)
        old = self.admin.snapshot()
        self.admin.request("publish", {"version": 1, "policy": default()})
        self.agent.refresh()
        self.assertEqual(self.agent.version, 2)
        with self.assertRaises(ValueError):
            self.agent.install(old)
        with self.assertRaises(ValueError):
            self.admin.request("publish", {"version": 1, "policy": default()})
        old["version"] = 3
        with self.assertRaises(InvalidSignature):
            self.agent.install(old)
        self.admin.request("revoke", self.cfg)
        self.agent.refresh()
        self.assertFalse(self.agent.online)
        cached = Agent(self.cfg, self.agent.cache)
        self.assertEqual(cached.version, 2)
        self.assertEqual(
            cached.request("test", {"text": "token=demo"})["action"], "BLOCK"
        )
