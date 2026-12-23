"""Hub: danh sách dự án, các lượt đồng bộ, ghi chú, tài liệu tham khảo và sao lưu ngữ cảnh của từng dự án."""
import threading
import time
from datetime import datetime
from pathlib import Path

from . import backup as hub_backup
from . import config as hub_config
from . import gitops
from .qwen import Qwen
from .qwen import status as qwen_status
from .store import Store

MAX_LOG = 60
MAX_RUNS = 30
TRIGGERS = {"schedule": "Theo lịch", "manual": "Bấm tay", "cli": "Dòng lệnh", "mcp": "MCP", "watch": "Khi có thay đổi"}
WATCH_EVERY = 20    # seconds between checks for changed context or chat files while Qwen is on
WATCH_GAP = 300     # at least this many seconds between two backups started by those checks
LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / "local.hub.sync.plist"


def now_ms():
    return int(time.time() * 1000)


class Hub:
    def __init__(self, root=None, data_dir=None, config_file=None, claude_home=None, codex_home=None):
        self.claude_home = Path(claude_home).expanduser() if claude_home else Path.home() / ".claude"
        self.codex_home = Path(codex_home).expanduser() if codex_home else Path.home() / ".codex"
        self.backing_up = threading.Lock()
        self.qwen = Qwen()
        self.agent = {"on": False, "starting": False, "error": ""}
        self.agent_cache = (0, {})
        self.seen = None
        self.config_file = Path(config_file or hub_config.CONFIG_FILE)
        self.config = hub_config.load(self.config_file)
        self.root = Path(root).expanduser().resolve() if root else hub_config.projects_root(self.config)
        self.store = Store(data_dir or hub_config.DATA_DIR)
        self.lock = threading.RLock()
        self.syncing = set()
        self.pending = set()
        self.cache = {}

    # Projects

    def project_dirs(self):
        try:
            entries = [entry for entry in self.root.iterdir() if entry.is_dir()
                       and not entry.name.startswith(".") and entry.name not in self.config["exclude"]]
        except OSError:
            return []
        return sorted(entries, key=lambda entry: entry.name.casefold())

    def project_path(self, name):
        if not isinstance(name, str) or not name or name.startswith(".") or "/" in name or "\\" in name:
            raise ValueError("Tên dự án không hợp lệ.")
        path = self.root / name
        if not path.is_dir() or name in self.config["exclude"]:
            raise ValueError("Không tìm thấy dự án này trong thư mục gốc.")
        return path

    def describe(self, path, saved):
        name = path.name
        is_git = gitops.is_repo(path)
        conf = saved.get(name, {})
        with self.lock:
            project = {
                "name": name,
                "path": str(path),
                "git": is_git,
                "sync": conf.get("sync", True),
                "backup": conf.get("backup", True),
                "autoUpdate": conf.get("autoUpdate", True),
                "notes": conf.get("notes", ""),
                "refs": list(conf.get("refs", [])),
                "lastSync": conf.get("lastSync"),
                "syncing": is_git and (name in self.syncing or name in self.pending),
            }
            cached = self.cache.get(name)
        if is_git:
            if not cached or time.time() - cached[0] > 4:
                cached = (time.time(), gitops.info(path))
                with self.lock:
                    self.cache[name] = cached
            project.update(cached[1])
        return project

    def projects(self):
        saved = self.store.read()["projects"]
        return [self.describe(path, saved) for path in self.project_dirs()]

    def project(self, name):
        return self.describe(self.project_path(name), self.store.read()["projects"])

    def overview(self):
        state = self.store.read()
        self.config = hub_config.load(self.config_file)
        return {
            "root": str(self.root),
            "projects": [self.describe(path, state["projects"]) for path in self.project_dirs()],
            "sync": dict(self.config["sync"], lastRound=state["lastRound"]),
            "log": state["log"],
            "runs": state["runs"],
            "backup": self.backup_status(state),
            "agent": self.agent_status(),
        }

    def project_detail(self, name):
        return gitops.detail(self.project_path(name))

    def system(self):
        """Where things live, for the system page."""
        return {
            "configFile": str(self.config_file),
            "dataDir": str(self.store.dir),
            "root": str(self.root),
            "exclude": self.config["exclude"],
            "port": self.config["port"],
            "launchAgent": LAUNCH_AGENT.exists(),
        }

    def update_project(self, body):
        self.project_path(body.get("name"))
        changes = {}
        # sync: include the project in sync rounds. backup: include its context and chat history in backups.
        # autoUpdate: fast-forward it after fetching.
        for key in ("sync", "backup", "autoUpdate"):
            if key in body:
                if not isinstance(body[key], bool):
                    raise ValueError("Giá trị bật/tắt không hợp lệ.")
                changes[key] = body[key]
        if "notes" in body:
            if not isinstance(body["notes"], str) or len(body["notes"]) > 8000:
                raise ValueError("Ghi chú dài quá 8.000 ký tự.")
            changes["notes"] = body["notes"]
        if "refs" in body:
            refs = body["refs"]
            if not isinstance(refs, list) or len(refs) > 30 or not all(
                isinstance(ref, str) and 0 < len(ref) <= 500 for ref in refs
            ):
                raise ValueError("Danh sách tài liệu tham khảo không hợp lệ.")
            changes["refs"] = refs
        self.store.update(lambda state: state["projects"].setdefault(body["name"], {}).update(changes))

    def update_sync_settings(self, body):
        self.config = hub_config.save_sync(body.get("enabled"), body.get("minutes"), self.config_file)

    # Git sync

    def sync(self, name, force=False):
        """Fetch one project and fast-forward it when safe. Returns the outcome, or None for a non-Git folder."""
        path = self.project_path(name)
        if not gitops.is_repo(path):
            return None
        with self.lock:
            if name in self.syncing:
                return None
            self.syncing.add(name)
        auto = self.store.read()["projects"].get(name, {}).get("autoUpdate", True)
        try:
            result = gitops.fetch_and_update(path, auto, force)
        except Exception as error:  # A failed project must not stop the round.
            result = {"state": "error", "message": "Không đồng bộ được: " + str(error)[:200]}
        result["at"] = now_ms()

        def record(state):
            conf = state["projects"].setdefault(name, {})
            changed = result["message"] != (conf.get("lastSync") or {}).get("message")
            conf["lastSync"] = result
            if result["state"] == "updated" or (result["state"] != "current" and changed):
                state["log"].insert(0, {"at": result["at"], "project": name,
                                        "state": result["state"], "message": result["message"]})
                del state["log"][MAX_LOG:]

        self.store.update(record)
        with self.lock:
            self.syncing.discard(name)
            self.cache.pop(name, None)
        return result

    def sync_all(self, trigger="manual"):
        """One round over every project. Returns the run summary that is also written to the logs."""
        saved = self.store.read()["projects"]
        names = [path.name for path in self.project_dirs()
                 if gitops.is_repo(path) and saved.get(path.name, {}).get("sync", True)]
        started = time.time()
        # Queued projects count as syncing, so the interface keeps watching the whole round.
        with self.lock:
            self.pending.update(names)
        self.store.update(lambda state: state.update(lastRound=now_ms()))
        counts = {"updated": 0, "current": 0, "held": 0, "error": 0}
        for name in names:
            with self.lock:
                self.pending.discard(name)
            try:
                result = self.sync(name)
            except ValueError:
                continue
            if result:
                key = result["state"] if result["state"] in ("updated", "current", "error") else "held"
                counts[key] += 1
        run = {"at": now_ms(), "trigger": trigger, "ok": not counts["error"], "projects": len(names),
               "seconds": round(time.time() - started, 1), **counts}

        def record(state):
            state["runs"].insert(0, run)
            del state["runs"][MAX_RUNS:]

        self.store.update(record)
        self.store.append_run(
            f"{datetime.now():%Y-%m-%d %H:%M} {'OK' if run['ok'] else 'FAILED'} {trigger} "
            f"du_an={run['projects']} cap_nhat={run['updated']} giu_nguyen={run['held']} "
            f"loi={run['error']} {run['seconds']}s")
        return run

    def start_sync(self, name=None):
        """Sync in the background. One named project is a manual request, so it may update a dirty tree."""
        if name is not None:
            self.project_path(name)
            threading.Thread(target=self.sync, args=(name, True), daemon=True).start()
        else:
            threading.Thread(target=self.sync_all, daemon=True).start()

    def due(self):
        """True when the schedule is on and the last round, by any process, is old enough."""
        self.config = hub_config.load(self.config_file)
        settings = self.config["sync"]
        return settings["enabled"] and now_ms() - self.store.read()["lastRound"] >= settings["minutes"] * 60000

    def run_schedule(self):
        """Keep syncing and backing up on the configured intervals. Runs in the web server's background thread."""
        time.sleep(3)
        while True:
            if self.due():
                self.sync_all("schedule")
            if self.backup_due():
                self.backup("schedule")
            time.sleep(15)

    # Context and chat history backup

    def backup_repo(self):
        repo = self.config["backup"]["repo"]
        return (hub_config.REPO / Path(repo).expanduser()).resolve() if repo else self.store.dir / "context-backup"

    def backup_status(self, state=None):
        state = state or self.store.read()
        settings = self.config["backup"]
        return {
            "enabled": settings["enabled"],
            "hours": settings["hours"],
            "remote": settings["remote"],
            "repo": str(self.backup_repo()),
            "machine": hub_backup.machine_name(settings["machine"]),
            "running": self.backing_up.locked(),
            "lastBackup": state["lastBackup"],
            "runs": state["backups"],
            "projects": state["backupProjects"],
        }

    def update_backup_settings(self, body):
        self.config = hub_config.save_backup(body.get("enabled"), body.get("hours"), body.get("remote"),
                                             self.config_file)

    def backup(self, trigger="manual", dry_run=False, push=True):
        """Copy every project's context and chat history into the backup repo, commit and push.
        Returns the run summary, or None when another backup is running in this process."""
        if not self.backing_up.acquire(blocking=False):
            return None
        try:
            self.config = hub_config.load(self.config_file)
            settings = self.config["backup"]
            machine = hub_backup.machine_name(settings["machine"])
            repo = self.backup_repo()
            started = time.time()
            error, status, pushed, copied, deleted = "", "bỏ qua", False, 0, 0
            found = hub_backup.Collection()
            try:
                saved = self.store.read()["projects"]
                off = [name for name, conf in saved.items() if conf.get("backup") is False]
                dirs = [path for path in self.project_dirs() if path.name not in off]
                self.seen = hub_backup.fingerprint(dirs, self.claude_home, self.codex_home)
                found = hub_backup.collect(self.root, dirs, saved, self.claude_home, self.codex_home,
                                           [*self.config["exclude"], *off])
                found.files[hub_backup.SHARED] = hub_backup.shared_context(
                    found, dirs, repo / machine, machine).encode("utf-8")
                copied, deleted = hub_backup.write_tree(found, repo / machine, machine, dry_run)
                if not dry_run:
                    status, pushed = hub_backup.publish(repo, machine, settings["remote"], push)
            except (RuntimeError, OSError) as failure:
                error, status = str(failure)[:300], "lỗi"
            if found.skipped and not error:
                error = f"{len(found.skipped)} tệp ngữ cảnh có chuỗi giống bí mật nên không được chép."
            run = {"at": now_ms(), "trigger": trigger, "ok": not error, "projects": len(found.projects),
                   "files": len(found.files), "copied": copied, "deleted": deleted, "masked": found.masked,
                   "skipped": found.skipped[:20], "git": status, "pushed": pushed, "error": error,
                   "seconds": round(time.time() - started, 1)}
            if dry_run:
                return run

            def record(state):
                state["backups"].insert(0, run)
                del state["backups"][MAX_RUNS:]
                state["lastBackup"] = run["at"]
                state["backupProjects"] = found.projects

            self.store.update(record)
            self.store.append_run(
                f"{datetime.now():%Y-%m-%d %H:%M} {'OK' if run['ok'] else 'FAILED'} {trigger} may={machine} "
                f"tep={run['files']} chep={copied} xoa={deleted} che={run['masked']} bo_qua={len(found.skipped)} "
                f"git={status!r} {run['seconds']}s", self.store.backup_log)
            return run
        finally:
            self.backing_up.release()

    def backup_files(self):
        status = self.backup_status()
        target = self.backup_repo() / status["machine"]
        return {"folder": str(target), "shared": str(target / hub_backup.SHARED),
                "files": hub_backup.list_files(target)}

    def backup_file(self, rel):
        return hub_backup.read_file(self.backup_repo() / hub_backup.machine_name(self.config["backup"]["machine"]), rel)

    # Qwen: the local model, and backing up as soon as a project's context or chat history changes

    def agent_status(self):
        if time.time() - self.agent_cache[0] > 3:
            self.agent_cache = (time.time(), qwen_status(self.config["qwen"]["model"]))
        return {**self.agent_cache[1], **self.agent, "gapMinutes": WATCH_GAP // 60}

    def start_agent(self):
        if self.agent["on"] or self.agent["starting"]:
            return
        self.agent.update(starting=True, error="")

        def run():
            try:
                self.qwen.start(self.config["qwen"]["model"], self.store.dir / "ollama.log")
            except (ValueError, OSError) as failure:
                self.agent.update(starting=False, error=str(failure))
                return
            self.agent.update(on=True, starting=False)
            self.agent_cache = (0, {})
            self.watch()

        threading.Thread(target=run, daemon=True).start()

    def stop_agent(self):
        self.agent.update(on=False, starting=False, error="")
        self.qwen.stop(self.config["qwen"]["model"])
        self.agent_cache = (0, {})

    def changed(self):
        """True when a context file or a chat transcript changed since the last backup by this process."""
        saved = self.store.read()["projects"]
        dirs = [path for path in self.project_dirs() if saved.get(path.name, {}).get("backup", True)]
        return hub_backup.fingerprint(dirs, self.claude_home, self.codex_home) != self.seen

    def watch(self):
        """While Qwen is on, back up shortly after any project's context or chat history changes."""
        while self.agent["on"]:
            recent = now_ms() - self.store.read()["lastBackup"] < WATCH_GAP * 1000
            if self.changed() and not (recent and self.seen is not None):
                self.backup("watch")
            time.sleep(WATCH_EVERY)

    def start_backup(self):
        if self.backing_up.locked():
            raise ValueError("Đang có một lượt sao lưu chạy.")
        threading.Thread(target=self.backup, daemon=True).start()

    def backup_due(self):
        """True when backups are on and the last one, by any process, is old enough."""
        self.config = hub_config.load(self.config_file)
        settings = self.config["backup"]
        return settings["enabled"] and now_ms() - self.store.read()["lastBackup"] >= settings["hours"] * 3600000
