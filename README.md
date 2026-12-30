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
- `DATABASE_URL` phải là **External Database URL** lấy tại Render > PostgreSQL > Connect (không dùng Internal Database URL vì SillyDev nằm ngoài mạng nội bộ Render). Có thể dùng cùng database với dashboard; giữ nguyên URL đầy đủ, không đăng công khai.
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


## Event và role có thời hạn

Bật **Hệ thống Event** trong Dashboard. Quản trị viên dùng:

- `.event create Tên Event | Mô tả` — đăng Event có nút THAM GIA và ĐÓNG ĐĂNG KÝ; không giới hạn số người.
- Thành viên nhấn THAM GIA để vào danh sách; nhấn lại để rời khi Event còn mở.
- Người tạo hoặc người có cấp role cao hơn người tạo (quản trị viên có Manage Server cũng được) có thể đóng đăng ký bằng nút hoặc `.event close ID`.
- Khi đóng, bot khóa nút và gửi danh sách cuối cùng. Dữ liệu tham gia được lưu PostgreSQL.
- `.event winner ID @thành_viên ...` — chọn một hoặc nhiều người đã tham gia; bot cấp role `🏆 — EVENT WINNER` trong 7 ngày.
- `.yamirole event ROLE_ID` — cấu hình role Event winner nếu tên role khác mặc định.
- Giveaway winner được cấp `🎁 — GIVEAWAY WINNER` trong 3 ngày nếu role tồn tại; có thể cấu hình bằng `.yamirole giveaway ROLE_ID`.
- `.rolegrant @thành_viên @role SỐ_NGÀY` — cấp một role tùy chỉnh (ví dụ VIP) với timer độc lập. Cấp lại cùng role sẽ làm mới hạn của role đó, không ảnh hưởng role khác.
- Role `💎 — BOOSTER` (hoặc `BOOSTER`) được tự cấp khi thành viên bắt đầu boost và gỡ khi boost kết thúc; role này không dùng timer.

Yami cần quyền **Manage Roles**, và role Yami phải nằm cao hơn mọi role mà bot cần cấp/gỡ. Các role mặc định cần tạo trong Discord trước khi dùng. Sao lưu PostgreSQL trước khi deploy bản cập nhật.


## Sửa kết nối PostgreSQL cho bot chạy ngoài Render
Bản bot này tự chuẩn hóa `postgres://`/`postgresql://`, bật SSL bắt buộc khi kết nối PostgreSQL, thử kết nối lại tối đa 5 lần và in hostname (không in mật khẩu). Nếu hostname không phân giải được, log sẽ nói rõ cần External Database URL. Không cần sửa code để đổi URL: thay biến `DATABASE_URL` trong SillyDev Startup/Variables.
