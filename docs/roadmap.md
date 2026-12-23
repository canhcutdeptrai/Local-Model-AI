# Lộ trình

Danh sách hướng đi, không phải lịch. Mỗi mục chỉ làm khi có nhu cầu thật.

## Đã có

- [x] Lõi `projects` dùng chung cho MCP, web và dòng lệnh
- [x] Đồng bộ Git an toàn theo chu kỳ, có nhật ký lượt chạy và sự kiện
- [x] Ghi chú và tài liệu tham khảo cho từng dự án
- [x] Giao diện web bằng Radix Themes: Tổng quan, Dự án, Hoạt động, Hệ thống
- [x] Tệp khởi chạy `Local Hub.command`
- [x] Sao lưu ngữ cảnh và lịch sử chat (Claude Code, Codex) của từng dự án lên repo GitHub riêng
- [x] Script cài tác vụ nền launchd

- [x] Xem trước tệp ngữ cảnh và lịch sử chat dạng Markdown trong giao diện
- [x] Tệp `shared-context.md` để dự án này lấy dữ liệu của dự án khác
- [x] Nút bật Qwen, tự sao lưu khi ngữ cảnh hoặc lịch sử chat thay đổi

## Có thể làm tiếp

- Dùng Qwen tóm tắt từng phiên chat và ghi tóm tắt vào bản sao lưu.

- Chọn thư mục gốc và danh sách bỏ qua ngay trong giao diện, thay cho sửa `config/hub.json`.
- Cập nhật submodule và Git LFS sau khi fast-forward.
- Tìm kiếm trong ghi chú và lịch sử chat đã sao lưu của mọi dự án.
- Sao lưu thêm lịch sử của Cursor và các công cụ AI khác.
- Thông báo của macOS khi một dự án lỗi đồng bộ hoặc lệch nhánh.
- Thêm máy chủ MCP khác trong `servers/` khi hub cần quản lý thứ khác ngoài dự án Git.

## Không làm

- Tự gộp nhánh lệch, tự stash hoặc tự đẩy. Những việc này cần người quyết định.
- Framework hay hệ thống plugin. Mỗi máy chủ trong `servers/` được viết tay cho đúng một việc.
