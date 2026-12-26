"""Local review history and privileges. No review data is sent to workstations."""

import hashlib
import json
import secrets
import time

from .diagnostics import confidence
from .policy import NAMES, require

STATUSES = {"new", "review", "confirmed", "false_positive", "closed"}
ADMIN = ("admin", "Администратор")
TTL = 8 * 3600


class Access:
    def __init__(self):
        self.links = {}

    def active(self):
        now = time.time()
        self.links = {k: v for k, v in self.links.items() if v["expires"] > now}
        return list(self.links.values())

    def issue(self, body):
        name = body["name"].strip()
        role = body["role"]
        require(
            role in ("analyst", "observer")
            and 0 < len(name) <= 60
            and name.isprintable(),
            "Проверьте имя и роль.",
        )
        require(len(self.active()) < 100, "Слишком много активных ссылок.")
        secret = secrets.token_urlsafe(32)
        entry = {
            "id": secrets.token_hex(8),
            "name": name,
            "role": role,
            "expires": int(time.time()) + TTL,
        }
        self.links[hashlib.sha256(secret.encode()).digest()] = entry
        return {**entry, "token": secret}

    def revoke(self, identifier):
        self.links = {k: v for k, v in self.links.items() if v["id"] != identifier}
        return self.active()

    def resolve(self, token):
        entry = self.links.get(hashlib.sha256(token.encode()).digest())
        if not entry or entry["expires"] <= time.time():
            raise PermissionError
        return (entry["role"], entry["name"] + " · " + entry["id"][:8])


def catalog(policy):
    # No dictionaries, exceptions or custom rule names in the case history.
    return [
        [r["name"], [r["id"]] if r["type"] == "builtin" else r["value"]]
        for r in policy["rules"]
        if r["enabled"]
        and (
            r["type"] == "builtin"
            or r["type"] == "all"
            and set(r["value"]) <= NAMES.keys()
        )
    ]


def rule_names(config, event):
    if event["action"] == "RESTORE":
        return []
    kinds = set(event["categories"].split(","))
    if kinds.intersection({"PASSWORD", "API_KEY", "TOKEN", "ONE_TIME_CODE"}):
        kinds.add("CREDENTIAL")
    version = event["version"]
    rules = (
        catalog(config["policy"])
        if config["version"] == version
        else config.get("catalogs", {}).get(str(version), [])
    )
    return [name for name, needs in rules if set(needs) <= kinds]


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS reviews (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, device TEXT, id TEXT, stamp INTEGER,
        role TEXT, actor TEXT, status TEXT, note TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS by_incident ON reviews(device,id,seq)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS discard_review AFTER DELETE ON events
        BEGIN DELETE FROM reviews WHERE device=OLD.device AND id=OLD.id; END""")


def record(db, device, event, actor, status, note):
    db.execute(
        "INSERT INTO reviews(device,id,stamp,role,actor,status,note) VALUES(?,?,?,?,?,?,?)",
        (device, event, int(time.time()), *actor, status, note),
    )


def review(journal, body, actor=None):
    device, event = body["device"], body["id"]
    with journal.open() as db:
        row = db.execute(
            "SELECT id, device, categories, ts, version, action FROM events WHERE device=? AND id=?",
            (device, event),
        ).fetchone()
        require(row is not None, "Событие больше недоступно.")

        def history():
            return [
                dict(r)
                for r in db.execute(
                    "SELECT seq,stamp,role,actor,status,note FROM reviews WHERE device=? AND id=? ORDER BY seq DESC",
                    (device, event),
                )
            ]

        items = history()
        latest = next((item for item in items if item["status"]), None)
        status = latest["status"] if latest else "new"
        revision = latest["seq"] if latest else 0
        if actor:
            require(
                body["revision"] == revision, "Карточка изменилась. Откройте её заново."
            )
            new = body["status"]
            note = body["note"].strip()
            require(
                new in STATUSES and len(note) <= 1500,
                "Проверьте статус и длину комментария.",
            )
            require(new != status or note, "Измените статус или добавьте комментарий.")
            require(
                new == status
                or new not in ("confirmed", "closed", "false_positive")
                or note,
                "Укажите обоснование решения.",
            )
            record(db, device, event, actor, new, note)
            items = history()
            revision = items[0]["seq"]
            status = new
        related = []
        kinds = set(row["categories"].split(","))
        for previous in db.execute(
            """SELECT id,ts,site,action,categories FROM events WHERE device=? AND id!=? AND
            (ts<? OR (ts=? AND rowid < (SELECT rowid FROM events WHERE device=? AND id=?)))
            ORDER BY ts DESC,rowid DESC""",
            (device, event, row["ts"], row["ts"], device, event),
        ):
            if kinds.intersection(previous["categories"].split(",")):
                related.append(dict(previous))
                if len(related) == 5:
                    break
        raw = db.execute(
            "SELECT details FROM event_details WHERE device=? AND id=?", (device, event)
        ).fetchone()
        details = json.loads(raw[0]) if raw else None
        if details:
            for group in details["groups"]:
                group.append(confidence(group[1], group[2]))
        return {
            "details": details,
            "status": status,
            "revision": revision,
            "history": items,
            "related": related,
            "event": dict(row),
        }
