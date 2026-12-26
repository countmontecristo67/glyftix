"""Native Messaging endpoint for the unpacked glyftix Chromium extension."""

import argparse
import base64
import hashlib
import json
import re
import shlex
import sqlite3
import struct
import sys
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from .personal import evidence
from .personal.incidents import SITES, Journal
from .personal.policy import REVERSIBLE, default, evaluate
from .personal.service import Agent, encode, save

ROOT = Path(__file__).resolve().parents[1]
NAME = "org.glyftix.personal"
DOCUMENT_OPS = {
    "extract",
    "export-docx",
    "read-table",
    "write-table",
    "wait-reply",
    "save-reply",
    "save-blob",
}
DATA = Path.home() / ".local/share/glyftix"


def origin():
    manifest = json.loads((ROOT / "extension/manifest.json").read_bytes())
    digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
    return "chrome-extension://" + "".join(chr(97 + int(c, 16)) for c in digest) + "/"


def install(
    home, device=None, *, config=None, data=None, local_personal=False, standalone=False
):
    base = home / ".local/share/glyftix"
    launcher = base / "browser-host"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = (data or base).resolve()
    binding = base / "browser-profile.json"
    if device:
        config = json.loads(device.read_bytes())
    # Only the agent needs the device bearer token. The native host reads
    # a signed policy cache and a public verification key.
    profile = {"data": str(data)}
    if local_personal:
        profile["localPersonal"] = True
    elif not standalone and config is None and binding.exists():
        # Updating the native launcher must not unenrol a managed device.
        profile = json.loads(binding.read_bytes())
    if config is not None:
        public = {k: config[k] for k in ("device", "public", "url")}
        journal = Journal(data, public["device"])
        if journal.device == "local":
            raise ValueError("Invalid device")
        client = Agent(public, data / (journal.device + ".cache"))
        if not client.current:
            raise ValueError("Сначала синхронизируйте устройство в Personal")
        profile["config"] = public
    save(binding, profile)
    args = [sys.executable, "-m", "glyftix.browser", "serve", "--binding", str(binding)]
    launcher.write_text(
        "#!/bin/sh\ncd "
        + shlex.quote(str(ROOT))
        + " || exit 1\nexec "
        + shlex.join(args)
        + ' "$@"\n'
    )
    launcher.chmod(0o700)
    for browser in ["google-chrome", "chromium"]:
        path = home / ".config" / browser / "NativeMessagingHosts" / (NAME + ".json")
        save(
            path,
            {
                "name": NAME,
                "description": "glyftix local scanner",
                "path": str(launcher),
                "type": "stdio",
                "allowed_origins": [origin()],
            },
        )


def current(data, device):
    cfg = json.loads(device.read_bytes()) if device else None
    return snapshot_for(data, cfg)


def snapshot_for(data, cfg):
    if cfg is not None:
        key = cfg["device"]
        if len(key) != 16 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError
        client = Agent(cfg, data / (key + ".cache"))
        if not client.current:
            raise ValueError
        return client.current
    path = data / "admin.json"
    if not path.exists():
        return {"policy": default(), "version": 0}
    state = json.loads(path.read_bytes())
    return {"policy": state["policy"], "version": state["version"]}


def connect_browser(binding, cfg):
    """Validate a new device before replacing the current connection."""
    if (
        not isinstance(cfg, dict)
        or set(cfg) != {"device", "public", "url", "token"}
        or not all(isinstance(v, str) for v in cfg.values())
        or not re.fullmatch("[a-f0-9]{16}", cfg["device"])
        or any(not re.fullmatch("[a-f0-9]{64}", cfg[k]) for k in ("public", "token"))
        or len(cfg["url"]) > 2048
    ):
        return {"error": "Нужен файл .device.json из раздела «Устройства»."}
    # Each server key and device have their own cache and outbox.
    root = binding.parent / "browser-devices" / cfg["public"]
    client = Agent(cfg, root / (cfg["device"] + ".cache"))
    client.refresh(send_events=False)
    if not client.online:
        return {
            "error": "Доступ отклонён. Проверьте устройство в панели."
            if client.denied
            else "Проверьте доступность сервера и подпись политики. Подключение не изменено."
        }
    save(binding, {"data": str(root), "config": cfg, "direct": True})
    return {"ok": True, "device": cfg["device"], "version": client.version}


def sync_browser(binding, wake, stop):
    while not stop.is_set():
        wake.wait(30)
        wake.clear()
        if stop.is_set():
            return
        try:
            profile = json.loads(binding.read_bytes())
            if not profile.get("direct"):
                continue
            cfg = profile["config"]
            client = Agent(cfg, Path(profile["data"]) / (cfg["device"] + ".cache"))
            client.refresh()
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            InvalidSignature,
            RuntimeError,
            sqlite3.Error,
        ):
            # Preserve the last signed policy and retry pending records later.
            continue


def reversible_ranges(result):
    # Fail closed to ordinary masks for mixed, overlapping or blocked findings.
    if not result["masked"] or result["action"] == "BLOCK":
        return []
    ranges = []
    end = 0
    for hit in result["findings"]:
        if (
            hit.get("non_reversible")
            or hit["kind"] not in REVERSIBLE
            or hit["start"] < end
        ):
            return []
        end = hit["end"]
        ranges.append([hit["start"], end, hit["kind"]])
    return ranges


def handle(message, data, device=None, *, binding=None, staged=None):
    try:
        if message["op"] in DOCUMENT_OPS:
            from .documents import process

            return process(message)
        if message["op"] == "connect-device":
            if not binding:
                return {"error": "Обновите локальный обработчик glyftix."}
            return connect_browser(binding, message["config"])
        cfg = json.loads(device.read_bytes()) if device else None
        profile = {}
        if binding:
            profile = json.loads(binding.read_bytes())
            data = Path(profile["data"])
            cfg = profile.get("config")
        device_id = cfg["device"] if cfg is not None else "local"
        site = message.get("site")
        journal = None
        managed = cfg is not None or (
            profile.get("localPersonal") is True
            if binding
            else (data / "admin.json").exists()
        )
        if managed and site in SITES:
            journal = Journal(data, device_id)
        if message["op"] == "incident" and journal:
            sealed = None
            if staged is not None and message["flag"] == "masked":
                item = staged.pop((device_id, site, message["event"]), None)
                if (
                    item
                    and item[0] > time.monotonic()
                    and snapshot_for(data, cfg)["policy"].get("evidenceKey") == item[1]
                ):
                    sealed = item[2]
            journal.mark(site, message["event"], message["flag"], sealed)
            return {"ok": True}
        if not managed and message["op"] in {"incident", "restored"}:
            return {"logged": False}
        snapshot = (
            snapshot_for(data, cfg) if managed else {"policy": default(), "version": 0}
        )
        policy = snapshot["policy"]
        info = {
            "version": snapshot["version"],
            "profile": policy["name"],
            "logging": managed,
            "collectValues": bool(policy.get("evidenceKey")),
            "auditDevice": device_id if managed else None,
        }
        if message["op"] == "restored" and journal:
            if message.get("auditDevice", device_id) != device_id:
                return {"logged": False}
            kinds = message["kinds"]
            if (
                not isinstance(kinds, list)
                or not 1 <= len(kinds) <= 40
                or any(not isinstance(k, str) or k not in REVERSIBLE for k in kinds)
            ):
                raise ValueError
            event = journal.record(
                site,
                snapshot["version"],
                {
                    "risk": "NONE",
                    "action": "RESTORE",
                    "count": len(kinds),
                    "findings": [{"kind": k, "subtype": None} for k in kinds],
                },
            )
            return {"event": event}
        if message["op"] == "vision":
            from .vision import prepare

            return {
                **info,
                **prepare(
                    message["encoded"],
                    snapshot,
                    journal,
                    site,
                    reversible=message.get("reversible") is True,
                ),
            }
        if message["op"] == "status":
            return {**info, "device": device_id, "direct": profile.get("direct", False)}
        if message["op"] != "scan":
            raise ValueError
        text = message["text"]
        if not isinstance(text, str) or len(text) > 12000:
            return {"error": "Максимум 12 000 символов. Сократите текст."}
        aliases = message.get("aliases", [])
        if not isinstance(aliases, list) or len(aliases) > 100:
            raise ValueError
        result = evaluate(policy, text, aliases=aliases)
        if message.get("reversible") is True and result["count"]:
            info["ranges"] = reversible_ranges(result)
        if journal and result["count"]:
            try:
                info["event"] = journal.record(
                    site,
                    snapshot["version"],
                    result,
                    channel="table" if message.get("table") is True else None,
                )
                if staged is not None and policy.get("evidenceKey"):
                    try:
                        payload = evidence.seal(
                            policy["evidenceKey"],
                            device_id,
                            info["event"],
                            text,
                            result,
                        )
                        if payload:
                            if len(staged) >= 128:
                                staged.pop(next(iter(staged)))
                            staged[device_id, site, info["event"]] = (
                                time.monotonic() + 120,
                                policy["evidenceKey"],
                                payload,
                            )
                    except (ValueError, RuntimeError):
                        info["auditError"] = True
            except (OSError, sqlite3.Error):
                info["auditError"] = True
        result.pop("findings")
        if not result["count"]:
            result["masked"] = None
        return {**info, **result}
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        InvalidSignature,
        RuntimeError,
        AttributeError,
    ):
        return {
            "error": "Проверка недоступна. Проверьте профиль Personal и установку модели."
        }


def serve(src, dst, data, device=None, *, binding=None):
    wake, stop = threading.Event(), threading.Event()
    try:
        stream(src, dst, data, device, binding, wake, stop)
    finally:
        stop.set()
        wake.set()


def stream(src, dst, data, device, binding, wake, stop):
    staged = {}
    while True:
        header = src.read(4)
        if len(header) != 4:
            return
        size = struct.unpack("=I", header)[0]
        if not 0 < size <= 5600000:
            return
        try:
            request = json.loads(src.read(size))
        except (ValueError, RecursionError):
            return
        if not isinstance(request, dict) or (
            size > 180000 and request.get("op") not in DOCUMENT_OPS | {"vision"}
        ):
            return
        if binding and stop is not None and request.get("op") not in DOCUMENT_OPS:
            threading.Thread(
                target=sync_browser, args=(binding, wake, stop), daemon=True
            ).start()
            stop = None
            wake.set()
        result = handle(request, data, device, binding=binding, staged=staged)
        if result.get("event") or result.get("ok"):
            wake.set()
        for frame in response_frames(request, result):
            response = encode(frame)
            dst.write(struct.pack("=I", len(response)) + response)
        dst.flush()


def response_frames(request, result):
    # Leave room for JSON and policy metadata under the native message limit.
    key = request.get("id")
    chunk = 800_000
    if request.get("op") == "vision" and len(result.get("encoded", "")) > chunk:
        if not request.get("chunks"):
            yield {"id": key, "error": "Для большой копии обновите расширение glyftix."}
            return
        data = result["encoded"]
        for offset in range(0, len(data), chunk):
            yield {"id": key, "offset": offset, "piece": data[offset : offset + chunk]}
        yield {"id": key, **result, "encoded": "", "total": len(data)}
    else:
        yield {"id": key, **result}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["install", "serve"])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--device", type=Path)
    modes.add_argument("--standalone", action="store_true")
    parser.add_argument("--binding", type=Path)
    modes.add_argument("--local-personal", action="store_true")
    parser.add_argument("sender", nargs="?")
    args = parser.parse_intermixed_args()
    if args.command == "install":
        install(
            Path.home(),
            args.device,
            local_personal=args.local_personal,
            standalone=args.standalone,
        )
        print("Подключён локальный обработчик для", origin())
    elif args.sender == origin():
        serve(
            sys.stdin.buffer, sys.stdout.buffer, DATA, args.device, binding=args.binding
        )
    else:
        parser.error("Неверный источник")


if __name__ == "__main__":
    main()
