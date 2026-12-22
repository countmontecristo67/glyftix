"""Loopback text gateway. Only validated fields reach the configured upstream."""

import argparse
import json
import math
import os
import re
import secrets
import sqlite3
import string
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from cryptography.exceptions import InvalidSignature

from .browser import snapshot_for
from .personal.incidents import Journal
from .personal.policy import ALIAS, REVERSIBLE, default, evaluate, require
from .personal.service import NoRedirect, encode

CHAT = "/v1/chat/completions"
MESSAGES = "/v1/messages"
RESPONSES = "/v1/responses"
LIMIT = 2 * 1024 * 1024


class Blocked(Exception):
    pass


def fields(route, payload, model):
    require(type(payload) is dict and payload.get("model") == model)
    allowed = {"model", "temperature", "top_p", "stream"}
    if route == RESPONSES:
        allowed.update(("input", "instructions", "max_output_tokens"))
    else:
        allowed.update(("messages", "max_tokens"))
        allowed.add("system" if route == MESSAGES else "max_completion_tokens")
    require(payload.keys() <= allowed)
    stream = payload.get("stream", False)
    require(type(stream) is bool and (not stream or route == CHAT))
    for k in (
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "max_output_tokens",
    ):
        if k in payload:
            n = payload[k]
            if k.startswith("max"):
                require(type(n) is int and 1 <= n <= 1000000)
            else:
                require(
                    type(n) in (float, int)
                    and math.isfinite(n)
                    and 0 <= n <= (1 if k == "top_p" else 2)
                )
    refs = []
    for k in ("system", "instructions"):
        if k in payload:
            refs.append((payload, k))
    if route == RESPONSES:
        refs.append((payload, "input"))
    else:
        messages = payload["messages"]
        require(type(messages) is list and 1 <= len(messages) <= 64)
        for msg in messages:
            require(type(msg) is dict and msg.keys() == {"role", "content"})
            require(
                msg["role"]
                in (
                    ("user", "assistant")
                    if route == MESSAGES
                    else ("user", "assistant", "developer", "system")
                )
            )
            content = msg["content"]
            if isinstance(content, list):
                require(len(content) == 1)
                item = content[0]
                require(
                    type(item) is dict
                    and item.keys() == {"type", "text"}
                    and item["type"] == "text"
                )
                refs.append((item, "text"))
            else:
                refs.append((msg, "content"))
    require(all(type(o[k]) is str and o[k].strip() for o, k in refs))
    require(sum(len(o[k]) + 1 for o, k in refs) <= 12001)
    return refs


def mask(text, result, aliases):
    parts = []
    cursor = 0
    for hit in result["findings"]:
        start, end, kind = hit["start"], hit["end"], hit["kind"]
        if start < cursor:
            cursor = max(cursor, end)
            continue
        parts.append(text[cursor:start])
        marker = "[REDACTED]"
        if (
            kind in REVERSIBLE
            and not hit.get("non_reversible")
            and not any(
                h["start"] < end and start < h["end"] and h != hit
                for h in result["findings"]
            )
            and len(aliases) < 100
        ):
            suffix = "".join(secrets.choice(string.ascii_lowercase) for _ in range(12))
            marker = f"[{kind}_{len(aliases) + 1}_{suffix}]"
            aliases[marker] = text[start:end]
        parts.append(marker)
        cursor = end
    return "".join(parts) + text[cursor:]


def protect(refs, snapshot, journal):
    policy = snapshot["policy"]
    aliases = {}

    def audit(result, flag):
        if journal:
            eid = journal.record("gateway", snapshot["version"], result)
            journal.mark("gateway", eid, flag)

    def check(text):
        result = evaluate(policy, text, aliases=aliases)
        if result["action"] == "BLOCK":
            audit(result, "stopped")
            raise Blocked
        return result

    # Check combinations and contiguous excerpts across message boundaries too.
    if len(refs) > 1:
        combined = check("\n".join(obj[key] for obj, key in refs))
        # Never pass a partially hidden finding split across two fields.
        boundary = -1
        for obj, key in refs[:-1]:
            boundary += 1 + len(obj[key])
            if any(
                hit["start"] < boundary < hit["end"] for hit in combined["findings"]
            ):
                audit(combined, "stopped")
                raise Blocked
    changed = []
    for obj, key in refs:
        result = check(obj[key])
        if result["count"]:
            obj[key] = mask(obj[key], result, aliases)
            changed.append(result)
    if changed:
        for obj, key in refs:
            residual = check(obj[key])
            if residual["count"]:
                audit(residual, "stopped")
                raise Blocked
    if changed and len(refs) > 1:
        residual = check("\n".join(obj[key] for obj, key in refs))
        if residual["count"]:
            audit(residual, "stopped")
            raise Blocked
    for result in changed:
        audit(result, "masked")
    return aliases


def restore(route, data, aliases):
    if route == CHAT:
        items = [(c["message"], "content") for c in data["choices"]]
    elif route == MESSAGES:
        items = [(b, "text") for b in data["content"] if b["type"] == "text"]
    else:
        items = [
            (b, "text")
            for m in data["output"]
            if m["type"] == "message"
            for b in m["content"]
            if b["type"] == "output_text"
        ]
    remaining = LIMIT

    def resolve(match):
        nonlocal remaining
        value = aliases.get(match[0], match[0])
        remaining -= len(value)
        require(remaining >= 0)
        return value

    for obj, key in items:
        obj[key] = ALIAS.sub(resolve, obj[key])
    return data


def buffered_chat(data):
    # Return complete deltas only after substitution. No incomplete tags on wire.
    chunk = {k: data[k] for k in ("id", "model", "created") if k in data}
    chunk["object"] = "chat.completion.chunk"
    chunk["choices"] = [
        {"index": c["index"], "delta": c["message"], "finish_reason": None}
        for c in data["choices"]
    ]
    first = encode(chunk)
    chunk["choices"] = [
        {"index": c["index"], "delta": {}, "finish_reason": c["finish_reason"]}
        for c in data["choices"]
    ]
    return b"data: " + first + b"\n\ndata: " + encode(chunk) + b"\n\ndata: [DONE]\n\n"


def server(port, upstream, model, token, api_key="", data=None, device=None):
    target = urlsplit(upstream)
    require(
        target.hostname
        and target.username is None
        and not target.query
        and not target.fragment
        and (
            target.scheme == "https"
            or (target.scheme == "http" and target.hostname in {"127.0.0.1", "::1"})
        ),
        "Нужен HTTPS или локальный HTTP.",
    )
    require(
        token.isascii() and len(token) >= 24 and not re.search(r"\s", token),
        "Задайте GLYFTIX_TOKEN длиной от 24 символов.",
    )
    require(model and (data or not device))
    opener = build_opener(ProxyHandler({}), NoRedirect())
    journal = None
    config = json.loads(device.read_bytes()) if device else None
    if data:
        if not device:
            require((data / "admin.json").is_file(), "Не найден профиль Personal")
        snapshot_for(data, config)
        journal = Journal(data, config["device"] if device else "local")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, sse=False):
            self.send_response(code)
            self.send_header(
                "Content-Type", "text/event-stream" if sse else "application/json"
            )
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def error(self, code, message):
            self.send(
                code, encode({"error": {"message": message, "type": "glyftix_error"}})
            )

        def do_POST(self):
            if self.path not in (CHAT, MESSAGES, RESPONSES):
                return self.error(404, "Неизвестный маршрут")
            auth = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if self.path == MESSAGES:
                auth = self.headers.get("x-api-key", auth)
            if self.headers.get("Origin") or not secrets.compare_digest(
                auth.encode(), token.encode()
            ):
                return self.error(401, "Нет доступа")
            try:
                self.connection.settimeout(20)
                size = int(self.headers["Content-Length"])
                require(
                    0 < size <= 256 * 1024
                    and "Transfer-Encoding" not in self.headers
                    and self.headers.get_content_type() == "application/json"
                )
                payload = json.loads(self.rfile.read(size))
                refs = fields(self.path, payload, model)
                stream = payload.pop("stream", False)
                snapshot = (
                    snapshot_for(data, config)
                    if data
                    else {"policy": default(), "version": 0}
                )
                require(not data or snapshot["version"] > 0)
                aliases = protect(refs, snapshot, journal)
                body = encode(payload)
            except Blocked:
                return self.error(403, "glyftix остановил запрос")
            except (OSError, sqlite3.Error, InvalidSignature, RuntimeError):
                return self.error(503, "Недоступен профиль, журнал или детектор")
            except (ValueError, TypeError, KeyError, OverflowError, AttributeError):
                return self.error(
                    400,
                    "Проверьте текстовый формат, модель, лимит 12 000 символов и профиль",
                )
            headers = {"Content-Type": "application/json"}
            if self.path == MESSAGES:
                headers["anthropic-version"] = "2023-06-01"
                if api_key:
                    headers["x-api-key"] = api_key
            elif api_key:
                headers["Authorization"] = "Bearer " + api_key
            try:
                req = Request(upstream.rstrip("/") + self.path, body, headers)
                with opener.open(req, timeout=90) as response:
                    raw = response.read(LIMIT + 1)
                    require(len(raw) <= LIMIT)
                result = restore(self.path, json.loads(raw), aliases)
                output = buffered_chat(result) if stream else encode(result)
                require(len(output) <= 2 * LIMIT)
            except HTTPError as exc:
                exc.close()
                return self.error(
                    exc.code if 400 <= exc.code <= 599 else 502,
                    "Сервис модели отклонил запрос",
                )
            except (
                OSError,
                HTTPException,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                RecursionError,
            ):
                return self.error(502, "Ошибка ответа модели")
            self.send(200, output, stream)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", default=8765, type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--personal", action="store_true")
    mode.add_argument("--device", type=Path)
    parser.add_argument(
        "--data", type=Path, default=Path.home() / ".local/share/glyftix"
    )
    args = parser.parse_args()
    try:
        http = server(
            args.port,
            args.upstream,
            args.model,
            os.getenv("GLYFTIX_TOKEN", ""),
            os.getenv("GLYFTIX_UPSTREAM_KEY", ""),
            args.data if args.personal or args.device else None,
            args.device,
        )
    except InvalidSignature:
        parser.error("Неверная подпись профиля")
    except (OSError, ValueError, KeyError) as err:
        parser.error(str(err))
    print(f"glyftix Gateway · http://127.0.0.1:{http.server_port}/v1", flush=True)
    with http:
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
