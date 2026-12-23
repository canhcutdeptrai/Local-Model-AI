"""Máy chủ MCP `projects` chạy qua stdio. Mỗi dòng trên stdin là một thông điệp JSON-RPC.

Chỉ dùng thư viện chuẩn, nên chạy được bằng python3 của máy mà không cần cài thêm gói nào.
"""
import json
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
    if not project.get("sync", True):
        parts.append("đã tắt đồng bộ")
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
        lines.append("Tự cập nhật: " + ("bật" if project["autoUpdate"] else "tắt"))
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
    result = hub.sync(args.get("name"))
    return result["message"] if result else "Dự án này không dùng Git hoặc đang được đồng bộ."


def sync_all(hub, args):
    run = hub.sync_all("mcp")
    lines = [f"Đã đồng bộ {run['projects']} dự án trong {run['seconds']} giây: {run['updated']} cập nhật, "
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
    return "Đã bật tự cập nhật." if args.get("enabled") else "Đã tắt tự cập nhật."


def set_project_sync(hub, args):
    hub.update_project({"name": args.get("name"), "sync": args.get("enabled")})
    return ("Đã bật" if args.get("enabled") else "Đã tắt") + " đồng bộ Git cho dự án này."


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
    tool("set_auto_update", "Bật hoặc tắt tự cập nhật từ Git cho một dự án.", set_auto_update,
         {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("set_project_sync", "Bật hoặc tắt đồng bộ Git cho một dự án. Dự án đã tắt bị bỏ qua trong các lượt đồng bộ.",
         set_project_sync, {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("set_project_backup", "Bật hoặc tắt sao lưu ngữ cảnh và lịch sử chat cho một dự án.",
         set_project_backup, {"name": NAME, "enabled": {"type": "boolean"}}, ["name", "enabled"]),
    tool("sync_history", "Xem các lượt đồng bộ và sự kiện gần đây.", sync_history,
         {"limit": {"type": "integer", "description": "Số sự kiện tối đa, mặc định 15"}}),
    tool("backup_now", "Sao lưu ngữ cảnh và lịch sử chat của mọi dự án vào repo sao lưu, commit và đẩy lên remote "
         "nếu đã đặt remote.", backup_now),
    tool("backup_status", "Xem cài đặt sao lưu, các lượt gần đây và số tệp ngữ cảnh, phiên chat của từng dự án.",
         backup_status),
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
            "serverInfo": {"name": "projects", "version": "0.1.0"},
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
        except (ValueError, TypeError, KeyError, OSError) as error:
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
