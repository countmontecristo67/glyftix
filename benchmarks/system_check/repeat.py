"""Repeat evaluation without a browser. Check stability separately from accuracy."""

import json

from .metrics import read, subset
from .text import OUT, PROFILES, score


def run():
    data = []
    for name in ("text", "transfer"):
        reference = {r["id"]: r for r in subset(read(name), profile="engine")}
        rows = read(name, "cases")
        for i in range(2):
            mismatch = []
            for c in reversed(rows) if i else rows:
                r = score(c, PROFILES["engine"])
                expected = reference[r["id"]]
                if (
                    r["observed"] != list(map(tuple, expected["observed"]))
                    or r["action"] != expected["action"]
                ):
                    mismatch.append(r["id"])
            data.append([name, i + 1, len(rows), mismatch])
    (OUT / "results/repeat.json").write_text(json.dumps(data))


if __name__ == "__main__":
    run()
