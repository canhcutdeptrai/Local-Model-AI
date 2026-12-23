# Máy chủ MCP `projects`

Lõi của Local Hub. Quét các thư mục con của thư mục gốc, đọc trạng thái Git, đồng bộ an toàn, lưu ghi chú, tài liệu tham khảo của từng dự án, sao lưu ngữ cảnh cùng lịch sử chat AI vào một repo Git riêng, và lập chỉ mục toàn văn cho những nội dung đó. Giao diện web (`app/`) và dòng lệnh gọi cùng lõi này, nên mọi quy tắc nghiệp vụ chỉ nằm ở đây.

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
| `set_auto_update` | Bật hoặc tắt tự động pull cho một dự án. |
| `set_auto_push` | Bật hoặc tắt tự động push cho một dự án. |
| `set_project_enabled` | Kích hoạt hoặc vô hiệu hóa một dự án (không pull, không push). |
| `set_project_backup` | Bật hoặc tắt sao lưu ngữ cảnh và lịch sử chat cho một dự án. |
| `sync_history` | Các lượt đồng bộ và sự kiện gần đây. |
| `backup_now` | Sao lưu ngữ cảnh và lịch sử chat của mọi dự án, commit và đẩy lên remote nếu đã đặt. |
| `backup_status` | Cài đặt sao lưu, các lượt gần đây, số tệp ngữ cảnh và phiên chat của từng dự án. |
| `ctx_search` | Tìm trong ngữ cảnh, memory, lịch sử chat và kết quả lệnh đã lập chỉ mục. Nhận tối đa 8 câu hỏi, trả về đoạn khớp nhất. |
| `ctx_resume` | Khối trạng thái tối đa 2 KB của một dự án, dùng khi bắt đầu hoặc tiếp tục phiên. |
| `ctx_execute` | Chạy lệnh shell hoặc Python trong thư mục dự án; đầu ra trên 16 KB vào chỉ mục, chỉ đoạn khớp `intent` quay về. |
| `ctx_batch` | Chạy tối đa 10 lệnh rồi tìm trong kết quả, trong một lần gọi. |
| `ctx_index` | Đưa một đoạn văn bản hoặc một tệp trong dự án vào chỉ mục. |
| `ctx_stats` | Số nguồn, số đoạn và lượng dữ liệu đã giữ ngoài ngữ cảnh. |
| `ctx_doctor` | Kiểm tra Python, Git, SQLite FTS5, thư mục dữ liệu, chỉ mục, sao lưu, Ollama. |
| `ctx_reindex` | Lập chỉ mục lại từ bản sao lưu hiện có. |
| `ctx_purge` | Xóa một nguồn, một dự án hoặc cả chỉ mục (cần `confirm: true`). |

## Các tệp

| Tệp | Vai trò |
| --- | --- |
| `src/projects_mcp/config.py` | Đọc và ghi `config/hub.json`. |
| `src/projects_mcp/store.py` | Trạng thái trong `data/state.json`, có khóa tệp để nhiều tiến trình cùng ghi. |
| `src/projects_mcp/gitops.py` | Mọi lệnh Git trên dự án: `git fetch`, `git merge --ff-only`, và `git push` không force khi bật tự động push. |
| `src/projects_mcp/backup.py` | Gom ngữ cảnh và lịch sử chat, che bí mật, ghi vào repo sao lưu, commit và đẩy. |
| `src/projects_mcp/context.py` | Chỉ mục SQLite FTS5 trong `data/context.db`: cắt đoạn, tìm, chạy lệnh có giới hạn đầu ra. |
| `src/projects_mcp/hub.py` | Danh sách dự án, lượt đồng bộ, ghi chú, lượt sao lưu, chỉ mục. |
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
