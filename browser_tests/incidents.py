"""Run from the root with python3 -m browser_tests.incidents."""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from glyftix.browser import handle
from glyftix.personal.__main__ import server
from glyftix.personal.service import Admin, Agent


def main():
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td + "/.config")
        subprocess.run(
            [sys.executable, "-m", "glyftix.browser", "install", "--local-personal"],
            env=env,
            check=True,
        )
        shutil.copytree(td + "/.config/google-chrome", td + "/profile")
        root = Path(td) / ".local/share/glyftix"
        admin = Admin(root / "admin.json", "http://127.0.0.1")
        http = server(admin, 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        dist = server(admin, 0, True)
        threading.Thread(target=dist.serve_forever, daemon=True).start()
        admin.url = dist.url.split("/#")[0]
        cfg = admin.request("register", {"name": "Managed browser"})
        workstation = Path(td) / "client"
        agent = Agent(cfg, workstation / (cfg["device"] + ".cache"))
        agent.refresh()
        agent_http = server(agent, 0)
        threading.Thread(target=agent_http.serve_forever, daemon=True).start()
        ext = Path("extension").resolve()
        browser = pw.chromium.launch_persistent_context(
            td + "/profile",
            env=env,
            channel="chromium",
            headless=True,
            viewport={"width": 1360, "height": 870},
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
        try:
            page = browser.new_page()
            page.on("pageerror", lambda e: print(e))
            page.goto(http.url)
            page.click('nav [data-do="profile"]')
            page.click('[data-switch="EVIDENCE"]')
            page.click('[data-do="publish"]')
            page.click("dialog form button.primary")
            expect(page.locator("dialog")).not_to_be_visible()
            page.click('[data-do="incidents"]')
            expect(page.locator(".audit-empty")).to_contain_text("пуст")
            chat = browser.new_page()
            chat.route(
                "https://**/*",
                lambda route: route.fulfill(
                    content_type="text/html",
                    body='<textarea id="prompt-textarea"></textarea>',
                ),
            )
            chat.goto("https://chatgpt.com/")
            expect(chat.locator("[data-glyftix]")).to_be_visible()
            chat.fill("textarea", "webtest@example.test")
            expect(chat.locator("textarea")).to_have_value(
                re.compile(r"^\[EMAIL_\d+_[a-z]{12}\]$")
            )
            page.bring_to_front()
            expect(page.locator("#log-table")).to_contain_text(
                "Текст заменён", timeout=12000
            )
            expect(page.locator("#log-table")).to_contain_text("chatgpt.com")
            assert "webtest@" not in page.content()
            page.click("[data-evidence]")
            expect(page.locator(".investigation code")).to_have_text(
                "webtest@example.test"
            )
            page.click(".investigation button")
            expect(page.locator(".investigation")).to_have_count(0)
            expect(page.locator("#log-table")).to_contain_text("Просмотров · 1")
            assert "webtest@" not in page.content()
            chat.evaluate("""()=>{
                const reply = document.createElement('div');
                reply.dataset.messageAuthorRole = 'assistant';
                reply.textContent = document.querySelector('textarea').value;
                document.body.append(reply);
            }""")
            expect(page.locator("#log-table")).to_contain_text(
                "Ответ восстановлен локально", timeout=15000
            )
            assert "webtest@" not in page.content() and "[EMAIL_" not in page.content()
            print("Live extension to admin panel OK")
            with patch.object(Path, "home", return_value=Path(td)):
                employee = browser.new_page()
                employee.goto(agent_http.url)
                employee.click('[data-do="link-browser"]')
                expect(employee.locator("#browser-link")).to_contain_text("Привязано")
                assert cfg["token"] not in (root / "browser-profile.json").read_text()
                popup = browser.new_page()
                popup.goto(
                    browser.service_workers[0].url.replace("worker.js", "popup.html")
                )
                expect(popup.locator("#route")).to_contain_text(cfg["device"])
                popup.close()
                chat.bring_to_front()
                chat.fill("textarea", "new@example.test")
                expect(chat.locator("textarea")).to_have_value(
                    re.compile(r"^\[EMAIL_\d+_[a-z]{12}\]$")
                )
                for _ in range(30):
                    if any(row["masked"] for row in agent.journal.pending()):
                        break
                    chat.wait_for_timeout(100)
                assert any(row["masked"] for row in agent.journal.pending())
                assert len(admin.journal.rows()) == 2
                employee.bring_to_front()
                employee.click('[data-do="refresh"]')
                page.bring_to_front()
                expect(page.locator("#log-table")).to_contain_text(
                    "Managed browser", timeout=12000
                )
                assert not agent.journal.pending()
                assert "new@example" not in page.content()
                print("Managed ChatGPT tab -> employee -> admin OK")
            direct = admin.request("register", {"name": "Chrome only"})
            popup = browser.new_page()
            popup.goto(
                browser.service_workers[0].url.replace("worker.js", "popup.html")
            )
            with browser.expect_page() as tab:
                popup.click("#device-settings")
            setup = tab.value

            def upload(cfg):
                setup.set_input_files(
                    "#file",
                    {
                        "name": "new.device.json",
                        "mimeType": "application/json",
                        "buffer": json.dumps(cfg).encode(),
                    },
                )
                setup.click("#connect")

            upload(dict(direct, token="0" * 64))
            expect(setup.locator("#feedback")).to_contain_text("отклонён")
            expect(setup.locator("#current")).to_contain_text(cfg["device"])
            upload(direct)
            expect(setup.locator("#feedback")).to_contain_text("Подключено")
            expect(setup.locator("#current")).to_contain_text(direct["device"])
            assert direct["token"] not in setup.content()
            chat.bring_to_front()
            chat.fill("textarea", "standalone@example.test")
            expect(chat.locator("textarea")).to_have_value(
                re.compile(r"^\[EMAIL_\d+_[a-z]{12}\]$")
            )
            page.bring_to_front()
            expect(page.locator("#log-table")).to_contain_text(
                "Chrome only", timeout=12000
            )
            assert "standalone@" not in page.content()
            page.locator("tr", has_text="Chrome only").locator(
                "[data-evidence]"
            ).first.click(timeout=12000)
            expect(page.locator(".investigation code")).to_have_text(
                "standalone@example.test"
            )
            page.click(".investigation button")
            page.select_option("#audit-status", "available")
            expect(page.locator("#log-table tbody tr").first).to_be_visible()
            with page.expect_download() as export:
                page.click('[data-do="csv"]')
            safe = export.value.path().read_text(encoding="utf-8-sig")
            assert (
                "standalone@" not in safe
                and "webtest@" not in safe
                and "sealed" not in safe
            )
            exported = list(csv.DictReader(safe.splitlines(), delimiter=";"))
            assert any(
                r["channel"] == "message" and r["score"].isdigit() for r in exported
            )
            page.click('[data-do="clear-audit"]')
            print("Local and remote encrypted evidence OK")
            print("Manual file selection and direct incidents OK")
            for text in ["password=synthetic"] * 27 + [
                "ФИО: Иван Иванов; demo@example.org",
                "phone +1 650 555 0101",
                "4242424242424242",
                "OTP: 900888",
            ]:
                site = "claude.ai" if "password" in text else "chatgpt.com"
                out = handle({"op": "scan", "site": site, "text": text}, root)
                flag = "stopped" if out["action"] == "BLOCK" else "masked"
                handle(
                    {
                        "op": "incident",
                        "site": site,
                        "event": out["event"],
                        "flag": flag,
                    },
                    root,
                )
            page.click('[data-do="recheck"]')
            expect(page.locator("#log-table tbody tr")).to_have_count(25)
            assert page.input_value("#audit-period") == ""
            page.screenshot(path="/tmp/gly-incidents.png")
            page.select_option("#audit-category", "PASSWORD")
            page.click('[data-do="next-log"]')
            expect(page.locator("#log-table tbody tr")).to_have_count(2)
            with page.expect_download() as download:
                page.click('[data-do="csv"]')
            data = download.value.path().read_text(encoding="utf-8-sig")
            rows = list(csv.DictReader(data.splitlines(), delimiter=";"))
            assert len(rows) == 27 and all(r["categories"] == "PASSWORD" for r in rows)
            assert "synthetic" not in data and "demo@" not in data
            page.select_option("#audit-site", "chatgpt.com")
            expect(page.locator('[data-do="csv"]')).to_be_disabled()
            page.click('[data-do="clear-audit"]')
            page.select_option("#audit-status", "masked")
            expect(page.locator("#log-table tbody tr")).to_have_count(6)
            page.set_viewport_size({"width": 390, "height": 820})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("Incident filters, pagination, CSV and mobile layout OK")
        finally:
            browser.close()
            for srv in (dist, agent_http):
                srv.shutdown()
                srv.server_close()
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
