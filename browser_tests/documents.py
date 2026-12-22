"""Web document round trip in an isolated profile, with synthetic chat pages."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.browser import install
from glyftix.personal.incidents import Journal
from glyftix.personal.policy import default
from glyftix.personal.service import save

with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
    env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td + "/.config")
    subprocess.run(
        [sys.executable, "-m", "glyftix.browser", "install"],
        check=True,
        env=env,
    )
    shutil.copytree(td + "/.config/google-chrome", td + "/profile")
    root = Path(td) / ".local/share/glyftix"
    save(root / "admin.json", {"version": 1, "policy": {**default(), "ner": True}})
    ext = Path("extension").resolve()
    ctx = pw.chromium.launch_persistent_context(
        td + "/profile",
        env=env,
        channel="chromium",
        headless=True,
        args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
    )
    try:
        worker = (
            ctx.service_workers[0]
            if ctx.service_workers
            else ctx.wait_for_event("serviceworker")
        )
        panel = ctx.new_page()
        panel.on("pageerror", lambda e: print(e))
        panel.goto(worker.url.replace("worker.js", "popup.html"))

        def upload(page):
            page.locator("#source").set_input_files(
                {
                    "name": "notes.txt",
                    "mimeType": "text/plain",
                    "buffer": b"Mail: test@example.org",
                }
            )
            expect(page.locator("#preview")).to_be_visible(timeout=12000)
            clean = page.locator("#clean").input_value()
            assert "test@example.org" not in clean and "[EMAIL_" in clean, clean
            return clean

        doc = ctx.new_page()
        doc.goto(worker.url.replace("worker.js", "documents.html"))
        expect(doc.locator("#source")).to_be_enabled()
        expect(doc.locator("#mode")).to_contain_text("без журнала")
        upload(doc)
        expect(doc.locator("#docx")).to_be_disabled()
        doc.locator("#review").check()
        with doc.expect_download() as downloaded:
            doc.locator("#docx").click()
        dest = Path(td) / "copy.docx"
        downloaded.value.save_as(dest)
        doc.locator("#answer").set_input_files(dest)
        expect(doc.locator("#original")).to_have_value("Mail: test@example.org")
        doc.locator("#source").set_input_files(
            {
                "name": "blocked.txt",
                "mimeType": "text/plain",
                "buffer": b"password=synthetic",
            }
        )
        expect(doc.locator("#status")).to_contain_text("запрещена")
        expect(doc.locator("#preview")).to_be_hidden()
        chat = ctx.new_page()
        chat.route(
            "https://**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body='<textarea id="prompt-textarea"></textarea><article><div data-message-author-role="assistant"></div></article>',
            ),
        )
        chat.goto("https://chatgpt.com/c/file")
        expect(chat.locator("[data-glyftix]")).to_be_visible()
        chat.bring_to_front()
        with ctx.expect_page() as opened:
            panel.evaluate('document.querySelector("#documents").click()')
        linked = opened.value
        expect(linked.locator("#source")).to_be_enabled()
        expect(linked.locator("#session")).to_contain_text("chatgpt.com")
        clean = upload(linked)
        chat.bring_to_front()
        chat.locator("[data-message-author-role=assistant]").evaluate(
            "(el,text)=>el.textContent=text", clean
        )
        expect(chat.locator("[data-glyftix-word]")).to_have_count(1)
        assert not list(root.rglob("*.sqlite3"))
        print("OK autonomous Web, DOCX roundtrip, linked chat, no journal")
        save(root / "admin.json", {"version": 1, "policy": default()})
        install(Path(td), local_personal=True)
        doc.reload()
        expect(doc.locator("#mode")).to_contain_text("Personal")
        upload(doc)
        rows = Journal(root).rows()
        assert (
            len(rows) == 1 and rows[0]["site"] == "documents" and rows[0]["masked"] == 1
        ), rows
        assert "test@example.org" not in str(rows) and "notes.txt" not in str(rows)
        print("OK Personal, single masked document event")
    finally:
        ctx.close()
