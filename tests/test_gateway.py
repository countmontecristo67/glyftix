import base64
import json
import secrets
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from glyftix import gateway as gw
from glyftix.fingerprint import build, matches, valid
from glyftix.personal.policy import default, evaluate, rule
from glyftix.personal.service import Admin, Agent, encode
from glyftix.risk import Risk

TEXT = "Механизм распределения ресурсов предусматривает отдельный резерв для каждой рабочей группы"
REF = rule("USR_DOC", "Документ", Risk.CRITICAL, "fingerprint", build(TEXT))


class Fingerprint(unittest.TestCase):
    def test_windows(self):
        index = REF["value"]
        self.assertTrue(valid(index))
        self.assertFalse(valid({"hashes": ["not valid"], "salt": index["salt"]}))
        self.assertNotEqual(index, build(TEXT))
        self.assertNotIn("резерв", str(index))
        part = ";\n".join(TEXT.upper().split()[1:])
        self.assertEqual(list(matches("!" + part + "...", index)), [(1, len(part) + 1)])
        self.assertFalse(list(matches(" ".join(TEXT.split()[:7]), index)))
        self.assertRaises(ValueError, build, "три разных слова")

    def test_mask_and_switch(self):
        p = default()
        item = dict(REF, risk="HIGH", action="MASK")
        p["rules"].append(item)
        self.assertEqual(
            evaluate(p, TEXT + "! " + TEXT)["masked"], "[FINGERPRINT]! [FINGERPRINT]"
        )
        item["enabled"] = False
        self.assertEqual(evaluate(p, TEXT)["action"], "ALLOW")

    def test_signed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            admin = Admin(root / "admin.json", "http://127.0.0.1")
            grant = admin.request("issue", {"role": "analyst", "name": "Test"})
            body = {
                "kind": "csv",
                "file": base64.b64encode(TEXT.replace(" ", ";").encode()).decode(),
            }
            with self.assertRaises(PermissionError):
                admin.delegated(grant["token"], "fingerprint", body)
            p = default()
            p["rules"].append(dict(REF, value=admin.request("fingerprint", body)))
            admin.request("publish", {"version": 1, "policy": p})
            config = admin.request("register", {"name": "PC"})
            agent = Agent(config, root / "cache")
            agent.install(admin.snapshot())
            self.assertEqual(evaluate(agent.current["policy"], TEXT)["action"], "BLOCK")
            self.assertNotIn("резерв".encode(), encode(admin.snapshot()))


class Echo(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.captured.append((data, self.headers))
        text = (
            data["input"]
            if self.path == gw.RESPONSES
            else data["messages"][-1]["content"]
        )
        if text == "redirect":
            self.send_response(307)
            self.send_header("Location", "/other")
            self.end_headers()
            return
        if self.path == gw.MESSAGES:
            result = {"content": [{"type": "text", "text": text}]}
        elif self.path == gw.RESPONSES:
            result = {
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ]
            }
        else:
            result = {
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": text},
                    }
                ]
            }
        self.send_response(200)
        self.end_headers()
        self.wfile.write(encode(result))


class Gateway(unittest.TestCase):
    def start(self, http):
        threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        return http.server_port

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        self.token = secrets.token_urlsafe(32)
        self.echo = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
        self.echo.captured = []
        self.url = f"http://127.0.0.1:{self.start(self.echo)}"
        self.port = self.start(
            gw.server(0, self.url, "test", self.token, "upstream", self.root)
        )

    def call(self, text, route=gw.CHAT, token=None, **extra):
        payload = {"model": "test"}
        if route == gw.RESPONSES:
            payload["input"] = text
        else:
            payload["messages"] = [{"role": "user", "content": text}]
        payload.update(extra)
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request(
                "POST",
                route,
                encode(payload),
                {
                    "Authorization": "Bearer " + (token or self.token),
                    "Content-Type": "application/json",
                },
            )
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def test_restore_and_scope(self):
        for route in [gw.CHAT, gw.MESSAGES, gw.RESPONSES]:
            status, reply = self.call("demo@example.org", route)
            self.assertEqual(status, 200, reply)
            self.assertIn("demo@example.org", reply)
            sent, headers = self.echo.captured[-1]
            self.assertNotIn("demo@", str(sent))
            self.assertNotIn(self.token, str(headers))
            self.assertIn("upstream", str(headers))
            alias = gw.ALIAS.search(str(sent))[0]
            self.assertNotIn("demo@", self.call(alias)[1])
        self.assertIn("[DONE]", self.call("demo@example.org", stream=True)[1])
        self.assertEqual(self.admin.journal.rows()[0]["masked"], 1)
        self.assertNotIn("demo@", str(self.admin.journal.rows()))

    def test_live_policy_and_block(self):
        self.assertEqual(self.call(TEXT)[0], 200)
        p = default()
        p["rules"].append(REF)
        self.admin.request("publish", {"policy": p, "version": 1})
        self.assertEqual(self.call(TEXT)[0], 403)
        self.assertEqual(
            self.call(
                " ".join(TEXT.split()[4:]),
                gw.RESPONSES,
                instructions=" ".join(TEXT.split()[:4]),
            )[0],
            403,
        )
        self.assertEqual(len(self.echo.captured), 1)
        event = self.admin.journal.rows()[0]
        self.assertEqual(
            (event["site"], event["categories"], event["stopped"]),
            ("gateway", "FINGERPRINT", 1),
        )

    def test_device_queue_and_missing_profile(self):
        config = self.admin.request("register", {"name": "PC"})
        device = self.root / "test.device.json"
        device.write_bytes(encode(config))
        cache = self.root / (config["device"] + ".cache")
        agent = Agent(config, cache)
        agent.install(self.admin.snapshot())
        self.port = self.start(
            gw.server(0, self.url, "test", self.token, data=self.root, device=device)
        )
        self.assertEqual(self.call("demo@example.org")[0], 200)
        self.assertEqual(agent.journal.rows()[0]["site"], "gateway")
        self.assertFalse(self.admin.journal.rows())
        cache.unlink()
        self.assertNotEqual(self.call("demo@example.org")[0], 200)
        self.assertEqual(len(self.echo.captured), 1)

    def test_standalone(self):
        self.port = self.start(gw.server(0, self.url, "test", self.token))
        status, reply = self.call("demo@example.org", stream=True)
        self.assertEqual(status, 200)
        self.assertIn("demo@example.org", reply)
        self.assertNotIn("demo@", str(self.echo.captured[0][0]))
        self.assertFalse(self.admin.journal.rows())

    def test_invalid_and_redirect(self):
        for params in [
            {"tools": []},
            {"model": "other"},
            {"metadata": {"text": "demo@example.org"}},
            {"stream": "true"},
        ]:
            self.assertEqual(self.call("ok", **params)[0], 400)
        self.assertEqual(self.call("ok", token="bad")[0], 401)
        self.assertEqual(self.call("x" * 12001)[0], 400)
        self.assertEqual(self.call([{"type": "image_url"}])[0], 400)
        self.assertEqual(self.call("redirect")[0], 502)
        self.assertEqual(len(self.echo.captured), 1)
        with self.assertRaises(ValueError):
            gw.server(0, "http://example.org", "test", self.token)
