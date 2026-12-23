#!/bin/bash
# Khởi chạy Local Hub: nhấp đúp tệp này trong Finder, hoặc chạy ./"Local Hub.command" trong Terminal.
# Tệp bật máy chủ trên máy, mở giao diện trong trình duyệt và giữ cửa sổ Terminal cho đến khi bạn nhấn Ctrl+C.
# Mọi tham số được chuyển cho run.py, ví dụ: ./"Local Hub.command" --no-sync

cd "$(dirname "$0")" || exit 1

pause() {
  # Giữ cửa sổ Terminal mở khi được nhấp đúp, để còn đọc được thông báo lỗi.
  [ -t 0 ] && read -r -p "Nhấn Enter để đóng." _
}

if ! command -v python3 >/dev/null 2>&1; then
  echo "Chưa tìm thấy python3. Hãy chạy lệnh: xcode-select --install"
  pause
  exit 1
fi

PORT="$(python3 -c 'import json; print(json.load(open("config/hub.json")).get("port", 8766))' 2>/dev/null || echo 8766)"
previous=""
for arg in "$@"; do
  [ "$previous" = "--port" ] && PORT="$arg"
  previous="$arg"
done
URL="http://127.0.0.1:$PORT"

is_hub() {
  curl -fs -m 2 "$URL/api/overview" 2>/dev/null | grep -q '"projects"'
}

if is_hub; then
  echo "Local Hub đang chạy sẵn tại $URL. Mở giao diện trong trình duyệt."
  open "$URL"
  exit 0
fi

python3 run.py "$@" &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null' INT TERM HUP

for _ in $(seq 1 50); do
  is_hub && break
  if ! kill -0 "$SERVER" 2>/dev/null; then
    echo
    echo "Local Hub không khởi động được. Nếu lỗi ở trên là \"Address already in use\", cổng $PORT đang được ứng dụng khác dùng: hãy đổi \"port\" trong config/hub.json."
    pause
    exit 1
  fi
  sleep 0.2
done

open "$URL"
echo "Nhấn Ctrl+C trong cửa sổ này để dừng Local Hub."
wait "$SERVER"
echo
echo "Đã dừng Local Hub."
