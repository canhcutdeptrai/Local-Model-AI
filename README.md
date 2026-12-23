# Local Hub

Local Hub quản lý các dự án trong thư mục cha (`Documents`): theo dõi trạng thái Git, tự cập nhật từ remote khi an toàn, lưu ghi chú và tài liệu tham khảo của từng dự án, và sao lưu ngữ cảnh cùng lịch sử chat AI của từng dự án lên một repo GitHub riêng. Mọi thứ chạy trên máy, chỉ cần `python3` có sẵn của macOS.

Hub có một lõi nghiệp vụ và ba cửa vào: giao diện web, dòng lệnh và máy chủ MCP cho Claude Code.

## Chạy

Nhấp đúp `Local Hub.command` trong Finder. Tệp này bật máy chủ, mở giao diện trong trình duyệt và giữ một cửa sổ Terminal; nhấn Ctrl+C trong cửa sổ đó để dừng. Nếu hub đang chạy sẵn, tệp chỉ mở lại giao diện.

Hoặc chạy từng lệnh trong Terminal:

```sh
python3 run.py                      # giao diện web tại http://127.0.0.1:8766
python3 run.py status               # trạng thái các dự án
python3 run.py sync                 # một lượt đồng bộ cho mọi dự án
python3 run.py sync --project hsk   # đồng bộ một dự án
python3 run.py backup               # một lượt sao lưu ngữ cảnh và lịch sử chat
python3 run.py backup --dry-run     # chỉ đếm, không ghi và không đẩy
python3 run.py mcp                  # máy chủ MCP qua stdio (Claude Code tự gọi)
```

Giao diện gồm năm trang: **Tổng quan** (số liệu và dự án cần chú ý), **Dự án** (danh sách, chi tiết, ghi chú), **Sao lưu** (repo GitHub, chu kỳ, kết quả từng lượt), **Hoạt động** (các lượt đồng bộ và sự kiện), **Hệ thống** (chu kỳ đồng bộ, công cụ MCP, cấu hình).

## Cách đồng bộ

Mỗi lượt, hub chạy `git fetch` cho từng dự án, rồi `git merge --ff-only` khi nhánh đang ở sau remote và không có commit riêng.

| Tình huống | Hub làm gì |
| --- | --- |
| Nhánh ở sau remote, không sửa dở | Cập nhật lên bản mới nhất. |
| Có tệp sửa dở, lượt theo lịch | Giữ nguyên và ghi "bỏ qua". |
| Có tệp sửa dở, bấm Đồng bộ | Thử cập nhật. Git từ chối nếu thay đổi trùng tệp, và tệp của bạn không đổi. |
| Nhánh lệch (có commit riêng lẫn commit mới trên remote) | Giữ nguyên và báo để bạn tự gộp. |
| Tắt "Tự cập nhật" | Chỉ tải thông tin, không đổi tệp. |
| Tắt "Đồng bộ Git" của dự án | Bỏ qua dự án trong mọi lượt đồng bộ. Nút Đồng bộ của riêng dự án vẫn dùng được. |

Hub không chạy `reset`, `rebase`, `stash` hay `push`.

## Sao lưu ngữ cảnh và lịch sử chat

Mỗi 3 giờ (chỉnh được), hub gom dữ liệu AI của từng dự án vào một repo Git riêng, commit, rồi đẩy lên GitHub.

| Nguồn | Nơi lưu trong repo sao lưu |
| --- | --- |
| `CLAUDE.md`, `AGENTS.md`, `GEMINI.md` trong thư mục dự án | `<máy>/<dự án>/context/` |
| Memory của Claude Code (`~/.claude/projects/<dự án>/memory/`) | `<máy>/<dự án>/context/memory/` |
| Ghi chú và tài liệu tham khảo lưu trong hub | `<máy>/<dự án>/context/hub-notes.md` |
| Phiên chat Claude Code (`~/.claude/projects/`) | `<máy>/<dự án>/chats/claude/` |
| Phiên chat Codex (`~/.codex/sessions/`) | `<máy>/<dự án>/chats/codex/` |
| `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md` | `<máy>/_global/` |

Cách hub xử lý:

- **Phiên chat** được chép thành Markdown, chỉ gồm lời bạn và lời trợ lý. Kết quả công cụ và phần suy nghĩ của model không được chép.
- **Bí mật:** chuỗi giống token hoặc mật khẩu trong phiên chat được thay bằng `[đã che]`. Tệp ngữ cảnh có chuỗi như vậy thì không được chép và lượt sao lưu báo lỗi kèm tên tệp. Bộ lọc dựa trên mẫu nên có thể sót, vì vậy repo sao lưu phải là repo riêng tư.
- **Một chiều:** nguồn là Claude Code, Codex và thư mục dự án. Tệp bị xóa ở nguồn cũng bị xóa trong bản sao lưu; lịch sử Git vẫn giữ.
- **Nhiều máy:** mỗi máy ghi vào thư mục mang tên máy, nên nhiều máy đẩy chung một repo được.

Để loại một dự án khỏi bản sao lưu, mở trang chi tiết dự án và tắt **Sao lưu ngữ cảnh và lịch sử chat**. Ở lượt kế tiếp, dự án đó bị gỡ khỏi bản sao lưu và khỏi `shared-context.md`; lịch sử Git của repo sao lưu vẫn giữ các bản cũ.

Để bật đẩy lên GitHub:

1. Tạo một repo **riêng tư** trống trên GitHub.
2. Mở trang **Sao lưu**, dán địa chỉ repo (`https://github.com/<tài khoản>/<repo>.git`) rồi bấm Lưu.
3. Bấm **Sao lưu ngay**. Hub dùng đăng nhập Git sẵn có của máy, và từ chối đẩy nếu repo đang công khai.

Khi chưa đặt địa chỉ repo, bản sao lưu vẫn được commit trên máy tại `data/context-backup/`.

### Xem trước trong giao diện

Trang chi tiết của mỗi dự án có hai mục **Ngữ cảnh** và **Lịch sử chat**, liệt kê các tệp Markdown đã sao lưu. Bấm vào một tệp để xem nội dung đã được trình bày. HTML trong tệp chỉ hiện dưới dạng chữ.

### Tệp dùng chung cho các dự án

Mỗi lượt sao lưu tạo lại `shared-context.md` trong thư mục sao lưu của máy. Tệp này liệt kê, cho từng dự án: thư mục mã nguồn, tệp ngữ cảnh gốc, memory, ghi chú và các phiên chat gần đây. Để AI trong một dự án lấy được dữ liệu của các dự án khác, mở trang **Sao lưu**, bấm **Sao chép dòng hướng dẫn** rồi dán vào `CLAUDE.md` hoặc `AGENTS.md` của dự án đó. Hub không tự sửa tệp trong các dự án.

### Qwen và tự sao lưu khi có thay đổi

Nút **Khởi chạy Qwen** ở trang Tổng quan và trang Sao lưu bật Ollama (nếu chưa chạy) rồi nạp model `qwen2.5:7b`. Khi Qwen đang bật, cứ 20 giây hub kiểm tra một lần; nếu tệp ngữ cảnh hoặc phiên chat của dự án nào thay đổi thì hub sao lưu ngay, hai lượt cách nhau ít nhất 5 phút. **Dừng Qwen** gỡ model khỏi bộ nhớ, và tắt Ollama nếu chính hub đã bật nó. Hiện Qwen chưa tham gia xử lý nội dung sao lưu.

Đổi model trong `config/hub.json`: `"qwen": { "model": "qwen2.5:7b" }`.

## Đồng bộ khi không mở giao diện

Giao diện web tự đồng bộ và sao lưu theo chu kỳ khi đang chạy. Để làm cả hai khi không mở giao diện, cài tác vụ nền của macOS:

```sh
scripts/register-sync-task.sh             # xem trước, không thay đổi gì
scripts/register-sync-task.sh --register  # cài
scripts/register-sync-task.sh --remove    # gỡ
```

Lần chạy đầu, macOS có thể hỏi quyền truy cập thư mục Documents cho `python3`.

## Dùng với Claude Code

`.mcp.json` khai báo máy chủ `projects`. Mở Claude Code tại thư mục này và chấp nhận máy chủ khi được hỏi, rồi có thể nói "dự án nào đang ở sau remote?" hoặc "ghi chú cho dự án hsk: …". Danh sách công cụ ở [servers/projects/README.md](servers/projects/README.md).

## Cấu trúc

| Đường dẫn | Nội dung |
| --- | --- |
| `Local Hub.command` | Tệp khởi chạy: bật máy chủ và mở trình duyệt. |
| `run.py` | Điểm vào cho web, `sync`, `status` và `mcp`. |
| `servers/projects/` | Lõi nghiệp vụ và máy chủ MCP, kèm kiểm thử. |
| `app/` | Máy chủ web và giao diện (`app/static/`), viết bằng React và Radix Themes. Thư viện lưu sẵn trong `app/static/vendor/`, nên giao diện chạy được khi không có mạng. |
| `config/hub.json` | Thư mục gốc, cổng, danh sách bỏ qua, chu kỳ đồng bộ. Không chứa bí mật. |
| `data/` | Trạng thái do hub sinh ra: `state.json`, `sync-run.log`, `backup-run.log` và repo sao lưu `context-backup/`. Git bỏ qua. |
| `scripts/` | Cài tác vụ nền. |
| `docs/` | [Kiến trúc](docs/architecture.md) và [lộ trình](docs/roadmap.md). |

## Cấu hình

`config/hub.json`:

```json
{
  "root": "..", "port": 8766, "exclude": [],
  "sync": { "enabled": true, "minutes": 15 },
  "backup": { "enabled": true, "hours": 3, "remote": "", "repo": "", "machine": "" }
}
```

`root` là thư mục chứa các dự án, tính từ thư mục hub. `exclude` là tên các thư mục con cần bỏ qua. Chu kỳ đồng bộ (5, 15, 30 hoặc 60 phút) cũng chỉnh được ở trang Hệ thống.

Trong `backup`: `remote` là địa chỉ repo GitHub (để trống thì chỉ lưu trên máy), `repo` là thư mục repo sao lưu trên máy (để trống là `data/context-backup`), `machine` là tên thư mục của máy này trong repo (để trống là tên máy). Chu kỳ là 1, 3, 6, 12 hoặc 24 giờ.

## Kiểm thử

```sh
python3 -m unittest discover -s servers/projects/tests
```

Các bài kiểm thử tạo repo Git tạm và không đụng vào dự án thật.
# Local-Model-AI
# Local-Model-AI
