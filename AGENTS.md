# Local Hub

Local Hub quản lý các dự án trong thư mục cha (`Documents`): theo dõi trạng thái Git, tự cập nhật từ remote, lưu ghi chú và tài liệu tham khảo của từng dự án, sao lưu ngữ cảnh cùng lịch sử chat AI của từng dự án lên một repo GitHub riêng, và lập chỉ mục toàn văn để người dùng lẫn agent tìm lại đúng đoạn cần. Chạy `python3 run.py` từ thư mục gốc và mở `http://127.0.0.1:8766` để xem giao diện, hoặc nhấp đúp `Local Hub.command`. Kiến trúc và lý do nằm trong `docs/architecture.md`.

## Cấu trúc

| Đường dẫn | Vai trò |
| --- | --- |
| `servers/projects/src/projects_mcp/` | Lõi nghiệp vụ: `hub.py` (dự án, lượt đồng bộ, ghi chú, lượt sao lưu), `gitops.py` (lệnh Git trên dự án), `backup.py` (gom ngữ cảnh và lịch sử chat, tệp dùng chung, commit và đẩy repo sao lưu), `context.py` (chỉ mục SQLite FTS5: cắt đoạn, tìm, chạy lệnh có giới hạn đầu ra), `qwen.py` (bật và tắt model Qwen qua Ollama), `store.py` (trạng thái), `config.py`, `server.py` (MCP qua stdio), `cli.py`. |
| `app/server.py`, `app/static/` | Máy chủ web và giao diện. Chỉ gọi `Hub`, không chứa quy tắc nghiệp vụ. |
| `run.py` | Điểm vào: web (mặc định), `sync`, `status`, `mcp`. |
| `Local Hub.command` | Tệp khởi chạy bằng Terminal: bật máy chủ rồi mở trình duyệt. |
| `app/static/vendor/` | React, Radix Themes, Radix Icons và htm, lưu sẵn trên máy. Không sửa tay. |
| `config/hub.json` | Thiết lập, được Git theo dõi, không chứa bí mật. |
| `data/` | Trạng thái do hub sinh ra (`state.json`, `context.db`, `sync-run.log`), Git bỏ qua. |
| `scripts/register-sync-task.sh` | Cài hoặc gỡ tác vụ nền launchd. |
| `docs/LOCAL-HUB.md` | Tệp người dùng chép vào dự án khác để agent ở đó dùng hub qua MCP. Khi đổi tên hoặc tham số công cụ `ctx_*`, cập nhật tệp này. |

## Quy tắc

- **Logic nghiệp vụ nằm trong `servers/projects`.** Web, dòng lệnh và MCP là các cửa vào mỏng. Khi thêm một khả năng, viết nó trong `Hub` rồi mới nối vào các cửa vào.
- **Chỉ dùng thư viện chuẩn Python 3.9.** Không thêm gói phụ thuộc hay bước build. Máy không có Node, nên giao diện viết bằng `htm` thay cho JSX và nạp thư viện từ `app/static/vendor/`.
- **Đồng bộ Git trên dự án chỉ dùng `git fetch`, `git merge --ff-only`, và `git push` không force khi dự án bật Tự động push.** Không thêm lệnh ghi đè thay đổi trên máy hay trên remote. Tự động push mặc định tắt. Dự án bị vô hiệu hóa (`enabled: false`) không được chạy lệnh Git nào với remote, kể cả khi đồng bộ bằng tay hoặc qua MCP. `commit`, `pull --rebase` và `push` chỉ được chạy trong repo sao lưu của hub (`backup.py`), không bao giờ trong thư mục dự án. Khi sửa `gitops.py`, kiểm thử với repo sạch, repo có tệp sửa dở, repo lệch nhánh và repo có commit chưa đẩy.
- **Giữ dữ liệu trên máy, trừ bản sao lưu.** Hub chỉ lắng nghe trên `127.0.0.1`. Kết nối ra ngoài duy nhất là Git: tải thay đổi của dự án, và đẩy repo sao lưu lên địa chỉ người dùng đặt trong `backup.remote`.
- **Hub không ghi vào thư mục dự án.** Tệp dùng chung `shared-context.md` nằm trong thư mục sao lưu; người dùng tự dán dòng trỏ tới nó vào dự án.
- **Qwen chỉ gọi Ollama trên `127.0.0.1`.** Hub chỉ tắt máy chủ Ollama do chính nó bật.
- **Tệp Markdown xem trước được dựng với `html: false`.** Không bật HTML thô trong `markdown-it`, vì lịch sử chat là nội dung không tin cậy.
- **Sao lưu không được làm lộ bí mật.** Phiên chat chỉ chép lời người dùng và lời trợ lý, đã che chuỗi giống bí mật. Tệp ngữ cảnh khớp mẫu bí mật thì không chép. Không đẩy lên repo công khai. Khi thêm nguồn sao lưu mới, cho nó đi qua `Collection.add_context` hoặc `add_chat`. Trang không nạp script, CSS hay phông chữ từ CDN.
- **Chỉ mục ngữ cảnh chỉ nằm trên máy.** `data/context.db` không được đẩy đi đâu. Nội dung vào chỉ mục phải đi qua bản sao lưu (đã che bí mật) hoặc qua `mask_secrets`. `ctx_execute` và `ctx_batch` chỉ có ở MCP qua stdio; không thêm đường chạy lệnh vào API web, và không chạy lệnh trong dự án bị vô hiệu hóa. Hub dùng ý tưởng của context-mode (giấy phép Elastic 2.0), không chép mã của nó.
- **Sửa trạng thái qua `Store.update`.** Web, MCP và dòng lệnh là các tiến trình riêng cùng ghi `data/state.json`.
- **Không tự cài tác vụ nền.** Chỉ chạy `scripts/register-sync-task.sh --register` khi người dùng yêu cầu.

## Kiểm thử

- Chạy `python3 -m unittest discover -s servers/projects/tests` sau mỗi thay đổi trong `servers/projects`.
- Khi thử giao diện hoặc API, chạy `python3 run.py --port 8791 --root <thư mục thử> --data <thư mục tạm> --config <tệp cấu hình tạm> --no-sync --claude-home <thư mục giả> --codex-home <thư mục giả>` để không đụng vào dự án, dữ liệu, cấu hình và lịch sử chat thật.

## Khi sửa giao diện

- Giao diện là một ứng dụng React trong `app/static/app.js`. Bố cục: thanh ứng dụng có ô tìm kiếm (`.appbar`, `.searchbar`), thanh điều hướng trên dạng tab cho mọi trang (`.topnav`), thanh điều hướng dưới trên màn hình hẹp, snackbar (`.snackbar`), thẻ có viền, chip trạng thái và tab. Thành phần bên trong là [Radix Themes](https://www.radix-ui.com/themes), biểu tượng là [Radix Icons](https://www.radix-ui.com/icons). `app/static/style.css` chứa khung đó, danh sách `.rows` và quy tắc cho màn hình hẹp.
- Dùng thành phần Radix trước khi tự viết: `Button`, `IconButton`, `Badge`, `Card`, `Callout`, `Table`, `DataList`, `Switch`, `Select`, `SegmentedControl`, `TextField`, `TextArea`, `Tooltip`. `Tabs`. Trong `app.js` đã có sẵn `Panel`, `Tone`, `SyncButton`, `Fact`, `PageHead`, `SearchPanel` để dùng lại. Thẻ dùng `variant="surface"` (viền, không bóng), chip dùng `Tone` (bo tròn hẳn).
- **Màu: đen và trắng là chủ đạo, xanh dương là phụ trợ, đỏ chỉ cho lỗi.** `Theme` đặt `accentColor="blue"` và `grayColor="gray"`. Không có nút «Đồng bộ tất cả» trên giao diện: đồng bộ mọi dự án chạy theo lịch, qua `python3 run.py sync` hoặc công cụ MCP `sync_all`. Nút chính (`solid`) và nút phụ (`soft`, `outline`) đều dùng `color="gray" highContrast`, nên nút chính đen ở chế độ sáng và trắng ở chế độ tối. Xanh dương chỉ dành cho liên kết, mục đang chọn (tab, cây tệp), focus, công tắc đang bật và chip `accent` (việc đang chạy). Chip qua `Tone`: `attention` là chip đen đặc, `success` xám nhạt, `secondary` viền xám, `danger` đỏ. Không dùng amber, green hay màu nhấn khác.
- Trong `style.css`, lấy màu, khoảng cách và bo góc từ biến của Radix (`--gray-a5`, `--gray-12`, `--accent-9`, `--space-3`, `--radius-3`). Không đặt mã màu cố định. Khối `--md-*` ở đầu tệp chỉ giữ kích thước khung và hai biến màu thanh ứng dụng trỏ tới biến Radix.
- **Căn lề:** thanh ứng dụng, hàng tab, nội dung trang và snackbar dùng chung lề `--md-gutter` (cột rộng tối đa `--md-content`, 1280px), nên mép trái và mép phải của mọi thứ thẳng hàng. Trang mới chỉ cần nằm trong `.page`. Tiêu đề thẻ (`Panel`) cao bằng một nút để các thẻ cạnh nhau thẳng hàng. Chữ trên nút và tab viết thường, không viết hoa toàn bộ.
- Mục Ngữ cảnh là trình duyệt tệp (`Browser`): cây tệp theo dự án bên trái (`FileTree`), nội dung bên phải. Tệp hiện trong khung `.file-box` có hai chế độ Xem trước và Mã nguồn; phiên chat tách thành từng lượt (`ChatView`). Bảng Dự án không có cột công tắc hay nút đồng bộ: đồng bộ ngay, bật tắt tự pull, tự push và vô hiệu hóa nằm trong menu ⋯ và tab Cài đặt của dự án.
- Với thành phần Radix dùng `className`, với thẻ HTML thường trong `htm` dùng `class`.
- Giữ nội dung giao diện bằng tiếng Việt. Khi sửa bố cục, xem lại ở chế độ sáng và tối, trên màn hình rộng và hẹp (dưới 760px thanh điều hướng trên chuyển thành thanh điều hướng dưới, mục Hệ thống lên thanh ứng dụng; dưới 900px cây tệp của mục Ngữ cảnh gập thành nút Duyệt tệp), kiểm tra trạng thái focus và thao tác bằng bàn phím.
- Thông báo ngắn gọi qua `announce`/`setLive`, hiện trong snackbar và tự ẩn sau 6 giây. Lỗi cần người dùng xử lý thì dùng `Callout` có `role="alert"`.
- Trên nút đang chạy đồng bộ, dùng `aria-disabled` thay cho `disabled` để focus không bị mất. Đặt `key` ổn định cho mỗi dòng trong danh sách.
- Cập nhật thư viện trong `vendor/`: tải bản gói sẵn (ESM) của phiên bản mới, đổi các `import` từ `"react"`, `"react-dom"`, `"react/jsx-runtime"` sang đường dẫn tương đối trong `vendor/`, và cập nhật `LICENSES.txt`. Phiên bản hiện tại: React 19.3.1, Radix Themes 3.3.0, Radix Icons 1.3.2, htm 3.1.1, markdown-it 14.1.0.

## Skills giao diện

Thêm một dòng cho mỗi skill. Dùng tên trong trường `name` của `SKILL.md` và mô tả loại công việc mà skill hỗ trợ. Codex nên đọc `SKILL.md` của skill liên quan trước khi áp dụng.

| Tên skill | Nguồn GitHub | `SKILL.md` trong dự án | Khi nào dùng |
| --- | --- | --- | --- |
| `ui-ux-pro-max` | [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | `.agents/skills/ui-ux-pro-max/SKILL.md` | Rà soát bố cục, typography, responsive và khả năng truy cập. Bảng màu hiện tại lấy từ kết quả «Monochrome + blue accent» của skill, ánh xạ sang thang màu Radix. Thành phần theo Radix Themes. |

## Thêm skill từ GitHub

1. Mở thư mục skill trên GitHub và kiểm tra thư mục đó có `SKILL.md`. Dùng URL của thư mục skill trong bảng.
2. Tải hoặc sao chép toàn bộ thư mục skill vào `.agents/skills/` ở thư mục gốc, gồm các tệp tài nguyên đi kèm. Có thể nhờ Codex bằng câu lệnh mẫu dưới đây.

   > Dùng `$skill-installer` để cài skill từ URL GitHub này vào `.agents/skills/` của dự án (`--dest .agents/skills`), rồi cập nhật bảng trong `AGENTS.md`. URL của tôi là `<URL thư mục skill>`.

3. Kiểm tra dự án có `.agents/skills/<thư-mục-skill>/SKILL.md`. Sau khi cài, có thể gọi skill trong Codex IDE bằng cách nhập `$` rồi chọn tên skill. Nếu skill chưa xuất hiện, mở lại phiên Codex từ thư mục gốc.

URL trong bảng ghi lại nguồn để tiện cập nhật. Codex nạp skill từ thư mục cục bộ sau khi cài đặt.

[Hướng dẫn Codex Skills](https://learn.chatgpt.com/docs/build-skills) · [Hướng dẫn AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
