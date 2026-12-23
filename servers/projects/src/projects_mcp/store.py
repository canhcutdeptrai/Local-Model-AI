"""Trạng thái của hub trong data/state.json. Web, MCP và dòng lệnh là các tiến trình riêng
cùng ghi vào tệp này, nên mỗi lần sửa đều khóa tệp, đọc lại từ đĩa rồi mới ghi."""
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows has no fcntl; a single process is still safe through the thread lock.
    fcntl = None

EMPTY = {"projects": {}, "log": [], "runs": [], "lastRound": 0,
         "backups": [], "lastBackup": 0, "backupProjects": {}}


class Store:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file = self.dir / "state.json"
        self.run_log = self.dir / "sync-run.log"
        self.backup_log = self.dir / "backup-run.log"
        self.thread_lock = threading.Lock()

    @contextmanager
    def locked(self):
        with self.thread_lock, open(self.dir / ".lock", "w") as handle:
            if fcntl:
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def read(self):
        try:
            state = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        if not isinstance(state, dict):
            state = {}
        for key, default in EMPTY.items():
            if not isinstance(state.get(key), type(default)):
                state[key] = type(default)(default)
        return state

    def update(self, change):
        """Apply change(state) under the lock and write the result."""
        with self.locked():
            state = self.read()
            change(state)
            temporary = self.file.with_name(f"state.json.{os.getpid()}.tmp")
            temporary.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, self.file)
            return state

    def append_run(self, line, log=None):
        with self.locked(), open(log or self.run_log, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
