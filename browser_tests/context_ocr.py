"""Pixel coverage on local, unframed images with a neighboring control ID."""

import base64

from PIL import Image, ImageDraw, ImageFont

from glyftix import vision
from glyftix.personal.policy import default


def run():
    for label, number in [
        ("Медполис", "0012345678901234"),
        ("Страховой номер", "00123456789"),
        ("Медицинский полис", "0012345678901234"),
        ("Зарплатный счёт", "00086954321018721943"),
        ("Удостоверение личности", "0012345678"),
    ]:
        im = Image.new("RGB", (1100, 210), "white")
        draw = ImageDraw.Draw(im)
        font = ImageFont.truetype("DejaVuSans.ttf", 28)
        for x, title, value in [(30, label, number), (690, "Артикул", number)]:
            draw.text((x, 30), title, font=font, fill="black")
            draw.text((x, 95), value, font=font, fill="black")
        for enabled in [False, True]:
            result = vision.prepare(
                base64.b64encode(vision.raster(im)),
                {"policy": dict(default(), contextEngine=enabled), "version": 0},
                None,
                None,
                reversible=True,
            )
            assert "error" not in result, result.get("error")
            out = vision.image_copy(base64.b64decode(result["encoded"]))
            assert not result["fields"]
            control = (665, 85, 1100, 170)
            assert im.crop(control).tobytes() == out.crop(control).tobytes()
            box = (20, 90, 620, 148)
            raw = im.crop(box).convert("L").tobytes()
            masked = out.crop(box).convert("L").tobytes()
            coverage = all(
                b == 0 for a, b in zip(raw, masked) if a < 128
            ) and masked.count(0) > raw.count(0)
            print(label, enabled, coverage, result["count"])
            if enabled:
                assert coverage


def ledger():
    """Different values per row and identical safe controls in an unruled table."""
    im = Image.new("RGB", (880, 316), "white")
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype("DejaVuSans.ttf", 22)
    numbers = ["0013278419", "0025091136", "0007863148", "0001398427"]
    labels = [("ID", "Паспорт РФ", "Артикул")]
    for i, row in enumerate(
        labels + [(str(i), v, v) for i, v in enumerate(numbers, 6)]
    ):
        for x, word in zip((34, 167, 544), row):
            draw.text((x, 19 + 55 * i), word, font=font, fill="black")
    for enabled in (False, True):
        result = vision.prepare(
            base64.b64encode(vision.raster(im)),
            {"policy": dict(default(), contextEngine=enabled), "version": 1},
            None,
            None,
            reversible=True,
        )
        assert "error" not in result, result.get("error")
        assert not result["fields"], "Document values became reversible"
        out = vision.image_copy(base64.b64decode(result["encoded"]))
        for box in [(0, 0, 120, 316), (495, 0, 880, 316), (0, 0, 880, 55)]:
            assert im.crop(box).tobytes() == out.crop(box).tobytes()
        for i in range(len(numbers)):
            y = 74 + 55 * i
            area = (140, y, 420, y + 34)
            original = im.crop(area).convert("L").tobytes()
            clean = out.crop(area).convert("L").tobytes()
            assert clean.count(0) > original.count(0) > 0
            assert all(b == 0 for a, b in zip(original, clean) if a < 128)
        print("ledger", enabled, result["count"])


if __name__ == "__main__":
    run()
    ledger()
