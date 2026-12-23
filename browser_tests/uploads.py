"""Test trusted file input and drag events on an isolated local fixture."""

import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.documents import extract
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
        page = ctx.new_page()
        page.route(
            "https://**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body="""<textarea id="prompt-textarea"></textarea><input type=file multiple><div data-message-author-role=user></div><div data-message-author-role=assistant></div>
        <script>
        const received=[];
        for(const type of ["input","change","drop"])window.addEventListener(type,async e=>{
          e.preventDefault();
          for(const file of e.dataTransfer?.files||e.target.files||[]){
            received.push([type,file.name,await file.text()]);
          }
        },true);
        window.addEventListener("dragover",e=>e.preventDefault());
        </script>""",
            ),
        )
        page.goto("https://chatgpt.com/")
        expect(page.locator("[data-glyftix]")).to_be_visible()
        file = page.locator("input")
        sample = Path(td) / "private.csv"
        sample.write_text("ID;Email\n1;demo@example.org\n")
        file.set_input_files(sample)
        toast = page.locator("[data-glyftix-upload]")
        expect(toast).to_contain_text("glyftix-", timeout=10000)
        page.wait_for_function("received.length===2")
        received = page.evaluate("received")
        assert all(
            name.startswith("glyftix-") and "demo@" not in text and "[EMAIL_" in text
            for _, name, text in received
        ), received
        _, name, text = received[0]
        alias = text.split(";")[-1].strip()
        page.evaluate(
            """([name,key])=>{
         document.querySelector('[data-message-author-role=user]').textContent="glyftix-…csv";
         history.pushState({},'','/c/test');
         document.querySelector('[data-message-author-role=assistant]').textContent=key;
        }""",
            [name, alias],
        )
        expect(page.locator("[data-glyftix-word]")).to_have_count(1)
        # Markdown and the table widget can be siblings within the same turn.
        page.evaluate(
            """alias=>{
           document.querySelector('[data-message-author-role=assistant]').textContent="Result";
           const main=document.createElement('main');
           main.innerHTML='<article><div class="markdown">Response</div><div role="grid"><div role="row"><span></span></div></div><a href="#file">Download (.xlsx)</a><div>contacts.xlsx</div></article>';
           main.querySelector("span").textContent=alias;
           document.body.append(main);
        }""",
            alias,
        )
        expect(page.locator("[role=grid] [data-glyftix-word]")).to_have_count(1)
        assert "demo@example.org" not in page.content()
        import openpyxl
        import xlsxwriter

        downloads = Path(td) / "Downloads"
        downloads.mkdir()
        (downloads / "contacts.xlsx").write_bytes(b"old")
        source = downloads / "contacts (1).xlsx"
        page.evaluate("""()=>{
           document.querySelector("article div:last-child").textContent="Контакты.xlsx";
           document.body.insertAdjacentHTML("beforeend",'<aside><span>contacts .XLSX</span><button aria-label="Download"><svg></svg></button></aside>');
        }""")
        template = Path(td) / "template.xlsx"
        with xlsxwriter.Workbook(template) as book:
            sheet = book.add_worksheet()
            sheet.merge_range("A1:B1", "Title")
            sheet.freeze_panes(2, 0)
            sheet.write_string(2, 1, alias, book.add_format({"bold": True}))
        masked = base64.b64encode(template.read_bytes()).decode()
        ctx.new_cdp_session(page).send(
            "Browser.setDownloadBehavior",
            {"behavior": "allow", "downloadPath": str(downloads)},
        )
        page.evaluate(
            """encoded=>{
           const blob=new Blob([Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))]);
           document.querySelector("aside button").onclick=()=>{
             const a=document.createElement("a");
             a.download="contacts (1).xlsx";
             a.href=URL.createObjectURL(blob);
             // Simulate download latency beyond the filesystem timestamp tick.
             setTimeout(()=>a.click(), 50);
           };
        }""",
            masked,
        )
        page.locator("aside button").click()
        expect(toast).to_contain_text("Готовый XLSX", timeout=28000)
        expect(page.locator("[data-glyftix-sheet]")).to_have_count(1)
        for _ in range(50):
            frame = next(
                (f for f in page.frames if f.url.endswith("/sheet.html")), None
            )
            if frame:
                break
            page.wait_for_timeout(100)
        assert frame
        expect(frame.locator("td.mark")).to_have_text("demo@example.org")
        assert "demo@example.org" not in page.content()
        frame.locator("button").click()
        expect(page.locator("[data-glyftix-sheet]")).to_have_count(0)
        restored = openpyxl.load_workbook(source).active
        assert (
            restored["B3"].value == "demo@example.org"
            and restored["B3"].font.bold
            and restored.freeze_panes == "A3"
        )
        assert (downloads / "contacts.xlsx").read_bytes() == b"old"
        assert len(list(downloads.iterdir())) == 2
        browser_downloads = []
        page.on("download", lambda item: browser_downloads.append(item))
        page.evaluate(
            """encoded=>{
            const a=document.createElement("a");
            a.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))]));
            a.download="contacts.xlsx";
            a.id="blob-link";
            a.textContent="Скачать XLSX";
            document.querySelector("article").append(a);
        }""",
            masked,
        )
        page.locator("#blob-link").click()
        expect(page.locator("[data-glyftix-sheet]")).to_have_count(1, timeout=6000)
        assert not browser_downloads
        assert (
            openpyxl.load_workbook(downloads / "contacts (2).xlsx").active["B3"].value
            == "demo@example.org"
        )
        assert len(list(downloads.iterdir())) == 3
        page.keyboard.press("Escape")
        print("Blob intercepted before browser download, existing files preserved")
        print("Grid and automatic XLSX reply recovery OK")
        blocked = Path(td) / "blocked.csv"
        blocked.write_text("password=synthetic")
        file.set_input_files(blocked)
        expect(toast).to_contain_text("запрещена")
        assert page.evaluate("received.length") == 2
        session = ctx.new_cdp_session(page)
        data = {"items": [], "files": [str(sample)], "dragOperationsMask": 1}
        for kind in ("dragEnter", "dragOver", "drop"):
            session.send(
                "Input.dispatchDragEvent",
                {"type": kind, "x": 90, "y": 110, "data": data},
            )
        page.wait_for_function("received.length===3", timeout=6000)
        kind, name, value = page.evaluate("received[2]")
        assert kind == "drop" and "demo@" not in value and "[EMAIL_" in value
        sample = Path(td) / "private.xlsx"
        with xlsxwriter.Workbook(sample) as book:
            sheet = book.add_worksheet("confidential")
            sheet.write_string(0, 0, "ID")
            sheet.write_string(0, 1, "Email")
            sheet.write_string(0, 2, "Full Name")
            sheet.write_string(2, 2, "Zora O’Neill")
            sheet.write_number(2, 0, 42)
            sheet.write_string(2, 1, "demo@example.org")
            sheet.write_comment(0, 0, "hidden@example.org")
        file.set_input_files(sample)
        page.wait_for_function("received.length===5", timeout=6000)
        data = file.evaluate(
            "async el=>btoa(String.fromCharCode(...new Uint8Array(await el.files[0].arrayBuffer())))"
        )
        import io
        from zipfile import ZipFile

        with ZipFile(io.BytesIO(base64.b64decode(data))) as z:
            xml = b"".join(z.read(f) for f in z.namelist())
            assert b"example.org" not in xml and b"confidential" not in xml
        text = extract("xlsx", data)["text"]
        assert text.startswith("ID\tEmail\tFull Name\n\n42\t[EMAIL_"), text
        assert "\t[PERSON_" in text and "Zora" not in text
        print("XLSX cells, gaps, masking and metadata OK")
        print("Picker, first-turn restoration, blocked CSV, dropped file OK")
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (900, 180), "white")
        ImageDraw.Draw(image).text(
            (40, 50),
            "Телефон +7 900 123 45 67",
            font=ImageFont.truetype("DejaVuSans.ttf", 48),
            fill="black",
        )
        page.goto("https://chatgpt.com/?test=image")
        expect(page.locator("[data-glyftix]")).to_be_visible()
        picture = Path(td) / "private.png"
        image.save(picture)
        preview = page.locator("[data-glyftix-vision]")
        file.set_input_files(picture)
        expect(preview).to_be_visible(timeout=12000)
        assert page.evaluate("received.length") == 0
        page.keyboard.press("Escape")
        expect(preview).to_have_count(0)
        expect(toast).to_contain_text("отменена")
        file.set_input_files(picture)
        expect(preview).to_be_visible(timeout=12000)
        bounds = preview.bounding_box()
        ctx.grant_permissions(
            ["clipboard-read", "clipboard-write"], origin="https://chatgpt.com"
        )
        page.mouse.click(
            bounds["x"] + bounds["width"] * 0.42, bounds["y"] + bounds["height"] - 40
        )
        page.wait_for_function(
            "async()=> (await navigator.clipboard.readText()).includes('[PHONE_')",
            timeout=4000,
        )
        instruction = page.evaluate("navigator.clipboard.readText()")
        assert "900" not in instruction
        page.mouse.click(
            bounds["x"] + bounds["width"] - 92, bounds["y"] + bounds["height"] - 40
        )
        expect(toast).to_contain_text("glyftix-", timeout=6000)
        page.wait_for_function("received.length===2", timeout=6000)
        data = file.evaluate(
            "async el=>btoa(String.fromCharCode(...new Uint8Array(await el.files[0].arrayBuffer())))"
        )
        with Image.open(io.BytesIO(base64.b64decode(data))) as result:
            colors = result.convert("RGB").crop((380, 70, 440, 92)).getcolors(5000)
            assert sum(n for n, c in colors if max(c) < 110) > 800
            assert result.height > image.height
            assert (
                len(
                    result.crop(
                        (66, image.height + 46, 500, image.height + 81)
                    ).getcolors(100000)
                )
                > 2
            )
        keys = re.findall(r"\[PHONE_\d+_[a-z]{12}\]", instruction)
        assert len(keys) == 1
        page.evaluate(
            """key=>{
          document.querySelector('[data-message-author-role=user]').textContent="Повтори метку телефона с картинки";
          history.pushState({}, "", "/c/vision");
          const el=document.createElement("div");
          el.id="vision-answer";
          el.dataset.messageAuthorRole="assistant";
          el.textContent=key;
          document.body.append(el);
        }""",
            keys[0],
        )
        expect(page.locator("#vision-answer [data-glyftix-word]")).to_have_count(
            1, timeout=8000
        )
        print("Vision cancellation, confirmation, legend and inline recovery OK")
        ctx.grant_permissions(
            ["clipboard-read", "clipboard-write"], origin="https://chatgpt.com"
        )
        page.evaluate(
            """async data=>{
            window.pasted=[];
            window.addEventListener("paste",e=>pasted.push(e.clipboardData.files[0]?.name),true);
            const blob=await (await fetch("data:image/png;base64,"+data)).blob();
            await navigator.clipboard.write([new ClipboardItem({"image/png":blob})]);
        }""",
            base64.b64encode(picture.read_bytes()).decode(),
        )
        page.locator("textarea").focus()
        page.keyboard.press("Control+v")
        expect(preview).to_be_visible(timeout=12000)
        assert page.evaluate("pasted.length") == 0
        bounds = preview.bounding_box()
        page.mouse.click(
            bounds["x"] + bounds["width"] - 92, bounds["y"] + bounds["height"] - 40
        )
        page.wait_for_function("pasted.length===1", timeout=6000)
        assert page.evaluate("pasted[0]").startswith("glyftix-")
        print("Vision paste OK")
        page.goto("https://chatgpt.com/?test=names")
        expect(page.locator("[data-glyftix]")).to_be_visible()
        form = Image.new("RGB", (960, 370), "white")
        for i, line in enumerate(
            ["СНИЛС", "Фамилия: ИВАНОВ", "Имя: ИВАН", "Отчество: ИВАНОВИЧ"]
        ):
            ImageDraw.Draw(form).text(
                (40, 10 + 84 * i),
                line,
                fill="black",
                font=ImageFont.truetype("DejaVuSans.ttf", 44),
            )
        card = Path(td) / "form.png"
        form.save(card)
        file.set_input_files(card)
        expect(preview).to_be_visible(timeout=12000)
        bounds = preview.bounding_box()
        page.mouse.click(
            bounds["x"] + bounds["width"] * 0.42, bounds["y"] + bounds["height"] - 40
        )
        page.wait_for_function(
            "async()=> (await navigator.clipboard.readText()).includes('[PERSON_')",
            timeout=4000,
        )
        guide = page.evaluate("navigator.clipboard.readText()")
        names = re.findall(r"\[PERSON_\d+_[a-z]{12}\]", guide)
        assert len(set(names)) == 3 and "ИВАН" not in guide
        page.mouse.click(
            bounds["x"] + bounds["width"] - 92, bounds["y"] + bounds["height"] - 40
        )
        page.wait_for_function("received.length===2", timeout=6000)
        page.evaluate(
            """keys=>{
              document.querySelector('[data-message-author-role=user]').textContent="Повтори ФИО";
              history.pushState({}, "", "/c/names");
              document.querySelector('[data-message-author-role=assistant]').textContent=keys.join(" ");
            }""",
            names,
        )
        page.wait_for_function(
            """()=> [...document.querySelectorAll('[data-glyftix-word]')]
                .filter(el=>el.style.userSelect==='all').length===3""",
            timeout=8000,
        )
        page.evaluate("""()=>{
          document.activeElement.blur();
          getSelection().selectAllChildren(document.querySelector('[data-message-author-role=assistant]'));
        }""")
        page.keyboard.press("Control+c")
        assert page.evaluate("navigator.clipboard.readText()").split() == [
            "ИВАНОВ",
            "ИВАН",
            "ИВАНОВИЧ",
        ]
        print("Vision labelled form, exact name recovery and copy OK")
        # Neither the originals nor the first approved image may be dispatched
        # while another file in the same selection is still pending.
        page.goto("https://chatgpt.com/?test=batch")
        expect(page.locator("[data-glyftix]")).to_be_visible()
        second = Path(td) / "second.png"
        image.save(second)

        def accept_preview():
            expect(preview).to_be_visible(timeout=12000)
            bounds = preview.bounding_box()
            page.mouse.click(
                bounds["x"] + bounds["width"] - 92, bounds["y"] + bounds["height"] - 40
            )
            expect(preview).to_have_count(0)

        file.set_input_files([picture, blocked])
        accept_preview()
        expect(toast).to_contain_text("Ничего не прикреплено", timeout=12000)
        assert page.evaluate("received.length") == 0
        file.set_input_files([picture, second])
        accept_preview()
        expect(preview).to_be_visible(timeout=12000)
        page.keyboard.press("Escape")
        expect(toast).to_contain_text("отменена")
        assert page.evaluate("received.length") == 0
        file.set_input_files([picture, second, Path(td) / "private.csv"])
        accept_preview()
        assert page.evaluate("received.length") == 0
        accept_preview()
        expect(toast).to_contain_text("копий — 3", timeout=12000)
        page.wait_for_function("received.length===6")
        assert page.evaluate("""["input","change"].every(type=>{
          const items=received.filter(r=>r[0]===type);
          return items.length===3 && new Set(items.map(r=>r[1])).size===3 &&
            items.every(r=>r[1].startsWith('glyftix-')) &&
            items[2][2].includes('[EMAIL_') && !items[2][2].includes('demo@')
        })""")
        print("Batch images, mixed CSV, cancel and policy rejection OK")
        for host in ("claude.ai", "chat.deepseek.com", "gemini.google.com"):
            page.goto("https://" + host + "/")
            data = {"items": [], "files": [str(picture)], "dragOperationsMask": 1}
            if host == "claude.ai":
                data["files"].append(str(second))
            for kind in ("dragEnter", "dragOver", "drop"):
                session.send(
                    "Input.dispatchDragEvent",
                    {"type": kind, "x": 90, "y": 110, "data": data},
                )
            expect(preview).to_be_visible(timeout=12000)
            assert page.evaluate("received.length") == 0
            bounds = preview.bounding_box()
            page.mouse.click(
                bounds["x"] + bounds["width"] - 92, bounds["y"] + bounds["height"] - 40
            )
            if host == "claude.ai":
                expect(preview).to_have_count(0)
                accept_preview()
            page.wait_for_function(
                "n=>received.length===n", arg=len(data["files"]), timeout=6000
            )
            assert page.evaluate("received.every(r=>r[1].startsWith('glyftix-'))")
            print("Vision drop", host, "OK")
    finally:
        ctx.close()
