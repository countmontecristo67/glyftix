"""Run locally with python3 -m browser_tests.numeric_ocr and bundled OCR."""

import base64

from PIL import Image, ImageDraw, ImageFont

from glyftix import vision
from glyftix.personal.policy import default

DOCUMENTS = [
    "Паспорт: 00 01 000002",
    "СНИЛС: 112-233-445 94",
    "Полис ОМС: 1234 5678 9012 3456",
]
CONTROLS = [
    "Номер партии: 1234567890",
    "Стоимость: 123 000 руб.",
    "Встреча 12.01.2026 в 10:30",
]


def run(size, lines, expected):
    image = Image.new("RGB", (22 * size, 6 * size), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", size)
    for i, line in enumerate(lines):
        ImageDraw.Draw(image).text(
            (12, (i * 2 + 0.2) * size), line, font=font, fill="black"
        )
    raw = vision.raster(image)
    text, _ = vision.layout(vision.recognize(raw, boxes=True), image.size)
    kinds = [h.kind for h in vision.scan(text, ocr=True)]
    assert kinds == expected, (size, kinds)
    result = vision.prepare(
        base64.b64encode(raw),
        {"policy": default(), "version": 0},
        None,
        None,
        reversible=True,
    )
    assert "error" not in result, result.get("error")
    assert result["count"] == len(expected) and not result["fields"]
    clean = vision.image_copy(base64.b64decode(result["encoded"]))
    if not expected:
        assert clean.tobytes() == image.tobytes()
    else:
        for i, line in enumerate(lines):
            # Verify mask coverage independently on each line.
            x = 12 + int(font.getlength(line.partition(":")[0] + ": "))
            box = (x, i * 2 * size, image.width, (i + 1) * 2 * size)
            original = image.crop(box).convert("L").tobytes()
            masked = clean.crop(box).convert("L").tobytes()
            assert min(original) < 128 and len(set(masked)) > 1
            assert all(b == 0 for a, b in zip(original, masked) if a < 128)
    print(size, kinds, "OK")


if __name__ == "__main__":
    for size in (18, 28, 40):
        run(size, DOCUMENTS, ["PASSPORT", "SNILS", "OMS"])
        run(size, CONTROLS, [])
