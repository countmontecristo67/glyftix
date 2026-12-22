"""One warmed-up run. Alternate versions in separate processes."""

import json
import statistics
import time
from itertools import islice

from glyftix import __version__
from glyftix.personal.policy import default, evaluate

from .stress import cases, manual


def measure(p, texts):
    evaluate(p, texts[0])
    elapsed = []
    for text in texts:
        start = time.perf_counter_ns()
        evaluate(p, text)
        elapsed.append((time.perf_counter_ns() - start) / 1e6)
    return {
        "n": len(elapsed),
        "p50": round(statistics.median(elapsed), 4),
        "p95": round(sorted(elapsed)[(len(elapsed) * 95 - 1) // 100], 4),
    }


if __name__ == "__main__":
    data = {"version": __version__}
    for ner in (False, True):
        profile = dict(default(), ner=ner)
        if "context" in profile:
            profile["context"] = True
        data["ner" if ner else "rules"] = {
            "short": measure(profile, [t for _, t, _ in islice(cases(), 500)]),
            "crm": measure(profile, [manual()[1]] * 20),
        }
    print(json.dumps(data))
