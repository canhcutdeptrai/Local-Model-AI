# Kiến trúc

Local Hub theo mô hình của dự án `personal-assistant`: **một lõi nghiệp vụ dạng MCP server, nhiều cửa vào mỏng**. Lõi nằm trong `servers/projects/`. Giao diện web, dòng lệnh, tác vụ nền và Claude Code đều gọi cùng lõi đó.

```
 Trình duyệt        Claude Code         Terminal / launchd
     |                   |                      |
 app/server.py     run.py mcp (stdio)     run.py sync | status
     |                   |                      |
     +-------------------+----------------------+
                         |
            servers/projects  (projects_mcp)
            hub.py  ->  gitops.py  ->  git fetch, git merge --ff-only
              |
       config.py, store.py
              |
   config/hub.json      data/state.json, data/sync-run.log
                        data/context-backup/  ->  git push  ->  repo GitHub riêng
```

## Các quyết định

### Logic nghiệp vụ chỉ nằm trong `servers/projects`
`app/server.py` chỉ phục vụ tệp tĩnh và chuyển yêu cầu sang `Hub`. Dòng lệnh và máy chủ MCP cũng vậy. Nhờ đó một quy tắc như "không cập nhật dự án đang sửa dở" được viết và kiểm thử một lần, và mọi cửa vào đều tuân theo.

### Chỉ dùng thư viện chuẩn
Máy không có `uv` hay gói `mcp`, và hub cần chạy được bằng `python3` có sẵn của macOS (3.9). Vì vậy `server.py` tự xử lý JSON-RPC của MCP qua stdio, cấu hình dùng JSON thay cho YAML, kiểm thử dùng `unittest`. Đổi lại, máy chủ MCP chỉ hỗ trợ công cụ (không có resource hay prompt).

### Giao diện Radix không cần bước build
Giao diện dùng React, Radix Themes và Radix Icons. Máy không có Node, nên các thư viện được lưu sẵn dưới dạng ESM trong `app/static/vendor/` và `app.js` viết bằng `htm` thay cho JSX. Trình duyệt nạp thẳng các tệp này từ máy chủ của hub, không qua CDN.

### `config/` tách khỏi `data/`
`config/hub.json` là thiết lập do người dùng quyết định, không chứa bí mật và được Git theo dõi. `data/` là trạng thái do hub sinh ra (ghi chú, nhật ký, kết quả đồng bộ) và bị Git bỏ qua.

### Nhiều tiến trình dùng chung một tệp trạng thái
Web, MCP và dòng lệnh là các tiến trình riêng. Mỗi lần sửa, `Store.update` khóa `data/.lock`, đọc lại `state.json` từ đĩa rồi mới ghi, nên không tiến trình nào ghi đè thay đổi của tiến trình khác. Lịch đồng bộ dựa trên `lastRound` trong tệp này, nên giao diện web và tác vụ nền không chạy trùng lượt.

### Đồng bộ Git chỉ tiến, không ghi đè
Hub chạy `git fetch`, rồi `git merge --ff-only` khi nhánh không có commit riêng. Lượt theo lịch bỏ qua dự án có tệp đã theo dõi đang sửa dở. Đồng bộ bằng tay vẫn thử, và Git tự từ chối khi thay đổi trên máy trùng tệp. Hub không chạy `reset`, `rebase`, `stash` hay `push`, và không hỏi mật khẩu.

### Sao lưu ngữ cảnh và lịch sử chat theo mẫu của `personal-assistant`
Dự án tham chiếu có script chép memory của Claude vào một repo Git, quét bí mật, commit, `pull --rebase`, `push`, chạy theo lịch và ghi một dòng `OK`/`FAILED` cho mỗi lượt. `backup.py` giữ đúng quy trình đó và mở rộng nguồn: ngoài memory còn có tệp ngữ cảnh của dự án, ghi chú trong hub và lịch sử chat của Claude Code, Codex, tất cả xếp theo từng dự án trong thư mục gốc.

Khác với bản gốc ở ba điểm. Phiên chat được chép thành Markdown chỉ gồm lời người dùng và lời trợ lý, vì tệp gốc nặng hàng chục MB và chứa kết quả công cụ. Chuỗi giống bí mật trong phiên chat được che thay vì bỏ cả phiên. Hub chỉ `git add` thư mục của máy mình và từ chối đẩy lên repo công khai.

Hook nhắc lưu memory (`memory_audit_hook.py`) của dự án tham chiếu không được mang sang: nó chỉ tác động lên phiên Claude Code mở trong chính repo đó, không liên quan đến việc sao lưu.

### Qwen là công tắc cho chế độ theo dõi
Bật Qwen trong giao diện làm hai việc: nạp model qua Ollama, và chạy một luồng so dấu vết (thời điểm sửa, kích thước) của các tệp ngữ cảnh và phiên chat. Dấu vết đổi thì hub sao lưu, cách nhau ít nhất 5 phút để không tạo quá nhiều commit trong lúc đang chat. Model chưa xử lý nội dung sao lưu; việc để dành là tóm tắt phiên chat bằng model trên máy, giống cách dự án tham chiếu tóm tắt cuộc họp.

### Chỉ lắng nghe trên máy
Máy chủ web gắn vào `127.0.0.1`, kiểm tra tiêu đề `Host` và `Origin`. Kết nối ra ngoài duy nhất là Git: tải thay đổi của dự án và đẩy repo sao lưu lên địa chỉ người dùng đã đặt.

## Ngoài phạm vi

- Chat với model trong giao diện. Hub chỉ bật, tắt Qwen; Claude Code dùng hub qua MCP.
- Đẩy thay đổi của dự án lên remote, tạo commit trong dự án hay giải quyết xung đột.
- Khôi phục ngữ cảnh hay lịch sử chat từ bản sao lưu về Claude Code hoặc Codex. Sao lưu chỉ đi một chiều.
- Nhiều người dùng hoặc truy cập từ máy khác.
