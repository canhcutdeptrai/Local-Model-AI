"""Bật và tắt model Qwen chạy trên máy qua Ollama. Mọi lệnh gọi chỉ tới 127.0.0.1."""
import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://127.0.0.1:11434"
PLACES = ("/opt/homebrew/bin/ollama", "/usr/local/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama")


def call(path, body=None, timeout=4):
    """Ask the local Ollama server. Returns the answer, or None when it is not running."""
    request = urllib.request.Request(API + path, json.dumps(body).encode() if body is not None else None,
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")
    except (OSError, ValueError, urllib.error.URLError):
        return None


def binary():
    return shutil.which("ollama") or next((place for place in PLACES if Path(place).is_file()), None)


def names(answer):
    return [entry.get("name") or entry.get("model") or "" for entry in (answer or {}).get("models") or []]


def status(model):
    tags = call("/api/tags")
    return {
        "model": model,
        "installed": bool(binary()),
        "serving": tags is not None,
        "hasModel": model in names(tags),
        "loaded": tags is not None and model in names(call("/api/ps")),
    }


class Qwen:
    def __init__(self):
        self.server = None  # The Ollama server this hub started, if any. Only that one is stopped again.

    def start(self, model, log_file):
        """Start Ollama when it is not running, then load the model and keep it in memory."""
        program = binary()
        if not program:
            raise ValueError("Chưa cài Ollama trên máy này. Tải tại ollama.com rồi thử lại.")
        if call("/api/tags") is None:
            with open(log_file, "a", encoding="utf-8") as log:
                self.server = subprocess.Popen([program, "serve"], stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                               start_new_session=True)
            for _ in range(40):
                if call("/api/tags") is not None:
                    break
                time.sleep(0.5)
            else:
                raise ValueError("Ollama không khởi động được. Xem chi tiết trong " + str(log_file))
        if model not in names(call("/api/tags")):
            raise ValueError(f"Chưa tải model {model}. Chạy lệnh: ollama pull {model}")
        if call("/api/generate", {"model": model, "keep_alive": -1}, timeout=180) is None:
            raise ValueError(f"Ollama không nạp được model {model}.")

    def stop(self, model):
        """Unload the model, and stop the Ollama server when this hub was the one that started it."""
        call("/api/generate", {"model": model, "keep_alive": 0}, timeout=30)
        if self.server and self.server.poll() is None:
            self.server.terminate()
            try:
                self.server.wait(10)
            except subprocess.TimeoutExpired:
                self.server.kill()
        self.server = None
