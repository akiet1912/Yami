# Yami - Discord Server Management

Yami gồm Discord bot (`discord.py`) và dashboard web (`Flask`) dùng chung PostgreSQL.

## Cấu trúc
- `Yami-prefix-dot/bot/main.py`: Discord bot, prefix mặc định `.`
- `web/app.py`: Dashboard, Discord OAuth2, chọn server và cấu hình tính năng
- `requirements-bot.txt`, `requirements-web.txt`: dependencies riêng
- `.env.example`: biến môi trường mẫu

## Cấu hình môi trường
Sao chép `.env.example` thành `.env` và điền:
- `DISCORD_TOKEN`
- `DATABASE_URL` (cùng một URL cho bot và web)
- `WEB_SECRET_KEY`
- `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`
- `DISCORD_REDIRECT_URI` phải trùng Redirect URI trong Discord Developer Portal.

Không commit `.env` hoặc chia sẻ token/secret.

## Discord Developer Portal
Trong OAuth2, thêm Redirect URI chính xác, ví dụ `https://YOUR-DASHBOARD-DOMAIN/callback`.
Bot cần bật **Server Members Intent** và **Message Content Intent** trong Bot > Privileged Gateway Intents. Mời bot với quyền cần thiết và OAuth2 scope `bot` + `applications.commands`.

## Chạy bot
```bash
pip install -r requirements-bot.txt
python Yami-prefix-dot/bot/main.py
```

## Chạy dashboard local
```bash
pip install -r requirements-web.txt
python -m web.app
```
Dashboard mặc định tại `http://127.0.0.1:5000`.

Production web start:
```bash
gunicorn web.app:app
```

## Tính năng nền tảng hiện có
- Discord OAuth2 login (`identify`, `guilds`)
- Chỉ hiển thị server người dùng sở hữu hoặc có quyền Manage Server
- Bật/tắt welcome, logging, anti-spam, leveling, ticket, giveaway
- Lưu cấu hình vào PostgreSQL để bot đọc trực tiếp
- Bot xử lý anti-spam cơ bản và welcome/log khi thành viên tham gia

Các mục leveling, ticket, giveaway hiện mới có cờ cấu hình nền tảng; chức năng hoàn chỉnh sẽ được triển khai ở các giai đoạn tiếp theo.
