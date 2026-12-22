# Yami - Discord Server Management

Yami gồm bot Discord (SillyDev) và dashboard web (Render).

## Cấu trúc
- `bot/`: Discord bot dùng discord.py
- `web/`: Flask dashboard health/status starter
- `requirements-bot.txt`, `requirements-web.txt`
- `.env.example`

## Lưu ý
Không đưa token Discord, secret hoặc DATABASE_URL lên GitHub. Thêm chúng trong Environment Variables của dịch vụ hosting.

## Bot
Build/install: `pip install -r requirements-bot.txt`
Start: `python bot/main.py`

## Web
Build/install: `pip install -r requirements-web.txt`
Start: `gunicorn web.app:app`

Dashboard hiện là bộ khung ban đầu; phần đăng nhập Discord OAuth2 và trang cấu hình sẽ được bổ sung ở các bước tiếp theo.
