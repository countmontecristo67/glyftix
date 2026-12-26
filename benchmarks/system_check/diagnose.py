"""Reproduce the geometry and type of image matches without emitting values."""

import base64
import json

from glyftix import vision
from glyftix.context_engine import candidates

from .metrics import read, subset
from .text import OUT, PROFILES


def run():
    data = read("images") + read("dense")
    manifest = {
        i["id"]: i
        for n in ("images", "dense")
        for i in json.loads((OUT / f"cases/{n}.json").read_text())
    }
    with (OUT / "results/diagnose.jsonl").open("w") as out:
        for r in subset(data, enabled=True):
            if r["id"] != "PASSPORT-grid-normal" and not (
                r["labels"] and r["kind"] not in ("PERSON", "EMAIL")
            ):
                continue
            case = manifest[r["id"]]
            b = (OUT / "cases/images" / case["file"]).read_bytes()
            im = vision.image_copy(b)
            g = vision.grid(im)
            t, rs = vision.layout(vision.recognize(b, boxes=True), im.size, g)
            result = vision.prepare(
                base64.b64encode(b).decode(),
                {"policy": PROFILES["engine"], "version": 1},
                None,
                None,
                reversible=True,
            )
            diagnostic = {
                "id": r["id"],
                "grid": bool(g),
                "candidates": [
                    (c.row, c.column, c.length, sorted(c.header), sorted(c.above))
                    for c in candidates(t, rs, True)
                ],
                "reversible": [
                    {
                        "kind": f["kind"],
                        "box": f["box"],
                        "overlaps": [
                            o["role"]
                            for o in case["boxes"]
                            if vision.intersects(o["box"], f["box"])
                        ],
                    }
                    for f in result.get("fields", [])
                ],
            }
            print(json.dumps(diagnostic), file=out, flush=True)


if __name__ == "__main__":
    run()
