# Yami Discord Bot

## Prefix
Prefix được đặt cố định là dấu chấm: `.`

Ví dụ: `.help`, `.ping`, `.clear 5`

## Cài đặt trên SillyDev
1. Giải nén ZIP.
2. Đưa thư mục `bot` lên máy chủ, để có đường dẫn ` /home/container/bot/main.py `.
3. Đưa `requirements-bot.txt` vào thư mục gốc `/home/container/`.
4. Đặt biến môi trường `DISCORD_TOKEN` bằng token bot của bạn.
5. Đặt `PY_FILE=bot/main.py` nếu bảng Startup yêu cầu biến này.
6. Khởi động lại bot.

Bật **Message Content Intent** và **Server Members Intent** trong Discord Developer Portal.
Không chia sẻ bot token với người khác.
