"""Exercise the real content scripts on a synthetic, network-isolated chat."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    with tempfile.TemporaryDirectory() as home, sync_playwright() as pw:
        env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=home + "/.config")
        subprocess.run(
            [sys.executable, "-m", "glyftix.browser", "install"],
            check=True,
            env=env,
        )
        shutil.copytree(home + "/.config/google-chrome", home + "/profile")
        ext = Path("extension").resolve()
        browser = pw.chromium.launch_persistent_context(
            home + "/profile",
            env=env,
            channel="chromium",
            headless=True,
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
        try:
            worker = (
                browser.service_workers[0]
                if browser.service_workers
                else browser.wait_for_event("serviceworker")
            )
            page = browser.new_page()
            page.route(
                "**/*",
                lambda route: route.fulfill(
                    content_type="text/html",
                    body='<textarea id="prompt-textarea"></textarea>',
                    headers={
                        "Content-Security-Policy": "require-trusted-types-for 'script'"
                    },
                ),
            )
            page.goto("https://chatgpt.com/")
            widget = page.locator("[data-glyftix]")
            field = page.locator("textarea")
            expect(widget).to_be_visible()

            def scene():
                return worker.evaluate("""async()=>{
                 const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
                 const [value]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:()=>{
                   const host=document.querySelector('[data-glyftix]');
                   const root=chrome.dom.openOrClosedShadowRoot(host);
                   const svg=root.querySelector('svg');
                   if (!svg?.querySelector('path'))return 'missing';
                   return svg.dataset.scene;
                 }});
                 return value.result;
                }""")

            def wait_for(name):
                for _ in range(60):
                    found = scene()
                    if found == name:
                        return
                    page.wait_for_timeout(50)
                raise AssertionError((name, found))

            wait_for("hello")
            field.fill("Hello")
            wait_for("typing")
            wait_for("scan")
            wait_for("safe")
            field.fill("demo@example.org")
            wait_for("detected")
            wait_for("mask")
            assert "demo@" not in field.input_value()
            field.fill("token=synthetic")
            wait_for("block")
            widget.hover()
            assert scene() == "block"
            field.fill("")
            wait_for("idle")
            pos = widget.bounding_box()
            page.mouse.move(pos["x"] + 30, pos["y"] + 30)
            page.mouse.down()
            page.mouse.move(80, 100, steps=6)
            wait_for("drag")
            page.mouse.up()
            wait_for("snap")
            assert widget.bounding_box()["x"] < 25
            widget.click()
            assert widget.bounding_box()["height"] > 100
            page.keyboard.press("Escape")
            widget.click()
            pos = widget.bounding_box()
            page.mouse.click(pos["x"] + 85, pos["y"] + pos["height"] - 32)
            wait_for("hide")
            widget.click()
            assert scene() != "hide"
            page.emulate_media(reduced_motion="reduce")
            field.fill("token=synthetic")
            wait_for("block")
            assert page.evaluate(
                "document.querySelector('[data-glyftix]').shadowRoot===null"
            )
            print("Typing, results, policy priority, drag, panel, reduced motion OK")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
