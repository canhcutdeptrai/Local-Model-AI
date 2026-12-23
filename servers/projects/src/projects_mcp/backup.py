"""Sao lưu ngữ cảnh và lịch sử chat của từng dự án vào một repo Git riêng, rồi commit và đẩy lên remote.

Sao chép một chiều: Claude Code, Codex và thư mục dự án là nguồn. Với mỗi dự án trong thư mục gốc, hub lấy:
  <dự án>/CLAUDE.md, AGENTS.md, GEMINI.md                    -> <máy>/<dự án>/context/
  ~/.claude/projects/<dự án>/memory/**/*.md                  -> <máy>/<dự án>/context/memory/
  ghi chú và tài liệu tham khảo lưu trong hub                -> <máy>/<dự án>/context/hub-notes.md
  ~/.claude/projects/<dự án>/*.jsonl (phiên Claude Code)     -> <máy>/<dự án>/chats/claude/<ngày>-<mã>.md
  ~/.codex/sessions/**/*.jsonl (phiên Codex)                 -> <máy>/<dự án>/chats/codex/<ngày>-<mã>.md
  ~/.claude/CLAUDE.md, ~/.codex/AGENTS.md                    -> <máy>/_global/

Phiên chat được chép dưới dạng Markdown chỉ gồm lời người dùng và lời trợ lý. Kết quả công cụ và phần suy nghĩ
không được chép, vì chúng rất lớn và hay chứa nội dung tệp. Chuỗi khớp mẫu bí mật trong phiên chat được che đi;
tệp ngữ cảnh khớp mẫu bí mật thì không được chép và lượt sao lưu báo lỗi. Tệp bị xóa ở nguồn cũng bị xóa ở bản
sao lưu (lịch sử Git vẫn giữ).
"""
import json
import os
import re
import socket
import subprocess
from datetime import datetime
from pathlib import Path

CONTEXT_FILES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md")
INDEX = "index.md"
SHARED = "shared-context.md"
MAX_PREVIEW = 2 * 1024 * 1024
BRANCH = "main"
MASK = "[đã che]"
IDENTITY = ("-c", "user.name=Local Hub", "-c", "user.email=local-hub@localhost", "-c", "commit.gpgsign=false")

SECRET_PATTERNS = [
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{8,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(?:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"]?[^\s'\"*]{8,}"),
]
# Text the tools add around what the user typed. It is not part of the conversation.
INJECTED_BLOCK = re.compile(r"<(system-reminder|ide_opened_file|ide_selection|task-notification|local-command-stdout|"
                            r"local-command-caveat|command-name|command-message|command-args)>.*?</\1>", re.S)
INJECTED_START = re.compile(r"\s*(<[a-zA-Z_-]+>|# AGENTS\.md instructions for )")
ROLES = {"user": "Người dùng", "assistant": "Trợ lý"}


def find_secrets(text):
    return [pattern.pattern for pattern in SECRET_PATTERNS if pattern.search(text)]


def mask_secrets(text):
    """Return the text with every secret-looking string replaced, and how many were replaced."""
    count = 0
    for pattern in SECRET_PATTERNS:
        text, found = pattern.subn(MASK, text)
        count += found
    return text, count


def machine_name(configured=""):
    name = configured or socket.gethostname().split(".")[0]
    return re.sub(r"[^A-Za-z0-9._-]", "-", name).strip("-.").lower() or "may"


def claude_folder(path):
    """The folder name Claude Code uses under ~/.claude/projects for a working directory."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def read_jsonl(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    yield record
    except OSError:
        return


def parse_time(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def spoken(text, role):
    """What a person or the assistant actually said, without the text the tools add around it."""
    text = INJECTED_BLOCK.sub("", text).strip()
    return "" if role == "user" and INJECTED_START.match(text) else text


def add_turn(session, role, at, text, tools=()):
    turns = session["turns"]
    if turns and turns[-1]["role"] == role == "assistant":
        turns[-1]["text"] = "\n\n".join(part for part in (turns[-1]["text"], text) if part)
        turns[-1]["tools"] += [tool for tool in tools if tool not in turns[-1]["tools"]]
    elif text or tools:
        turns.append({"role": role, "at": at, "text": text, "tools": list(tools)})


def claude_session(path):
    """One Claude Code transcript as {id, tool, cwd, started, title, turns}."""
    session = {"id": Path(path).stem, "tool": "Claude Code", "cwd": "", "started": None, "title": "", "turns": []}
    for record in read_jsonl(path):
        kind = record.get("type")
        if kind == "ai-title" and isinstance(record.get("aiTitle"), str):
            session["title"] = record["aiTitle"]
        if kind not in ROLES or record.get("isSidechain") or record.get("isMeta"):
            continue
        session["cwd"] = session["cwd"] or record.get("cwd") or ""
        at = parse_time(record.get("timestamp"))
        session["started"] = session["started"] or at
        content = (record.get("message") or {}).get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
        blocks = [block for block in blocks if isinstance(block, dict)]
        texts = [spoken(block.get("text") or "", kind) for block in blocks if block.get("type") == "text"]
        tools = [block.get("name") or "" for block in blocks if block.get("type") == "tool_use"]
        add_turn(session, kind, at, "\n\n".join(text for text in texts if text), [tool for tool in tools if tool])
    return session


def codex_session(path):
    """One Codex rollout as {id, tool, cwd, started, title, turns}."""
    session = {"id": Path(path).stem[-36:], "tool": "Codex", "cwd": "", "started": None, "title": "", "turns": []}
    for record in read_jsonl(path):
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        at = parse_time(record.get("timestamp"))
        if record.get("type") == "session_meta":
            session["id"] = payload.get("id") or session["id"]
            session["cwd"] = payload.get("cwd") or ""
            session["started"] = parse_time(payload.get("timestamp")) or at
        if record.get("type") != "response_item":
            continue
        if payload.get("type") in ("function_call", "custom_tool_call") and payload.get("name"):
            add_turn(session, "assistant", at, "", [payload["name"]])
        if payload.get("type") != "message" or payload.get("role") not in ROLES:
            continue
        role = payload["role"]
        parts = [spoken(item.get("text") or "", role) for item in payload.get("content") or []
                 if isinstance(item, dict) and isinstance(item.get("text"), str)]
        add_turn(session, role, at, "\n\n".join(part for part in parts if part))
    return session


def render(session):
    """The session as Markdown."""
    first = next((turn["text"] for turn in session["turns"] if turn["role"] == "user" and turn["text"]), "")
    title = session["title"] or " ".join(first.split())[:80] or "Phiên chat"
    started = session["started"]
    lines = [f"# {title}", "", f"- Công cụ: {session['tool']}", f"- Phiên: {session['id']}",
             f"- Bắt đầu: {started:%Y-%m-%d %H:%M}" if started else "- Bắt đầu: không rõ",
             f"- Thư mục: {session['cwd']}", ""]
    for turn in session["turns"]:
        stamp = f" · {turn['at']:%Y-%m-%d %H:%M}" if turn["at"] else ""
        lines += [f"## {ROLES[turn['role']]}{stamp}", ""]
        if turn["text"]:
            lines += [turn["text"], ""]
        if turn["tools"]:
            lines += ["_Công cụ đã dùng: " + ", ".join(turn["tools"]) + "_", ""]
    return "\n".join(lines)


def owner(cwd, root, exclude=()):
    """The project folder a working directory belongs to, or None when it is outside the projects root."""
    if not cwd:
        return None
    for start in {str(root), os.path.realpath(root)}:
        for candidate in {str(cwd), os.path.realpath(cwd)}:
            try:
                parts = Path(candidate).relative_to(start).parts
            except ValueError:
                continue
            if parts and not parts[0].startswith(".") and parts[0] not in exclude:
                return parts[0]
    return None


class Collection:
    """Everything one backup run would write: target-relative path -> bytes."""

    def __init__(self):
        self.files = {}
        self.skipped = []
        self.masked = 0
        self.projects = {}
        self.chats = {}

    def count(self, project, kind):
        self.projects.setdefault(project, {"context": 0, "chats": 0})[kind] += 1

    def add_context(self, project, rel, source):
        """Copy a context file byte for byte. A file that looks like it holds a secret is left out."""
        try:
            data = Path(source).read_bytes()
        except OSError:
            return
        if find_secrets(data.decode("utf-8", errors="replace")):
            self.skipped.append(rel)
            return
        self.files[rel] = data
        if project:
            self.count(project, "context")

    def add_chat(self, project, session):
        if not any(turn["role"] == "user" and turn["text"] for turn in session["turns"]):
            return
        text, masked = mask_secrets(render(session))
        day = f"{session['started']:%Y-%m-%d}" if session["started"] else "khong-ro-ngay"
        folder = "claude" if session["tool"] == "Claude Code" else "codex"
        rel = f"{project}/chats/{folder}/{day}-{session['id'][:8]}.md"
        if rel in self.files:  # Codex ids are time-ordered, so two sessions can share their first characters.
            rel = f"{project}/chats/{folder}/{day}-{session['id']}.md"
        self.files[rel] = text.encode("utf-8")
        self.chats.setdefault(project, []).append((rel, text.split("\n", 1)[0].lstrip("# ")))
        self.masked += masked
        self.count(project, "chats")


def collect(root, project_dirs, saved, claude_home, codex_home, exclude=()):
    """Gather context and chat history for every project under root."""
    found = Collection()
    names = {claude_folder(path): path.name for path in project_dirs}
    for path in project_dirs:
        for name in CONTEXT_FILES:
            if (path / name).is_file():
                found.add_context(path.name, f"{path.name}/context/{name}", path / name)
        conf = saved.get(path.name, {})
        notes, refs = (conf.get("notes") or "").strip(), conf.get("refs") or []
        if notes or refs:
            text = f"# Ghi chú của hub cho {path.name}\n\n{notes}\n"
            if refs:
                text += "\n## Tài liệu tham khảo\n\n" + "\n".join(f"- {ref}" for ref in refs) + "\n"
            found.files[f"{path.name}/context/hub-notes.md"] = mask_secrets(text)[0].encode("utf-8")
            found.count(path.name, "context")

    claude_projects = Path(claude_home) / "projects"
    for folder in sorted(claude_projects.iterdir()) if claude_projects.is_dir() else []:
        if not folder.is_dir():
            continue
        # A session belongs to the project its working directory is in. The folder's own project is only a
        # fallback for transcripts that do not record one, and decides where the folder's memory notes go.
        project = names.get(folder.name)
        for transcript in sorted(folder.glob("*.jsonl")):
            session = claude_session(transcript)
            home = owner(session["cwd"], root, exclude) if session["cwd"] else project
            project = project or home
            if home:
                found.add_chat(home, session)
        memory = folder / "memory"
        if project and memory.is_dir():
            for note in sorted(memory.rglob("*.md")):
                if note.is_file():
                    found.add_context(project, f"{project}/context/memory/{note.relative_to(memory).as_posix()}", note)

    codex_sessions = Path(codex_home) / "sessions"
    for rollout in sorted(codex_sessions.rglob("*.jsonl")) if codex_sessions.is_dir() else []:
        session = codex_session(rollout)
        project = owner(session["cwd"], root, exclude)
        if project:
            found.add_chat(project, session)

    for rel, source in (("_global/CLAUDE.md", Path(claude_home) / "CLAUDE.md"),
                        ("_global/AGENTS.md", Path(codex_home) / "AGENTS.md")):
        if source.is_file():
            found.add_context(None, rel, source)
    return found


def fingerprint(project_dirs, claude_home, codex_home):
    """A value that changes whenever a context file or a chat transcript is added, removed or written to."""
    sources = [path / name for path in project_dirs for name in CONTEXT_FILES]
    sources += Path(claude_home, "projects").glob("*/*.jsonl")
    sources += Path(claude_home, "projects").glob("*/memory/**/*.md")
    sources += Path(codex_home, "sessions").rglob("*.jsonl")
    marks = []
    for source in sources:
        try:
            stat = source.stat()
        except OSError:
            continue
        marks.append((str(source), stat.st_mtime_ns, stat.st_size))
    return hash(tuple(sorted(marks)))


def shared_context(found, project_dirs, target, machine):
    """One file an agent in any project can read to find the other projects' folders, context and chat history."""
    target, paths = Path(target), {path.name: path for path in project_dirs}
    lines = [f"# Ngữ cảnh dùng chung của các dự án ({machine})", "",
             "Tệp này do Local Hub tạo lại sau mỗi lượt sao lưu. Dùng nó để tìm dữ liệu của dự án khác trên máy này:",
             "thư mục mã nguồn, tệp ngữ cảnh, memory và lịch sử chat với AI.", "",
             "Quy tắc khi dùng: chỉ đọc. Không sửa tệp trong thư mục của dự án khác trừ khi người dùng yêu cầu rõ.",
             "Các tệp trong thư mục sao lưu là bản sao, lượt sao lưu sau sẽ ghi đè.", ""]
    for name in sorted(set(paths) | set(found.projects), key=str.casefold):
        lines += [f"## {name}", ""]
        lines.append(f"- Thư mục dự án: `{paths[name]}`" if name in paths else "- Thư mục dự án: không còn trên máy")
        context = sorted(rel for rel in found.files if rel.startswith(f"{name}/context/"))
        originals = [paths[name] / file for file in CONTEXT_FILES if name in paths and (paths[name] / file).is_file()]
        if originals:
            lines.append("- Tệp ngữ cảnh gốc: " + ", ".join(f"`{path}`" for path in originals))
        extra = [rel for rel in context if rel.rsplit("/", 1)[-1] not in CONTEXT_FILES]
        if extra:
            lines.append("- Memory và ghi chú: " + ", ".join(f"`{target / rel}`" for rel in extra))
        chats = sorted(found.chats.get(name, []), reverse=True)
        if chats:
            lines.append(f"- Lịch sử chat ({len(chats)} phiên) trong `{target / name / 'chats'}`:")
            lines += [f"  - `{rel.split('/', 1)[1]}`: {title}" for rel, title in chats[:15]]
        if not (originals or extra or chats):
            lines.append("- Chưa có tệp ngữ cảnh hay lịch sử chat.")
        lines.append("")
    return "\n".join(lines)


def list_files(target):
    """Every backed-up Markdown file under the machine's folder, newest first."""
    target, files = Path(target), []
    for path in target.rglob("*.md") if target.is_dir() else []:
        rel = path.relative_to(target).as_posix()
        parts = rel.split("/")
        kind = "chat" if len(parts) > 2 and parts[1] == "chats" else "context" if len(parts) > 2 else "shared"
        project = parts[0] if len(parts) > 2 and parts[0] != "_global" else ""
        title = ""
        if kind == "chat":
            with open(path, encoding="utf-8", errors="replace") as handle:
                title = handle.readline().lstrip("# ").strip()
        stat = path.stat()
        files.append({"path": rel, "project": project, "kind": "global" if parts[0] == "_global" else kind,
                      "title": title, "size": stat.st_size, "modified": int(stat.st_mtime * 1000)})
    return sorted(files, key=lambda entry: entry["path"], reverse=True)


def read_file(target, rel):
    """The text of one backed-up file. The path must stay inside the machine's folder."""
    target = Path(target).resolve()
    if not isinstance(rel, str) or not rel.endswith(".md"):
        raise ValueError("Chỉ xem được tệp Markdown trong bản sao lưu.")
    path = (target / rel).resolve()
    if target not in path.parents or not path.is_file():
        raise ValueError("Không tìm thấy tệp này trong bản sao lưu.")
    if path.stat().st_size > MAX_PREVIEW:
        raise ValueError("Tệp lớn hơn 2 MB nên không xem trước được. Hãy mở tệp trong trình soạn thảo.")
    return {"path": rel, "file": str(path), "text": path.read_text(encoding="utf-8", errors="replace")}


def index(found, machine):
    rows = "\n".join(f"| {name} | {counts['context']} | {counts['chats']} |"
                     for name, counts in sorted(found.projects.items(), key=lambda item: item[0].casefold()))
    return (f"# Sao lưu ngữ cảnh và lịch sử chat: {machine}\n\n"
            "Do Local Hub tạo ra. Đây là bản sao chỉ để đọc: nguồn là Claude Code, Codex và thư mục dự án.\n"
            "Đừng sửa tệp ở đây, lượt sao lưu sau sẽ ghi đè.\n\n"
            f"| Dự án | Tệp ngữ cảnh | Phiên chat |\n|---|---|---|\n{rows}\n")


def write_tree(found, target, machine, dry_run=False):
    """Make target hold exactly the collected files. Returns how many were written and removed."""
    files = dict(found.files)
    files[INDEX] = index(found, machine).encode("utf-8")
    target = Path(target)
    copy = [rel for rel, data in files.items()
            if not (target / rel).is_file() or (target / rel).read_bytes() != data]
    delete = [path for path in sorted(target.rglob("*")) if path.is_file()
              and path.relative_to(target).as_posix() not in files] if target.is_dir() else []
    if not dry_run:
        for rel in copy:
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            (target / rel).write_bytes(files[rel])
        for path in delete:
            path.unlink()
        for folder in sorted((path for path in target.rglob("*") if path.is_dir()), reverse=True):
            if not any(folder.iterdir()):
                folder.rmdir()
    return len(copy), len(delete)


def git(repo, *args, timeout=180, config=()):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND="ssh -oBatchMode=yes", LC_ALL="C")
    try:
        return subprocess.run(["git", *config, "-C", str(repo), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "Git không trả lời trong thời gian cho phép.")


def clean(text):
    """A short Git error without any credentials that were part of a URL."""
    lines = [line for line in re.sub(r"//[^/@\s]+@", "//", text or "").strip().splitlines() if line.strip()]
    return (lines[-1] if lines else "không rõ lý do")[:300]


def is_public(remote):
    """True when anyone can read the remote without signing in. Only checked for https remotes."""
    if not remote.startswith("https://"):
        return False
    return git(".", "ls-remote", "--heads", remote, timeout=30, config=("-c", "credential.helper=")).returncode == 0


def publish(repo, machine, remote="", push=True):
    """Commit the machine's folder and, when a remote is set, push it. Returns (status, pushed)."""
    repo = Path(repo)
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        git(repo, "init", "-q")
        git(repo, "symbolic-ref", "HEAD", f"refs/heads/{BRANCH}")
    git(repo, "add", "-A", "--", machine)
    if git(repo, "diff", "--cached", "--quiet").returncode == 0:
        status = "không có gì mới"
    else:
        done = git(repo, "commit", "-q", "-m", f"chore: sao lưu ngữ cảnh từ {machine} {datetime.now():%Y-%m-%d %H:%M}",
                   config=IDENTITY)
        if done.returncode:
            raise RuntimeError("Git không commit được: " + clean(done.stderr or done.stdout))
        status = "đã commit"
    if not remote or not push:
        return status, False
    if git(repo, "rev-parse", "--verify", "-q", "HEAD").returncode:
        return status, False
    if is_public(remote):
        raise RuntimeError("Repo sao lưu đang công khai nên hub không đẩy lên. Hãy chuyển repo sang riêng tư.")
    current = git(repo, "remote", "get-url", "origin")
    if current.returncode:
        git(repo, "remote", "add", "origin", remote)
    elif current.stdout.strip() != remote:
        git(repo, "remote", "set-url", "origin", remote)
    heads = git(repo, "ls-remote", "--heads", "origin", BRANCH)
    if heads.returncode:
        raise RuntimeError("Không kết nối được với repo sao lưu: " + clean(heads.stderr))
    if heads.stdout.strip():
        pulled = git(repo, "pull", "-q", "--rebase", "origin", BRANCH, config=IDENTITY)
        if pulled.returncode:
            git(repo, "rebase", "--abort")
            raise RuntimeError("Không gộp được với bản trên remote: " + clean(pulled.stderr or pulled.stdout))
    pushed = git(repo, "push", "-q", "-u", "origin", f"HEAD:{BRANCH}")
    if pushed.returncode:
        raise RuntimeError("Không đẩy được lên remote: " + clean(pushed.stderr))
    return status + ", đã đẩy", True
