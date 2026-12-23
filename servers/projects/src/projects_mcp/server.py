"""Máy chủ MCP `projects` chạy qua stdio. Mỗi dòng trên stdin là một thông điệp JSON-RPC.

Chỉ dùng thư viện chuẩn, nên chạy được bằng python3 của máy mà không cần cài thêm gói nào.
"""
import json
import sqlite3
import sys
from datetime import datetime

from .hub import TRIGGERS, Hub

PROTOCOL = "2025-06-18"
NAME = {"type": "string", "description": "Tên thư mục dự án, đúng như list_projects trả về"}


def status_line(project):
    if not project["git"]:
        return "không dùng Git"
    if project.get("gitError"):
        return "Git báo lỗi: " + project["gitError"]
    parts = [f"nhánh {project['branch'] or 'không rõ'}"]
    if not project.get("enabled", True):
        parts.append("đã vô hiệu hóa (hub không pull, không push)")
    elif project.get("autoPush"):
        parts.append("tự động push đang bật")
    if not project["upstream"]:
        parts.append("chưa theo dõi remote")
    elif project["ahead"] or project["behind"]:
        parts.append(f"đi trước {project['ahead']}, chậm {project['behind']} commit")
    else:
        parts.append("khớp với remote")
    changes = project["dirty"] + project["untracked"]
    if changes:
        parts.append(f"{changes} thay đổi chưa commit")
    return ", ".join(parts)


def when(stamp):
    return datetime.fromtimestamp(stamp / 1000).strftime("%d/%m %H:%M") if stamp else "chưa có"


def list_projects(hub, args):
    projects = hub.projects()
    if not projects:
        return f"Không có dự án nào trong {hub.root}."
    lines = [f"{len(projects)} dự án trong {hub.root}:"]
    lines += [f"- {project['name']}: {status_line(project)}" for project in projects]
    return "\n".join(lines)


def get_project(hub, args):
    project = hub.project(args.get("name"))
    lines = [f"{project['name']} ({project['path']})", "Trạng thái: " + status_line(project)]
    if project["git"]:
        detail = hub.project_detail(project["name"])
        if project["head"]:
            lines.append(f"Commit hiện tại: {project['head']} {project['subject']}")
        if project["remote"]:
            lines.append("Remote: " + project["remote"])
        lines.append("Tự động pull: " + ("bật" if project["autoUpdate"] else "tắt")
                     + ". Tự động push: " + ("bật" if project["autoPush"] else "tắt"))
        sync = project["lastSync"]
        lines.append("Đồng bộ gần nhất: " + (f"{when(sync['at'])}, {sync['message']}" if sync else "chưa có"))
        for title, rows in (("Commit mới trên remote", detail["incoming"]), ("Commit gần đây", detail["commits"][:8])):
            if rows:
                lines.append(title + ":")
                lines += [f"  {row['hash']} {row['subject']} ({row['author']})" for row in rows]
        if detail["changes"]:
            lines.append(f"Thay đổi chưa commit ({detail['changesTotal']}):")
            lines += [f"  {change['code']} {change['path']}" for change in detail["changes"][:30]]
    if project["notes"].strip():
        lines.append("Ghi chú:\n" + project["notes"].strip())
    if project["refs"]:
        lines.append("Tài liệu tham khảo:\n" + "\n".join("- " + ref for ref in project["refs"]))
    return "\n".join(lines)


def sync_project(hub, args):
    result = hub.sync(args.get("name"), force=False)
    return result["message"] if result else "Dự án này không dùng Git hoặc đang được đồng bộ."


def sync_all(hub, args):
    run = hub.sync_all("mcp")
    lines = [f"Đã đồng bộ {run['projects']} dự án trong {run['seconds']} giây: {run['updated']} cập nhật, {run['pushed']} đẩy, "
             f"{run['current']} đã mới nhất, {run['held']} giữ nguyên, {run['error']} lỗi."]
    for project in hub.projects():
        sync = project["lastSync"]
        if sync and sync["state"] != "current" and sync["at"] >= run["at"] - run["seconds"] * 1000 - 1000:
            lines.append(f"- {project['name']}: {sync['message']}")
    return "\n".join(lines)


def set_project_notes(hub, args):
    hub.update_project({"name": args.get("name"), "notes": args.get("notes")})
    return "Đã lưu ghi chú."


def add_project_reference(hub, args):
    project = hub.project(args.get("name"))
    reference = " ".join(str(args.get("reference") or "").split())
    if not reference:
        raise ValueError("Thiếu liên kết hoặc đường dẫn.")
    if reference in project["refs"]:
        return "Tài liệu này đã có trong danh sách."
    hub.update_project({"name": project["name"], "refs": [*project["refs"], reference]})
    return "Đã thêm tài liệu tham khảo."


def set_auto_update(hub, args):
    hub.update_project({"name": args.get("name"), "autoUpdate": args.get("enabled")})
    return "Đã bật tự động pull." if args.get("enabled") else "Đã tắt tự động pull."


def set_auto_push(hub, args):
    hub.update_project({"name": args.get("name"), "autoPush": args.get("enabled")})
    return "Đã bật tự động push." if args.get("enabled") else "Đã tắt tự động push."


def set_project_enabled(hub, args):
    hub.update_project({"name": args.get("name"), "enabled": args.get("enabled")})
    return "Đã kích hoạt lại dự án." if args.get("enabled") else "Đã vô hiệu hóa dự án: hub sẽ không pull hay push."


def set_project_backup(hub, args):
    hub.update_project({"name": args.get("name"), "backup": args.get("enabled")})
    return ("Đã bật" if args.get("enabled") else "Đã tắt") + " sao lưu ngữ cảnh và lịch sử chat cho dự án này."


def sync_history(hub, args):
    state = hub.store.read()
    limit = args.get("limit") if isinstance(args.get("limit"), int) else 15
    lines = ["Các lượt đồng bộ gần đây:"]
    lines += [f"- {when(run['at'])} {'OK' if run['ok'] else 'LỖI'} ({TRIGGERS.get(run['trigger'], run['trigger'])}): "
              f"{run['updated']} cập nhật, {run['held']} giữ nguyên, {run['error']} lỗi"
              for run in state["runs"][:5]] or ["- chưa có lượt nào"]
    lines.append("Sự kiện:")
    lines += [f"- {when(entry['at'])} {entry['project']}: {entry['message']}"
              for entry in state["log"][:max(1, min(limit, 60))]] or ["- chưa có sự kiện nào"]
    return "\n".join(lines)


def backup_now(hub, args):
    run = hub.backup("mcp")
    if run is None:
        return "Đang có một lượt sao lưu chạy."
    text = (f"Đã sao lưu {run['projects']} dự án: {run['files']} tệp, {run['copied']} chép mới, {run['deleted']} xóa, "
            f"{run['masked']} chuỗi giống bí mật được che. Git: {run['git']}.")
    if run["error"]:
        raise ValueError(text + " Lỗi: " + run["error"])
    return text


def backup_status(hub, args):
    status = hub.backup_status()
    lines = [f"Repo sao lưu trên máy: {status['repo']} (thư mục {status['machine']})",
             "Remote: " + (status["remote"] or "chưa đặt, bản sao lưu chỉ nằm trên máy"),
             "Tự động: " + (f"mỗi {status['hours']} giờ" if status["enabled"] else "tắt"),
             "Lượt gần nhất: " + when(status["lastBackup"])]
    lines += [f"- {when(run['at'])} {'OK' if run['ok'] else 'LỖI'}: {run['files']} tệp, git {run['git']}"
              + (f", {run['error']}" if run["error"] else "") for run in status["runs"][:5]]
    lines += [f"- {name}: {counts['context']} tệp ngữ cảnh, {counts['chats']} phiên chat"
              for name, counts in sorted(status["projects"].items())]
    return "\n".join(lines)


def size_text(count):
    return f"{count} B" if count < 1024 else f"{count / 1024:.1f} KB" if count < 1024 ** 2 else f"{count / 1024 ** 2:.1f} MB"


def ctx_search(hub, args):
    results = hub.search(args.get("queries"), args.get("project"), args.get("limit"))
    lines = []
    for result in results:
        lines.append(f"## {result['query']}")
        if not result["hits"]:
            lines.append("Không có đoạn nào khớp.")
        for hit in result["hits"]:
            where = " › ".join(part for part in (hit["project"] or "dùng chung", hit["label"], hit["heading"]) if part)
            lines += [f"### {where}", hit["snippet"], ""]
    return "\n".join(lines).strip()


def ctx_index(hub, args):
    done = hub.index_text(args.get("project"), args.get("label"), args.get("text"), args.get("path"))
    return (f"Đã lập chỉ mục {done['label']}: {size_text(done['bytes'])}, {done['chunks']} đoạn"
            + (f", che {done['masked']} chuỗi giống bí mật" if done["masked"] else "") + ". Tìm bằng ctx_search.")


def ctx_execute(hub, args):
    return hub.execute(args.get("project"), args.get("language", "shell"), args.get("code"),
                       args.get("intent", ""), args.get("timeout", 120))


def ctx_batch(hub, args):
    commands = args.get("commands")
    if not isinstance(commands, list) or not 0 < len(commands) <= 10:
        raise ValueError("Cần từ 1 đến 10 lệnh.")
    parts = []
    for number, command in enumerate(commands, 1):
        command = command if isinstance(command, dict) else {"code": command}
        try:
            output = hub.execute(args.get("project"), command.get("language", "shell"), command.get("code"),
                                 command.get("intent", ""), command.get("timeout", 120))
        except ValueError as error:
            output = "Lỗi: " + str(error)
        parts.append(f"## Lệnh {number}\n{output}")
    queries = args.get("queries")
    if queries:
        parts.append(ctx_search(hub, {"queries": queries, "project": args.get("project")}))
    return "\n\n".join(parts)


def ctx_resume(hub, args):
    return hub.resume(args.get("project"))


def ctx_stats(hub, args):
    stats = hub.context_stats()
    lines = [f"Chỉ mục: {stats['sources']} nguồn, {stats['chunks']} đoạn, {size_text(stats['bytes'])} ({stats['file']}).",
             f"Đã phục vụ {stats['searches']} lượt tìm và {stats['runs']} lượt chạy lệnh: nguồn {size_text(stats['raw'])}, "
             f"trả về {size_text(stats['returned'])}, giữ ngoài ngữ cảnh {stats['keptOut']}%."]
    lines += [f"- {row['project'] or 'dùng chung'}: {row['sources']} nguồn, {size_text(row['bytes'] or 0)}"
              for row in stats["projects"]]
    return "\n".join(lines)


def ctx_doctor(hub, args):
    marks = {"pass": "[x]", "warn": "[!]", "fail": "[ ]"}
    return "\n".join(f"{marks[check['state']]} {check['name']}: {check['detail']}"
                     + (f" → {check['fix']}" if check["fix"] else "") for check in hub.doctor())


def ctx_purge(hub, args):
    if args.get("confirm") is not True:
        raise ValueError("Cần confirm: true. Phần lập từ bản sao lưu sẽ được lập lại ở lượt sao lưu sau; "
                         "nội dung do ctx_index và ctx_execute thêm thì mất hẳn.")
    return f"Đã xóa {hub.purge_index(args.get('project'), args.get('label'))['removed']} nguồn khỏi chỉ mục."


def ctx_reindex(hub, args):
    done = hub.reindex()
    return f"Đã lập chỉ mục lại từ bản sao lưu: {done['indexed']} nguồn mới hoặc đổi, {done['removed']} nguồn bị gỡ."


def tool(name, description, handler, properties=None, required=()):
    return {"name": name, "description": description, "handler": handler,
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required)}}


TOOLS = [
    tool("list_projects", "Liệt kê các dự án trong thư mục gốc kèm trạng thái Git của từng dự án.", list_projects),
    tool("get_project", "Xem chi tiết một dự án: nhánh, commit, thay đổi chưa commit, ghi chú và tài liệu tham khảo.",
         get_project, {"name": NAME}, ["name"]),
    tool("sync_project", "Tải thay đổi mới của một dự án từ remote và cập nhật kiểu fast-forward khi an toàn. "
         "Không bao giờ ghi đè thay đổi trên máy.", sync_project, {"name": NAME}, ["name"]),
    tool("sync_all", "Chạy một lượt đồng bộ cho mọi dự án dùng Git và trả về tóm tắt.", sync_all),
    tool("set_project_notes", "Ghi đè ghi chú của một dự án.", set_project_notes,
         {"name": NAME, "notes": {"type": "string", "description": "Toàn bộ nội dung ghi chú mới"}}, ["name", "notes"]),
    tool("add_project_reference", "Thêm một liên kết hoặc đường dẫn vào tài liệu tham khảo của dự án.",
         add_project_reference,
         {"name": NAME, "reference": {"type": "string", "description": "Liên kết hoặc đường dẫn"}}, ["name", "reference"]),
    tool("set_auto_update", "Bật hoặc tắt tự động pull (fast-forward) cho một dự án.", set_auto_update,
         {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("set_auto_push", "Bật hoặc tắt tự động push cho một dự án: đẩy các commit đã có trên máy lên nhánh đang "
         "theo dõi, không force và không tự commit.", set_auto_push,
         {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("set_project_enabled", "Kích hoạt hoặc vô hiệu hóa một dự án. Dự án bị vô hiệu hóa không được hub pull hay push, "
         "kể cả khi đồng bộ bằng tay.", set_project_enabled,
         {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("set_project_backup", "Bật hoặc tắt sao lưu ngữ cảnh và lịch sử chat cho một dự án.",
         set_project_backup, {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("sync_history", "Xem các lượt đồng bộ và sự kiện gần đây.", sync_history,
         {"limit": {"type": "integer", "description": "Số sự kiện tối đa, mặc định 15"}}),
    tool("backup_now", "Sao lưu ngữ cảnh và lịch sử chat của mọi dự án vào repo sao lưu, commit và đẩy lên remote "
         "nếu đã đặt remote.", backup_now),
    tool("backup_status", "Xem cài đặt sao lưu, các lượt gần đây và số tệp ngữ cảnh, phiên chat của từng dự án.",
         backup_status),
    tool("ctx_search", "Tìm trong ngữ cảnh, memory, lịch sử chat và kết quả lệnh đã lập chỉ mục của mọi dự án. Trả về "
         "các đoạn khớp nhất thay vì cả tệp. Gõ có dấu hay không dấu đều được. Gửi nhiều câu hỏi trong một lần gọi.",
         ctx_search, {"queries": {"type": "array", "items": {"type": "string"}, "description": "Tối đa 8 câu tìm"},
                      "project": dict(NAME, description="Chỉ tìm trong một dự án. Bỏ trống để tìm mọi dự án"),
                      "limit": {"type": "integer", "description": "Số đoạn cho mỗi câu, mặc định 5"}}, ["queries"]),
    tool("ctx_resume", "Khối trạng thái ngắn (tối đa 2 KB) của một dự án: Git, ghi chú, phiên chat gần đây, tệp ngữ cảnh. "
         "Dùng khi bắt đầu phiên làm việc hoặc sau khi ngữ cảnh bị nén.", ctx_resume, {"project": NAME}, ["project"]),
    tool("ctx_execute", "Chạy một lệnh shell hoặc đoạn Python trong thư mục dự án. Chỉ phần in ra quay về, tối đa 16 KB; "
         "đầu ra dài hơn được lập chỉ mục và trả về các đoạn khớp với intent. Dùng cho lệnh in nhiều (log, test, grep).",
         ctx_execute, {"project": NAME, "language": {"type": "string", "enum": ["shell", "python"]},
                       "code": {"type": "string"}, "intent": {"type": "string", "description": "Điều cần tìm trong đầu ra"},
                       "timeout": {"type": "integer", "description": "Giây, mặc định 120, tối đa 600"}},
         ["project", "code"]),
    tool("ctx_batch", "Chạy tối đa 10 lệnh trong một dự án rồi tìm trong kết quả, tất cả trong một lần gọi.", ctx_batch,
         {"project": NAME,
          "commands": {"type": "array", "items": {"type": "object", "properties": {
              "language": {"type": "string", "enum": ["shell", "python"]}, "code": {"type": "string"},
              "intent": {"type": "string"}}, "required": ["code"]}},
          "queries": {"type": "array", "items": {"type": "string"}}}, ["project", "commands"]),
    tool("ctx_index", "Đưa một đoạn văn bản hoặc một tệp trong dự án vào chỉ mục để tìm lại sau bằng ctx_search, "
         "thay vì giữ cả nội dung trong ngữ cảnh.", ctx_index,
         {"project": NAME, "label": {"type": "string", "description": "Tên ngắn để nhận ra nguồn này"},
          "text": {"type": "string"}, "path": {"type": "string", "description": "Đường dẫn tệp, tính từ thư mục dự án"}},
         ["project", "label"]),
    tool("ctx_stats", "Số nguồn, số đoạn trong chỉ mục và lượng dữ liệu đã được giữ ngoài ngữ cảnh.", ctx_stats),
    tool("ctx_doctor", "Kiểm tra những thứ hub cần: Python, Git, SQLite FTS5, thư mục dữ liệu, chỉ mục, sao lưu, Ollama.",
         ctx_doctor),
    tool("ctx_reindex", "Lập chỉ mục lại từ bản sao lưu hiện có mà không chạy sao lưu.", ctx_reindex),
    tool("ctx_purge", "Xóa dữ liệu trong chỉ mục: một nguồn (project và label), một dự án (project), hoặc tất cả.",
         ctx_purge, {"project": NAME, "label": {"type": "string"}, "confirm": {"type": "boolean"}}, ["confirm"]),
]


def handle(hub, message):
    """Return the response for one JSON-RPC message, or None for a notification."""
    method, request_id = message.get("method"), message.get("id")
    if request_id is None:
        return None
    if method == "initialize":
        result = {
            "protocolVersion": (message.get("params") or {}).get("protocolVersion") or PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "projects", "version": "0.2.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [{key: entry[key] for key in ("name", "description", "inputSchema")} for entry in TOOLS]}
    elif method == "tools/call":
        params = message.get("params") or {}
        entry = next((entry for entry in TOOLS if entry["name"] == params.get("name")), None)
        if entry is None:
            return {"jsonrpc": "2.0", "id": request_id,
                    "error": {"code": -32602, "message": "Không có công cụ này."}}
        try:
            text, failed = entry["handler"](hub, params.get("arguments") or {}), False
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as error:
            text, failed = str(error) or "Công cụ gặp lỗi.", True
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        return {"jsonrpc": "2.0", "id": request_id,
                "error": {"code": -32601, "message": "Phương thức không được hỗ trợ."}}
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main():
    hub = Hub()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            response = handle(hub, json.loads(line))
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON không hợp lệ."}}
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
