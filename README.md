# Yami Expanded — Bot + Dashboard

Bản mở rộng dựa trên ZIP bạn gửi. Giữ kiến trúc bot Discord + Flask dashboard + PostgreSQL dùng chung. Prefix cố định `.`.

## Tính năng đã triển khai
- OAuth2 Discord, chọn server mà tài khoản có quyền Manage Server.
- Dashboard bật/tắt: Welcome, Logging, Anti-Spam, Anti-Link, Anti-Caps, Auto Role, Leveling, Ticket.
- Dashboard cấu hình ID kênh chào mừng, kênh log, role tự động, ngưỡng spam, thời gian timeout và tỷ lệ chữ hoa.
- Bot: `.help`, `.ping`, `.clear`, `.kick`, `.ban`, `.timeout`, `.warn`, `.warnings`, `.rank`, `.ticket`, `.close`.
- Logging: thành viên vào/rời, tin nhắn sửa/xóa và hành động kiểm duyệt.
- PostgreSQL schema tự tạo và có migration `ADD COLUMN IF NOT EXISTS` cho database starter cũ.

## Cấu trúc
- `bot/main.py`
- `web/app.py`
- `requirements-bot.txt`
- `requirements-web.txt`
- `.env.example`

## SillyDev (Bot)
- Upload thư mục `bot/` để có `/home/container/bot/main.py`.
- Upload `requirements-bot.txt` vào thư mục gốc.
- Startup: `PY_FILE=bot/main.py`
- Variables: `DISCORD_TOKEN` và `DATABASE_URL`.
- `DATABASE_URL` phải là cùng database PostgreSQL mà dashboard dùng.
- Cài dependencies từ `requirements-bot.txt`, sau đó Restart.

## Render (Dashboard)
- Root Directory: để trống nếu repo root chính là thư mục chứa các file này; nếu upload vào thư mục con thì đặt đúng thư mục đó.
- Build Command: `pip install -r requirements-web.txt`
- Start Command: `gunicorn web.app:app`
- Environment: `DATABASE_URL`, `WEB_SECRET_KEY`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`, `COOKIE_SECURE=true`.
- Dùng cùng `DATABASE_URL` với bot.
- `DISCORD_REDIRECT_URI` phải trùng tuyệt đối Redirect URL trong Discord Developer Portal.

## Discord Developer Portal
- Bot intents: Server Members Intent, Message Content Intent.
- OAuth2 Redirects: thêm `https://TEN-DOMAIN-RENDER.onrender.com/callback`.
- Bot permissions tối thiểu theo tính năng: View Channels, Send Messages, Read Message History, Manage Messages, Moderate Members, Manage Roles, Manage Channels, Kick Members, Ban Members.
- Đặt role Yami cao hơn role mà bot cần cấp hoặc kiểm duyệt.

## Lưu ý
- Các tính năng ticket/leveling cần bot đang online và kết nối database.
- Anti-Link hiện gỡ URL và lời mời Discord; không có danh sách ngoại lệ domain trong bản này.
- Anti-Raid chưa tự động xử lý thành viên mới; không tự kick/ban hàng loạt. Có thể bổ sung cơ chế cảnh báo và xác minh riêng ở bản sau.
- Không đưa token/secret vào GitHub hoặc gửi trong chat.
- Backup database trước khi cập nhật bot và dashboard.


## Giveaway
Bật mục **Giveaway** trong Dashboard để cho phép tạo giveaway trên server.

- `.giveaway 1h 2 Nitro` — tạo giveaway kéo dài 1 giờ, chọn 2 người thắng.
- `.gwend <message_id>` — kết thúc giveaway sớm.
- `.gwreroll <message_id>` — quay lại người thắng từ những người tham gia còn lại.

Người tham gia nhấn reaction 🎉 dưới bài giveaway. Thời gian hỗ trợ dạng `10m`, `2h`, `1d` (tối đa 30 ngày); số người thắng từ 1 đến 20. Các lệnh quản lý giveaway yêu cầu quyền **Manage Server**. Bot tự kiểm tra và kết thúc giveaway định kỳ, dữ liệu được lưu trong PostgreSQL để tiếp tục sau khi bot khởi động lại.


## Khắc phục lỗi sau khi đăng nhập Discord
- Bản web đã bổ sung xử lý lỗi OAuth/Discord API/PostgreSQL và ghi traceback vào Logs thay vì chỉ hiện trang Internal Server Error chung.
- Trên Render kiểm tra đủ `WEB_SECRET_KEY`, `DATABASE_URL`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`.
- `DISCORD_REDIRECT_URI` phải giống tuyệt đối URL callback trong Discord Developer Portal, ví dụ `https://ten-app.onrender.com/callback` (không thêm dấu `/` ở cuối).
- Mở trang web bằng HTTPS và luôn dùng cùng một hostname; không đổi qua lại giữa domain `onrender.com` và custom domain trong lúc đăng nhập.
- Sau khi cập nhật code, Deploy lại dịch vụ web. Nếu vẫn lỗi, xem Logs để lấy traceback mới.
