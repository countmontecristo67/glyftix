"""Check Personal investigation roles against a disposable loopback server."""

import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.browser import handle
from glyftix.personal.__main__ import server
from glyftix.personal.policy import default
from glyftix.personal.service import Admin


def main():
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        root = Path(td)
        admin = Admin(root / "admin.json", "http://127.0.0.1")
        admin.request(
            "publish",
            {
                "version": 1,
                "policy": dict(default(), evidenceKey=admin.evidence_public),
            },
        )
        staged = {}
        for address in ("demo@example.org", "second@example.org"):
            event = handle(
                {"op": "scan", "site": "chatgpt.com", "text": address},
                root,
                staged=staged,
            )["event"]
            handle(
                {
                    "op": "incident",
                    "site": "chatgpt.com",
                    "event": event,
                    "flag": "masked",
                },
                root,
                staged=staged,
            )
        http = server(admin, 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="chromium")
        try:
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.goto(http.url)
            page.click('nav [data-do="access"]')

            def grant(role):
                page.fill("[name=person]", role)
                page.select_option("[name=role]", role)
                page.click("#issue-link button")
                expect(page.locator("#grant input")).to_be_visible()
                client = browser.new_page()
                client.set_default_timeout(5000)
                client.goto(page.input_value("#grant input"))
                page.click("#hide-grant")
                client.locator("[data-case]").first.click()
                expect(client.locator("dialog.case-card .facts")).to_be_visible()
                expect(client.locator(".event-analysis")).to_contain_text("Текст чата")
                expect(client.locator(".explain-row")).to_contain_text(
                    "Встроенные правила"
                )
                expect(client.locator(".certainty")).to_contain_text("Уверенность")
                assert (
                    "@example.org" not in client.locator(".event-analysis").inner_text()
                )
                expect(client.locator("nav [data-do=access]")).to_have_count(0)
                return client

            analyst = grant("analyst")
            analyst.select_option("[name=status]", "review")
            analyst.fill("[name=note]", "Проверка <тест>")
            analyst.click(".case-form button")
            expect(analyst.locator(".case-step").first).to_contain_text(
                "Проверка <тест>"
            )
            analyst.once("dialog", lambda dialog: dialog.accept("Проверка данных"))
            analyst.click("[data-unseal]")
            expect(analyst.locator(".investigation")).to_contain_text("@example.org")
            analyst.click(".investigation button")
            expect(analyst.locator(".case-step").first).to_contain_text(
                "Проверка данных"
            )
            analyst.click("[data-related]")
            expect(analyst.locator(".case-form select")).to_have_value("new")
            analyst.click("[data-dismiss]")
            expect(analyst.locator("#log-table")).to_contain_text("В работе")
            analyst.select_option("#audit-review", "review")
            expect(analyst.locator("[data-case]")).to_have_count(1)
            with analyst.expect_download() as download:
                analyst.click("[data-do=csv]")
            csv = download.value.path().read_text(encoding="utf-8-sig")
            assert len(csv.splitlines()) == 2 and '"review"' in csv
            assert "Проверка" not in csv and "@example.org" not in csv
            observer = grant("observer")
            expect(observer.locator("dialog.case-card")).to_contain_text("В работе")
            expect(
                observer.locator(".case-step,.case-form,[data-unseal],[data-evidence]")
            ).to_have_count(0)
            assert observer.evaluate(
                'async()=>{try{await api("publish",{});return false}catch{return true}}'
            )
            observer.set_viewport_size({"width": 390, "height": 844})
            assert observer.evaluate(
                'document.documentElement.scrollWidth <= innerWidth && document.querySelector(".case-card").scrollWidth <= document.querySelector(".case-card").clientWidth'
            )
            page.locator(".grant").filter(has_text="observer").locator("button").click()
            observer.bring_to_front()
            expect(observer.locator("body")).to_contain_text(
                "Доступ завершён", timeout=9000
            )
            print("Personal roles, history, values, mobile layout and revocation OK")
        finally:
            browser.close()
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
