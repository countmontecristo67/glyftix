"""Run the administrator console or a managed workstation."""

import argparse
import json
import secrets
import sqlite3
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..detectors.ner import NERError
from .service import LIMIT, Admin, Agent, encode

UI = Path(__file__).with_name("ui")


def server(app, port, distribution=False):
    key = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, data, code=200, mime="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            files = {
                "/": ("index.html", "text/html"),
                "/app.js": ("app.js", "text/javascript"),
                "/style.css": ("style.css", "text/css"),
                "/wordmark.svg": ("wordmark.svg", "image/svg+xml"),
                "/logo.png": ("logo.png", "image/png"),
                "/mascot.png": ("mascot.png", "image/png"),
            }
            if distribution or self.path not in files:
                return self.send(b"{}", 404)
            name, mime = files[self.path]
            self.send((UI / name).read_bytes(), mime=mime)

        def do_POST(self):
            try:
                auth = self.headers.get("Authorization", "")
                delegated = False
                if distribution:
                    if self.path != "/sync" or not auth.startswith("Bearer "):
                        raise PermissionError
                elif self.headers.get(
                    "Host"
                ) != f"127.0.0.1:{self.server.server_port}" or not auth.startswith(
                    "Bearer "
                ):
                    raise PermissionError
                elif not secrets.compare_digest(auth, "Bearer " + key):
                    if not isinstance(app, Admin):
                        raise PermissionError
                    delegated = True
                length = int(self.headers.get("Content-Length", "0"))
                limit = 65536 if distribution else LIMIT
                if (
                    self.path == "/fingerprint"
                    and not delegated
                    and not distribution
                    and isinstance(app, Admin)
                ):
                    limit = 5_600_000  # 4 MiB in base64 with JSON envelope
                if not 0 < length <= limit:
                    raise ValueError("Неверный размер запроса")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise TypeError
                result = (
                    app.sync(body, auth[7:])
                    if distribution
                    else app.delegated(auth[7:], self.path[1:], body)
                    if delegated
                    else app.request(self.path[1:], body)
                )
                self.send(encode(result))
            except PermissionError:
                self.send(
                    encode({"error": "Нет доступа. Откройте ссылку из терминала."}), 403
                )
            except (
                TypeError,
                AttributeError,
                KeyError,
                RecursionError,
                json.JSONDecodeError,
                UnicodeError,
            ):
                self.send(encode({"error": "Неверный формат данных"}), 400)
            except (ValueError, NERError) as err:
                self.send(encode({"error": str(err)}), 400)
            except sqlite3.Error:
                self.send(encode({"error": "Журнал временно недоступен"}), 500)
            except OSError:
                self.send(encode({"error": "Не удалось записать настройки"}), 500)

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.url = f"http://127.0.0.1:{http.server_port}/#{key}"
    return http


def main():
    parser = argparse.ArgumentParser(description="glyftix: Personal")
    parser.add_argument("role", choices=["admin", "agent"])
    parser.add_argument("--config", type=Path, help="Файл подключения устройства")
    parser.add_argument("--port", type=int)
    parser.add_argument("--sync-port", type=int, default=8791)
    parser.add_argument(
        "--public-url", help="Внешний HTTPS-адрес сервиса синхронизации"
    )
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--data", type=Path, default=Path.home() / ".local/share/glyftix"
    )
    args = parser.parse_args()
    stop = threading.Event()
    if args.role == "admin":
        app = Admin(
            args.data / "admin.json",
            args.public_url or f"http://127.0.0.1:{args.sync_port}",
        )
        dist = server(app, args.sync_port, True)
        threading.Thread(target=dist.serve_forever, daemon=True).start()
    else:
        if not args.config:
            parser.error("Нужен --config с файлом устройства")
        config = json.loads(args.config.read_bytes())
        device = config["device"]
        if len(device) != 16 or any(c not in "0123456789abcdef" for c in device):
            parser.error("Неверное устройство")
        app = Agent(config, args.data / (device + ".cache"))

        def poll():
            while not stop.is_set():
                app.refresh()
                stop.wait(30)

        threading.Thread(target=poll, daemon=True).start()
    http = server(app, args.port or (8790 if app.role == "admin" else 8792))
    print("Личная ссылка на интерфейс (не пересылайте):", http.url, flush=True)
    if not args.no_browser:
        webbrowser.open(http.url)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        stop.set()
        http.server_close()


if __name__ == "__main__":
    main()
