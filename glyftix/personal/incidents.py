"""Bounded incident store shared by native host and Personal."""

import base64
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager

from ..risk import _ACTION, Risk
from . import cases, diagnostics
from .evidence import MAX_SEALED
from .policy import NAMES, REVERSIBLE, require

SITES = {
    "documents",
    "gateway",
    "chatgpt.com",
    "claude.ai",
    "chat.deepseek.com",
    "gemini.google.com",
}
KINDS = set(NAMES) | {
    "PASSWORD",
    "ONE_TIME_CODE",
    "API_KEY",
    "TOKEN",
    "CUSTOM",
    "FINGERPRINT",
}
FIELDS = (
    "id",
    "ts",
    "site",
    "version",
    "risk",
    "action",
    "categories",
    "hits",
    "masked",
    "stopped",
)
RETENTION = 30 * 86400
CAP = 10000
BATCH = 100


def validate_event(e):
    require(
        type(e) is dict
        and set(FIELDS) <= e.keys() <= set(FIELDS) | {"sealed", "details"}
    )
    if "sealed" in e:
        require(e["masked"] == 1 and e["action"] not in ("BLOCK", "RESTORE"))
        value = e["sealed"]
        require(
            type(value) is str and 64 <= len(value) <= MAX_SEALED and value.isascii()
        )
        require(len(base64.b64decode(value, validate=True)) > 48)
    require(re.fullmatch("[a-f0-9]{32}", e["id"]))
    require(e["site"] in SITES)
    if e["action"] == "RESTORE":
        require(e["risk"] == "NONE" and not e["masked"] and not e["stopped"])
        require(set(e["categories"].split(",")) <= REVERSIBLE)
    else:
        require(e["action"] in _ACTION[1:])
        require(e["risk"] in {r.name for r in Risk if r})
    for key in ("ts", "version", "hits", "masked", "stopped"):
        require(type(e[key]) is int)
    require(0 <= e["version"] <= 2**53 - 1 and 1 <= e["hits"] <= 2000)
    require(0 < e["ts"] <= time.time() + 300)
    require(e["masked"] in (0, 1) and e["stopped"] in (0, 1))
    kinds = e["categories"].split(",")
    require(
        len(kinds) <= e["hits"] and kinds == sorted(set(kinds)) and set(kinds) <= KINDS
    )
    if "details" in e:
        diagnostics.validate(e["details"], e)


class Journal:
    def __init__(self, root, device="local"):
        require(device == "local" or re.fullmatch("[0-9a-f]{16}", device))
        self.device = device
        self.path = root / (
            "incidents.sqlite3" if device == "local" else device + ".queue.sqlite3"
        )

    @contextmanager
    def open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                device TEXT, id TEXT, ts INTEGER, site TEXT, version INTEGER,
                risk TEXT, action TEXT, categories TEXT, hits INTEGER,
                masked INTEGER, stopped INTEGER, pending INTEGER,
                PRIMARY KEY(device,id))""")
            db.execute("CREATE INDEX IF NOT EXISTS by_time ON events(ts)")
            cases.schema(db)
            db.execute("""CREATE TABLE IF NOT EXISTS event_details (
                device TEXT, id TEXT, details TEXT NOT NULL, PRIMARY KEY(device,id))""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS discard_details AFTER DELETE ON events
                BEGIN DELETE FROM event_details WHERE device=OLD.device AND id=OLD.id; END""")
            db.execute("""CREATE TABLE IF NOT EXISTS evidence (
                device TEXT, id TEXT, sealed TEXT NOT NULL, views INTEGER DEFAULT 0,
                last_view INTEGER, PRIMARY KEY(device,id))""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS discard_evidence AFTER DELETE ON events
                BEGIN DELETE FROM evidence WHERE device=OLD.device AND id=OLD.id; END""")
            db.execute(
                "DELETE FROM events WHERE ts < ?", (int(time.time()) - RETENTION,)
            )
            yield db

    def insert(self, device, events):
        require(type(events) is list and len(events) <= BATCH)
        for e in events:
            validate_event(e)
        with self.open() as db:
            db.executemany(
                """INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(device,id) DO UPDATE SET
              masked=max(masked,excluded.masked), stopped=max(stopped,excluded.stopped)""",
                [
                    (device, *(e[k] for k in FIELDS), int(self.device != "local"))
                    for e in events
                    if e["ts"] >= int(time.time()) - RETENTION
                ],
            )
            for e in events:
                if "details" in e:
                    db.execute(
                        """INSERT OR IGNORE INTO event_details(device,id,details)
                        SELECT device,id,? FROM events WHERE device=? AND id=? AND categories=? AND hits=? AND action=?""",
                        (
                            json.dumps(e["details"], separators=(",", ":")),
                            device,
                            e["id"],
                            e["categories"],
                            e["hits"],
                            e["action"],
                        ),
                    )
                if "sealed" in e:
                    self._attach(db, device, e["id"], e["sealed"])
            db.execute(
                """DELETE FROM events WHERE rowid IN
              (SELECT rowid FROM events ORDER BY ts DESC,rowid DESC LIMIT -1 OFFSET ?)""",
                (CAP,),
            )

    def record(self, site, version, result, *, channel=None):
        if result["action"] == "RESTORE":
            channel = "restore"
        elif not channel:
            channel = {"gateway": "gateway", "documents": "document"}.get(
                site, "message"
            )
        kinds = []
        for h in result["findings"]:
            k = (
                "FINGERPRINT"
                if h.get("source") == "fingerprint"
                else h.get("subtype") or h["kind"]
            )
            kinds.append(k if k in KINDS else "CUSTOM")
        e = {
            "id": secrets.token_hex(16),
            "ts": int(time.time()),
            "site": site,
            "risk": result["risk"],
            "action": result["action"],
            "version": version,
            "categories": ",".join(sorted(set(kinds))),
            "details": diagnostics.build(channel, result, kinds),
            "hits": result["count"],
            "masked": 0,
            "stopped": 0,
        }
        self.insert(self.device, [e])
        return e["id"]

    @staticmethod
    def _attach(db, device, event_id, sealed):
        db.execute(
            """INSERT OR IGNORE INTO evidence(device,id,sealed)
          SELECT device,id,? FROM events WHERE device=? AND id=? AND masked=1 AND action NOT IN ('BLOCK','RESTORE')""",
            (sealed, device, event_id),
        )

    def fetch_evidence(self, device, event_id):
        with self.open() as db:
            row = db.execute(
                "SELECT sealed FROM evidence WHERE device=? AND id=?",
                (device, event_id),
            ).fetchone()
            require(row is not None, "Для события нет исходных значений.")
            return row[0]

    def note_access(self, device, event_id, actor, reason):
        with self.open() as db:
            result = db.execute(
                "UPDATE evidence SET views=views+1,last_view=? WHERE device=? AND id=?",
                (int(time.time()), device, event_id),
            )

            require(result.rowcount == 1)
            cases.record(db, device, event_id, actor, None, reason)

    def mark(self, site, event_id, flag, sealed=None):
        require(flag in ("stopped", "masked") and site in SITES)
        with self.open() as db:
            changed = db.execute(
                f"""UPDATE events SET {flag}=1,pending=1
                WHERE device=? AND id=? AND site=? AND {flag}=0 AND action!='RESTORE'""",
                (self.device, event_id, site),
            )

            if changed.rowcount and sealed and flag == "masked":
                self._attach(db, self.device, event_id, sealed)

    def rows(self, *, reviews=False):
        with self.open() as db:
            status = (
                ""
                if not reviews
                else """, COALESCE((SELECT status FROM reviews WHERE device=events.device AND id=events.id AND status IS NOT NULL ORDER BY seq DESC LIMIT 1),'new') AS review"""
            )
            results = []
            for row in db.execute(
                "SELECT device,"
                + ",".join(FIELDS)
                + status
                + ", evidence.views, evidence.last_view, details FROM events LEFT JOIN evidence USING(device,id) LEFT JOIN event_details USING(device,id) ORDER BY ts DESC,events.rowid DESC"
            ):
                item = dict(row)
                raw = item.pop("details")
                if reviews and raw:
                    details = json.loads(raw)
                    item.update(channel=details["channel"], score=details["score"])
                results.append(item)
            return results

    def pending(self):
        if not self.path.exists():
            return []
        with self.open() as db:
            batch = []
            size = 0
            for row in db.execute(
                "SELECT "
                + ",".join(FIELDS)
                + ",sealed,details FROM events LEFT JOIN evidence USING(device,id) LEFT JOIN event_details USING(device,id) WHERE pending=1 ORDER BY ts,events.rowid LIMIT ?",
                (BATCH,),
            ):
                event = dict(row)
                details = event.pop("details")
                if details:
                    event["details"] = json.loads(details)
                if event["sealed"] is None:
                    del event["sealed"]
                size += len(json.dumps(event)) + 1
                if size > 65000:
                    break
                batch.append(event)
            return batch

    def acknowledge(self, events):
        # Don't lose a status change that happened during the round trip.
        with self.open() as db:
            db.executemany(
                "UPDATE events SET pending=0 WHERE id=? AND masked=? AND stopped=?",
                [(e["id"], e["masked"], e["stopped"]) for e in events],
            )
            if self.device != "local":
                db.executemany(
                    "DELETE FROM evidence WHERE device=? AND id=?",
                    [(self.device, e["id"]) for e in events if "sealed" in e],
                )
