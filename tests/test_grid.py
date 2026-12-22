import unittest

from PIL import Image, ImageDraw

from glyftix import redact, scan, vision
from glyftix.grid import grid, project
from glyftix.personal.policy import default, evaluate


class Contacts(unittest.TestCase):
    def test_names(self):
        for name in [
            "Jane Doe",
            "John O’Connor",
            "Anne-Marie Dubois",
            "José García",
            "Liam van der Meer",
            "Élodie Martin",
        ]:
            text = f"Напиши {name} пожалуйста."
            self.assertEqual(
                redact(text, scan(text)), "Напиши [PERSON] пожалуйста.", name
            )
        self.assertFalse(scan("New York, Product Design, Вот Так, Full Name"))
        self.assertEqual(
            redact("Name: Zora Weiss", scan("Name: Zora Weiss")), "Name: [PERSON]"
        )

    def test_columns(self):
        table = "ID\tFull Name\tPhone Number\tDepartment\n1\tZora Weiss\t020 1234 5678\tHuman Resources\n2\t李小明\t\tData Science"
        self.assertEqual(
            redact(table, scan(table)),
            "ID\tFull Name\tPhone Number\tDepartment\n1\t[PERSON]\t[PHONE]\tHuman Resources\n2\t[PERSON]\t\tData Science",
        )
        csv = 'First Name,Last Name,Team\r\n"Zora","Weiss","A, B"'
        self.assertEqual(
            redact(csv, scan(csv)),
            'First Name,Last Name,Team\r\n"[PERSON]","[PERSON]","A, B"',
        )
        self.assertFalse(
            scan("Full Name\tPhone\n[PERSON_1_abcdefghijkl]\t[PHONE_1_abcdefghijkl]")
        )

    def test_grid(self):
        im = Image.new("RGB", (500, 140), "white")
        draw = ImageDraw.Draw(im)
        for i in range(6):
            for x in [20, 160, 360]:
                draw.rectangle((x, 10 + 18 * i, x + 90, 20 + 18 * i), fill="black")
        geometry = grid(im)
        self.assertIsNotNone(geometry)

        def read(canvas):
            text = ""
            words = []
            for i in range(6):
                y = (i * canvas.height) // 6 + 10
                for x, value in zip(
                    [20, 160, 360],
                    [
                        "Jane Doe",
                        "a@example.org" if i < 5 else "a?example.org",
                        "Design",
                    ],
                ):
                    words.append(
                        (
                            len(text),
                            len(text) + len(value),
                            (2 * x, y, 2 * x + 90, y + 12),
                        )
                    )
                    text += value + " "
            return text, words

        text, regions, hints = project(im, geometry, read)
        p = default()
        result = evaluate(p, text, grid_hits=hints)
        fields = vision.label_fields(text, regions, result)
        self.assertEqual(result["count"], 12)
        self.assertEqual(len(fields), 11)
        self.assertFalse(any("?" in f["value"] for f in fields))
        for box in vision.rectangles(result, regions, {r[2] for r in regions}):
            draw.rectangle(box, fill="white")
        for i in range(6):
            for x in [20, 160, 360]:
                self.assertEqual(
                    im.getpixel((x, 10 + 18 * i)),
                    (0, 0, 0) if x == 360 else (255, 255, 255),
                )
        next(r for r in p["rules"] if r["id"] == "EMAIL")["action"] = "BLOCK"
        self.assertEqual(evaluate(p, text, grid_hits=hints)["action"], "BLOCK")
