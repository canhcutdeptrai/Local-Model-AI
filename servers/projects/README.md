# Máy chủ MCP `projects`

Lõi của Local Hub. Quét các thư mục con của thư mục gốc, đọc trạng thái Git, đồng bộ an toàn, lưu ghi chú, tài liệu tham khảo của từng dự án, và sao lưu ngữ cảnh cùng lịch sử chat AI vào một repo Git riêng. Giao diện web (`app/`) và dòng lệnh gọi cùng lõi này, nên mọi quy tắc nghiệp vụ chỉ nằm ở đây.

Chỉ dùng thư viện chuẩn Python 3.9 trở lên. Không cần cài gói nào.

## Công cụ

| Công cụ | Tác dụng |
| --- | --- |
| `list_projects` | Liệt kê dự án kèm trạng thái Git. |
| `get_project` | Chi tiết một dự án: nhánh, commit, thay đổi chưa commit, ghi chú, tài liệu tham khảo. |
| `sync_project` | Tải thay đổi của một dự án và cập nhật kiểu fast-forward khi an toàn. |
| `sync_all` | Chạy một lượt đồng bộ cho mọi dự án dùng Git. |
| `set_project_notes` | Ghi đè ghi chú của dự án. |
| `add_project_reference` | Thêm liên kết hoặc đường dẫn vào tài liệu tham khảo. |
| `set_auto_update` | Bật hoặc tắt tự cập nhật cho một dự án. |
| `set_project_sync` | Bật hoặc tắt đồng bộ Git cho một dự án. |
| `set_project_backup` | Bật hoặc tắt sao lưu ngữ cảnh và lịch sử chat cho một dự án. |
| `sync_history` | Các lượt đồng bộ và sự kiện gần đây. |
| `backup_now` | Sao lưu ngữ cảnh và lịch sử chat của mọi dự án, commit và đẩy lên remote nếu đã đặt. |
| `backup_status` | Cài đặt sao lưu, các lượt gần đây, số tệp ngữ cảnh và phiên chat của từng dự án. |

## Các tệp

| Tệp | Vai trò |
| --- | --- |
| `src/projects_mcp/config.py` | Đọc và ghi `config/hub.json`. |
| `src/projects_mcp/store.py` | Trạng thái trong `data/state.json`, có khóa tệp để nhiều tiến trình cùng ghi. |
| `src/projects_mcp/gitops.py` | Mọi lệnh Git trên dự án. Chỉ `git fetch` và `git merge --ff-only` thay đổi dự án. |
| `src/projects_mcp/backup.py` | Gom ngữ cảnh và lịch sử chat, che bí mật, ghi vào repo sao lưu, commit và đẩy. |
| `src/projects_mcp/hub.py` | Danh sách dự án, lượt đồng bộ, ghi chú. |
| `src/projects_mcp/server.py` | Giao thức MCP qua stdio và định nghĩa công cụ. |
| `src/projects_mcp/qwen.py` | Bật và tắt model Qwen qua Ollama trên máy. |
| `src/projects_mcp/cli.py` | Lệnh `sync`, `backup`, `status` và `tick`. |

## Chạy và kiểm thử

Chạy từ thư mục gốc của hub.

```sh
python3 run.py mcp                                      # máy chủ MCP qua stdio
python3 run.py status                                   # trạng thái các dự án
python3 -m unittest discover -s servers/projects/tests  # kiểm thử trên repo Git tạm
```

## Thêm một công cụ

1. Viết hàm `ten_cong_cu(hub, args)` trong `server.py`, trả về văn bản cho model đọc. Báo lỗi bằng `ValueError` kèm câu tiếng Việt.
2. Thêm một dòng `tool(...)` vào `TOOLS`.
3. Thêm kiểm thử trong `tests/` và một dòng trong bảng trên.
