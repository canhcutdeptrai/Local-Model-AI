#!/bin/sh
# Tác vụ nền của macOS (launchd) chạy `python3 run.py tick` mỗi 5 phút, để các dự án được đồng bộ
# và ngữ cảnh, lịch sử chat được sao lưu theo chu kỳ kể cả khi không mở giao diện web.
#
#   scripts/register-sync-task.sh             chỉ in định nghĩa tác vụ, không thay đổi gì
#   scripts/register-sync-task.sh --register  cài và bật tác vụ
#   scripts/register-sync-task.sh --remove    tắt và gỡ tác vụ
set -eu

LABEL="local.hub.sync"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PYTHON="$(command -v python3)"

definition() {
  cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PYTHON</string>
    <string>$REPO/run.py</string>
    <string>tick</string>
  </array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>StartInterval</key><integer>300</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$REPO/data/sync-task-last-run.txt</string>
  <key>StandardErrorPath</key><string>$REPO/data/sync-task-last-run.txt</string>
</dict>
</plist>
PLIST
}

case "${1:-}" in
  --register)
    mkdir -p "$HOME/Library/LaunchAgents" "$REPO/data"
    definition > "$PLIST"
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    echo "Đã cài tác vụ $LABEL. Kết quả lượt gần nhất: $REPO/data/sync-task-last-run.txt"
    ;;
  --remove)
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Đã gỡ tác vụ $LABEL."
    ;;
  "")
    definition
    echo "Chưa thay đổi gì. Thêm --register để cài tác vụ vào $PLIST" >&2
    ;;
  *)
    echo "Tham số không hợp lệ: $1. Dùng --register hoặc --remove." >&2
    exit 2
    ;;
esac
