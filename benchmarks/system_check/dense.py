"""Denser independent raster layouts. Four to eight distinct values per image."""

import json
from concurrent.futures import ProcessPoolExecutor

from PIL import Image, ImageDraw, ImageFont

from .images import FIELDS, OUT, run
from .text import number


def generate(kind, m, style):
    size = {"compact": 13, "dark": 19, "serif": 22}[style]
    im = Image.new("RGB", (1160, 415), "#172333" if style == "dark" else "#fafafa")
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(
        "DejaVuSerif.ttf" if style == "serif" else "DejaVuSans.ttf", size
    )
    boxes = []

    def add(x, y, t, role="label"):
        bb = draw.textbbox((x, y), t, font=font)
        assert bb[2] < im.width and bb[3] < im.height
        draw.text(
            (x, y), t, font=font, fill="#e1e9fa" if style == "dark" else "#2a3346"
        )
        boxes.append({"text": t, "role": role, "box": bb})

    layout = ["ledger", "form", "paragraph", "bilingual"][m]
    title = FIELDS[kind][m % 2]
    en = {
        "EMAIL": "Email",
        "PERSON": "Full name",
        "PASSPORT": "Passport number",
        "SNILS": "SNILS",
        "BANK_CARD": "Card number",
        "BANK_ACCOUNT": "Account number",
        "INN": "Tax ID",
        "OMS": "Health policy",
    }
    if m == 0:
        for x, t in [(32, "ID"), (162, title), (615, "Код партии"), (934, "Статус")]:
            add(x, 16, t)
    if m == 3:
        title = en[kind]
    for j in range(8 if m == 0 else 4):
        y = 57 + j * 43 if m == 0 else 32 + j * 92
        idx = 10000 + m * 1000 + size * 10 + j
        if kind == "EMAIL":
            v = f"staff.{idx}@example.org"
        elif kind == "PERSON":
            v = [
                "Émile Dubois",
                "Nina Becker",
                "Jorge Pérez",
                "Chen Wei",
                "Ethan Miller",
                "Linda Park",
                "Alex Moore",
                "Sofia Silva",
            ][j]
        else:
            v = number(kind, idx)
        if m == 0:
            add(32, y, str(j + 1))
            add(162, y, v, "target")
            add(615, y, f"00061{idx}", "control")
            add(934, y, "готово", "control")
        elif m == 2:
            pre = "В карточке указан реквизит — " + title + ": "
            add(27, y, pre)
            add(27 + round(font.getlength(pre)), y, v, "target")
            add(27, y + 34, "Подтверждено отделом обработки обращений", "control")
        else:
            add(30, y, title + ":")
            add(380, y, v, "target")
            add(838, y, "OK / 2026", "control")
    key = f"{kind}-{layout}-{style}"
    name = key + ".png"
    im.save(OUT / "cases/images" / name)
    return {
        "id": key,
        "file": name,
        "kind": kind,
        "style": style,
        "layout": layout,
        "boxes": boxes,
    }


if __name__ == "__main__":
    jobs = [
        generate(k, m, s)
        for k in FIELDS
        if k != "CONTROL"
        for m in range(4)
        for s in ("compact", "dark", "serif")
    ]
    (OUT / "cases/dense.json").write_text(
        json.dumps(jobs, ensure_ascii=False, indent=1)
    )
    with (
        ProcessPoolExecutor(max_workers=4) as pool,
        (OUT / "results/dense.jsonl").open("w") as out,
    ):
        for i, rows in enumerate(pool.map(run, jobs)):
            for row in rows:
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            if i % 10 == 0:
                print(i, flush=True)
