import io
import json
import struct
import tempfile
import unittest
from pathlib import Path

from glyftix.browser import handle, install, origin, serve
from glyftix.personal.policy import default
from glyftix.personal.service import Admin, encode, save


class WebBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.request = {"op": "scan", "text": "📨 demo@example.org"}

    def test_native_stream(self):
        messages = [{"op": "status", "id": 9}, dict(self.request, id=10)]
        src = io.BytesIO()
        for data in messages:
            raw = encode(data)
            src.write(struct.pack("=I", len(raw)) + raw)
        out = io.BytesIO()
        src.seek(0)
        serve(src, out, self.root)
        out.seek(0)
        self.assertNotIn(b"demo@example.org", out.getvalue())
        for data in messages:
            size = struct.unpack("=I", out.read(4))[0]
            reply = json.loads(out.read(size))
            self.assertEqual(reply["id"], data["id"])
        self.assertEqual(reply["masked"], "📨 [EMAIL]")

    def test_block(self):
        data = handle({"op": "scan", "text": "password=synthetic"}, self.root)
        self.assertEqual(data["action"], "BLOCK")
        self.assertIsNone(data["masked"])
        self.assertNotIn(b"synthetic", encode(data))

    def test_publication(self):
        admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        self.assertEqual(handle(self.request, self.root)["action"], "WARN")
        policy = default()
        next(r for r in policy["rules"] if r["id"] == "EMAIL")["action"] = "BLOCK"
        admin.request("publish", {"version": 1, "policy": policy})
        self.assertEqual(handle(self.request, self.root)["action"], "BLOCK")
        self.assertNotIn(b"secret", encode(handle({"op": "status"}, self.root)))

    def test_device_policy(self):
        admin = Admin(self.root / "admin.json", "http://127.0.0.1")
        cfg = admin.request("register", {"name": "web"})
        file = self.root / "device.json"
        save(file, cfg)
        self.assertIn("error", handle(self.request, self.root, file))
        cache = self.root / (cfg["device"] + ".cache")
        packet = admin.snapshot()
        save(cache, packet)
        self.assertEqual(handle(self.request, self.root, file)["version"], 1)
        packet["version"] = 5
        save(cache, packet)
        self.assertIn("error", handle(self.request, self.root, file))

    def test_registration(self):
        install(self.root)
        for browser in ["chromium", "google-chrome"]:
            path = (
                self.root
                / ".config"
                / browser
                / "NativeMessagingHosts/org.glyftix.personal.json"
            )
            self.assertEqual(
                json.loads(path.read_bytes())["allowed_origins"], [origin()]
            )

    def test_input_limits(self):
        for req in [{"op": "publish"}, {"op": "scan", "text": "x" * 12001}]:
            self.assertIn("error", handle(req, self.root))
