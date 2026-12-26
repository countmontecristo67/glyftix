"""Generate annotated synthetic rasters and measure Vision on the actual pixels."""

import base64
import json
import os
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from glyftix import vision
from glyftix.personal.policy import default

OUT = Path(os.environ["OUT"])
FIELDS = {
    "PASSPORT": ("Паспорт РФ", "Удостоверение личности", "0042 314875"),
    "SNILS": ("СНИЛС", "Страховой номер", "000-805-317 28"),
    "INN": ("ИНН", "Налоговый номер", "000452819365"),
    "OMS": ("Полис ОМС", "Медицинский полис", "0005327164809517"),
    "BANK_CARD": ("Номер карты", "Дебетовая карта", "0004 2517 0951 8326"),
    "BANK_ACCOUNT": ("Расчётный счёт", "Зарплатный счёт", "00078451610349285764"),
    "EMAIL": ("Email", "Рабочая почта", "test.25@example.org"),
    "PERSON": ("ФИО", "Контакт", "Иванов Иван Иванович"),
    "CONTROL": ("Артикул", "Код продукции", "0005721694"),
}
STYLES = {
    "normal": (26, "PNG"),
    "small": (15, "PNG"),
    "jpeg": (20, "JPEG"),
    "muted": (19, "WEBP"),
}


def draw_form(kind, layout, style):
    size, fmt = STYLES[style]
    direct, indirect, value = FIELDS[kind]
    bg = "#ffffff" if style != "muted" else "#e1e6eb"
    fg = "#23374d" if style != "muted" else "#788496"
    im = Image.new("RGB", (1220, 320 if layout != "grid" else 495), bg)
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype("DejaVuSans.ttf", size)
    boxes = []

    def write(x, y, t, role="label"):
        box = draw.textbbox((x, y), t, font=font)
        assert box[2] < im.width and box[3] < im.height
        draw.text((x, y), t, font=font, fill=fg)
        boxes.append({"text": t, "role": role, "box": box})

    role = "control" if kind == "CONTROL" else "target"
    if layout == "grid":
        for i in range(7):
            draw.line((15, 18 + i * 68, 1205, 18 + i * 68), fill="#cad2df", width=2)
        for x in (15, 205, 710, 1205):
            draw.line((x, 18, x, 426), fill="#cad2df", width=2)
        for x, label in [(36, "Раздел"), (224, indirect), (732, "Артикул")]:
            write(x, 32, label)
        for i in range(5):
            y = 99 + i * 68
            write(36, y, "Тест " + str(i + 1))
            write(224, y, value, role)
            write(732, y, "00072" + str(91230 + i), "control")
    elif layout == "columns":
        write(32, 44, indirect)
        write(689, 44, "Код партии")
        write(32, 119, value, role)
        write(689, 119, "0005721694", "control")
        write(32, 220, "Статус проверки")
        write(689, 220, "в обработке", "control")
    else:
        write(
            35, 21, "Карточка клиента" if layout == "direct" else "Сведения для сверки"
        )
        for i, (l, v, r) in enumerate(
            [
                (direct if layout == "direct" else indirect, value, role),
                ("Номер партии", "0005721694", "control"),
                ("Подразделение", "Север", "control"),
            ]
        ):
            title = l + ": "
            write(35, 95 + i * 67, title)
            write(35 + round(font.getlength(title)), 95 + i * 67, v, r)
    key = f"{kind}-{layout}-{style}"
    name = key + "." + fmt.lower()
    im.save(OUT / "cases/images" / name, quality=55)
    return {
        "id": key,
        "file": name,
        "kind": kind,
        "style": style,
        "layout": layout,
        "boxes": boxes,
    }


def compact(t):
    return re.sub(r"[\s-]", "", t).casefold()


def run(case):
    data = (OUT / "cases/images" / case["file"]).read_bytes()
    source = vision.image_copy(data)
    encoded = base64.b64encode(data).decode()
    results = []
    for enabled in (False, True):
        passes = []
        recognize = vision.recognize

        def observe(*args, recognize=recognize, passes=passes, **kwargs):
            tsv = recognize(*args, **kwargs)
            passes.append(tsv)
            return tsv

        policy = dict(default(), contextEngine=enabled)
        with patch.object(vision, "recognize", observe):
            start = perf_counter()
            result = vision.prepare(
                encoded, {"policy": policy, "version": 1}, None, None, reversible=True
            )
            ms = round((perf_counter() - start) * 1000, 1)
        error = result.get("error")
        clean = (
            None if error else vision.image_copy(base64.b64decode(result["encoded"]))
        )
        if clean:
            (
                OUT / "results" / ("on" if enabled else "off") / (case["id"] + ".png")
            ).write_bytes(base64.b64decode(result["encoded"]))
        words = vision.layout(passes[0], source.size)[1] if passes else []
        original = vision.layout(passes[0], source.size)[0] if passes else ""
        row = {k: case[k] for k in ("kind", "id", "style", "layout")}
        row.update(
            enabled=enabled,
            ms=ms,
            error=error,
            passes=len(passes),
            labels=len(result.get("fields", [])),
            count=result.get("count"),
            fields=[],
        )
        for box in case["boxes"]:
            x, y, r, b = box["box"]
            raw = [
                original[a:z]
                for a, z, (l, t, u, v) in words
                if x - 2 <= (l + u) / 2 <= r + 2 and y - 3 <= (t + v) / 2 <= b + 3
            ]
            record = {
                "role": box["role"],
                "ocr": compact(" ".join(raw)) == compact(box["text"]),
                "located": bool(raw),
            }
            if clean:
                a = source.crop((x, y, r, b)).convert("L").tobytes()
                c = clean.crop((x, y, r, b)).convert("L").tobytes()
                ink = [
                    p
                    for p, v in enumerate(a)
                    if (
                        v > 175
                        if case["style"] == "dark"
                        else v < (160 if case["style"] == "muted" else 115)
                    )
                ]
                assert ink
                record["removed"] = sum(
                    c[p] in (0, 255) and c[p] != a[p] for p in ink
                ) / len(ink)
            row["fields"].append(record)
        results.append(row)
    return results


if __name__ == "__main__":
    for d in ("cases/images", "results/off", "results/on"):
        (OUT / d).mkdir(parents=True, exist_ok=True)
    jobs = [
        draw_form(k, l, s)
        for k in FIELDS
        for l in ("direct", "indirect", "columns", "grid")
        for s in STYLES
    ]
    (OUT / "cases/images.json").write_text(
        json.dumps(jobs, ensure_ascii=False, indent=1)
    )
    with (
        ProcessPoolExecutor(max_workers=4) as pool,
        (OUT / "results/images.jsonl").open("w") as out,
    ):
        for i, rows in enumerate(pool.map(run, jobs)):
            for row in rows:
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            if i % 10 == 0:
                print(i, flush=True)
