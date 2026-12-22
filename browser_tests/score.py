"""Exercise the administrator's draft in a disposable local browser."""

import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.personal.__main__ import server
from glyftix.personal.policy import CONTEXT_NAMES
from glyftix.personal.service import Admin


def main():
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        admin = Admin(Path(td) / "admin.json", "http://127.0.0.1")
        # Simulate the published 0.9.1 schema before opening the draft.
        rules = admin.data["policy"]["rules"]
        rules[:] = [r for r in rules if r["id"] not in CONTEXT_NAMES]
        http = server(admin, 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="chromium")
        try:
            page = browser.new_page()
            page.goto(http.url)

            def check(text, action):
                page.click('nav [data-do="test"]')
                page.fill("#sample", text)
                page.click('[data-do="run"]')
                expect(page.locator("#output")).to_contain_text(action)

            check("Наш бюджет 2 млн руб.", "Разрешить")
            page.click('nav [data-do="profile"]')
            page.click('[data-switch="CONTEXT_ON"]')
            page.click('[data-do="extend-context"]')
            check("В справке установлен диагноз: анемия.", "Сведения о здоровье")
            check("Наш бюджет 2 млн руб.", "90/100")
            assert not any(
                r["id"] in CONTEXT_NAMES for r in admin.data["policy"]["rules"]
            )
            page.click('nav [data-do="profile"]')
            page.click('[data-switch="CONTEXT_ON"]')
            page.fill("#maskLimit", "30")
            check("Наш бюджет 2 млн руб.", "Разрешить")
            check("client@example.test", "Скрыть данные")
            page.click('nav [data-do="profile"]')
            page.click('[data-switch="RISK_ON"]')
            check("client@example.test", "Предупредить")
            print("Admin context, thresholds and score OK")
        finally:
            browser.close()
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
