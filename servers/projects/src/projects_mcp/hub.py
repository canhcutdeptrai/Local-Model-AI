"""Hub: danh sách dự án, các lượt đồng bộ, ghi chú, tài liệu tham khảo và sao lưu ngữ cảnh của từng dự án."""
import shutil
import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import backup as hub_backup
from . import config as hub_config
from . import context as hub_context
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
        self.index = hub_context.Index(self.store.dir)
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
                "enabled": conf.get("enabled", conf.get("sync", True)),
                "autoPush": conf.get("autoPush", False),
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
        # enabled: the hub may fetch, pull and push the project at all. autoUpdate: pull (fast-forward) after
        # fetching. autoPush: push the branch's own commits. backup: include its context and chat history in backups.
        for key in ("enabled", "backup", "autoUpdate", "autoPush"):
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
        conf = self.store.read()["projects"].get(name, {})
        if not conf.get("enabled", conf.get("sync", True)):
            raise ValueError("Dự án này đang bị vô hiệu hóa nên hub không pull hay push. Hãy kích hoạt lại trước.")
        with self.lock:
            if name in self.syncing:
                return None
            self.syncing.add(name)
        try:
            result = gitops.fetch_and_update(path, conf.get("autoUpdate", True), force, conf.get("autoPush", False))
        except Exception as error:  # A failed project must not stop the round.
            result = {"state": "error", "message": "Không đồng bộ được: " + str(error)[:200]}
        result["at"] = now_ms()

        def record(state):
            conf = state["projects"].setdefault(name, {})
            changed = result["message"] != (conf.get("lastSync") or {}).get("message")
            conf["lastSync"] = result
            if result["state"] in ("updated", "pushed") or (result["state"] != "current" and changed):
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
                 if gitops.is_repo(path)
                 and saved.get(path.name, {}).get("enabled", saved.get(path.name, {}).get("sync", True))]
        started = time.time()
        # Queued projects count as syncing, so the interface keeps watching the whole round.
        with self.lock:
            self.pending.update(names)
        self.store.update(lambda state: state.update(lastRound=now_ms()))
        counts = {"updated": 0, "pushed": 0, "current": 0, "held": 0, "error": 0}
        for name in names:
            with self.lock:
                self.pending.discard(name)
            try:
                result = self.sync(name)
            except ValueError:
                continue
            if result:
                key = result["state"] if result["state"] in ("updated", "pushed", "current", "error") else "held"
                counts[key] += 1
        run = {"at": now_ms(), "trigger": trigger, "ok": not counts["error"], "projects": len(names),
               "seconds": round(time.time() - started, 1), **counts}

        def record(state):
            state["runs"].insert(0, run)
            del state["runs"][MAX_RUNS:]

        self.store.update(record)
        self.store.append_run(
            f"{datetime.now():%Y-%m-%d %H:%M} {'OK' if run['ok'] else 'FAILED'} {trigger} "
            f"du_an={run['projects']} cap_nhat={run['updated']} day={run['pushed']} giu_nguyen={run['held']} "
            f"loi={run['error']} {run['seconds']}s")
        return run

    def start_sync(self, name=None):
        """Sync in the background. One named project is a manual request, so it may update a dirty tree."""
        if name is not None:
            if not self.project(name)["enabled"]:
                raise ValueError("Dự án này đang bị vô hiệu hóa nên hub không pull hay push.")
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
            try:
                self.reindex()
            except (OSError, sqlite3.Error):
                pass  # The index is rebuilt from the backup on the next run; a failure here must not fail the backup.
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

    # Context index: full text stays in SQLite on this machine, agents get only the matching parts

    def backup_target(self):
        return self.backup_repo() / hub_backup.machine_name(self.config["backup"]["machine"])

    def reindex(self, rebuild=False):
        """Make the index mirror the backed-up Markdown files. Returns {indexed, removed}."""
        target = self.backup_target()
        if rebuild:  # Command output and text that agents added cannot be rebuilt, so they stay.
            self.index.purge(kinds=hub_context.SYNCED)
        files = [(entry["project"], entry["path"], entry["kind"], entry["title"], target / entry["path"])
                 for entry in hub_backup.list_files(target) if entry["kind"] != "shared"]  # index.md and shared-context.md only list the other files
        indexed, removed = self.index.sync(files)
        return {"indexed": indexed, "removed": removed}

    def search(self, queries, project=None, limit=5, count=True):
        if isinstance(queries, str):
            queries = [queries]
        if not isinstance(queries, list) or not any(isinstance(query, str) and query.strip() for query in queries):
            raise ValueError("Cần ít nhất một câu tìm kiếm.")
        if project:
            self.known_project(project)
        return self.index.search(queries, project or None, max(1, min(limit if isinstance(limit, int) else 5, 20)), count)

    def known_project(self, name):
        """A project on disk, or one that only lives on in the backup and the index."""
        try:
            self.project_path(name)
        except ValueError:
            if not any(row["project"] == name for row in self.index.stats()["projects"]):
                raise

    def context_stats(self):
        stats = self.index.stats()
        stats["recent"] = [source for source in self.index.sources() if source["kind"] not in hub_context.SYNCED][:20]
        return stats

    def index_text(self, project, label, text=None, path=None):
        """Index text an agent wants to keep out of its context: given directly, or read from a file in the project."""
        folder = self.project_path(project)
        label = " ".join(str(label or "").split())[:120]
        if not label:
            raise ValueError("Cần đặt nhãn cho nội dung.")
        if path:
            file = (folder / str(path)).resolve()
            if folder.resolve() not in file.parents or not file.is_file():
                raise ValueError("Chỉ lập chỉ mục được tệp nằm trong thư mục của dự án.")
            if file.stat().st_size > hub_backup.MAX_PREVIEW:
                raise ValueError("Tệp lớn hơn 2 MB.")
            text = file.read_text(encoding="utf-8", errors="replace")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Cần text hoặc path.")
        text, masked = hub_backup.mask_secrets(text)
        return {"label": "manual/" + label, "bytes": hub_context.size(text), "masked": masked,
                "chunks": self.index.index_text(project, "manual/" + label, text, "manual", label)}

    def purge_index(self, project=None, label=None):
        if not project and label:
            raise ValueError("Cần tên dự án khi xóa một nguồn.")
        return {"removed": self.index.purge(project or None, label or None)}

    def execute(self, project, language, code, intent="", timeout=120):
        """Run a command for an agent inside a project folder and return only a bounded part of what it prints.
        Offered over MCP only: the agent already has a shell there, the web page does not."""
        path = self.project_path(project)
        if not self.project(project)["enabled"]:
            raise ValueError("Dự án này đang bị vô hiệu hóa nên hub không chạy lệnh trong đó.")
        return self.index.run(path, language, code, intent if isinstance(intent, str) else "", timeout, project)

    def resume(self, name):
        """A state block of at most STATE_BUDGET bytes that tells an agent where a project stands."""
        try:
            project = self.project(name)
        except ValueError:
            self.known_project(name)
            project = None
        lines = [f"# {name}"]
        if project is None:
            lines.append("Thư mục dự án không còn trên máy; chỉ còn bản sao lưu.")
        elif project["git"] and not project.get("gitError"):
            changes = project["dirty"] + project["untracked"]
            lines.append(f"Git: nhánh {project['branch'] or 'không rõ'}, đi trước {project['ahead']}, chậm {project['behind']}, "
                         f"{changes} thay đổi chưa commit. Commit: {project['head']} {project['subject']}")
            if not project["enabled"]:
                lines.append("Dự án đang bị vô hiệu hóa: hub không pull, không push.")
            if project["lastSync"]:
                lines.append("Đồng bộ gần nhất: " + project["lastSync"]["message"])
        if project and project["notes"].strip():
            lines += ["## Ghi chú", hub_context.clip(project["notes"].strip(), 500)]
        if project and project["refs"]:
            lines += ["## Tài liệu tham khảo", *("- " + ref for ref in project["refs"][:5])]
        sources = self.index.sources(name)
        chats = sorted((source for source in sources if source["kind"] == "chat"), key=lambda row: row["label"], reverse=True)
        if chats:
            lines.append(f"## Phiên chat gần đây ({len(chats)} phiên)")
            lines += [f"- {row['label'].rsplit('/', 1)[-1][:10]} {hub_context.clip(row['title'], 90)}" for row in chats[:6]]
        context = [source["label"].split("/", 2)[-1] for source in sources if source["kind"] == "context"]
        if context:
            lines.append("## Tệp ngữ cảnh đã lập chỉ mục\n" + ", ".join(sorted(context)[:12]))
        lines.append(f'Tìm chi tiết: ctx_search(queries=[...], project="{name}").')
        return hub_context.clip("\n".join(lines), hub_context.STATE_BUDGET)

    def doctor(self):
        """Checks on what the hub depends on: [{name, state: pass|warn|fail, detail, fix}]."""
        checks = []

        def check(name, state, detail, fix=""):
            checks.append({"name": name, "state": state, "detail": detail, "fix": "" if state == "pass" else fix})

        version = ".".join(str(part) for part in sys.version_info[:3])
        check("Python", "pass" if sys.version_info >= (3, 9) else "fail", version, "Cần Python 3.9 trở lên.")
        git = shutil.which("git")
        check("Git", "pass" if git else "fail", git or "không tìm thấy", "Cài Git bằng lệnh xcode-select --install.")
        try:
            with sqlite3.connect(":memory:") as db:
                db.execute("CREATE VIRTUAL TABLE probe USING fts5(text, tokenize='trigram')")
            check("SQLite FTS5", "pass", "SQLite " + sqlite3.sqlite_version + ", có trigram")
        except sqlite3.Error as failure:
            check("SQLite FTS5", "fail", str(failure), "Bản Python này thiếu FTS5 hoặc trigram (cần SQLite 3.34 trở lên).")
        check("Thư mục gốc", "pass" if self.root.is_dir() else "fail", str(self.root), "Sửa root trong config/hub.json.")
        try:
            probe = self.store.dir / ".doctor"
            probe.write_text("")
            probe.unlink()
            check("Thư mục dữ liệu", "pass", str(self.store.dir))
        except OSError as failure:
            check("Thư mục dữ liệu", "fail", str(failure), "Hub cần quyền ghi vào thư mục dữ liệu.")
        try:
            stats = self.index.stats()
            check("Chỉ mục ngữ cảnh", "pass" if stats["sources"] else "warn",
                  f"{stats['sources']} nguồn, {stats['chunks']} đoạn", "Chạy một lượt sao lưu để lập chỉ mục.")
        except sqlite3.Error as failure:
            check("Chỉ mục ngữ cảnh", "fail", str(failure), "Xóa data/context.db rồi lập lại chỉ mục.")
        state, settings = self.store.read(), self.config["backup"]
        last = state["backups"][0] if state["backups"] else None
        check("Lượt sao lưu gần nhất", "warn" if not last else "pass" if last["ok"] else "fail",
              "chưa có" if not last else last["error"] or f"{last['files']} tệp, git {last['git']}",
              "Chạy sao lưu ở trang Sao lưu." if not last else "Xem lỗi ở trang Sao lưu.")
        check("Remote sao lưu", "pass" if settings["remote"] else "warn", settings["remote"] or "chưa đặt",
              "Bản sao lưu chỉ nằm trên máy. Đặt địa chỉ repo GitHub riêng tư ở trang Sao lưu.")
        agent = self.agent_status()
        check("Ollama", "pass" if agent.get("installed") else "warn",
              "đã cài" if agent.get("installed") else "chưa cài", "Chỉ cần khi dùng nút Khởi chạy Qwen.")
        check("Tác vụ nền launchd", "pass" if LAUNCH_AGENT.exists() else "warn",
              "đã cài" if LAUNCH_AGENT.exists() else "chưa cài",
              "Không bắt buộc. Hub vẫn chạy theo lịch khi trang web đang mở. Cài bằng scripts/register-sync-task.sh --register.")
        return checks
