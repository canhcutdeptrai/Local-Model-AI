"""Điểm khởi động của Local Hub.

    python3 run.py            mở giao diện web
    python3 run.py mcp        chạy máy chủ MCP `projects` qua stdio (Claude Code gọi lệnh này)
    python3 run.py sync       chạy một lượt đồng bộ rồi thoát
    python3 run.py status     in trạng thái các dự án
    python3 run.py backup     sao lưu ngữ cảnh và lịch sử chat của các dự án, commit và đẩy lên remote
    python3 run.py tick       chạy đồng bộ và sao lưu nếu đã đến chu kỳ (dùng cho tác vụ nền)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "servers" / "projects" / "src")]


def main():
    command = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "web"
    if command == "web":
        from app.server import main as run
        return run(sys.argv[2:] if sys.argv[1:2] == ["web"] else sys.argv[1:])
    if command == "mcp":
        from projects_mcp.server import main as run
        return run()
    from projects_mcp.cli import main as run
    return run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
