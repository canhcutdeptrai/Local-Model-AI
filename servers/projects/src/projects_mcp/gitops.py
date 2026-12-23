"""Thao tác Git của hub. Chỉ có `git fetch` và `git merge --ff-only` thay đổi dự án,
nên hub không bao giờ ghi đè thay đổi trên máy."""
import os
import re
import subprocess


def git(path, *args, timeout=20):
    """Run git without ever waiting for a password prompt."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
    try:
        result = subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
            stdin=subprocess.DEVNULL,
        )
        return result.returncode, result.stdout.strip("\n"), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", "Hết thời gian chờ Git."
    except OSError as error:
        return 127, "", str(error)


def hide_credentials(text):
    return re.sub(r"//[^@/\s]+@", "//", text)


def short_error(text):
    lines = [line.strip() for line in hide_credentials(text).splitlines() if line.strip()]
    if not lines:
        return "Git không trả về thông tin lỗi."
    # The first line usually names the cause and the last one the failure.
    return " · ".join(dict.fromkeys([lines[0], lines[-1]]))[:240]


def is_repo(path):
    return (path / ".git").exists()


def info(path):
    """Branch, head commit and distance from the upstream branch, as of the last fetch."""
    result = {"branch": "", "head": "", "subject": "", "committedAt": 0, "remote": "",
              "upstream": False, "ahead": 0, "behind": 0, "dirty": 0, "untracked": 0}
    code, out, error = git(path, "status", "--porcelain=v2", "--branch")
    if code:
        result["gitError"] = short_error(error)
        code, out, _ = git(path, "rev-parse", "--abbrev-ref", "HEAD")
        result["branch"] = "" if code else out
        return result
    for line in out.splitlines():
        if line.startswith("# branch.head "):
            result["branch"] = line[14:]
        elif line.startswith("# branch.oid "):
            result["head"] = line[13:20]
        elif line.startswith("# branch.upstream "):
            result["upstream"] = True
        elif line.startswith("# branch.ab "):
            ahead, behind = line.split()[2:4]
            result["ahead"], result["behind"] = int(ahead), -int(behind)
        elif line.startswith("? "):
            result["untracked"] += 1
        elif line[:1] in ("1", "2", "u"):
            result["dirty"] += 1
    code, out, _ = git(path, "log", "-1", "--format=%s%x1f%ct")
    if not code and "\x1f" in out:
        subject, stamp = out.rsplit("\x1f", 1)
        result["subject"] = subject[:140]
        result["committedAt"] = int(stamp) * 1000 if stamp.isdigit() else 0
    code, out, _ = git(path, "remote", "get-url", "origin")
    if not code:
        result["remote"] = hide_credentials(out)
    return result


def commits(path, *revision):
    code, out, _ = git(path, "log", "-15", "--format=%h%x1f%s%x1f%an%x1f%ct", *revision)
    rows = []
    for line in out.splitlines() if not code else []:
        parts = line.split("\x1f")
        if len(parts) == 4:
            rows.append({"hash": parts[0], "subject": parts[1][:200], "author": parts[2],
                         "at": int(parts[3]) * 1000 if parts[3].isdigit() else 0})
    return rows


def detail(path):
    """Recent commits, commits waiting on the remote, and uncommitted files."""
    result = {"commits": [], "incoming": [], "changes": [], "changesTotal": 0}
    if not is_repo(path):
        return result
    result["commits"] = commits(path)
    result["incoming"] = commits(path, "HEAD..@{u}")
    code, out, _ = git(path, "status", "--porcelain")
    if not code:
        lines = [line for line in out.splitlines() if len(line) > 3]
        result["changesTotal"] = len(lines)
        result["changes"] = [{"code": line[:2].strip(), "path": line[3:]} for line in lines[:60]]
    return result


def push_ahead(path, current):
    """Push the branch's own commits to the branch it tracks. Never forces, never commits."""
    _, remote, _ = git(path, "config", f"branch.{current['branch']}.remote")
    _, ref, _ = git(path, "config", f"branch.{current['branch']}.merge")
    if not remote or not ref:
        return {"state": "skipped", "message": "Không rõ nhánh trên remote để đẩy lên."}
    code, _, error = git(path, "push", remote, f"HEAD:{ref}", timeout=120)
    if code:
        return {"state": "error", "message": "Không đẩy được lên remote: " + short_error(error)}
    return {"state": "pushed", "message": f"Đã đẩy {current['ahead']} commit lên remote.", "count": current["ahead"]}


def fetch_and_update(path, auto, force, push=False):
    """Fetch, fast-forward when that is safe, and push the branch's own commits when push is on.
    Returns {state, message}."""
    code, _, error = git(path, "fetch", timeout=120)
    if code:
        return {"state": "error", "message": "Không tải được từ remote: " + short_error(error)}
    current = info(path)
    if current.get("gitError"):
        return {"state": "error", "message": "Git không đọc được trạng thái dự án: " + current["gitError"]}
    if not current["upstream"]:
        return {"state": "skipped", "message": "Nhánh hiện tại chưa theo dõi nhánh nào trên remote."}
    behind, ahead = current["behind"], current["ahead"]
    if not behind and ahead and push:
        return push_ahead(path, current)
    if not behind:
        return {"state": "current", "message": "Đã ở phiên bản mới nhất."}
    if ahead:
        return {"state": "diverged", "message":
                f"Nhánh có {ahead} commit riêng và chậm {behind} commit so với remote. Cần gộp thủ công."}
    if not auto and not force:
        return {"state": "behind", "message": f"Có {behind} commit mới. Tự động pull đang tắt cho dự án này."}
    if current["dirty"] and not force:
        return {"state": "skipped", "message":
                f"Có {behind} commit mới nhưng còn {current['dirty']} tệp sửa dở. "
                "Hãy commit trước, hoặc bấm Đồng bộ để thử cập nhật."}
    code, _, error = git(path, "merge", "--ff-only", "@{u}", timeout=120)
    if code and "would be overwritten" in error:
        return {"state": "skipped", "message":
                f"Có {behind} commit mới nhưng thay đổi trên máy trùng với tệp được cập nhật. "
                "Hãy commit hoặc cất thay đổi rồi đồng bộ lại."}
    if code:
        return {"state": "error", "message": "Git từ chối cập nhật: " + short_error(error)}
    _, head, _ = git(path, "rev-parse", "--short=7", "HEAD")
    return {"state": "updated", "message": f"Đã cập nhật {behind} commit ({current['head']} → {head}).",
            "from": current["head"], "to": head, "count": behind}
