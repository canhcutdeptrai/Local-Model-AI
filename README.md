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

Mỗi lượt, hub chạy `git fetch` cho từng dự án, rồi `git merge --ff-only` (pull) khi nhánh đang ở sau remote và không có commit riêng. Với dự án bật **Tự động push**, hub chạy thêm `git push` khi nhánh có commit chưa đẩy.

Mỗi dự án có ba công tắc, ở bảng Dự án (menu ⋯ cuối mỗi dòng) và ở mục Cài đặt dự án của trang chi tiết:

| Công tắc | Mặc định | Tác dụng |
| --- | --- | --- |
| Tự động pull | Bật | Cập nhật dự án lên bản mới nhất khi an toàn. Tắt thì hub chỉ báo có bản mới. |
| Tự động push | Tắt | Đẩy các commit bạn đã tạo lên nhánh đang theo dõi. Hub không tự commit và không đẩy đè (force). |
| Cho phép hub pull và push | Bật | Tắt là vô hiệu hóa dự án: hub không tải, không pull, không push, kể cả khi bấm Đồng bộ hoặc gọi qua MCP. |

| Tình huống | Hub làm gì |
| --- | --- |
| Nhánh ở sau remote, không sửa dở | Cập nhật lên bản mới nhất. |
| Có tệp sửa dở, lượt theo lịch | Giữ nguyên và ghi "bỏ qua". |
| Có tệp sửa dở, bấm Đồng bộ | Thử cập nhật. Git từ chối nếu thay đổi trùng tệp, và tệp của bạn không đổi. |
| Nhánh lệch (có commit riêng lẫn commit mới trên remote) | Giữ nguyên và báo để bạn tự gộp. |
| Tắt "Tự động pull" | Chỉ tải thông tin, không đổi tệp. |
| Bật "Tự động push", có commit chưa đẩy, không chậm so với remote | Đẩy các commit đó lên. |
| Bật "Tự động push" nhưng nhánh lệch | Không đẩy; báo để bạn tự gộp. |
| Dự án bị vô hiệu hóa | Không chạy lệnh Git nào với remote của dự án. |

Hub không chạy `reset`, `rebase`, `stash`, `commit` hay `push --force` trong dự án của bạn.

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

Trang **Ngữ cảnh** là một trình duyệt tệp: cây bên trái xếp tệp theo dự án, rồi theo Ngữ cảnh, Chat · Claude Code và Chat · Codex; bên phải là nội dung tệp. Mỗi tệp có hai chế độ: **Xem trước** (Markdown đã trình bày, phiên chat tách thành từng lượt người dùng và trợ lý) và **Mã nguồn** (Markdown gốc có số dòng). HTML trong tệp chỉ hiện dưới dạng chữ. Trang chi tiết của mỗi dự án cũng có hai tab **Ngữ cảnh** và **Lịch sử chat** dẫn tới cùng các tệp này.

### Tệp dùng chung cho các dự án

Mỗi lượt sao lưu tạo lại `shared-context.md` trong thư mục sao lưu của máy. Tệp này liệt kê, cho từng dự án: thư mục mã nguồn, tệp ngữ cảnh gốc, memory, ghi chú và các phiên chat gần đây. Để AI trong một dự án lấy được dữ liệu của các dự án khác, mở trang **Sao lưu**, bấm **Sao chép dòng hướng dẫn** rồi dán vào `CLAUDE.md` hoặc `AGENTS.md` của dự án đó. Hub không tự sửa tệp trong các dự án.

Để agent trong dự án khác dùng được cả công cụ của hub (tìm trong lịch sử chat, khối trạng thái khi bắt đầu phiên, chạy lệnh có giới hạn đầu ra), chép `docs/LOCAL-HUB.md` vào thư mục gốc của dự án đó và làm theo mục Cài đặt trong tệp.

### Qwen và tự sao lưu khi có thay đổi

Nút **Khởi chạy Qwen** trên thanh ứng dụng, ở trang Tổng quan và trang Sao lưu bật Ollama (nếu chưa chạy) rồi nạp model `qwen2.5:7b`. Khi Qwen đang bật, cứ 20 giây hub kiểm tra một lần; nếu tệp ngữ cảnh hoặc phiên chat của dự án nào thay đổi thì hub sao lưu ngay, hai lượt cách nhau ít nhất 5 phút. **Dừng Qwen** gỡ model khỏi bộ nhớ, và tắt Ollama nếu chính hub đã bật nó. Hiện Qwen chưa tham gia xử lý nội dung sao lưu.

Đổi model trong `config/hub.json`: `"qwen": { "model": "qwen2.5:7b" }`.

## Chỉ mục ngữ cảnh

Sau mỗi lượt sao lưu, hub lập chỉ mục toàn văn cho các tệp ngữ cảnh, memory và phiên chat vào `data/context.db` (SQLite FTS5). Cách làm theo ý tưởng của [context-mode](https://github.com/mksglu/context-mode): nội dung đầy đủ nằm trên máy, agent chỉ nhận đoạn khớp với điều nó hỏi nên cửa sổ ngữ cảnh không bị lấp bởi cả tệp.

| Việc | Cách hub làm |
| --- | --- |
| Cắt đoạn | Mỗi đoạn tối đa 4 KB, theo mục Markdown, không cắt ngang khối mã vừa một đoạn. |
| Tìm | Hai bảng FTS5: bảng từ (không phân biệt dấu tiếng Việt, "dang nhap" khớp "đăng nhập") và bảng trigram (khớp một phần tên, "OtpTok" khớp `verifyOtpToken`). Xếp hạng BM25, gộp bằng Reciprocal Rank Fusion. Mỗi đoạn trả về tối đa 800 byte. |
| Chạy lệnh (`ctx_execute`, `ctx_batch`) | Agent chạy lệnh shell hoặc Python trong thư mục dự án qua MCP. Đầu ra tối đa 16 KB quay về nguyên vẹn; dài hơn thì vào chỉ mục và agent nhận các đoạn khớp với `intent`. Chuỗi giống bí mật bị che. Giao diện web không có chức năng này. |
| Tiếp tục phiên (`ctx_resume`) | Một khối trạng thái tối đa 2 KB cho mỗi dự án: Git, ghi chú, phiên chat gần đây, tệp ngữ cảnh. |
| Thống kê (`ctx_stats`) | Số nguồn, số đoạn và tỉ lệ dữ liệu đã giữ ngoài ngữ cảnh. |
| Kiểm tra (`ctx_doctor`) | Python, Git, SQLite FTS5, thư mục dữ liệu, chỉ mục, sao lưu, Ollama. Cũng hiện ở trang Hệ thống. |

Trong giao diện, gõ vào ô tìm trên thanh ứng dụng hoặc mở trang **Ngữ cảnh**. Chỉ mục không được đẩy đi đâu; xóa `data/context.db` rồi bấm **Lập chỉ mục lại** để dựng lại từ bản sao lưu.

Hub chỉ mượn ý tưởng của context-mode và viết lại bằng thư viện chuẩn Python. Những phần không mang sang: hook chặn công cụ của agent, tải và lập chỉ mục trang web, bộ đếm token.

## Đồng bộ khi không mở giao diện

Giao diện web tự đồng bộ và sao lưu theo chu kỳ khi đang chạy. Để làm cả hai khi không mở giao diện, cài tác vụ nền của macOS:

```sh
scripts/register-sync-task.sh             # xem trước, không thay đổi gì
scripts/register-sync-task.sh --register  # cài
scripts/register-sync-task.sh --remove    # gỡ
```

Lần chạy đầu, macOS có thể hỏi quyền truy cập thư mục Documents cho `python3`.

## Dùng với Claude Code

`.mcp.json` khai báo máy chủ `projects`. Mở Claude Code tại thư mục này và chấp nhận máy chủ khi được hỏi, rồi có thể nói "dự án nào đang ở sau remote?", "ghi chú cho dự án hsk: …" hoặc "tìm trong lịch sử chat của các dự án xem đã xử lý lỗi đăng nhập thế nào". Danh sách công cụ ở [servers/projects/README.md](servers/projects/README.md).

## Cấu trúc

| Đường dẫn | Nội dung |
| --- | --- |
| `Local Hub.command` | Tệp khởi chạy: bật máy chủ và mở trình duyệt. |
| `run.py` | Điểm vào cho web, `sync`, `status` và `mcp`. |
| `servers/projects/` | Lõi nghiệp vụ và máy chủ MCP, kèm kiểm thử. |
| `app/` | Máy chủ web và giao diện (`app/static/`), viết bằng React và Radix Themes, màu đen trắng với xanh dương phụ trợ (thanh ứng dụng, thanh điều hướng trên, nút hành động nổi, snackbar). Thư viện lưu sẵn trong `app/static/vendor/`, nên giao diện chạy được khi không có mạng. |
| `config/hub.json` | Thư mục gốc, cổng, danh sách bỏ qua, chu kỳ đồng bộ. Không chứa bí mật. |
| `data/` | Trạng thái do hub sinh ra: `state.json`, `context.db` (chỉ mục ngữ cảnh), `sync-run.log`, `backup-run.log` và repo sao lưu `context-backup/`. Git bỏ qua. |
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
