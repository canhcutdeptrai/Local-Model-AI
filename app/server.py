"""Giao diện web của hub. Chỉ phục vụ tệp tĩnh và chuyển yêu cầu đến lõi trong servers/projects."""
import argparse
import json
import signal
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from projects_mcp.hub import Hub
from projects_mcp.server import TOOLS

STATIC = Path(__file__).resolve().parent / "static"
HUB = None
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", TYPES[".css"]),
    "/app.js": ("app.js", TYPES[".js"]),
}
# React and Radix are served from the vendored copies, so the page never loads anything from the network.
ASSETS.update({
    f"/vendor/{file.name}": (f"vendor/{file.name}", TYPES[file.suffix])
    for file in (STATIC / "vendor").glob("*") if file.suffix in TYPES
})
MAX_BODY = 64 * 1024


def system_info():
    info = HUB.system()
    info["tools"] = [{"name": tool["name"], "description": tool["description"]} for tool in TOOLS]
    return info


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        pass

    def send_payload(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send_payload(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def answer(self, action, *args):
        """Run a hub action and report the outcome as JSON."""
        try:
            self.send_json(200, {"ok": True, "result": action(*args)})
        except (AttributeError, KeyError, TypeError, ValueError, sqlite3.Error) as error:
            self.send_json(400, {"ok": False, "error": str(error) or "Dữ liệu gửi lên không hợp lệ."})
        except OSError:
            self.send_json(500, {"ok": False, "error": "Không ghi được dữ liệu của hub."})

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return
        url = urlsplit(self.path)
        if url.path == "/api/overview":
            self.send_json(200, HUB.overview())
            return
        if url.path == "/api/system":
            self.answer(system_info)
            return
        if url.path == "/api/backup/files":
            self.answer(HUB.backup_files)
            return
        if url.path == "/api/backup/file":
            self.answer(HUB.backup_file, parse_qs(url.query).get("path", [""])[0])
            return
        query = parse_qs(url.query)
        if url.path == "/api/search":
            self.answer(HUB.search, query.get("q", [""])[0], query.get("project", [""])[0], 8, False)
            return
        if url.path == "/api/context":
            self.answer(HUB.context_stats)
            return
        if url.path == "/api/doctor":
            self.answer(HUB.doctor)
            return
        if url.path == "/api/resume":
            self.answer(HUB.resume, query.get("name", [""])[0])
            return
        if url.path == "/api/project":
            self.answer(HUB.project_detail, parse_qs(url.query).get("name", [""])[0])
            return
        asset = ASSETS.get(url.path)
        if asset is None:
            self.send_error(404)
            return
        filename, content_type = asset
        self.send_payload(200, (STATIC / filename).read_bytes(), content_type)

    def read_body(self):
        """Return the JSON object in the request, or None after answering with an error."""
        origin = self.headers.get("Origin")
        if not self.valid_host() or (origin and origin != f"http://{self.headers['Host']}"):
            self.send_json(403, {"ok": False, "error": "Yêu cầu phải đến từ giao diện trên máy này."})
            return None
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"ok": False, "error": "Hub chỉ nhận dữ liệu JSON."})
            return None
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            self.send_json(400, {"ok": False, "error": "Dữ liệu gửi lên không hợp lệ."})
            return None
        return body

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/api/sync", "/api/backup", "/api/agent", "/api/reindex", "/api/purge"):
            self.send_error(404)
            return
        body = self.read_body()
        if body is not None and path == "/api/agent":
            self.answer(HUB.start_agent if body.get("on") is True else HUB.stop_agent)
        elif body is not None and path == "/api/reindex":
            self.answer(HUB.reindex, body.get("rebuild") is True)
        elif body is not None and path == "/api/purge":
            self.answer(HUB.purge_index, body.get("project"), body.get("label"))
        elif body is not None and path == "/api/backup":
            self.answer(HUB.start_backup)
        elif body is not None:
            self.answer(HUB.start_sync, body.get("project"))

    def do_PUT(self):
        changes = {"/api/project": HUB.update_project, "/api/sync-settings": HUB.update_sync_settings,
                   "/api/backup-settings": HUB.update_backup_settings}
        change = changes.get(urlsplit(self.path).path)
        if change is None:
            self.send_error(404)
            return
        body = self.read_body()
        if body is not None:
            self.answer(change, body)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="run.py", description="Giao diện web quản lý và đồng bộ Git cho các dự án")
    parser.add_argument("--port", type=int, help="Cổng, thay cho giá trị trong config/hub.json")
    parser.add_argument("--root", help="Thư mục chứa các dự án, thay cho config/hub.json")
    parser.add_argument("--data", help="Thư mục dữ liệu, thay cho data/")
    parser.add_argument("--config", help="Tệp cấu hình, thay cho config/hub.json")
    parser.add_argument("--no-sync", action="store_true", help="Không tự đồng bộ Git và không tự sao lưu theo chu kỳ")
    parser.add_argument("--claude-home", help="Thư mục dữ liệu của Claude Code, thay cho ~/.claude")
    parser.add_argument("--codex-home", help="Thư mục dữ liệu của Codex, thay cho ~/.codex")
    args = parser.parse_args(argv)
    global HUB
    HUB = Hub(args.root, args.data, args.config, args.claude_home, args.codex_home)
    if not args.no_sync:
        threading.Thread(target=HUB.run_schedule, daemon=True).start()
    with ThreadingHTTPServer(("127.0.0.1", args.port or HUB.config["port"]), Handler) as server:
        print(f"Local Hub đang chạy tại http://127.0.0.1:{server.server_port}", flush=True)
        # The launcher stops the hub with SIGTERM; treat it like Ctrl+C so the cleanup below runs.
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if HUB.agent["on"]:  # Do not leave the model loaded, or an Ollama server this hub started, behind.
                HUB.stop_agent()
    return 0
