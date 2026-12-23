"""End-to-end round trip in an isolated profile, with synthetic chat pages."""

import base64
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from glyftix.personal.policy import default
from glyftix.personal.service import save

with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
    env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td + "/.config")
    subprocess.run(
        [sys.executable, "-m", "glyftix.browser", "install", "--local-personal"],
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
        worker = (
            ctx.service_workers[0]
            if ctx.service_workers
            else ctx.wait_for_event("serviceworker")
        )
        panel = ctx.new_page()
        panel.on("pageerror", lambda e: print(e))
        panel.goto(worker.url.replace("worker.js", "popup.html"))

        def fixture():
            page = ctx.new_page()
            page.route(
                "https://**/*",
                lambda route: route.fulfill(
                    content_type="text/html",
                    body='<textarea id="prompt-textarea"></textarea><div data-message-author-role="user"></div><article><div data-message-author-role="assistant"></div></article>',
                ),
            )
            page.goto("https://chatgpt.com/")
            expect(page.locator("[data-glyftix]")).to_be_visible()
            panel.evaluate("tabStatus()")
            expect(panel.locator("#vault, #mode, #inline")).to_have_count(0)
            expect(panel.locator("#recovery")).to_be_visible()
            expect(panel.locator("#forget")).to_be_hidden()
            return page

        chat = fixture()
        text = "📩 Отправь Ивану Петрову на demo@example.test и demo@example.test"
        field = chat.locator("textarea")
        field.fill(text)
        expect(field).to_have_value(re.compile(r"\[PERSON_1_"), timeout=7000)
        masked = field.input_value()
        tokens = re.findall(r"\[[A-Z]+_\d+_[a-z]{12}\]", masked)
        assert len(tokens) == 3 and tokens[1] == tokens[2] and "demo@" not in masked
        # ChatGPT can assign the route before rendering the first user turn.
        chat.evaluate("history.pushState({},'', '/c/test?model=first')")
        chat.wait_for_timeout(650)
        panel.evaluate("tabStatus()")
        expect(panel.locator("#recovery")).to_be_visible()
        panel.evaluate("document.querySelector('#recovery').open=true")
        expect(panel.locator("#waiting")).to_be_visible()
        panel.evaluate("m=>restore(m)", masked)
        assert panel.locator("#restored").is_hidden()
        chat.evaluate(
            """m=>{
                history.replaceState({},'', '/c/test');
                document.querySelector('[data-message-author-role=user]').textContent=m;
                document.querySelector('[data-message-author-role=assistant]').textContent='Ответ '+m;
            }""",
            masked,
        )
        words = chat.locator("[data-glyftix-word]")
        expect(words).to_have_count(3)

        def wait_words(n):
            for _ in range(60):
                frames = [f for f in chat.frames if f.url.endswith("/word.html")]
                if len(frames) == n and all(
                    f.locator("body").text_content() for f in frames
                ):
                    return frames
                chat.wait_for_timeout(80)
            raise AssertionError("Unexpected number of rendered words")

        frames = wait_words(3)
        expect(panel.locator("#waiting")).to_be_hidden()
        assert sorted(f.locator("body").text_content() for f in frames) == sorted(
            ["Ивану Петрову", "demo@example.test", "demo@example.test"]
        )
        ctx.grant_permissions(
            ["clipboard-read", "clipboard-write"], origin="https://chatgpt.com"
        )
        chat.bring_to_front()
        reply = chat.locator("[data-message-author-role=assistant]")
        chat.evaluate("document.activeElement.blur()")

        def clipboard():
            return chat.evaluate("navigator.clipboard.readText()")

        reply.evaluate("el=>getSelection().selectAllChildren(el)")
        chat.keyboard.press("Control+c")
        assert clipboard() == "Ответ " + text, (
            clipboard(),
            reply.inner_text(),
            chat.evaluate("getSelection().toString()"),
        )
        box = reply.bounding_box()
        last = words.last.bounding_box()
        chat.mouse.move(box["x"], box["y"] + box["height"] / 2)
        chat.mouse.down()
        chat.mouse.move(
            last["x"] + last["width"] + 10, box["y"] + box["height"] / 2, steps=15
        )
        chat.mouse.up()
        assert chat.evaluate("getSelection().toString()") == "Ответ " + masked, (
            chat.evaluate("getSelection().toString()")
        )
        chat.keyboard.press("Control+c")
        assert clipboard() == "Ответ " + text
        chat.locator("[data-message-author-role=user]").evaluate(
            "el=>getSelection().selectAllChildren(el)"
        )
        chat.keyboard.press("Control+c")
        assert clipboard() == masked
        words.first.dblclick()
        chat.keyboard.press("Control+c")
        assert clipboard() == "Ивану Петрову", (
            clipboard(),
            chat.evaluate("getSelection().toString()"),
        )
        reply.evaluate("""el=>{
          const turn=el.parentElement;
          const btn=document.createElement('button');
          btn.dataset.testid='copy-turn-action';
          btn.textContent='Copy';
          btn.onclick=()=>navigator.clipboard.writeText('masked');
          turn.append(btn);
        }""")
        chat.locator("[data-testid=copy-turn-action]").click()
        expect(
            chat.get_by_role("status").filter(has_text="Скопировано с заменами")
        ).to_be_visible()
        assert clipboard() == "Ответ " + text, clipboard()
        chat.evaluate("getSelection().removeAllRanges()")
        # Chrome can paint an opaque iframe despite transparent CSS. Check pixels.
        for scheme, bg, fg in [("dark", 0, 236), ("light", 255, 22)]:
            chat.evaluate(
                """([scheme,bg,fg])=>{
                const style=document.documentElement.style;
                style.colorScheme=scheme;
                style.backgroundColor='rgb('+[bg,bg,bg]+')';
                style.color='rgb('+[fg,fg,fg]+')';
            }""",
                [scheme, bg, fg],
            )
            expect(frames[0].locator("body")).to_have_css(
                "color", f"rgb({fg}, {fg}, {fg})"
            )
            png = words.first.screenshot()
            ratio = panel.evaluate(
                """async ([encoded,bg])=>{
                const img=new Image();
                img.src='data:image/png;base64,'+encoded;
                await img.decode();
                const c=new OffscreenCanvas(img.width,img.height).getContext('2d');
                c.drawImage(img,0,0);
                const pixels=c.getImageData(0,0,img.width,img.height).data;
                let n=0;
                for(let i=0;i<pixels.length;i+=4) if (pixels[i]===bg) n++;
                return n/(img.width*img.height);
            }""",
                [base64.b64encode(png).decode(), bg],
            )
            assert 0.5 < ratio < 1, (scheme, ratio)
        chat.evaluate("document.documentElement.removeAttribute('style')")
        assert "demo@" not in chat.content()
        assert "demo@" not in chat.evaluate("document.body.innerText")
        assert (
            chat.evaluate(
                "document.querySelector('[data-message-author-role=assistant]').textContent"
            )
            == "Ответ " + masked
        )
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text("Ответ " + text)
        assert "demo@" not in chat.content()
        panel.evaluate(
            """()=>{document.querySelector('#draft').value='demo@example.test, next@example.test';return request('scan')}"""
        )
        preview = panel.locator("article pre").text_content()
        assert tokens[1] in preview and "[EMAIL_2_" in preview, preview
        panel.evaluate("restore('[EMAIL_1_oooooooooooo]')")
        assert panel.locator("#restored").is_hidden()
        chat.evaluate("""()=>{
            const btn=document.createElement('button');
            btn.dataset.testid='stop-button';
            document.body.append(btn);
            const el=document.querySelector('[data-message-author-role=assistant]');
            el.textContent = el.textContent;
        }""")
        chat.wait_for_timeout(650)
        expect(words).to_have_count(0)
        chat.evaluate(
            """([name,email])=>{
          const el=document.querySelector('[data-message-author-role=assistant]');
          const strong=document.createElement('strong');
          strong.textContent=name;
          el.replaceChildren('Отправьте ',strong,' письмо на '+email+'.');
          el.style.cssText='padding:24px; font:18px/1.6 system-ui;color:#222;max-width:740px';
          document.querySelector('[data-testid=stop-button]').remove();
        }""",
            tokens[:2],
        )
        expect(words).to_have_count(2)
        wait_words(2)
        expect(chat.locator("strong [data-glyftix-word]")).to_have_count(1)
        assert (
            chat.locator("[data-message-author-role=user] [data-glyftix-word]").count()
            == 0
        )
        chat.locator("[data-message-author-role=assistant]").screenshot(
            path="/tmp/glyinline.png"
        )
        # Streaming can split an intact alias among several inline spans.
        chat.evaluate(
            """key=>{
            const reply = document.querySelector('[data-message-author-role=assistant]');
            const part = document.createElement('span');
            part.textContent = key.slice(6, 12);
            reply.replaceChildren('Ответ ' + key.slice(0, 6), part, key.slice(12) + '.');
        }""",
            tokens[1],
        )
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text("Ответ demo@example.test.")
        expect(words).to_have_count(1)
        assert wait_words(1)[0].locator("body").text_content() == "demo@example.test"
        assert "demo@" not in chat.content()
        # The stop control can be reused as a send button without being removed.
        chat.evaluate(
            """key=>{
            const btn = document.createElement('button');
            btn.dataset.testid = 'stop-button';
            document.body.append(btn);
            const reply = document.querySelector('[data-message-author-role=assistant]');
            reply.textContent = key;
        }""",
            tokens[0],
        )
        chat.wait_for_timeout(700)
        expect(words).to_have_count(0)
        chat.evaluate(
            "document.querySelector('[data-testid=stop-button]').dataset.testid='send-button'"
        )
        expect(words).to_have_count(1)
        assert wait_words(1)[0].locator("body").text_content() == "Ивану Петрову"
        # No readable assistant turn. Pasted text must still work.
        chat.locator("[data-message-author-role=assistant]").evaluate("el=>el.remove()")
        panel.evaluate("restore()")
        expect(panel.locator("#restore-status")).to_contain_text("на странице")
        phone = "+7 999 123-45-67"
        field.fill(phone)
        expect(field).to_have_value(re.compile(r".*\[PHONE_"), timeout=7000)
        template = "Принял новые данные:\n\nНомер телефона: {}\n\nФИО: {}"
        pasted = template.format(field.input_value(), tokens[0])
        expected = template.format(phone, "Ивану Петрову")
        panel.evaluate(
            """m=>{
            const input = document.querySelector('#answer');
            input.closest('details').open = true;
            input.value = m;
            input.dispatchEvent(new Event('input'));
            document.querySelector('#restore').click();
        }""",
            pasted,
        )
        expect(panel.locator("#restore")).to_have_text("Восстановить вставленный текст")
        expect(panel.locator("#restored")).to_have_text(expected)
        panel.evaluate("document.querySelector('#clear-answer').click()")
        expect(panel.locator("#restore")).to_have_text("Восстановить последний ответ")
        chat.evaluate(
            """m=>{
            for (const role of ['assistant','user']) {
                const turn = document.createElement('article');
                turn.dataset.turn = role;
                turn.style.display = 'contents';
                const p = document.createElement('p');
                p.textContent = role === 'assistant' ? m : 'user ' + m;
                turn.append(p);
                document.body.append(turn);
            }
        }""",
            pasted,
        )
        expect(words).to_have_count(2)
        wait_words(2)
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text(expected)
        assert phone not in chat.content()
        field.fill("password=synthetic")
        chat.wait_for_timeout(800)
        assert field.input_value() == "password=synthetic"
        other = fixture()
        panel.evaluate("m=>restore(m)", masked)
        assert panel.locator("#restored").is_hidden()
        other.close()
        chat.bring_to_front()
        panel.evaluate("tabStatus()")
        panel.evaluate("document.querySelector('#recovery').open=true")
        panel.evaluate("m=>restore(m)", masked)
        expect(panel.locator("#restored")).to_have_text(text)
        panel.bring_to_front()
        panel.set_viewport_size({"width": 370, "height": 680})
        panel.evaluate("document.querySelector('#recovery').open=false")
        panel.evaluate("document.querySelector('#clear').click()")
        panel.screenshot(path="/tmp/gly-reversible.png")
        chat.bring_to_front()
        chat.evaluate("history.pushState({},'', '/c/other')")
        panel.evaluate("m=>restore(m)", masked)
        assert panel.locator("#restored").is_hidden()
        expect(words).to_have_count(0)
        # A fresh chat is immediately reversible. Test role-less Markdown
        # and a hidden stop button left behind after generation.
        chat.evaluate("""()=>{
          document.querySelectorAll('article').forEach(el=>el.remove());
          history.pushState({},'', '/');
        }""")
        field.fill(phone)
        expect(field).to_have_value(re.compile(r"\[PHONE_1_"), timeout=7000)
        new_key = field.input_value()
        chat.evaluate(
            """key=>{
          history.pushState({},'', '/c/second');
          const main = document.createElement('main');
          main.innerHTML = '<article><div class="user-message-bubble"></div></article><article><div class="markdown"></div></article><button hidden data-testid="stop-button"></button>';
          main.querySelector('.user-message-bubble').textContent = key;
          main.querySelector('.markdown').textContent = 'Ответ ' + key;
          document.body.append(main);
        }""",
            new_key,
        )
        expect(words).to_have_count(1)
        wait_words(1)
        panel.evaluate("tabStatus()")
        expect(panel.locator("#recovery")).to_be_visible()
        panel.evaluate("document.querySelector('#recovery').open=true")
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text("Ответ " + phone)
        panel.evaluate("document.querySelector('#forget').click()")
        expect(panel.locator("#empty")).to_contain_text("удалены вручную")
        expect(panel.locator("#forget")).to_be_hidden()
        expect(words).to_have_count(0)
        panel.evaluate("m=>restore(m)", new_key)
        assert panel.locator("#restored").is_hidden()
        field.fill(phone)
        expect(field).to_have_value(re.compile(r"\[PHONE_1_"))
        assert field.input_value() != new_key
        # Signed-in desktop: user turn exists before a permanent ID is assigned.
        signed = ctx.new_page()
        signed.route(
            "https://**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body='<main><div data-user-message-bubble></div><div data-turn-response data-final-response data-chatgpt-assistant-response><div data-response-body><p></p></div></div></main><div data-composer-markdown contenteditable="true"></div>',
            ),
        )
        signed.goto("https://chatgpt.com/")
        signed_editor = signed.locator("[data-composer-markdown]")
        signed_editor.fill(phone)
        expect(signed_editor).to_have_text(re.compile(r"\[PHONE_1_"), timeout=7000)
        first_alias = signed_editor.inner_text()
        signed.evaluate(
            r"""key=>{
            document.querySelector('[data-user-message-bubble]').textContent=key;
            history.pushState({},'', '/c/local-chatgpt%3A1234-abcd');
            const line=document.querySelector('[data-response-body] p');
            line.textContent='Твой номер: ';
            for (const piece of key.match(/\[PHONE|_|1|[a-z]+\]/g)) {
                const span=document.createElement('span');
                const strong=document.createElement('strong');
                strong.textContent=piece;
                span.append(strong);
                line.append(span);
            }
        }""",
            first_alias,
        )
        signed.wait_for_timeout(750)
        expect(signed.locator("[data-glyftix-word]")).to_have_count(0)
        signed.evaluate("history.replaceState({},'', '/c/assigned-id')")
        expect(
            signed.locator("[data-response-body] [data-glyftix-word]")
        ).to_have_count(1)
        expect(
            signed.locator("[data-user-message-bubble] [data-glyftix-word]")
        ).to_have_count(0)
        panel.evaluate("tabStatus()")
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text("Твой номер: " + phone)
        assert phone not in signed.locator("main").inner_text()
        signed.close()
        rich = fixture()
        rich.bring_to_front()
        rich.locator("textarea").fill("demo@example.test")
        expect(rich.locator("textarea")).to_have_value(
            re.compile(r"\[EMAIL_1_"), timeout=7000
        )
        alias = rich.locator("textarea").input_value()
        rich.evaluate(
            """key=>{
            const article=document.querySelector("article");
            article.innerHTML='<div data-turn-response><div data-response-body><h2>Отчёт</h2><ul><li><strong>А &amp; Б</strong></li></ul>'+
                '<table style="width:76px;table-layout:fixed;font:11px/16px Arial"><thead><tr><th>Почта</th></tr></thead><tbody>'+
                ('<tr><td>'+key+'</td></tr>').repeat(41)+'</tbody></table>'+
                '<pre><code>&lt;test&gt;</code></pre><span hidden>hidden-text</span></div></div>'+
                '<div><button aria-label="Copy"><span>Copy</span></button></div>';
            article.querySelector("button").onclick=()=>navigator.clipboard.writeText("masked");
        }""",
            alias,
        )
        cells = rich.locator("td [data-glyftix-word]")
        expect(cells).to_have_count(41, timeout=9000)
        rich.wait_for_timeout(2300)
        for cell in (cells.first, cells.last):
            expect(cell).to_have_css("font-size", "14px")
            assert cell.bounding_box()["height"] >= 35, cell.bounding_box()
        rich.locator("button[aria-label=Copy]").click()
        expect(
            rich.get_by_role("status").filter(
                has_text="Скопировано с заменами и форматированием"
            )
        ).to_be_visible()
        plain = rich.evaluate("navigator.clipboard.readText()")
        assert plain.count("demo@example.test") == 41 and alias not in plain, plain[
            :200
        ]
        html = rich.evaluate(
            """async()=>await (await (await navigator.clipboard.read())[0].getType("text/html")).text()"""
        )
        assert html.count("demo@example.test") == 41 and alias not in html, html[:500]
        assert all(
            t in html
            for t in ("<table", "<strong", "<ul", "<h2", "&lt;test&gt;", "<td")
        ), html[:500]
        assert "hidden-text" not in html and "iframe" not in html
        assert "demo@example.test" not in rich.content()
        rich.locator("table").evaluate('el=>el.style.width="400px"')
        rich.wait_for_timeout(500)
        assert (
            cells.first.bounding_box()["height"] < 40
            and cells.last.bounding_box()["height"] < 40
        )
        rich.close()
        print("Rich copy, plain text, responsive table and isolated values OK")
        # ChatGPT desktop guest UI uses the mobile composer and /uc/ paths.
        guest = ctx.new_page()
        guest.route(
            "https://**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body='<form data-mobile-composer><div data-composer-editor-host><textarea id="mobile-composer-prompt" data-mobile-composer-prompt name="prompt"></textarea></div></form><ol data-conversation-transcript></ol>',
            ),
        )
        guest.goto("https://chatgpt.com/")
        prompt = guest.locator("textarea")
        prompt.fill(phone)
        expect(prompt).to_have_value(re.compile(r"\[PHONE_1_"), timeout=7000)
        alias = prompt.input_value()
        guest.evaluate(
            """key=>{
            history.pushState({}, "", "/uc/guest-id");
            document.querySelector("ol").innerHTML =
              '<li data-message-role="user"><div data-user-message-bubble><p data-user-message-copy>'+key+'</p></div></li>'+
              '<li data-message-role="assistant"><div data-assistant-markdown-root><div aria-busy="true"><p><span>'+key+'</span></p></div></div></li>';
        }""",
            alias,
        )
        guest.wait_for_timeout(800)
        expect(guest.locator("[data-glyftix-word]")).to_have_count(0)
        guest.locator("[aria-busy]").evaluate(
            "el=>el.setAttribute('aria-busy','false')"
        )
        expect(
            guest.locator("[data-message-role=assistant] [data-glyftix-word]")
        ).to_have_count(1)
        expect(
            guest.locator("[data-message-role=user] [data-glyftix-word]")
        ).to_have_count(0)
        panel.evaluate("tabStatus()")
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text(phone)
        guest.evaluate("history.pushState({},'', '/c/guest-id')")
        expect(guest.locator("[data-glyftix-word]")).to_have_count(0)
        guest.close()
        # Exercise the actual second scan before a synthetic chat accepts Enter.
        for original, expected in [
            ("Перезвони +44 20 7946 0222", r"Перезвони \[PHONE_1_[a-z]{12}\]"),
            (
                "Отправь Петровой Анне Викторовне письмо по заявке 42.",
                r"Отправь \[PERSON_1_[a-z]{12}\] письмо по заявке 42\.",
            ),
            ("Почта team [at] example [dot] org", r"Почта \[EMAIL_1_[a-z]{12}\]"),
        ]:
            retry = fixture()
            field91 = retry.locator("textarea")
            field91.fill(original)
            expect(field91).to_have_value(
                re.compile("^" + expected + "$"), timeout=7000
            )
            retry.evaluate("""()=>window.addEventListener("keydown",e=>{
              if(e.key==="Enter"&&!e.defaultPrevented)window.delivered=true
            })""")
            retry.wait_for_timeout(1200)
            field91.press("Enter")
            assert retry.evaluate("window.delivered"), (
                "second check stopped masked input"
            )
            retry.close()
        print("International, inflected name and disguised email passed second scan")
        # First send with document replacement, not pushState.
        fresh = fixture()
        draft = fresh.locator("textarea")
        draft.fill("Мой номер " + phone)
        expect(draft).to_have_value(re.compile(r"Мой номер \[PHONE_1_"), timeout=7000)
        outgoing = draft.input_value()
        key = outgoing.split()[-1]
        fresh.evaluate("""()=>document.addEventListener('keydown', e=>{
          if(e.key==='Enter' && !e.defaultPrevented) location.assign('/c/created');
        })""")
        fresh.wait_for_timeout(700)
        draft.press("Enter")
        fresh.wait_for_url("**/c/created", timeout=5000)
        fresh.evaluate(
            """key=>{
            document.querySelector('[data-message-author-role=assistant]').innerHTML='Твой номер телефона: <strong>'+key+'</strong>';
        }""",
            key,
        )
        fresh.wait_for_timeout(400)
        expect(fresh.locator("[data-glyftix-word]")).to_have_count(0)
        fresh.locator("[data-message-author-role=user]").evaluate(
            "(el,m)=>el.textContent=m", outgoing
        )
        expect(fresh.locator("strong [data-glyftix-word]")).to_have_count(1)
        panel.evaluate("tabStatus()")
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text("Твой номер телефона: " + phone)
        assert phone not in fresh.content()
        fresh.reload()
        fresh.locator("[data-message-author-role=user]").evaluate(
            "(el,m)=>el.textContent=m", outgoing
        )
        panel.evaluate("tabStatus()")
        panel.evaluate("m=>restore(m)", key)
        assert panel.locator("#restored").is_hidden()
        # Full CRM sample: exercise the native NER, re-scan, display and audit.
        bulk = fixture()
        crm = (Path(__file__).parent / "fixtures/crm.txt").read_text().strip()
        box = bulk.locator("textarea")
        box.fill(crm)
        expect(box).to_have_value(re.compile(r"\[PHONE_1_"), timeout=12000)
        batch = box.input_value()
        assert all(
            v not in batch
            for v in (
                "123-45-67",
                "Тестовая",
                "12345678",
                "66778899",
                "Новиков",
                "example.org",
            )
        )
        aliases = re.findall(r"\[[A-Z_]+_\d+_[a-z]{12}\]", batch)
        assert len(aliases) > 40 and batch.count("Телефон:") == crm.count("Телефон:")
        bulk.evaluate(
            """()=>window.addEventListener('keydown',e=>{if(e.key==='Enter')window.accepted=true})"""
        )
        bulk.wait_for_timeout(1700)
        box.press("Enter")
        assert bulk.evaluate("window.accepted"), "masked CRM still blocked"
        bulk.evaluate(
            """m=>{
            history.pushState({},'', '/c/provisional');
            history.replaceState({},'', '/c/crm');
            document.querySelector('[data-message-author-role=user]').textContent=m;
            document.querySelector('[data-message-author-role=assistant]').textContent=m;
        }""",
            batch,
        )
        expect(bulk.locator("[data-glyftix-word]")).to_have_count(
            len(aliases), timeout=10000
        )
        panel.evaluate("tabStatus()")
        panel.evaluate("restore()")
        expect(panel.locator("#restored")).to_have_text(crm)
        assert "123-45-67" not in bulk.content()
        bulk.bring_to_front()
        # A wrapper exists before its isolated frame has rendered the value.
        # Only visibly restored words are eligible for clipboard replacement.
        bulk.wait_for_function(
            """n => [...document.querySelectorAll('[data-glyftix-word]')]
                .filter(el => el.style.userSelect === 'all').length === n""",
            arg=len(aliases),
            timeout=10000,
        )
        bulk.locator("[data-message-author-role=assistant]").evaluate(
            "el=>{document.activeElement.blur();getSelection().selectAllChildren(el)}"
        )
        bulk.keyboard.press("Control+c")
        assert bulk.evaluate("navigator.clipboard.readText()").split() == crm.split()
        print("CRM restored", len(aliases), "occurrences")
        bulk.close()
        # A first send may result in pushState followed by full navigation,
        # without an observable Send event in the original document.
        remount = fixture()
        remount.locator("textarea").fill(phone)
        expect(remount.locator("textarea")).to_have_value(re.compile(r"\[PHONE_1_"))
        first_key = remount.locator("textarea").input_value()
        remount.evaluate(
            """m=>{
           document.querySelector('[data-message-author-role=user]').textContent=m;
           history.pushState({},'', '/c/permanent');
        }""",
            first_key,
        )
        remount.wait_for_timeout(400)
        remount.goto("https://chatgpt.com/c/permanent?loaded=1")
        remount.evaluate(
            """m=>{
           document.querySelector('[data-message-author-role=user]').textContent=m;
           document.querySelector('[data-message-author-role=assistant]').textContent=m;
        }""",
            first_key,
        )
        expect(remount.locator("[data-glyftix-word]")).to_have_count(1)
        remount.close()
        # Automatic restoration without opening the extension popup.
        for domain, start, target, editor, user, reply in [
            (
                "chat.deepseek.com",
                "/",
                "/a/chat/s/test",
                '<textarea id="chat-input"></textarea>',
                '<div class="ds-message"></div>',
                '<div class="ds-message"><div class="ds-markdown"></div></div>',
            ),
            (
                "claude.ai",
                "/new",
                "/chat/test",
                "<fieldset><textarea></textarea></fieldset>",
                '<div data-testid="user-message"></div>',
                '<div class="font-claude-response"></div>',
            ),
            (
                "gemini.google.com",
                "/app",
                "/app/test",
                '<rich-textarea><div role="textbox" contenteditable="true"></div></rich-textarea>',
                "<user-query></user-query>",
                "<model-response></model-response>",
            ),
        ]:
            page = ctx.new_page()
            page.route(
                "https://**/*",
                lambda route, request, editor=editor: route.fulfill(
                    content_type="text/html", body=editor
                ),
            )
            page.goto("https://" + domain + start)
            el = page.locator("textarea,[role=textbox]")
            el.fill(phone)
            page.wait_for_function(
                r"""()=>/^\[PHONE_1_/.test(document.querySelector('textarea,[role=textbox]').value || document.querySelector('textarea,[role=textbox]').innerText)""",
                timeout=7000,
            )
            alias = el.evaluate("e=>e.value||e.innerText")
            page.evaluate("url=>history.pushState({},'',url)", target)
            page.wait_for_timeout(350)
            page.evaluate(
                """([user,reply,key])=>{
              const main = document.createElement('main');
              main.innerHTML = user + reply;
              main.firstElementChild.textContent = key;
              const answer = main.querySelector('.ds-markdown') || main.lastElementChild;
              answer.textContent = 'Ответ ' + key + ' ' + key;
              document.body.append(main);
            }""",
                [user, reply, alias],
            )
            expect(page.locator("main [data-glyftix-word]")).to_have_count(2)
            expect(
                page.locator("main > :first-child [data-glyftix-word]")
            ).to_have_count(0)
            page.wait_for_timeout(1200)
            frames = [f for f in page.frames if f.url.endswith("/word.html")]
            assert len(frames) == 2 and all(
                f.locator("body").text_content() == phone for f in frames
            ), domain
            assert phone not in page.content()
            with sqlite3.connect(root / "incidents.sqlite3") as db:
                rows = db.execute(
                    "SELECT categories,hits FROM events WHERE site=? AND action='RESTORE'",
                    (domain,),
                ).fetchall()
                assert sum(n for k, n in rows if k == "PHONE") == 2, (domain, rows)
                assert alias not in str(list(db.iterdump())) and phone not in str(
                    list(db.iterdump())
                )
            print(domain, "automatic display and metadata OK")
            page.close()
        assert b"demo@example.test" not in (root / "incidents.sqlite3").read_bytes()
        print("Reversible aliases, popup draft, BLOCK, tab and chat isolation OK")
    finally:
        ctx.close()
