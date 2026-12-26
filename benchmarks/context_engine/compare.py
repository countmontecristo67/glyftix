"""Pairwise shadow comparison. Outputs contain only aggregate counts."""

import argparse
import json
from collections import Counter
from math import sqrt
from statistics import median, quantiles
from time import perf_counter_ns

from glyftix.context_engine import additions, candidates
from glyftix.personal.policy import evaluate

from .baseline import profile
from .corpus import TYPES, cases
from .train import train


def interval(success, n):
    # Descriptive Wilson interval. Layout siblings are correlated.
    z = 1.96
    center = success / n + z * z / (2 * n)
    d = z * sqrt(success * (n - success) / n**3 + z * z / (4 * n * n))
    return [round((center + sign * d) / (1 + z * z / n), 4) for sign in (-1, 1)]


def measure(split, name, mode, ranker, omit=""):
    total = Counter()
    by_kind = {k: Counter() for k in TYPES}
    timings = []
    policy = profile(name)
    for case in cases(split):
        ocr = case.source == "ocr"
        baseline = evaluate(policy, case.text, ocr=ocr)
        base = {(h["start"], h["end"], h["kind"]) for h in baseline["findings"]}
        start = perf_counter_ns()
        if omit:
            from glyftix import Finding

            hits = [Finding(**h) for h in baseline["findings"]]
            found = base | {
                (h.start, h.end, h.kind)
                for h in additions(
                    case.text,
                    hits,
                    case.regions,
                    ocr,
                    ranker if mode == "C" else None,
                    omit,
                )
            }
        else:
            result = evaluate(
                dict(policy, contextEngine=mode != "A"),
                case.text,
                ocr=ocr,
                regions=case.regions,
                experiment_model=ranker if mode == "C" else None,
            )
            timings.append((perf_counter_ns() - start) / 1e6)
            found = {(h["start"], h["end"], h["kind"]) for h in result["findings"]}
            total["action_errors"] += result["action"] != case.action
            total["damaged"] += any(
                a < end and start < b
                for a, b, _ in found
                for start, end in case.readable
                if start < end
            )
            assert base <= found
            if baseline["action"] == "BLOCK":
                assert result["action"] == "BLOCK"
            if case.source == "table" and result["masked"] is not None:
                for sep in ("\t", ";", ",", "\n"):
                    assert case.text.count(sep) == result["masked"].count(sep)
        gold = (case.start, case.end, case.kind)
        relevant = {h for h in found if h[2] in TYPES}
        total["cases"] += 1
        total["FP"] += len(relevant - {gold})
        total["new_FP"] += len(relevant - base - {gold})
        if case.kind:
            total["gold"] += 1
            by_kind[case.kind]["n"] += 1
            hit = gold in found
            total["TP"] += hit
            by_kind[case.kind]["tp"] += hit
            total["lost"] += gold in base and not hit
            covered = set()
            for a, b, _ in found:
                covered.update(range(max(a, case.start), min(b, case.end)))
            total["partial"] += 0 < len(covered) < case.end - case.start
            total["full_coverage"] += len(covered) == case.end - case.start
            total["candidates"] += any(
                (c.start, c.end) == gold[:2]
                for c in candidates(case.text, case.regions, ocr)
            )
        else:
            total["controls"] += 1
            total["alarms"] += bool(relevant)
        total["outside"] += any(a < case.start or b > case.end for a, b, _ in found)
    return dict(
        split=split,
        profile=name,
        mode=mode,
        omit=omit,
        **total,
        recall=round(total["TP"] / total["gold"], 4),
        precision=round(total["TP"] / max(1, total["TP"] + total["FP"]), 4),
        fp100=round(100 * total["alarms"] / total["controls"], 2),
        recall_interval=interval(total["TP"], total["gold"]),
        p50=round(median(timings), 3) if timings else None,
        p95=round(quantiles(timings, n=20)[18], 3) if timings else None,
        classes=by_kind,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["train", "dev", "test"], default="dev")
    parser.add_argument("--profile", choices=["web", "personal"], default="web")
    args = parser.parse_args()
    model = train()
    print(json.dumps(model.thresholds))
    evaluate(profile(args.profile), "Разогрев")
    for mode in "ABC":
        for omit in [""] if mode == "A" else ["", "words", "geometry", "checksum"]:
            print(
                json.dumps(measure(args.split, args.profile, mode, model, omit)),
                flush=True,
            )


if __name__ == "__main__":
    main()
