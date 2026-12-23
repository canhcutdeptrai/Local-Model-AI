"""Dòng lệnh của hub: đồng bộ, sao lưu hoặc xem trạng thái mà không cần mở giao diện."""
import argparse
import sys

from .hub import Hub
from .server import status_line


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(prog="run.py", description="Đồng bộ, sao lưu và xem trạng thái dự án từ dòng lệnh")
    parser.add_argument("command", choices=("sync", "status", "backup", "tick"))
    parser.add_argument("--project", help="Chỉ đồng bộ một dự án")
    parser.add_argument("--if-due", action="store_true",
                        help="Chỉ chạy khi đã đến chu kỳ và đồng bộ tự động đang bật (dùng cho tác vụ nền)")
    parser.add_argument("--root", help="Thư mục chứa các dự án, thay cho config/hub.json")
    parser.add_argument("--data", help="Thư mục dữ liệu, thay cho data/")
    parser.add_argument("--config", help="Tệp cấu hình, thay cho config/hub.json")
    parser.add_argument("--dry-run", action="store_true", help="backup: chỉ đếm, không ghi tệp và không commit")
    parser.add_argument("--no-push", action="store_true", help="backup: commit trên máy nhưng không đẩy lên remote")
    parser.add_argument("--claude-home", help="Thư mục dữ liệu của Claude Code, thay cho ~/.claude")
    parser.add_argument("--codex-home", help="Thư mục dữ liệu của Codex, thay cho ~/.codex")
    args = parser.parse_args(argv)
    hub = Hub(args.root, args.data, args.config, args.claude_home, args.codex_home)

    if args.command == "tick":
        # One call for the background task: run whatever is due.
        codes = [main([name, "--if-due", *argv[1:]]) for name in ("sync", "backup")]
        return max(codes)
    if args.command == "backup":
        if args.if_due and not hub.backup_due():
            print("Chưa đến chu kỳ sao lưu.")
            return 0
        run = hub.backup("cli", args.dry_run, not args.no_push)
        for rel in run["skipped"]:
            print(f"  BỎ QUA (giống bí mật): {rel}", file=sys.stderr)
        if run["error"]:
            print("  LỖI: " + run["error"], file=sys.stderr)
        print(f"{'OK' if run['ok'] else 'FAILED'}: {run['projects']} dự án, {run['files']} tệp, {run['copied']} chép, "
              f"{run['deleted']} xóa, {run['masked']} chuỗi được che, git: {run['git']}, {run['seconds']} giây"
              + (" (chạy thử)" if args.dry_run else ""))
        return 0 if run["ok"] else 1

    if args.command == "status":
        for project in hub.projects():
            print(f"{project['name']}: {status_line(project)}")
        return 0
    if args.project:
        result = hub.sync(args.project, force=True)
        print(result["message"] if result else "Dự án này không dùng Git.")
        return 1 if result and result["state"] == "error" else 0
    if args.if_due and not hub.due():
        print("Chưa đến chu kỳ đồng bộ.")
        return 0
    run = hub.sync_all("cli")
    for project in hub.projects():
        sync = project["lastSync"]
        if sync and sync["state"] != "current":
            print(f"{project['name']}: {sync['message']}")
    print(f"{'OK' if run['ok'] else 'FAILED'}: {run['projects']} dự án, {run['updated']} cập nhật, {run['pushed']} đẩy, "
          f"{run['held']} giữ nguyên, {run['error']} lỗi, {run['seconds']} giây")
    return 0 if run["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
