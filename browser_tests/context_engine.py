"""Publish an isolated policy, then inspect the local page's received CSV."""

import os
import shutil
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.browser import install
from glyftix.personal.__main__ import server
from glyftix.personal.service import Admin


def main():
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        home = Path(td)
        env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td + "/.config")
        root = home / ".local/share/glyftix"
        admin = Admin(root / "admin.json", "http://127.0.0.1")
        install(home, data=root, local_personal=True)
        shutil.copytree(home / ".config/google-chrome", home / "profile")
        http = server(admin, 0)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        ext = Path("extension").resolve()
        ctx = pw.chromium.launch_persistent_context(
            home / "profile",
            env=env,
            channel="chromium",
            headless=True,
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
        try:
            page = ctx.new_page()
            page.goto(http.url)
            page.click("nav [data-do=profile]")
            switch = page.locator("[data-switch=ENGINE_ON]")
            expect(switch).to_have_attribute("aria-checked", "false")
            switch.click()
            page.click("[data-do=publish]")
            page.click("dialog button.primary")
            expect(page.locator("header")).to_contain_text("Опубликовано")
            page.reload()
            page.click("nav [data-do=profile]")
            expect(switch).to_have_attribute("aria-checked", "true")
            chat = ctx.new_page()
            chat.route(
                "**/*",
                lambda route: route.fulfill(
                    content_type="text/html",
                    body="""<textarea id="prompt-textarea"></textarea><input type=file>
            <script>window.received=[];for(const type of ["input","change"])window.addEventListener(type,async e=>{
              for(const file of e.target.files||[])received.push(await file.text())
            },true)</script>""",
                ),
            )
            chat.goto("https://chatgpt.com/")
            expect(chat.locator("[data-glyftix]")).to_be_visible()
            csv = home / "example.csv"
            csv.write_text(
                "ID;Страховой номер;ЕНП;Статус\n1;00123456789;0012345678901234;готово"
            )
            chat.locator("input").set_input_files(csv)
            expect(chat.locator("[data-glyftix-upload]")).to_contain_text(
                "glyftix-", timeout=7000
            )
            chat.wait_for_function("received.length===2", timeout=12000)
            for received in chat.evaluate("received"):
                assert (
                    "00123456789" not in received
                    and "1;[SNILS];[OMS];готово" in received
                )
            # Keeping the same digits in an adjacent column is intentional.
            for header, row, expected in (
                (
                    "📋;Серия паспорта РФ;Номер;Код",
                    "А;00 12;003456;003456",
                    "А;[PASSPORT];[PASSPORT];003456",
                ),
                (
                    "📋;Паспорт РФ;Номер анкеты на паспорт",
                    "А;0007295432;0007295432",
                    "А;[PASSPORT];0007295432",
                ),
                (
                    "📋;Номер письма ПФР;Пенсионный идентификатор работника",
                    "А;00081724693;00081724693",
                    "А;00081724693;[SNILS]",
                ),
                (
                    "📋;Налоговый реквизит;Код входящего документа ФНС",
                    "Б;000217364801;000217364801",
                    "Б;[INN];000217364801",
                ),
                (
                    "📋;Номер ведомости;Зарплатный счёт",
                    "А;00086954321018721943;00086954321018721943",
                    "А;00086954321018721943;[BANK_ACCOUNT]",
                ),
            ):
                chat.evaluate("received.length=0")
                csv.write_text(header + "\n" + row)
                chat.locator("input").set_input_files(csv)
                chat.wait_for_function("received.length===2", timeout=12000)
                for received in chat.evaluate("received"):
                    assert received.lstrip("\ufeff").splitlines() == [
                        header,
                        expected,
                    ], received
            print("Opt-in policy published, persisted and applied to both CSV events")
        finally:
            ctx.close()
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    main()
