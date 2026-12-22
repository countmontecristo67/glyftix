"""Use an isolated Chrome profile and intercepted fake chat pages only."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

EXT = Path("extension").resolve()
with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
    env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td + "/.config")
    subprocess.run(
        [sys.executable, "-m", "glyftix.browser", "install", "--local-personal"],
        check=True,
        env=env,
    )
    shutil.copytree(td + "/.config/google-chrome", td + "/profile")
    # Simulate an existing tab without the initial content script by excluding
    # one fixture from automatic matching in this temporary copy only.
    test_ext = Path(td) / "test-extension"
    shutil.copytree(EXT, test_ext)
    manifest = test_ext / "manifest.json"
    cfg = json.loads(manifest.read_bytes())
    cfg["content_scripts"][0]["exclude_matches"] = ["https://chatgpt.com/missing*"]
    manifest.write_text(json.dumps(cfg))
    ctx = pw.chromium.launch_persistent_context(
        td + "/profile",
        env=env,
        channel="chromium",
        headless=True,
        args=[
            f"--disable-extensions-except={test_ext}",
            f"--load-extension={test_ext}",
        ],
    )
    try:
        worker = (
            ctx.service_workers[0]
            if ctx.service_workers
            else ctx.wait_for_event("serviceworker", timeout=6000)
        )
        page = ctx.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda e: print(e))
        page.on("console", lambda e: print(e.text) if e.type == "error" else None)
        page.goto(worker.url.replace("worker.js", "popup.html"))
        page.set_viewport_size({"width": 370, "height": 660})
        page.wait_for_timeout(800)
        page.click("#sample")
        page.click("#run")
        expect(page.locator("article pre")).to_contain_text("[EMAIL]")
        page.screenshot(path="/tmp/gly-popup.png")
        page.fill("#draft", "token=synthetic")
        page.click("#run")
        expect(page.locator("article b")).to_contain_text("запрещает")
        expect(page.locator("#copy")).to_be_hidden()
        page.set_viewport_size({"width": 900, "height": 680})
        for site, editor in [
            ("chatgpt.com", '<div id="prompt-textarea" contenteditable="true"></div>'),
            ("claude.ai", '<div contenteditable="true" class="ProseMirror"></div>'),
            ("chat.deepseek.com", '<textarea id="chat-input"></textarea>'),
            (
                "gemini.google.com",
                '<rich-textarea><div role="textbox" contenteditable="true"></div></rich-textarea>',
            ),
        ]:
            page.unroute_all()
            html = (
                "<meta charset=utf-8><style>body{background:#f6f7fb;padding:240px 40px;font:18px Arial}textarea,[contenteditable]{font:inherit;width:350px;height:110px;border:1px solid #ccc;padding:15px;background:white;border-radius:20px}</style>"
                + editor
                + '<button aria-label="Send message" onclick="window.sent=true">Send</button>'
            )
            page.route(
                "https://**/*",
                lambda route, request, html=html: route.fulfill(
                    content_type="text/html", body=html
                ),
            )
            page.goto("https://" + site)
            el = page.locator("textarea,[contenteditable]")
            el.fill("Черновик")
            el.fill("Письмо demo@example.org")
            page.keyboard.press("Enter")
            page.wait_for_timeout(800)
            read = "el=>el.value??el.innerText"
            assert re.fullmatch(r"^Письмо \[EMAIL_\d+_[a-z]{12}\]$", el.evaluate(read))
            page.locator("button").click()
            assert page.evaluate("window.sent")
            page.evaluate("window.sent=false")
            el.fill("token=synthetic")
            page.wait_for_timeout(650)
            page.locator("button").click()
            assert not page.evaluate("window.sent")
            el.fill("номер заказа 12345")
            page.locator("button").click()
            assert not page.evaluate("window.sent")
            el.focus()
            page.wait_for_timeout(850)
            assert re.fullmatch(
                r"^номер заказа \[ORDER_ID_\d+_[a-z]{12}\]$", el.evaluate(read)
            )
            el.fill("Карта 4242424242424242")
            page.wait_for_timeout(850)
            assert el.evaluate(read) == "Карта [BANK_CARD]"
            el.fill("token=old")
            el.fill("Новый черновик")
            page.wait_for_timeout(700)
            assert el.evaluate(read) == "Новый черновик"
            el.fill("Обычный текст")
            page.wait_for_timeout(650)
            page.locator("button").click()
            assert page.evaluate("window.sent")
            print(site, "OK")
        # Simulate the app mounting a rich editor after an empty textarea.
        page.unroute_all()
        fixture = """
        <main><form><textarea hidden id="prompt-textarea"></textarea>
        <button id="composer-submit-button" type="submit">Отправить</button>
        </form></main>
        <script>
        window.attempts = [];
        const form = document.querySelector("form");
        for (const event of ["pointerdown","click","submit","keydown"]) {
          form.addEventListener(event,e=>{
            if(event==="keydown" && e.key!=="Enter")return;
            window.attempts.push(event);e.preventDefault();
          });
        }
        </script>
        """
        page.route(
            "https://**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=fixture,
                headers={
                    "Content-Security-Policy": "require-trusted-types-for 'script'"
                },
            ),
        )
        page.goto("https://chatgpt.com/c/fixture")
        widget = page.locator("[data-glyftix]")
        expect(widget).to_be_visible()

        def status():
            return worker.evaluate("""async()=> {
                const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
                return chrome.tabs.sendMessage(tab.id,{op:"editorStatus"},{frameId:0})
            }""")

        assert not status()["detected"]
        page.evaluate("""() => {
            const field=document.createElement("div");
            field.className="ProseMirror";
            field.contentEditable="true";
            document.querySelector("form").prepend(field);
        }""")
        assert status()["detected"]
        field = page.locator(".ProseMirror")
        field.fill("Перезвони +7 (000) 123-45-67")
        field.press("Enter")
        page.locator("button").click()
        page.evaluate("document.querySelector('form').requestSubmit()")
        assert page.evaluate("window.attempts") == []
        field.focus()
        expect(field).to_have_text(re.compile(r"^Перезвони \[PHONE_\d+_[a-z]{12}\]$"))
        field.evaluate("e=>e.replaceWith(e.cloneNode(true))")
        page.wait_for_timeout(900)
        assert re.fullmatch(r"^Перезвони \[PHONE_\d+_[a-z]{12}\]$", field.inner_text())
        field.fill("token=synthetic")
        page.wait_for_timeout(850)
        field.press("Enter")
        assert page.evaluate("window.attempts") == []
        field.fill("ФИО: Иван Иванов")
        expect(field).to_have_text(re.compile(r"^ФИО: \[PERSON_\d+_[a-z]{12}\]$"))
        page.wait_for_timeout(350)
        field.press("Enter")
        assert page.evaluate("window.attempts") == ["keydown"]
        page.evaluate("window.attempts = []")
        field.evaluate("""e => {
            const mention = document.createElement('span');
            mention.contentEditable='false';
            mention.textContent='@example';
            e.replaceChildren(mention, ' user@example.test');
            e.dispatchEvent(new Event('input',{bubbles:true}));
        }""")
        page.wait_for_timeout(850)
        field.press("Enter")
        assert page.evaluate("window.attempts") == []
        assert field.locator("span").count() == 1
        field.fill("Привет")
        page.wait_for_timeout(900)
        field.press("Enter")
        assert page.evaluate("window.attempts") == ["keydown"]
        print("Dynamic ChatGPT composer + phone OK")
        panel = ctx.new_page()
        panel.goto(worker.url.replace("worker.js", "popup.html"))
        page.bring_to_front()
        panel.evaluate("tabStatus()")
        expect(panel.locator("#tab-status")).to_contain_text("Поле чата найдено")
        page.goto("https://chatgpt.com/missing")
        page.evaluate("""() => {
            const field=document.createElement("div");
            field.className="ProseMirror";
            field.contentEditable="true";
            field.textContent="Позвони +7 (000) 123-45-67";
            document.querySelector("form").prepend(field);
        }""")
        expect(widget).to_have_count(0)
        panel.evaluate("tabStatus()")
        expect(panel.locator("#reconnect")).to_be_visible()
        panel.evaluate("document.getElementById('reconnect').click()")
        expect(panel.locator("#tab-status")).to_contain_text("Поле чата найдено")
        panel.evaluate("tabStatus(true)")
        page.wait_for_timeout(900)
        expect(widget).to_have_count(1)
        assert widget.bounding_box()["height"] > 150
        field.press("Enter")
        page.locator("button").click()
        assert page.evaluate("window.attempts") == []
        field.focus()
        expect(field).to_have_text(re.compile(r"^Позвони \[PHONE_\d+_[a-z]{12}\]$"))
        print("Reconnect, deduplication and draft preservation OK")
        db = sqlite3.connect(Path(td) / ".local/share/glyftix/incidents.sqlite3")
        try:
            rows = db.execute(
                "SELECT site,categories,masked,stopped FROM events"
            ).fetchall()
            assert len({r[0] for r in rows}) == 4
            assert all(
                site
                in {
                    "chatgpt.com",
                    "claude.ai",
                    "gemini.google.com",
                    "chat.deepseek.com",
                }
                for site, *_ in rows
            )
            assert any(r[1] == "TOKEN" and r[3] for r in rows)
            assert any(r[1] == "EMAIL" and r[2] for r in rows)
            assert "synthetic" not in str(list(db.iterdump()))
            print("Incident metadata and outcomes OK")
        finally:
            db.close()
    finally:
        ctx.close()
