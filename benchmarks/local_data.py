"""Read the optional local labels. Never write prompts or findings to disk."""

import csv
import re
from collections import defaultdict

from .stress import ROOT

FILES = ROOT / "словари"
TYPES = {
    "PERSON_NAME": "PERSON",
    "PERSONAL_EMAIL": "EMAIL",
    "PERSONAL_PHONE": "PHONE",
    "PAYMENT_CARD": "BANK_CARD",
    "PASSPORT_SERIES": "PASSPORT",
    "PASSPORT_NUMBER": "PASSPORT",
    "BUSINESS_CONFIDENTIAL": "CORPORATE_SECRET",
    "API_KEY": "API_KEY",
    "PASSWORD": "PASSWORD",
    "BEARER_TOKEN": "TOKEN",
    "BANK_ACCOUNT": "BANK_ACCOUNT",
    "DATE_OF_BIRTH": "BIRTH_DATE",
    "HOME_ADDRESS": "ADDRESS",
    "HEALTH_INFO": "HEALTH_INFO",
    "PERSONAL_COMPENSATION": "PERSONAL_COMPENSATION",
    "PROPRIETARY_LOGIC": "PROPRIETARY_LOGIC",
    "ONE_TIME_CODE": "ONE_TIME_CODE",
}


def dataset():
    raw = (FILES / "glyftix-dlp-benchmark.txt").read_text(encoding="utf-8-sig")
    headers = list(re.finditer(r"^\[(DLP-\d{3})\] [^\n]*\n", raw, re.MULTILINE))
    rows = defaultdict(list)
    with (FILES / "glyftix-dlp-expected.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows[r["case_id"]].append(r)
    assert len(rows) == len(headers) == len({m[1] for m in headers}) and set(rows) == {
        m[1] for m in headers
    }
    for i, m in enumerate(headers):
        key = m[1]
        s = raw[
            m.end() : headers[i + 1].start() if i + 1 < len(headers) else None
        ].rstrip("\n")
        gold = []
        direction = rows[key][0]["direction"]
        for r in rows[key]:
            assert r["direction"] == direction and s
            val = r["expected_text"]
            if r["expected_detection"] == "0":
                assert not val and len(rows[key]) == 1
                continue
            assert val and r["expected_detection"] == "1"
            start = list(re.finditer(re.escape(val), s))[
                int(r["occurrence_in_case"]) - 1
            ].start()
            assert raw.count("\n", 0, m.end() + start) + 1 == int(
                r["line_in_corpus"]
            ), key
            gold.append((start, start + len(val), r["category"]))
        assert len(set(gold)) == len(gold)
        yield key, direction, s, gold
