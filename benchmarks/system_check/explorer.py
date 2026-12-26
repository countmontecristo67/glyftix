"""Generate a local searchable results viewer and an error register."""

import csv
import json

from .metrics import OUT, read, subset


def style(x):
    return {"base": "Базовый", "engine": "Контекст", "ner": "Контекст + NER"}[x]


def entries():
    for test in ("text", "transfer", "files"):
        cases = {c["id"]: c for c in read(test, "cases")}
        for r in read(test):
            case = cases[r["id"]]
            issues = []
            if r["miss"]:
                issues.append("Пропуск")
            if r["partial"]:
                issues.append("Частично")
            if r["tp"] + r["miss"] + r["partial"] < r["gold"]:
                issues.append("Тип или границы")
            if r["fp"]:
                issues.append("Лишнее совпадение")
            if not r.get("shape", True):
                issues.append("Ячейки")
            if not r.get("rescan", True):
                issues.append("Повторная проверка")

            def labels(spans, case=case):
                return (
                    "\n".join(
                        f"{k}  [{a}, {b})  {case['text'][a:b]}" for a, b, k in spans
                    )
                    or "—"
                )

            sample = case["text"]
            msg = f"Решение {r['action']} · {r['ms']} мс\n\nЭталон\n{labels(case['gold'])}\n\nДетектор\n{labels(r['observed'])}\n\nИсходный текст\n{sample}"
            yield [
                test,
                style(r["profile"]),
                r["id"],
                r["group"],
                ", ".join(issues) or "OK",
                msg,
                "cases/files/" + r["id"] if test == "files" else "",
                "",
            ]
    for test in ("images", "dense"):
        files = {
            c["id"]: c for c in json.loads((OUT / f"cases/{test}.json").read_text())
        }
        for r in read(test):
            targets = subset(r["fields"], role="target")
            covered = sum(f.get("removed", 0) == 1 for f in targets)
            issues = []
            if r["error"]:
                issues.append("Остановлено")
            elif covered < len(targets):
                issues.append("Пропуск")
            if any(f.get("removed", 0) and f["role"] != "target" for f in r["fields"]):
                issues.append("Затронут сосед")
            if r["labels"] and r["kind"] not in ("PERSON", "EMAIL"):
                issues.append("Проверить метку")
            msg = f"Закрыто {covered} из {len(targets)} · меток {r['labels']} · {r['ms']} мс\nСверху оригинал, снизу результат Vision до наложения меток."
            mode = "on" if r["enabled"] else "off"
            yield [
                "vision",
                "Контекст" if r["enabled"] else "Базовый",
                r["id"],
                r["kind"],
                ", ".join(issues) or "OK",
                msg,
                "cases/images/" + files[r["id"]]["file"],
                f"results/{mode}/{r['id']}.png",
            ]
    for r in read("browser"):
        issue = {"sent": "OK", "shape": "Ячейки", "policy": "Штатный запрет"}.get(
            r["state"], "Другое"
        )
        yield [
            "browser",
            "Контекст",
            r["id"],
            r["family"],
            issue,
            r.get(
                "error",
                "Принята изменённая копия. Осталось исходных значений в проверенных полях — "
                + str(r.get("remains", 0)),
            ),
            "cases/files/" + r["id"],
            "results/received/" + r["id"] if r["state"] == "sent" else "",
        ]


def build():
    data = list(entries())
    with (OUT / "results/issues.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Набор", "Профиль", "Пример", "Категория", "Отклонение"])
        writer.writerows(r[:5] for r in data if r[4] not in ("OK", "Штатный запрет"))
    page = """<!doctype html><html lang="ru"><meta charset="utf-8"><title>glyftix · Проверки</title>
<style>body{margin:3vw;background:#f4f6fb;color:#202942;font:15px system-ui}a,h1{color:#4a4baf}select,input,button{padding:10px;border:1px solid #cdd1e6;border-radius:8px;font:inherit;background:white;color:inherit}main{display:grid;grid-template-columns:37% 1fr;gap:15px;margin-top:18px}nav,section{background:white;border-radius:16px;padding:15px;overflow:auto;max-height:70vh}button{display:block;width:100%;text-align:left;margin-bottom:5px;cursor:pointer;font-size:13px;overflow-wrap:anywhere}button:hover,.active{background:#e8e8ff}img{width:100%;border:1px solid #eee;margin:10px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.5 monospace}small{color:#a44925}@media(max-width:780px){main{display:block}nav{max-height:25vh}}</style>
<a href="results/issues.csv">Таблица ошибок CSV</a><h1>glyftix · Примеры и ошибки</h1>
<p>Учебные данные. Для текста OK означает точное совпадение классов и границ. Для Vision оцениваются пиксели, для браузера — прикрепление копии. Каждый профиль учитывается отдельно.</p>
<select id="dataset"><option value="">Все наборы</option><option selected>vision</option><option>text</option><option>transfer</option><option>files</option><option>browser</option></select>
<select id="profile"><option value="">Все профили</option><option selected>Контекст</option><option>Базовый</option><option>Контекст + NER</option></select>
<select id="mode"><option value="errors">Отклонения</option><option value="all">Все результаты</option><option value="ok">Только OK</option></select>
<input id="search" placeholder="ID, класс или ошибка"> <b id="count"></b><main><nav></nav><section></section></main>
<script>const data=DATA;const $=s=>document.querySelector(s),nav=$('nav'),box=$('section');
function el(p,t,v){let x=document.createElement(t);x.textContent=v;p.append(x);return x}
function show(r,b){box.replaceChildren();nav.querySelector('.active')?.classList.remove('active');b.className='active';el(box,'h3',r[2]+' · '+r[1]);el(box,'small',r[4]);el(box,'pre',r[5]);for(const link of r.slice(6)){if(!link)continue;const a=el(box,'a',link);a.href=link;el(box,'br','');if(r[0]==='vision')el(box,'img','').src=link}box.scrollTop=0}
function render(){const [ds,p,m,q]=[...document.querySelectorAll('select,input')].map(e=>e.value);let rows=data.filter(r=>(!ds||ds===r[0])&&(!p||p===r[1])&& (m==='all'||(m==='ok'?r[4]==='OK':!['OK','Штатный запрет'].includes(r[4])))&&r.slice(2,5).join(' ').toLowerCase().includes(q.toLowerCase()));$('#count').textContent='Найдено '+rows.length;nav.replaceChildren();box.replaceChildren();let j=0;function more(){for(let n=0;j<rows.length&&n<100;n++,j++){let r=rows[j],b=el(nav,'button',r[2]+' · '+r[1]);el(b,'br','');el(b,'small',r[4]);b.onclick=()=>show(r,b);if(!j)b.click()}if(j<rows.length)el(nav,'button','Ещё 100').onclick=e=>{e.target.remove();more()}}more();nav.scrollTop=0}document.oninput=render;render()</script></html>"""
    (OUT / "index.html").write_text(
        page.replace(
            "DATA", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        )
    )


if __name__ == "__main__":
    build()
