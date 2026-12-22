"""Publish a reference from a disposable Personal browser session."""

import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.browser import handle
from glyftix.personal.__main__ import server
from glyftix.personal.service import Admin


def main():
    source = "Механизм распределения ресурсов предусматривает отдельный резерв для каждой рабочей группы"
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        root = Path(td)
        admin = Admin(root / "admin.json", "http://127.0.0.1")
        http = server(admin, 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="chromium")
        try:
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.goto(http.url)
            page.click("nav [data-do=rules]")
            page.click("[data-do=new]")
            page.fill("#name", "Документ 1")
            page.select_option("#type", "fingerprint")
            page.set_input_files(
                "#reference",
                {
                    "name": "sample.txt",
                    "mimeType": "text/plain",
                    "buffer": source.encode(),
                },
            )
            page.click("dialog button.primary")
            expect(page.locator("tbody")).to_contain_text("Отпечаток документа")
            page.click("nav [data-do=test]")
            page.fill("#sample", source.upper().replace(" ", " — "))
            page.click("[data-do=run]")
            expect(page.locator("#output")).to_contain_text("Заблокировать")
            page.click("[data-do=publish]")
            page.click("dialog button.primary")
            expect(page.locator("header")).to_contain_text("Опубликовано")
            expect(page.locator("header")).not_to_contain_text("v2")
            assert "распределения" not in admin.path.read_text()
            result = handle({"op": "scan", "text": source, "site": "chatgpt.com"}, root)
            assert result["action"] == "BLOCK"
            page.click("nav [data-do=incidents]")
            expect(page.locator("#log-table")).to_contain_text("Отпечаток документа")
            print(
                "Fingerprint import, preview, publication, native Web scan and log OK"
            )
        finally:
            browser.close()
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
