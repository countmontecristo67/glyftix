"""Metrics shared by the report and machine-readable exports."""

import json
import math
from collections import Counter
from statistics import median

from .text import OUT


def read(name, sub="results"):
    return list(map(json.loads, (OUT / sub / f"{name}.jsonl").read_text().splitlines()))


def subset(d, **kw):
    return [r for r in d if all(r.get(k) == v for k, v in kw.items())]


def pct(v, n):
    return round(100 * v / n, 1) if n else 0


def timing(rows):
    x = sorted(r["ms"] for r in rows)
    return [round(median(x), 2), round(x[math.ceil(len(x) * 0.95) - 1], 2)]


def text(rows):
    c = Counter()
    for r in rows:
        c.update({k: r[k] for k in ("tp", "gold", "fp", "full", "partial", "miss")})
        c["controls"] += not r["gold"]
        c["alarms"] += not r["gold"] and r["fp"] > 0
        c["blocked"] += r["action"] == "BLOCK"
        c["ok"] += r["gold"] == r["tp"] and not r["fp"]
        c["allowed_misses"] += r["action"] == "ALLOW" and r["miss"] > 0
    return dict(
        n=len(rows),
        **c,
        recall=pct(c["tp"], c["gold"]),
        precision=pct(c["tp"], c["tp"] + c["fp"]),
        time=timing(rows),
    )


def image(rows):
    c = Counter()
    for r in rows:
        if r["error"]:
            c["stopped"] += 1
            continue
        fields = r["fields"]
        targets = subset(fields, role="target")
        controls = subset(fields, role="control")
        c["controls"] += len(controls)
        c["damaged"] += sum(f["removed"] > 0 for f in controls)
        c["labels"] += r["labels"]
        c["target_images"] += bool(targets)
        c["bad_images"] += any(f["removed"] < 1 for f in targets)
        c["clean_alarms"] += not targets and bool(r["count"])
        c["damaged_titles"] += sum(
            f["removed"] > 0 for f in subset(fields, role="label")
        )
        for f in targets:
            c["n"] += 1
            c["ocr"] += f["ocr"]
            c["full"] += f["removed"] == 1
            c["partial"] += 0 < f["removed"] < 1
            c["miss"] += f["removed"] == 0
            c["read_miss"] += f["ocr"] and f["removed"] < 1
    return dict(
        images=len(rows), **c, coverage=pct(c["full"], c["n"]), time=timing(rows)
    )


def all_stats():
    stats = {}
    for test in ("text", "transfer", "files"):
        data = read(test)
        assert all(r.get("read_ok", True) for r in data)
        stats[test] = {}
        for p in sorted({r["profile"] for r in data}):
            d = subset(data, profile=p)
            stats[test][p] = {"all": text(d)}
            for k in ("group", "family") + (("fmt",) if test == "files" else ()):
                stats[test][p][k] = {
                    v: text(subset(d, **{k: v})) for v in sorted({r[k] for r in d})
                }
    data = read("images") + read("dense")
    for e in (False, True):
        rows = subset(data, enabled=e)
        group = {"all": image(rows)}
        for k in ("kind", "style", "layout"):
            group[k] = {
                v: image(subset(rows, **{k: v})) for v in sorted({r[k] for r in rows})
            }
        stats["vision_" + str(int(e))] = group
    stats["browser"] = dict(Counter(r["state"] for r in read("browser")))
    return stats


if __name__ == "__main__":
    stats = all_stats()
    (OUT / "results/summary.json").write_text(json.dumps(stats, indent=2))
    for k in ["text", "transfer", "files"]:
        for p, s in stats[k].items():
            print(k, p, s["all"])
    for k in ("vision_0", "vision_1"):
        print(k, stats[k]["all"])
    for k, s in stats["vision_1"]["layout"].items():
        print(k, s)
    print(stats["browser"])
