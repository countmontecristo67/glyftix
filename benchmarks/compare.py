"""Reproducible offline evaluation. Optional private corpus never exported."""

import csv
import hashlib
import json
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from glyftix import __version__
from glyftix.browser import reversible_ranges
from glyftix.personal.policy import default, evaluate

from .stress import ROOT, cases, manual, test_vault


def datasets(private):
    yield "standard", list(cases())
    with (ROOT / "contacts.tsv").open() as f:
        contacts = []
        for kind, line in csv.reader(f, delimiter="\t"):
            if kind == "clean":
                contacts.append((kind, line, []))
            else:
                before, value, after = line.split("|")
                contacts.append(
                    (
                        kind,
                        before + value + after,
                        [(len(before), len(before + value), kind)],
                    )
                )
        yield "contacts", contacts
    for name in ("context", "transfer", "holdout", "review"):
        with (ROOT / f"{name}.tsv").open() as f:
            yield (
                name,
                [
                    (group, text, action)
                    for group, action, text in csv.reader(f, delimiter="\t")
                ],
            )
    if private:
        from .local_data import TYPES, dataset

        yield (
            "local",
            [
                (direction, t, [(a, b, TYPES[c]) for a, b, c in gold])
                for _, direction, t, gold in dataset()
            ],
        )


def run(samples, policy, context, pipe, local):
    rows = []
    for group, text, expected in samples:
        start = time.perf_counter_ns()
        out = evaluate(policy, text)
        ms = (time.perf_counter_ns() - start) / 1e6
        act = out["action"]
        row = Counter(n=1, ms=round(ms, 5), block=int(act == "BLOCK"))
        row["stopped"] = int(act in ("WARN", "MASK", "BLOCK"))
        if context:
            row.update(
                correct=int(act == expected),
                positive=int(expected == "BLOCK"),
                tp=int(expected == act == "BLOCK"),
                fp=int(expected != "BLOCK" and act == "BLOCK"),
                fn=int(expected == "BLOCK" and act != "BLOCK"),
                clean=int(expected == "ALLOW"),
                alarm=int(expected == "ALLOW" and act != "ALLOW"),
            )
        else:
            gold = set(expected)
            pred = {
                (
                    h["start"],
                    h["end"],
                    h["subtype"]
                    if local and h["kind"] == "CREDENTIAL" and h["subtype"]
                    else h["kind"],
                )
                for h in out["findings"]
            }
            row.update(
                gold=len(gold),
                protected=int(bool(gold) and act in ("WARN", "MASK", "BLOCK")),
                sensitive=int(bool(gold)),
                clean_stopped=int(not gold and act in ("WARN", "MASK", "BLOCK")),
                blocked_targets=len(gold) if act == "BLOCK" else 0,
                partial=sum(
                    any(i < b and a < j for i, j, _ in pred)
                    and not any(i <= a and b <= j for i, j, _ in pred)
                    for a, b, _ in gold
                ),
                tp=len(gold & pred),
                fp=len(pred - gold),
                fn=len(gold - pred),
                covered=sum(
                    any(i <= a and b <= j for i, j, _ in pred) for a, b, _ in gold
                ),
                clean=int(not gold),
                alarm=int(not gold and bool(pred)),
                miss=int(bool(gold) and not pred),
                exposed=sum(
                    out["masked"] is not None and text[a:b] in out["masked"]
                    for a, b, _ in gold
                ),
            )
            if pipe and reversible_ranges(out):
                v = test_vault(pipe, text, out)
                row.update(
                    eligible=1,
                    exact=int(v["exact"]),
                    reuse=int(v["repeat"]),
                    isolated=int(v["isolated"]),
                    pass2=int(
                        bool(v["masked"])
                        and evaluate(policy, v["masked"], aliases=v["aliases"])[
                            "action"
                        ]
                        in ("ALLOW", "INFORM")
                    ),
                )
        rows.append((group, row, act, out.get("score")))

    def stats(rr):
        totals = Counter()
        for row in rr:
            totals.update(row)
        durations = sorted(row["ms"] for row in rr)
        totals["ms"] = round(totals["ms"], 3)
        return dict(
            totals,
            p50=statistics.median(durations),
            p95=durations[(95 * len(rr) - 1) // 100],
        )

    data = {
        "total": stats([r for _, r, _, _ in rows]),
        "groups": {
            g: stats([r for k, r, _, _ in rows if g == k])
            for g in sorted({k for k, *_ in rows})
        },
    }
    if context:
        data.update(actions=[a for _, _, a, _ in rows], scores=[s for *_, s in rows])
    return data


def main():
    report = {"version": __version__}
    with subprocess.Popen(
        ["node", str(ROOT / "roundtrip.cjs")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as pipe:
        try:
            for name, rows in datasets("--private" in sys.argv):
                report[name] = {
                    "sha256": hashlib.sha256(
                        json.dumps(rows, ensure_ascii=False).encode()
                    ).hexdigest()
                }
                for ner in (False, True):
                    p = dict(default(), ner=ner)
                    if "context" in p:
                        p["context"] = True
                    evaluate(p, "Привет, Иван Иванов.")
                    result = run(
                        rows,
                        p,
                        name in {"context", "transfer", "holdout", "review"},
                        pipe if ner and name in {"standard", "contacts"} else None,
                        name == "local",
                    )
                    report[name]["ner" if ner else "rules"] = result
                    print(name, ner, result["total"], flush=True)
                if "context" in p and name in {"standard", "local"}:
                    report[name]["score_only"] = run(
                        rows, dict(p, context=False), False, None, name == "local"
                    )
                if (
                    name in {"context", "transfer", "holdout", "review"}
                    and "context" in p
                ):
                    for mode, settings in {
                        "score_only": {"context": False},
                        "context_only": {"thresholds": None},
                        "legacy": {"context": False, "thresholds": None},
                    }.items():
                        report[name][mode] = run(
                            rows, {**p, **settings}, True, None, False
                        )

            _, text, gold = manual()
            r = evaluate(p, text)
            v = test_vault(pipe, text, r)
            report["crm"] = {
                "chars": len(text),
                "gold": len(gold),
                "count": r["count"],
                "exact": v["exact"],
                "aliases": len(v["aliases"]),
                "second": evaluate(p, v["masked"], aliases=v["aliases"])["action"]
                if v["masked"]
                else None,
            }
        finally:
            pipe.stdin.close()
    Path(sys.argv[1]).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
