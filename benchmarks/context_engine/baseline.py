"""Run before integrating any extra classifier. No raw fields in output."""

import collections

from glyftix.personal.policy import default, evaluate

from .corpus import TYPES, cases


def profile(name):
    return dict(default(), ner=name == "personal", context=name == "personal")


def baseline(name):
    p = profile(name)
    counts = collections.Counter()
    for c in cases("train"):
        hits = evaluate(p, c.text, ocr=c.source == "ocr")["findings"]
        found = {(h["start"], h["end"], h["kind"]) for h in hits if h["kind"] in TYPES}
        if c.kind:
            counts["positive"] += 1
            if (c.start, c.end, c.kind) in found:
                counts["exact"] += 1
            else:
                counts[c.kind + " missed"] += 1
        else:
            counts["controls"] += 1
            counts["false alarms"] += bool(found)
    return dict(counts)


if __name__ == "__main__":
    for name in ("web", "personal"):
        print(name, baseline(name), flush=True)
