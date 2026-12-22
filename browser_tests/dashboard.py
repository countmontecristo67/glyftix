"""Overview metrics and drill-down with disposable events."""

import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.personal.__main__ import server
from glyftix.personal.service import Admin


def main():
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        admin = Admin(Path(td) / "admin.json", "http://127.0.0.1")
        now = int(time.time())
        for i in range(32):
            blocked = i % 3 == 0
            event = {
                "id": f"{i:032x}",
                "site": "chatgpt.com" if i % 2 else "gateway",
                "version": 1,
                "ts": now - i * 24000,
                "action": "BLOCK" if blocked else "MASK",
                "categories": "FINGERPRINT" if blocked else "EMAIL,PHONE",
                "risk": "CRITICAL" if blocked else "HIGH",
                "masked": int(not blocked),
                "stopped": int(blocked),
                "hits": 1 if blocked else 2,
            }
            admin.journal.insert("local", [event])
            if i < 2:
                admin.request(
                    "review",
                    {
                        "device": "local",
                        "id": event["id"],
                        "revision": 0,
                        "note": "Скрытый комментарий",
                        "status": "confirmed" if i else "false_positive",
                    },
                )
        http = server(admin, 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="chromium")
        try:
            page = browser.new_page(viewport={"width": 1360, "height": 920})
            page.goto(http.url)
            expect(page.locator(".metric b").first).to_have_text("26")
            expect(page.locator("#board")).to_contain_text("50% (1 из 2)")
            expect(page.locator(".trend svg")).to_have_count(7)
            expect(page.locator("#board")).not_to_contain_text("Скрытый комментарий")
            page.select_option("#range", "month")
            expect(page.locator(".metric b").first).to_have_text("32")
            page.select_option("#range", "day")
            expect(page.locator(".metric b").first).to_have_text("4")
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator(".rank").filter(has_text="Gateway").click()
            expect(page.locator("#audit-period")).to_have_value("day")
            expect(page.locator("#audit-site")).to_have_value("gateway")
            expect(page.locator("#log-table tbody tr")).to_have_count(2)
            page.click("nav [data-do=overview]")
            page.locator(".queue").filter(has_text="Ложное").click()
            expect(page.locator("#log-table tbody tr")).to_have_count(1)
            print("Dashboard periods, metrics, privacy, mobile layout and filters OK")
        finally:
            browser.close()
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
