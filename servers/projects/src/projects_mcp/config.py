"""Cấu hình của hub, đọc từ config/hub.json. Tệp này không chứa bí mật và được theo dõi bằng Git."""
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
CONFIG_FILE = REPO / "config" / "hub.json"
DATA_DIR = REPO / "data"
SYNC_MINUTES = (5, 15, 30, 60)
BACKUP_HOURS = (1, 3, 6, 12, 24)
# A Git remote without credentials in it: https://host/owner/repo(.git) or git@host:owner/repo(.git).
REMOTE = re.compile(r"(https://[A-Za-z0-9.-]+/[A-Za-z0-9._/-]+|git@[A-Za-z0-9.-]+:[A-Za-z0-9._/-]+)")


def load(path=CONFIG_FILE):
    """Return the config with defaults filled in. A missing or broken file gives the defaults."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError
    except (OSError, ValueError):
        raw = {}
    sync = raw.get("sync") if isinstance(raw.get("sync"), dict) else {}
    exclude = raw.get("exclude") if isinstance(raw.get("exclude"), list) else []
    backup = raw.get("backup") if isinstance(raw.get("backup"), dict) else {}
    qwen = raw.get("qwen") if isinstance(raw.get("qwen"), dict) else {}
    text = {key: backup[key] if isinstance(backup.get(key), str) else "" for key in ("remote", "repo", "machine")}
    return {
        "root": raw["root"] if isinstance(raw.get("root"), str) and raw["root"] else "..",
        "port": raw["port"] if isinstance(raw.get("port"), int) else 8766,
        "exclude": [name for name in exclude if isinstance(name, str)],
        "sync": {
            "enabled": sync.get("enabled") is not False,
            "minutes": sync.get("minutes") if sync.get("minutes") in SYNC_MINUTES else 15,
        },
        # remote: where the backup is pushed, empty to keep it on this machine. repo: the local backup repo,
        # empty for <data>/context-backup. machine: this machine's folder in the repo, empty for the host name.
        "qwen": {"model": qwen["model"] if isinstance(qwen.get("model"), str) and qwen["model"] else "qwen2.5:7b"},
        "backup": {
            "enabled": backup.get("enabled") is not False,
            "hours": backup.get("hours") if backup.get("hours") in BACKUP_HOURS else 3,
            **text,
        },
    }


def projects_root(config):
    """The folder whose subfolders are projects. A relative path starts at the hub's own folder."""
    return (REPO / Path(config["root"]).expanduser()).resolve()


def write(config, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return config


def save_sync(enabled, minutes, path=CONFIG_FILE):
    if not isinstance(enabled, bool) or minutes not in SYNC_MINUTES:
        raise ValueError("Cài đặt đồng bộ không hợp lệ.")
    config = load(path)
    config["sync"] = {"enabled": enabled, "minutes": minutes}
    return write(config, path)


def save_backup(enabled, hours, remote, path=CONFIG_FILE):
    if not isinstance(enabled, bool) or hours not in BACKUP_HOURS or not isinstance(remote, str):
        raise ValueError("Cài đặt sao lưu không hợp lệ.")
    remote = remote.strip()
    if remote and not REMOTE.fullmatch(remote):
        raise ValueError("Địa chỉ repo phải có dạng https://github.com/<tài khoản>/<repo>.git hoặc "
                         "git@github.com:<tài khoản>/<repo>.git, và không kèm mật khẩu hay token.")
    config = load(path)
    config["backup"].update(enabled=enabled, hours=hours, remote=remote)
    return write(config, path)
