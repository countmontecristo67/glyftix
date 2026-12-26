"""Submit synthetic tables to a routed, offline page with the unpacked extension."""

import base64
import json
import os
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix import tables
from glyftix.browser import install
from glyftix.personal.service import save

from .text import OUT, PROFILES


def run():
    manifest = {
        c["id"]: c
        for c in map(json.loads, (OUT / "cases/files.jsonl").read_text().splitlines())
    }
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        home = Path(td)
        root = home / ".local/share/glyftix"
        install(home, data=root, local_personal=True)
        save(root / "admin.json", {"version": 1, "policy": PROFILES["engine"]})
        shutil.copytree(home / ".config/google-chrome", home / "profile")
        ext = Path("extension").resolve()
        browser = pw.chromium.launch_persistent_context(
            td + "/profile",
            env=dict(os.environ, HOME=td, XDG_CONFIG_HOME=td + "/.config"),
            channel="chromium",
            headless=True,
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
        page = browser.new_page()
        page.route(
            "**/*",
            lambda r: r.fulfill(
                content_type="text/html",
                body="""<textarea id="prompt-textarea"></textarea><input type=file>
        <script>window.received=[];for(const type of ["input","change"])window.addEventListener(type,async e=>{
          for(const f of e.target.files||[])received.push([type,f.name,btoa(String.fromCharCode(...new Uint8Array(await f.arrayBuffer())))])
        },true)</script>""",
            ),
        )
        with (OUT / "results/browser.jsonl").open("w") as out:
            for name, c in manifest.items():
                fmt = name.split(".")[-1]
                if fmt not in tables.FORMATS:
                    continue
                page.goto("https://chatgpt.com/?fixture=" + name)
                expect(page.locator("[data-glyftix]")).to_be_visible()
                page.locator("input").set_input_files(OUT / "cases/files" / name)
                page.wait_for_function(
                    """()=>received.length>=2 || document.querySelector('[data-glyftix-upload]')?.textContent.includes('не прикреплена')""",
                    timeout=12000,
                )
                row = {"id": name, "fmt": fmt, "family": c["family"]}
                received = page.evaluate("received")
                if received:
                    assert (
                        len(received) == 2
                        and received[0][2] == received[1][2]
                        and all(x[1].startswith("glyftix-") for x in received)
                    )
                    text = tables.parse({"kind": fmt, "encoded": received[0][2]})[
                        "text"
                    ]
                    row.update(
                        state="sent",
                        remains=sum(c["text"][a:b] in text for a, b, _ in c["gold"]),
                        structure=[len(l.split("\t")) for l in text.splitlines()]
                        == [len(l.split("\t")) for l in c["text"].splitlines()],
                    )
                    (OUT / "results/received" / name).write_bytes(
                        base64.b64decode(received[0][2])
                    )
                else:
                    error = page.locator("[data-glyftix-upload]").text_content()
                    row.update(
                        state="shape"
                        if "границы" in error
                        else "policy"
                        if "политик" in error
                        else "other",
                        error=error,
                    )
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
        browser.close()


if __name__ == "__main__":
    (OUT / "results/received").mkdir(exist_ok=True)
    run()
