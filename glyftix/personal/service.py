"""Private state, signed snapshots and authenticated incident delivery."""

import hashlib
import json
import os
import secrets
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from nacl.public import PrivateKey

from . import cases, evidence
from .incidents import Journal
from .policy import (
    CONTEXT_NAMES,
    default,
    evaluate,
    require,
    validate,
    with_numeric_rules,
)

LIMIT = 512 * 1024


def encode(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(encode(data))
    os.replace(f.name, path)


def endpoint(url):
    u = urlsplit(url)
    require(
        u.hostname
        and not u.username
        and not u.password
        and not u.query
        and not u.fragment
        and (u.scheme == "https" or (u.scheme == "http" and u.hostname == "127.0.0.1")),
        "Для удалённого сервера нужен адрес HTTPS",
    )
    return url.rstrip("/")


class Admin:
    role = "admin"

    def __init__(self, path, url):
        self.path = Path(path)
        self.journal = Journal(self.path.parent)
        self.access = cases.Access()
        self.url = endpoint(url)
        self.lock = threading.RLock()
        if not self.path.exists():
            key = Ed25519PrivateKey.generate()
            save(
                self.path,
                {
                    "secret": key.private_bytes_raw().hex(),
                    "devices": {},
                    "version": 1,
                    "policy": default(),
                },
            )
        self.data = json.loads(self.path.read_bytes())
        self.key = Ed25519PrivateKey.from_private_bytes(
            bytes.fromhex(self.data["secret"])
        )

        self.evidence_key = (
            PrivateKey(bytes.fromhex(self.data["evidenceSecret"]))
            if "evidenceSecret" in self.data
            else PrivateKey.generate()
        )
        self.evidence_public = bytes(self.evidence_key.public_key).hex()

    def snapshot(self):
        item = {k: self.data[k] for k in ("policy", "version")}
        return dict(item, signature=self.key.sign(encode(item)).hex())

    def delegated(self, token, route, body):
        with self.lock:
            actor = self.access.resolve(token)
            return self.request(route, body, actor=actor)

    def request(self, route, body, *, actor=cases.ADMIN):
        role, name = actor
        if role != "admin":
            if route == "state":
                return {
                    "role": role,
                    "name": name,
                    "labels": cases.NAMES,
                    "devices": [
                        {"id": k, "name": v["name"]}
                        for k, v in self.data["devices"].items()
                    ],
                }
            if route not in {"incidents", "case"} and not (
                role == "analyst" and route in {"review", "reveal"}
            ):
                raise PermissionError
        if route in {"access", "issue", "withdraw"}:
            with self.lock:
                if route == "issue":
                    return self.access.issue(body)
                if route == "withdraw":
                    return self.access.revoke(body["id"])
                return self.access.active()
        if route in {"case", "review"}:
            detail = cases.review(
                self.journal, body, actor if route == "review" else None
            )
            if role == "observer":
                detail["history"] = []
            detail["rules"] = cases.rule_names(self.data, detail.pop("event"))
            return detail
        if route == "reveal":
            reason = body.get("reason", "").strip()
            require(
                len(reason) <= 300 and (role == "admin" or reason),
                "Укажите причину просмотра до 300 символов.",
            )
            device, event = body["device"], body["id"]
            sealed = self.journal.fetch_evidence(device, event)
            values = evidence.reveal(
                bytes(self.evidence_key).hex(), device, event, sealed
            )
            self.journal.note_access(device, event, actor, reason)
            return {"values": values}
        if route == "incidents":
            rows = self.journal.rows(reviews=True)
            if role == "observer":
                for row in rows:
                    row.pop("views")
                    row.pop("last_view")
            return {"events": rows}
        if route == "fingerprint":
            from ..documents import process
            from ..fingerprint import build

            require(body["kind"] in {"txt", "csv", "tsv", "docx", "xlsx", "pdf"})
            doc = process(
                {"op": "extract", "kind": body["kind"], "encoded": body["file"]}
            )
            if "error" in doc:
                raise ValueError(doc["error"])
            return build(doc["text"])
        if route == "test":
            return evaluate(body["policy"], body["text"])
        if route == "validate":
            return validate(body["policy"])
        with self.lock:
            d = self.data
            if route == "publish":
                require(
                    body["version"] == d["version"],
                    "Версия изменилась. Обновите страницу.",
                )
                policy = validate(body["policy"])
                if "evidenceKey" in policy:
                    require(
                        policy["evidenceKey"] == self.evidence_public,
                        "Укажите ключ текущей панели.",
                    )
                    d = dict(d, evidenceSecret=bytes(self.evidence_key).hex())
                require(len(encode(policy)) < LIMIT - 4096, "Профиль слишком большой")
                evaluate(policy, "")
                catalogs = {
                    **d.get("catalogs", {}),
                    str(d["version"]): cases.catalog(d["policy"]),
                }
                d = dict(
                    d,
                    version=d["version"] + 1,
                    policy=policy,
                    catalogs=dict(
                        sorted(catalogs.items(), key=lambda item: int(item[0]))[-100:]
                    ),
                )
            elif route == "register":
                name = body["name"].strip()
                require(0 < len(name) <= 60, "Укажите имя устройства")
                token = secrets.token_hex(32)
                device = secrets.token_hex(8)
                d["devices"][device] = {
                    "name": name,
                    "hash": hashlib.sha256(token.encode()).hexdigest(),
                    "last": 0,
                    "version": 0,
                }
                save(self.path, d)
                return {
                    "device": device,
                    "token": token,
                    "url": self.url,
                    "public": self.key.public_key().public_bytes_raw().hex(),
                }
            elif route == "revoke":
                d["devices"].pop(body["device"], None)
            elif route != "state":
                raise PermissionError
            if route != "state":
                save(self.path, d)
                self.data = d
            return {
                "role": self.role,
                "evidencePublic": self.evidence_public,
                "url": self.url,
                "version": d["version"],
                "policy": with_numeric_rules(d["policy"])
                if len(d["policy"]["rules"]) <= 97
                else d["policy"],
                "contextRules": [
                    r for r in default()["rules"] if r["id"] in CONTEXT_NAMES
                ],
                "devices": [
                    {
                        "id": k,
                        "name": v["name"],
                        "last": v["last"],
                        "version": v["version"],
                    }
                    for k, v in d["devices"].items()
                ],
            }

    def sync(self, body, token):
        with self.lock:
            device = self.data["devices"].get(body["device"])
            if not device or not secrets.compare_digest(
                device["hash"], hashlib.sha256(token.encode()).hexdigest()
            ):
                raise PermissionError
            require(type(body["version"]) is int)
            device.update(last=int(time.time()), version=body["version"])
            save(self.path, self.data)
            response = self.snapshot()
            if "events" in body:
                try:
                    self.journal.insert(body["device"], body["events"])
                except (OSError, sqlite3.Error):
                    # Policy delivery must continue even when the journal is unavailable.
                    response["received"] = False
                else:
                    response["received"] = True
            return response


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Agent:
    role = "agent"

    def __init__(self, config, cache):
        self.config = config
        self.url = endpoint(config["url"])
        self.cache = Path(cache)
        self.journal = Journal(self.cache.parent, config["device"])
        self.lock = threading.Lock()
        self.current = None
        self.online = False
        self.denied = False
        if self.cache.exists():
            self.install(json.loads(self.cache.read_bytes()), write=False)

    def install(self, snapshot, write=True):
        item = {k: snapshot[k] for k in ("policy", "version")}
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(self.config["public"]))
        pub.verify(bytes.fromhex(snapshot["signature"]), encode(item))
        require(
            type(item["version"]) is int and item["version"] >= self.version,
            "Устаревшая политика",
        )
        if self.current and item["version"] == self.version:
            require(item == self.current)
            return
        evaluate(item["policy"], "")
        if write:
            save(self.cache, snapshot)
        self.current = item

    @property
    def version(self):
        return self.current["version"] if self.current else 0

    def refresh(self, *, send_events=True):
        with self.lock:
            try:
                body = {"device": self.config["device"], "version": self.version}
                try:
                    batch = self.journal.pending() if send_events else []
                except (OSError, sqlite3.Error):
                    batch = []
                if batch:
                    body["events"] = batch
                req = Request(
                    self.url + "/sync",
                    data=encode(body),
                    headers={
                        "Authorization": "Bearer " + self.config["token"],
                        "Content-Type": "application/json",
                    },
                )
                with build_opener(ProxyHandler({}), NoRedirect()).open(
                    req, timeout=5
                ) as response:
                    payload = response.read(LIMIT + 1)
                    require(len(payload) <= LIMIT)
                    snapshot = json.loads(payload)
                    received = snapshot.pop("received", False)
                    self.install(snapshot)
                    if batch and received is True:
                        self.journal.acknowledge(batch)
                self.online = True
                self.denied = False
            except HTTPError as exc:
                self.online = False
                self.denied = exc.code in (401, 403)
                exc.close()
            except (
                sqlite3.Error,
                OSError,
                ValueError,
                InvalidSignature,
                TypeError,
                KeyError,
                RuntimeError,
            ):
                self.online = False

    def browser_linked(self):
        path = Path.home() / ".local/share/glyftix/browser-profile.json"
        try:
            profile = json.loads(path.read_bytes())
            return profile["data"] == str(self.cache.parent.resolve()) and profile.get(
                "config"
            ) == {k: self.config[k] for k in ("device", "public", "url")}
        except (OSError, ValueError, TypeError, KeyError):
            return False

    def request(self, route, body):
        if route == "link-browser":
            from ..browser import install

            self.refresh()
            require(
                self.online and self.current, "Сначала подключитесь к серверу Personal."
            )
            install(Path.home(), config=self.config, data=self.cache.parent)
        elif route == "refresh":
            self.refresh()
        elif route == "test":
            require(self.current, "Нет проверенной политики. Подключитесь к серверу.")
            return evaluate(self.current["policy"], body["text"])
        elif route != "state":
            raise PermissionError
        return {
            "role": self.role,
            "online": self.online,
            "browserLinked": self.browser_linked(),
            "denied": self.denied,
            "device": self.config["device"],
            "version": self.version,
            "name": self.current["policy"]["name"] if self.current else "",
        }
