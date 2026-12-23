# Local Hub

Local Hub quản lý các dự án trong thư mục cha (`Documents`): theo dõi trạng thái Git, tự cập nhật từ remote, lưu ghi chú và tài liệu tham khảo của từng dự án, và sao lưu ngữ cảnh cùng lịch sử chat AI của từng dự án lên một repo GitHub riêng. Chạy `python3 run.py` từ thư mục gốc và mở `http://127.0.0.1:8766` để xem giao diện, hoặc nhấp đúp `Local Hub.command`. Kiến trúc và lý do nằm trong `docs/architecture.md`.

## Cấu trúc

| Đường dẫn | Vai trò |
| --- | --- |
| `servers/projects/src/projects_mcp/` | Lõi nghiệp vụ: `hub.py` (dự án, lượt đồng bộ, ghi chú, lượt sao lưu), `gitops.py` (lệnh Git trên dự án), `backup.py` (gom ngữ cảnh và lịch sử chat, tệp dùng chung, commit và đẩy repo sao lưu), `qwen.py` (bật và tắt model Qwen qua Ollama), `store.py` (trạng thái), `config.py`, `server.py` (MCP qua stdio), `cli.py`. |
| `app/server.py`, `app/static/` | Máy chủ web và giao diện. Chỉ gọi `Hub`, không chứa quy tắc nghiệp vụ. |
| `run.py` | Điểm vào: web (mặc định), `sync`, `status`, `mcp`. |
| `Local Hub.command` | Tệp khởi chạy bằng Terminal: bật máy chủ rồi mở trình duyệt. |
| `app/static/vendor/` | React, Radix Themes, Radix Icons và htm, lưu sẵn trên máy. Không sửa tay. |
| `config/hub.json` | Thiết lập, được Git theo dõi, không chứa bí mật. |
| `data/` | Trạng thái do hub sinh ra (`state.json`, `sync-run.log`), Git bỏ qua. |
| `scripts/register-sync-task.sh` | Cài hoặc gỡ tác vụ nền launchd. |

## Quy tắc

- **Logic nghiệp vụ nằm trong `servers/projects`.** Web, dòng lệnh và MCP là các cửa vào mỏng. Khi thêm một khả năng, viết nó trong `Hub` rồi mới nối vào các cửa vào.
- **Chỉ dùng thư viện chuẩn Python 3.9.** Không thêm gói phụ thuộc hay bước build. Máy không có Node, nên giao diện viết bằng `htm` thay cho JSX và nạp thư viện từ `app/static/vendor/`.
- **Đồng bộ Git trên dự án chỉ dùng `git fetch` và `git merge --ff-only`.** Không thêm lệnh ghi đè thay đổi trên máy. `commit`, `pull --rebase` và `push` chỉ được chạy trong repo sao lưu của hub (`backup.py`), không bao giờ trong thư mục dự án. Khi sửa `gitops.py`, kiểm thử với repo sạch, repo có tệp sửa dở và repo lệch nhánh.
- **Giữ dữ liệu trên máy, trừ bản sao lưu.** Hub chỉ lắng nghe trên `127.0.0.1`. Kết nối ra ngoài duy nhất là Git: tải thay đổi của dự án, và đẩy repo sao lưu lên địa chỉ người dùng đặt trong `backup.remote`.
- **Hub không ghi vào thư mục dự án.** Tệp dùng chung `shared-context.md` nằm trong thư mục sao lưu; người dùng tự dán dòng trỏ tới nó vào dự án.
- **Qwen chỉ gọi Ollama trên `127.0.0.1`.** Hub chỉ tắt máy chủ Ollama do chính nó bật.
- **Tệp Markdown xem trước được dựng với `html: false`.** Không bật HTML thô trong `markdown-it`, vì lịch sử chat là nội dung không tin cậy.
- **Sao lưu không được làm lộ bí mật.** Phiên chat chỉ chép lời người dùng và lời trợ lý, đã che chuỗi giống bí mật. Tệp ngữ cảnh khớp mẫu bí mật thì không chép. Không đẩy lên repo công khai. Khi thêm nguồn sao lưu mới, cho nó đi qua `Collection.add_context` hoặc `add_chat`. Trang không nạp script, CSS hay phông chữ từ CDN.
- **Sửa trạng thái qua `Store.update`.** Web, MCP và dòng lệnh là các tiến trình riêng cùng ghi `data/state.json`.
- **Không tự cài tác vụ nền.** Chỉ chạy `scripts/register-sync-task.sh --register` khi người dùng yêu cầu.

## Kiểm thử

- Chạy `python3 -m unittest discover -s servers/projects/tests` sau mỗi thay đổi trong `servers/projects`.
- Khi thử giao diện hoặc API, chạy `python3 run.py --port 8791 --root <thư mục thử> --data <thư mục tạm> --config <tệp cấu hình tạm> --no-sync --claude-home <thư mục giả> --codex-home <thư mục giả>` để không đụng vào dự án, dữ liệu, cấu hình và lịch sử chat thật.

## Khi sửa giao diện

- Giao diện là một ứng dụng React trong `app/static/app.js`, dùng [Radix Themes](https://www.radix-ui.com/themes) cho thành phần và [Radix Icons](https://www.radix-ui.com/icons) cho biểu tượng. `app/static/style.css` chỉ chứa bố cục riêng của hub (khung trang, thanh bên, danh sách `.rows`, quy tắc cho màn hình hẹp).
- Dùng thành phần Radix trước khi tự viết: `Button`, `IconButton`, `Badge`, `Card`, `Callout`, `Table`, `DataList`, `Switch`, `Select`, `SegmentedControl`, `TextField`, `TextArea`, `Tooltip`. Trong `app.js` đã có sẵn `Panel`, `Tone`, `SyncButton`, `Fact`, `PageHead` để dùng lại.
- Trong `style.css`, lấy màu, khoảng cách và bo góc từ biến của Radix (`--gray-a5`, `--accent-9`, `--space-3`, `--radius-3`). Không viết mã màu cố định, để chế độ sáng và tối luôn khớp.
- Với thành phần Radix dùng `className`, với thẻ HTML thường trong `htm` dùng `class`.
- Giữ nội dung giao diện bằng tiếng Việt. Khi sửa bố cục, xem lại ở chế độ sáng và tối, trên màn hình rộng và hẹp (dưới 760px thanh bên chuyển thành thanh trên), kiểm tra trạng thái focus và thao tác bằng bàn phím.
- Trên nút đang chạy đồng bộ, dùng `aria-disabled` thay cho `disabled` để focus không bị mất. Đặt `key` ổn định cho mỗi dòng trong danh sách.
- Cập nhật thư viện trong `vendor/`: tải bản gói sẵn (ESM) của phiên bản mới, đổi các `import` từ `"react"`, `"react-dom"`, `"react/jsx-runtime"` sang đường dẫn tương đối trong `vendor/`, và cập nhật `LICENSES.txt`. Phiên bản hiện tại: React 19.3.1, Radix Themes 3.3.0, Radix Icons 1.3.2, htm 3.1.1, markdown-it 14.1.0.

## Skills giao diện

Thêm một dòng cho mỗi skill. Dùng tên trong trường `name` của `SKILL.md` và mô tả loại công việc mà skill hỗ trợ. Codex nên đọc `SKILL.md` của skill liên quan trước khi áp dụng.

| Tên skill | Nguồn GitHub | `SKILL.md` trong dự án | Khi nào dùng |
| --- | --- | --- | --- |
| `ui-ux-pro-max` | [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | `.agents/skills/ui-ux-pro-max/SKILL.md` | Rà soát bố cục, typography, responsive và khả năng truy cập. Màu sắc và thành phần theo Radix Themes. |

## Thêm skill từ GitHub

1. Mở thư mục skill trên GitHub và kiểm tra thư mục đó có `SKILL.md`. Dùng URL của thư mục skill trong bảng.
2. Tải hoặc sao chép toàn bộ thư mục skill vào `.agents/skills/` ở thư mục gốc, gồm các tệp tài nguyên đi kèm. Có thể nhờ Codex bằng câu lệnh mẫu dưới đây.

   > Dùng `$skill-installer` để cài skill từ URL GitHub này vào `.agents/skills/` của dự án (`--dest .agents/skills`), rồi cập nhật bảng trong `AGENTS.md`. URL của tôi là `<URL thư mục skill>`.

3. Kiểm tra dự án có `.agents/skills/<thư-mục-skill>/SKILL.md`. Sau khi cài, có thể gọi skill trong Codex IDE bằng cách nhập `$` rồi chọn tên skill. Nếu skill chưa xuất hiện, mở lại phiên Codex từ thư mục gốc.

URL trong bảng ghi lại nguồn để tiện cập nhật. Codex nạp skill từ thư mục cục bộ sau khi cài đặt.

[Hướng dẫn Codex Skills](https://learn.chatgpt.com/docs/build-skills) · [Hướng dẫn AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
