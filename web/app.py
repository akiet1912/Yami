import os
import logging
import re
import secrets
from datetime import timedelta
from functools import wraps
from urllib.parse import urlencode

import psycopg
import requests
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template_string, request, session, url_for
from psycopg.rows import dict_row

load_dotenv()
logging.basicConfig(level=os.getenv('LOG_LEVEL', 'INFO').upper())
logger = logging.getLogger('yami.web')
app = Flask(__name__)
app.secret_key = os.getenv("WEB_SECRET_KEY", "")
if not app.secret_key:
    raise RuntimeError("Thiếu WEB_SECRET_KEY.")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "true").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    SESSION_COOKIE_NAME="yami_session",
    SESSION_REFRESH_EACH_REQUEST=True,
)
DATABASE_URL = os.getenv("DATABASE_URL", "")
DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
DISCORD_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI", "")
DISCORD_API = "https://discord.com/api/v10"

FEATURES = {
    "welcome_enabled": ("Chào mừng thành viên", "Gửi lời chào khi có thành viên mới."),
    "logging_enabled": ("Nhật ký hoạt động", "Ghi nhận thành viên vào/rời, tin nhắn sửa/xóa và kiểm duyệt."),
    "anti_spam_enabled": ("Chống spam", "Timeout khi gửi quá nhiều tin nhắn trong thời gian ngắn."),
    "anti_link_enabled": ("Chống liên kết", "Tự động gỡ tin nhắn chứa URL hoặc lời mời Discord."),
    "anti_caps_enabled": ("Chống viết hoa", "Gỡ tin nhắn có tỷ lệ chữ in hoa quá cao."),
    "auto_role_enabled": ("Tự động cấp role", "Cấp role đã chọn cho thành viên mới."),
    "leveling_enabled": ("Hệ thống cấp độ", "Tích lũy XP và thông báo khi lên cấp."),
    "ticket_enabled": ("Hệ thống ticket", "Cho thành viên tạo kênh hỗ trợ riêng."),
    "giveaway_enabled": ("Giveaway", "Cho phép quản trị viên tạo sự kiện quay thưởng bằng reaction 🎉."),
}

DASHBOARD_SECTIONS = {
    "overview": ("Tổng quan", "▦", "Tổng quan cấu hình máy chủ"),
    "security": ("Bảo mật", "🛡️", "Anti-Spam, Anti-Link, Anti-Caps và nhật ký"),
    "community": ("Cộng đồng", "👥", "Chào mừng, role tự động và cấp độ"),
    "engagement": ("Tương tác", "🎁", "Giveaway"),
    "ticket": ("Hệ thống Ticket", "🎫", "Kênh tạo ticket, phân quyền, giới hạn và nội dung hỗ trợ"),
    "events": ("Sự kiện", "🏆", "Event và role người chiến thắng"),
    "roles": ("Vai trò", "♛", "Cấu hình role được bot tự động cấp"),
    "settings": ("Cài đặt", "⚙️", "Thiết lập kênh và ngưỡng hoạt động"),
}
SECTION_FEATURES = {
    "security": ["logging_enabled", "anti_spam_enabled", "anti_link_enabled", "anti_caps_enabled"],
    "community": ["welcome_enabled", "auto_role_enabled", "leveling_enabled"],
    "engagement": ["giveaway_enabled"],
    "ticket": ["ticket_enabled"],
    "events": ["events_enabled"],
}
SECTION_FIELDS = {
    "security": ["log_channel_id", "spam_limit", "spam_window", "spam_timeout", "caps_percent"],
    "community": ["welcome_channel_id", "auto_role_id"],
    "events": ["event_winner_role_id", "giveaway_winner_role_id"],
    "roles": ["auto_role_id", "event_winner_role_id", "giveaway_winner_role_id"],
    "settings": ["welcome_channel_id", "log_channel_id", "auto_role_id"],
    "ticket": ["ticket_panel_channel_id", "ticket_category_id", "ticket_log_channel_id", "ticket_support_role_id", "ticket_max_open", "ticket_name_prefix", "ticket_greeting", "ticket_panel_title", "ticket_panel_description", "ticket_button_label", "ticket_button_emoji", "ticket_panel_color"],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
 guild_id BIGINT PRIMARY KEY, guild_name TEXT NOT NULL DEFAULT '',
 welcome_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 logging_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 anti_spam_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 leveling_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 ticket_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 ticket_panel_channel_id BIGINT,
 ticket_category_id BIGINT,
 ticket_log_channel_id BIGINT,
 ticket_support_role_id BIGINT,
 ticket_max_open INTEGER NOT NULL DEFAULT 1,
 ticket_name_prefix TEXT NOT NULL DEFAULT 'ticket',
 ticket_greeting TEXT NOT NULL DEFAULT 'Xin chào! Hãy mô tả vấn đề của bạn, đội ngũ hỗ trợ sẽ phản hồi sớm nhất.',
 ticket_panel_title TEXT NOT NULL DEFAULT 'Support',
 ticket_panel_description TEXT NOT NULL DEFAULT 'Nếu bạn cần yêu cầu role hoặc hỗ trợ chung, hãy mở ticket để liên hệ đội ngũ hỗ trợ.',
 ticket_button_label TEXT NOT NULL DEFAULT 'Ticket',
 ticket_button_emoji TEXT NOT NULL DEFAULT '📩',
 ticket_panel_color TEXT NOT NULL DEFAULT '#B026FF',
 giveaway_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 events_enabled BOOLEAN NOT NULL DEFAULT TRUE,
 event_winner_role_id BIGINT,
 giveaway_winner_role_id BIGINT,
 anti_link_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 anti_caps_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 auto_role_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 welcome_channel_id BIGINT,
 log_channel_id BIGINT,
 auto_role_id BIGINT,
 spam_limit INTEGER NOT NULL DEFAULT 6,
 spam_window INTEGER NOT NULL DEFAULT 5,
 spam_timeout INTEGER NOT NULL DEFAULT 60,
 caps_percent INTEGER NOT NULL DEFAULT 75,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS moderation_warnings (
 id BIGSERIAL PRIMARY KEY, guild_id BIGINT NOT NULL, user_id BIGINT NOT NULL,
 moderator_id BIGINT NOT NULL, reason TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS member_xp (
 guild_id BIGINT NOT NULL, user_id BIGINT NOT NULL, xp INTEGER NOT NULL DEFAULT 0,
 level INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (guild_id,user_id)
);
CREATE TABLE IF NOT EXISTS oauth_sessions (
 session_id TEXT PRIMARY KEY,
 user_id BIGINT,
 access_token TEXT NOT NULL,
 refresh_token TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

def db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL chưa được cấu hình.")
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=8)

def init_db():
    with db() as conn:
        conn.execute(SCHEMA)
        migrations = [
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS anti_link_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS anti_caps_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS auto_role_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS auto_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS spam_limit INTEGER NOT NULL DEFAULT 6",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS spam_window INTEGER NOT NULL DEFAULT 5",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS spam_timeout INTEGER NOT NULL DEFAULT 60",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS caps_percent INTEGER NOT NULL DEFAULT 75",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS giveaway_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS events_enabled BOOLEAN NOT NULL DEFAULT TRUE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS event_winner_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS giveaway_winner_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_channel_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_category_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_log_channel_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_support_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_max_open INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_name_prefix TEXT NOT NULL DEFAULT 'ticket'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_greeting TEXT NOT NULL DEFAULT 'Xin chào! Hãy mô tả vấn đề của bạn, đội ngũ hỗ trợ sẽ phản hồi sớm nhất.'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_title TEXT NOT NULL DEFAULT 'Support'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_description TEXT NOT NULL DEFAULT 'Nếu bạn cần yêu cầu role hoặc hỗ trợ chung, hãy mở ticket để liên hệ đội ngũ hỗ trợ.'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_button_label TEXT NOT NULL DEFAULT 'Ticket'",
            "UPDATE guild_settings SET ticket_button_label = 'Ticket' WHERE ticket_button_label = 'Inquire'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_button_emoji TEXT NOT NULL DEFAULT '📩'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_color TEXT NOT NULL DEFAULT '#B026FF'",
            "CREATE TABLE IF NOT EXISTS oauth_sessions (session_id TEXT PRIMARY KEY, user_id BIGINT, access_token TEXT NOT NULL, refresh_token TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "ALTER TABLE oauth_sessions ADD COLUMN IF NOT EXISTS user_id BIGINT",
            "ALTER TABLE oauth_sessions ADD COLUMN IF NOT EXISTS access_token TEXT",
            "ALTER TABLE oauth_sessions ADD COLUMN IF NOT EXISTS refresh_token TEXT",
            "ALTER TABLE oauth_sessions ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
            "ALTER TABLE oauth_sessions ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
        ]
        for sql in migrations:
            conn.execute(sql)

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def current_oauth_session():
    session_id = session.get("oauth_session_id")
    if not session_id:
        return None
    with db() as conn:
        return conn.execute(
            "SELECT * FROM oauth_sessions WHERE session_id=%s", (session_id,)
        ).fetchone()


def refresh_discord_token():
    """Làm mới token ở PostgreSQL; trình duyệt chỉ giữ mã phiên ngẫu nhiên."""
    stored = current_oauth_session()
    if not stored or not stored.get("refresh_token"):
        return False
    response = requests.post(
        "https://discord.com/api/v10/oauth2/token",
        data={
            "client_id": DISCORD_CLIENT_ID,
            "client_secret": DISCORD_CLIENT_SECRET,
            "grant_type": "refresh_token",
            "refresh_token": stored["refresh_token"],
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=12,
    )
    if not response.ok:
        return False
    token_data = response.json()
    with db() as conn:
        conn.execute(
            "UPDATE oauth_sessions SET access_token=%s, refresh_token=%s, updated_at=NOW() WHERE session_id=%s",
            (token_data.get("access_token"), token_data.get("refresh_token", stored["refresh_token"]), session["oauth_session_id"]),
        )
    return bool(token_data.get("access_token"))


def discord_get(path):
    stored = current_oauth_session()
    if not stored:
        abort(401)
    response = requests.get(
        DISCORD_API + path,
        headers={"Authorization": f"Bearer {stored['access_token']}"},
        timeout=12
    )
    if response.status_code == 401 and refresh_discord_token():
        stored = current_oauth_session()
        response = requests.get(
            DISCORD_API + path,
            headers={"Authorization": f"Bearer {stored['access_token']}"},
            timeout=12,
        )
    if response.status_code == 401:
        sid = session.get("oauth_session_id")
        if sid:
            with db() as conn:
                conn.execute("DELETE FROM oauth_sessions WHERE session_id=%s", (sid,))
        logger.warning("Discord OAuth session rejected (HTTP 401); clearing local session.")
        session.clear()
        abort(401, description="Phiên Discord đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.")
    response.raise_for_status()
    return response.json()

def can_manage(guild):
    return guild.get("owner") or (int(guild.get("permissions", "0")) & 0x20) == 0x20

STYLE = """
:root{color-scheme:dark;--bg:#0b0d17;--panel:#151827;--line:#2a2e46;--muted:#a4a9c1;--text:#f5f5ff;--purple:#9878ff;--green:#55d6a0}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 12% 0%,#252044 0,transparent 40%),var(--bg);color:var(--text);font:15px Inter,system-ui,Arial}.wrap{max-width:1100px;margin:auto;padding:26px}a{color:inherit;text-decoration:none}.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:32px}.brand{font-weight:900;font-size:22px;letter-spacing:2px}.brand span{color:var(--purple)}.muted{color:var(--muted)}.hero{padding:28px 0}.hero h1{font-size:clamp(32px,5vw,48px);margin:8px 0}.tag{font-size:11px;letter-spacing:2px;color:#c9bbff;font-weight:800}.panel{background:linear-gradient(145deg,#191c2e,#121522);border:1px solid var(--line);border-radius:17px;padding:22px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}.btn{display:inline-block;background:var(--purple);padding:11px 16px;border-radius:10px;color:white;font-weight:700;border:0;cursor:pointer}.btn.secondary{background:#2a2e46}.server{display:flex;align-items:center;gap:14px}.avatar{width:48px;height:48px;border-radius:14px;background:#30294d;display:grid;place-items:center;font-size:20px}.feature{display:grid;grid-template-columns:1fr auto;gap:16px;padding:16px 0;border-bottom:1px solid var(--line);align-items:center}.feature:last-child{border:0}.feature p{margin:5px 0 0;color:var(--muted);font-size:13px}.switch{width:48px;height:27px;position:relative}.switch input{display:none}.slider{position:absolute;inset:0;border-radius:20px;background:#41445a;cursor:pointer}.slider:before{content:'';position:absolute;width:19px;height:19px;left:4px;top:4px;background:white;border-radius:50%;transition:.2s}.switch input:checked+.slider{background:#8061ec}.switch input:checked+.slider:before{transform:translateX(21px)}.field{display:grid;gap:7px;margin:14px 0}.field input,.field textarea{width:100%;background:#0d1020;border:1px solid var(--line);border-radius:9px;padding:11px;color:var(--text);font:inherit}.field textarea{resize:vertical;min-height:90px}.notice{background:#25213d;padding:12px 15px;border-radius:10px;margin:12px 0;color:#ddd3ff}.foot{text-align:center;color:var(--muted);font-size:12px;margin:28px 0}
/* Hiệu ứng chỉ áp dụng cho phần tử thực sự có thể tương tác. */
a[href],button,.switch .slider,.profile-menu summary{transition:transform .2s ease,box-shadow .2s ease,background-color .2s ease,border-color .2s ease,filter .2s ease}
a[href]:hover,button:hover{transform:translateY(-2px);filter:brightness(1.12);box-shadow:0 8px 24px #9878ff35}
a[href]:active,button:active{transform:translateY(0) scale(.98)}
.btn:hover{box-shadow:0 8px 28px #9878ff70}
.server-link{display:block;transition:transform .22s ease,border-color .22s ease,box-shadow .22s ease}
.server-link:hover{transform:translateY(-4px);border-color:#9878ff;box-shadow:0 12px 30px #0005,0 0 18px #9878ff25}
.switch .slider{transition:background .2s ease,box-shadow .2s ease}
.switch:hover .slider{box-shadow:0 0 0 4px #9878ff20}
.profile-area{position:relative;display:flex;align-items:center;gap:10px}
.profile-menu{position:relative}
.profile-menu summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:9px;padding:5px 9px;border:1px solid var(--line);border-radius:14px;background:#171a2b}
.profile-menu summary::-webkit-details-marker{display:none}
.profile-menu summary:hover{transform:translateY(-2px);border-color:var(--purple);box-shadow:0 0 18px #9878ff35}
.profile-avatar{width:38px;height:38px;border-radius:50%;object-fit:cover;background:#30294d}
.profile-name{font-size:13px;font-weight:700;max-width:145px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.profile-caret{color:var(--muted);font-size:12px}
.profile-dropdown{position:absolute;right:0;top:calc(100% + 9px);z-index:20;width:205px;padding:7px;background:#191c2e;border:1px solid var(--line);border-radius:13px;box-shadow:0 16px 40px #0009}
.profile-dropdown a{display:flex;align-items:center;gap:9px;padding:11px;border-radius:9px;font-size:13px}
.profile-dropdown a:hover{background:#292442;box-shadow:none;transform:translateX(3px)}
.profile-dropdown .logout{color:#ff9b9b}
@media(max-width:600px){.wrap{padding:17px}.top{gap:12px;align-items:flex-start}}
"""

HOME = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Yami Dashboard</title><style>""" + STYLE + """</style><main class=wrap><nav class=top><div class=brand>YAMI<span>.</span></div>{% if user %}<div class=profile-area><details class=profile-menu><summary><img class=profile-avatar src='{{ avatar_url }}' alt='Avatar'><span class=profile-name>{{ user.username }}</span><span class=profile-caret>▾</span></summary><div class=profile-dropdown><a href='/servers'>▦ Máy chủ của tôi</a><a href='/switch-account'>⇄ Đổi tài khoản</a><a class=logout href='/logout'>↪ Đăng xuất</a></div></details></div>{% else %}<a class='btn secondary' href='/login'>Đăng nhập Discord</a>{% endif %}</nav><section class=hero><div class=tag>DISCORD SERVER MANAGEMENT</div><h1>Quản lý máy chủ<br><span style='color:var(--purple)'>trong một nơi.</span></h1><p class=muted>Điều khiển bảo vệ, kiểm duyệt và cộng đồng bằng dashboard Yami.</p><p>{% if user %}<a class=btn href='/servers'>Vào Dashboard →</a>{% else %}<a class=btn href='/login'>Bắt đầu với Discord →</a>{% endif %}</p></section><section class=grid><div class=panel><h3>🛡️ Bảo vệ</h3><p class=muted>Anti-Spam, Anti-Link, Anti-Caps và nhật ký.</p></div><div class=panel><h3>👥 Cộng đồng</h3><p class=muted>Chào mừng, role tự động và cấp độ.</p></div><div class=panel><h3>🎫 Hỗ trợ</h3><p class=muted>Ticket riêng cho thành viên.</p></div></section><div class=foot>Yami Management</div></main></html>"""

SERVERS = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Máy chủ • Yami</title><style>""" + STYLE + """</style><main class=wrap><nav class=top><a class=brand href='/'>YAMI<span>.</span></a><div class=profile-area><details class=profile-menu><summary><img class=profile-avatar src='{{ avatar_url }}' alt='Avatar'><span class=profile-name>{{ user.username }}</span><span class=profile-caret>▾</span></summary><div class=profile-dropdown><a href='/servers'>▦ Máy chủ của tôi</a><a href='/switch-account'>⇄ Đổi tài khoản</a><a class=logout href='/logout'>↪ Đăng xuất</a></div></details></div></nav><section class=hero><div class=tag>YOUR SERVERS</div><h1>Chọn máy chủ</h1><p class=muted>Chỉ server bạn sở hữu hoặc có quyền Quản lý máy chủ mới được hiển thị.</p></section>{% if not servers %}<div class=panel>Không tìm thấy máy chủ phù hợp.</div>{% endif %}<div class=grid>{% for g in servers %}<a class='panel server-link' href='{{ url_for("dashboard",guild_id=g.id) }}'><div class=server><div class=avatar>{% if g.icon %}<img src="https://cdn.discordapp.com/icons/{{ g.id }}/{{ g.icon }}.png?size=128" alt="" style="width:100%;height:100%;object-fit:cover;border-radius:14px">{% else %}{{ g.name[:1]|upper }}{% endif %}</div><div><strong>{{ g.name }}</strong><div class=muted>Thiết lập Yami →</div></div></div></a>{% endfor %}</div></main></html>"""

DASHBOARD = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{{ guild.name }} • Yami</title><style>""" + STYLE + """
.dashboard-shell{display:block;min-height:100vh}
.sidebar{position:fixed;z-index:30;left:18px;top:18px;bottom:18px;width:248px;overflow-y:auto;overscroll-behavior:contain;background:linear-gradient(160deg,#191c2e,#111422);border:1px solid var(--line);border-radius:18px;padding:15px;box-shadow:0 18px 45px #0003}
.dash-main{margin-left:268px;min-width:0}
.side-head{padding:8px 9px 16px;border-bottom:1px solid var(--line);margin-bottom:12px}.side-server{font-size:13px;color:var(--muted);overflow-wrap:anywhere;margin-top:5px}
.side-label{font-size:10px;letter-spacing:1.7px;color:#858ba8;font-weight:800;padding:10px 10px 7px}.side-nav{display:grid;gap:5px}
.side-nav a{display:flex;align-items:center;gap:11px;padding:11px 12px;border-radius:10px;color:#c7c9dc;font-size:13px;font-weight:650}
.side-nav a:hover{background:#292442;color:#fff;box-shadow:none;transform:translateX(3px)}.side-nav a.active{background:linear-gradient(100deg,#6f54c8,#453574);color:#fff;box-shadow:0 7px 20px #9878ff24}
.side-icon{width:22px;text-align:center;font-size:16px}.dash-main{min-width:0}.dash-top{display:flex;justify-content:space-between;align-items:center;gap:14px;margin-bottom:18px}
.dash-content{background:linear-gradient(145deg,#191c2e,#121522);border:1px solid var(--line);border-radius:18px;padding:24px}.dash-title{margin:0 0 7px;font-size:25px}.dash-desc{color:var(--muted);font-size:13px;margin:0 0 22px}
.dash-section{max-width:850px}.dash-section .feature{padding:17px 0}.dash-section .grid{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
.empty-overview{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-top:20px}.overview-tile{display:block;background:#101322;border:1px solid var(--line);border-radius:13px;padding:16px}.overview-tile strong{display:block;margin:8px 0 5px}.overview-tile small{color:var(--muted)}
@media(max-width:820px){.dashboard-shell{display:block}.sidebar{position:relative;left:auto;top:auto;bottom:auto;width:auto;max-height:none;overflow:visible;margin-bottom:16px;padding:10px}.dash-main{margin-left:0}.side-head,.side-label{display:none}.side-nav{display:flex;overflow-x:auto;gap:6px;padding:2px}.side-nav a{white-space:nowrap;flex:0 0 auto}.side-nav a:hover{transform:translateY(-2px)}.dash-content{padding:18px}.dash-top{align-items:flex-start;flex-wrap:wrap}}
</style><main class=wrap><div class=dashboard-shell>
<aside class=sidebar><div class=side-head><a class=brand href='/servers'>YAMI<span>.</span></a><div class=side-server style="display:flex;align-items:center;gap:9px">{% if guild.icon %}<img src="https://cdn.discordapp.com/icons/{{ guild.id }}/{{ guild.icon }}.png?size=64" alt="" style="width:28px;height:28px;border-radius:9px;object-fit:cover">{% else %}<span class=side-icon>▣</span>{% endif %}<span>{{ guild.name }}</span></div></div><div class=side-label>QUẢN LÝ MÁY CHỦ</div><nav class=side-nav>{% for key,item in sections.items() %}<a href='{{ url_for("dashboard",guild_id=guild.id,section=key) }}' class='{% if section==key %}active{% endif %}'><span class=side-icon>{{ item[1] }}</span>{{ item[0] }}</a>{% endfor %}</nav></aside>
<div class=dash-main><nav class=dash-top><a class=brand href='/servers'>YAMI<span>.</span></a><div class=profile-area><a href='/servers' class=muted>← Máy chủ</a><details class=profile-menu><summary><img class=profile-avatar src='{{ avatar_url }}' alt='Avatar'><span class=profile-name>{{ user.username }}</span><span class=profile-caret>▾</span></summary><div class=profile-dropdown><a href='/servers'>▦ Máy chủ của tôi</a><a href='/switch-account'>⇄ Đổi tài khoản</a><a class=logout href='/logout'>↪ Đăng xuất</a></div></details></div></nav>
<section class=dash-content><div class=tag>SERVER CONTROL</div><h1 class=dash-title>{{ guild.name }} · {{ sections[section][0] }}</h1><p class=dash-desc>{{ sections[section][2] }}</p>{% if saved %}<div class=notice>Đã lưu mục {{ sections[section][0] }} thành công.</div>{% endif %}{% if save_error %}<div class=notice style="border:1px solid #b85b68;color:#ffd5dc">{{ save_error }}</div>{% endif %}
{% if section == "overview" %}<div class=panel><h2 style='margin-top:0'>Xin chào 👋</h2><p class=muted>Chọn một mục ở thanh bên trái để cấu hình riêng. Mỗi trang chỉ hiển thị những thiết lập thuộc chức năng đó.</p></div><div class=empty-overview>{% for key,item in sections.items() if key != "overview" %}<a class=overview-tile href='{{ url_for("dashboard",guild_id=guild.id,section=key) }}'><span>{{ item[1] }}</span><strong>{{ item[0] }}</strong><small>{{ item[2] }}</small></a>{% endfor %}</div>
{% else %}<form method=post class=dash-section><input type=hidden name=csrf value='{{ csrf }}'><input type=hidden name=section value='{{ section }}'>
{% if section in feature_groups %}<h2 style='margin-top:0'>Bật / tắt chức năng</h2>{% for key in feature_groups[section] %}{% set item=features.get(key) %}{% if item %}<div class=feature><div><strong>{{ item[0] }}</strong><p>{{ item[1] }}</p></div><label class=switch><input type=checkbox name='{{ key }}' {% if settings and settings[key] %}checked{% endif %}><span class=slider></span></label></div>{% endif %}{% endfor %}{% endif %}
{% if section == "security" %}<h3>Kênh nhật ký và giới hạn bảo mật</h3><div class=grid><label class=field>Kênh nhật ký (ID)<input name=log_channel_id type=number min=1 value='{{ settings.log_channel_id if settings and settings.log_channel_id else "" }}'></label><label class=field>Số tin nhắn spam<input name=spam_limit type=number min=3 max=20 value='{{ settings.spam_limit if settings else 6 }}'></label><label class=field>Cửa sổ chống spam (giây)<input name=spam_window type=number min=2 max=30 value='{{ settings.spam_window if settings else 5 }}'></label><label class=field>Timeout spam (giây)<input name=spam_timeout type=number min=10 max=10080 value='{{ settings.spam_timeout if settings else 60 }}'></label><label class=field>Tỷ lệ chữ HOA (%)<input name=caps_percent type=number min=50 max=100 value='{{ settings.caps_percent if settings else 75 }}'></label></div>
{% elif section == "community" %}<h3>Kênh chào mừng và role mặc định</h3><div class=grid><label class=field>Kênh chào mừng (ID)<input name=welcome_channel_id type=number min=1 value='{{ settings.welcome_channel_id if settings and settings.welcome_channel_id else "" }}'></label><label class=field>Role tự động (ID)<input name=auto_role_id type=number min=1 value='{{ settings.auto_role_id if settings and settings.auto_role_id else "" }}'></label></div>
{% elif section == "engagement" %}<div class=notice>Giveaway được bật/tắt tại đây. Cấu hình role người thắng nằm trong mục Vai trò.</div>
{% elif section == "ticket" %}<h3>Bảng Ticket giống mẫu Support</h3><p class=muted>Chọn kênh đăng bảng, tùy chỉnh nội dung và nút bấm. Sau khi lưu, dùng lệnh <b>.ticketpanel</b> trong Discord để bot đăng bảng.</p><div class=grid>
<label class=field>Kênh đăng bảng Ticket (ID)<input name=ticket_panel_channel_id type=number min=1 placeholder='ID kênh sẽ hiện bảng Support' value='{{ settings.ticket_panel_channel_id if settings and settings.ticket_panel_channel_id else "" }}'></label>
<label class=field>Danh mục chứa ticket (ID)<input name=ticket_category_id type=number min=1 value='{{ settings.ticket_category_id if settings and settings.ticket_category_id else "" }}'></label>
<label class=field>Kênh nhật ký ticket (ID)<input name=ticket_log_channel_id type=number min=1 value='{{ settings.ticket_log_channel_id if settings and settings.ticket_log_channel_id else "" }}'></label>
<label class=field>Role hỗ trợ (ID)<input name=ticket_support_role_id type=number min=1 value='{{ settings.ticket_support_role_id if settings and settings.ticket_support_role_id else "" }}'></label>
<label class=field>Số ticket mở tối đa / người<input name=ticket_max_open type=number min=1 max=10 value='{{ settings.ticket_max_open if settings else 1 }}'></label>
<label class=field>Tiền tố tên kênh ticket<input name=ticket_name_prefix maxlength=20 value='{{ settings.ticket_name_prefix if settings and settings.ticket_name_prefix else "ticket" }}'></label></div>
<h3>Nội dung bảng hiển thị</h3><div class=grid><label class=field>Tiêu đề<input name=ticket_panel_title maxlength=100 value='{{ settings.ticket_panel_title if settings and settings.ticket_panel_title else "Support" }}'></label><label class=field>Tên nút<input name=ticket_button_label maxlength=40 value='{{ settings.ticket_button_label if settings and settings.ticket_button_label else "Ticket" }}'></label><label class=field>Emoji nút<input name=ticket_button_emoji maxlength=16 value='{{ settings.ticket_button_emoji if settings and settings.ticket_button_emoji else "📩" }}'></label><label class=field>Màu khung (HEX)<input name=ticket_panel_color maxlength=7 placeholder='#B026FF' value='{{ settings.ticket_panel_color if settings and settings.ticket_panel_color else "#B026FF" }}'></label></div>
<label class=field>Mô tả bảng<textarea name=ticket_panel_description rows=5 maxlength=3500>{{ settings.ticket_panel_description if settings and settings.ticket_panel_description else "Nếu bạn cần yêu cầu role hoặc hỗ trợ chung, hãy mở ticket để liên hệ đội ngũ hỗ trợ!\n\n• Yêu cầu role\n• Khôi phục vật phẩm\n• Câu hỏi / hỗ trợ chung\n\nVui lòng cung cấp đầy đủ thông tin khi mở ticket." }}</textarea></label>
<label class=field>Lời chào bên trong ticket<textarea name=ticket_greeting rows=3 maxlength=1500>{{ settings.ticket_greeting if settings and settings.ticket_greeting else "Xin chào! Hãy mô tả vấn đề của bạn, đội ngũ hỗ trợ sẽ phản hồi sớm nhất." }}</textarea></label>
<div class=notice>Quy trình: Lưu thiết lập → dùng <b>.ticketpanel</b> trong Discord để đăng bảng. Thành viên bấm nút trên bảng để mở ticket, không cần gõ lệnh.</div>
{% elif section == "events" %}<h3>Cấu hình Event</h3><div class=grid><label class=field>Role Event Winner (ID)<input name=event_winner_role_id type=number min=1 value='{{ settings.event_winner_role_id if settings and settings.event_winner_role_id else "" }}'></label><label class=field>Role Giveaway Winner (ID)<input name=giveaway_winner_role_id type=number min=1 value='{{ settings.giveaway_winner_role_id if settings and settings.giveaway_winner_role_id else "" }}'></label></div><p class=muted>Event không giới hạn người tham gia. Role Event Winner mặc định 7 ngày; Giveaway Winner 3 ngày.</p>
{% elif section == "roles" %}<h3>Role tự động</h3><div class=grid><label class=field>Role tự động cho thành viên mới (ID)<input name=auto_role_id type=number min=1 value='{{ settings.auto_role_id if settings and settings.auto_role_id else "" }}'></label><label class=field>Role Event Winner (ID)<input name=event_winner_role_id type=number min=1 value='{{ settings.event_winner_role_id if settings and settings.event_winner_role_id else "" }}'></label><label class=field>Role Giveaway Winner (ID)<input name=giveaway_winner_role_id type=number min=1 value='{{ settings.giveaway_winner_role_id if settings and settings.giveaway_winner_role_id else "" }}'></label></div><p class=muted>Mỗi role có bộ đếm độc lập, không ảnh hưởng role khác.</p>
{% elif section == "settings" %}<h3>Cấu hình kênh</h3><div class=grid><label class=field>Kênh chào mừng (ID)<input name=welcome_channel_id type=number min=1 value='{{ settings.welcome_channel_id if settings and settings.welcome_channel_id else "" }}'></label><label class=field>Kênh nhật ký (ID)<input name=log_channel_id type=number min=1 value='{{ settings.log_channel_id if settings and settings.log_channel_id else "" }}'></label><label class=field>Role tự động (ID)<input name=auto_role_id type=number min=1 value='{{ settings.auto_role_id if settings and settings.auto_role_id else "" }}'></label></div>{% endif %}
<div style='text-align:right;margin-top:22px'><button class=btn type=submit>Lưu mục này</button></div></form>{% endif %}</section><div class=foot>Yami Management • Dashboard</div></div></div></main></html>"""


_schema_ready = False

@app.before_request
def ensure_schema():
    global _schema_ready
    if DATABASE_URL and not _schema_ready:
        init_db()
        _schema_ready = True

def avatar_url(user):
    if user.get("avatar"):
        return f"https://cdn.discordapp.com/avatars/{user['id']}/{user['avatar']}.png?size=96"
    try:
        default_index = (int(user.get("id", "0")) >> 22) % 6
    except (TypeError, ValueError):
        default_index = 0
    return f"https://cdn.discordapp.com/embed/avatars/{default_index}.png"


@app.get("/")
def home():
    user = session.get("user")
    return render_template_string(HOME, user=user, avatar_url=avatar_url(user) if user else "")

@app.get("/health")
def health():
    try:
        with db() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok", "app": "Yami Dashboard", "database": "connected"}
    except Exception:
        return {"status": "degraded", "app": "Yami Dashboard", "database": "unavailable"}, 503

@app.errorhandler(401)
def unauthorized(error):
    # Không để người dùng nhìn thấy trang Unauthorized mặc định của Flask.
    session.clear()
    return redirect(url_for("login", reason="session_expired"))


@app.get("/login")
def login():
    if not all([DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET, DISCORD_REDIRECT_URI]):
        return "Thiếu DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET hoặc DISCORD_REDIRECT_URI.", 503
    state = secrets.token_urlsafe(32)
    session["oauth_state"] = state
    params = {
        "client_id": DISCORD_CLIENT_ID,
        "redirect_uri": DISCORD_REDIRECT_URI,
        "response_type": "code",
        "scope": "identify guilds",
        "state": state
    }
    if request.args.get("switch") == "1":
        params["prompt"] = "consent"
    return redirect("https://discord.com/oauth2/authorize?" + urlencode(params))

@app.get("/callback")
def callback():
    expected = session.pop("oauth_state", None)
    if not expected or request.args.get("state") != expected:
        abort(400, "OAuth state không hợp lệ.")
    if request.args.get("error"):
        return redirect(url_for("home"))
    response = requests.post(
        "https://discord.com/api/v10/oauth2/token",
        data={
            "client_id": DISCORD_CLIENT_ID,
            "client_secret": DISCORD_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": request.args.get("code"),
            "redirect_uri": DISCORD_REDIRECT_URI
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=12
    )
    if not response.ok:
        logger.error("Discord token exchange failed: HTTP %s; response=%s",
                     response.status_code, response.text[:500])
        return ("Discord không cấp được phiên đăng nhập. Hãy kiểm tra Client ID, "
                "Client Secret và Redirect URI trên Render/Developer Portal."), 502
    token = response.json()
    session.clear()
    session.permanent = True
    session_id = secrets.token_urlsafe(48)
    with db() as conn:
        conn.execute(
            "INSERT INTO oauth_sessions (session_id, access_token, refresh_token) VALUES (%s, %s, %s)",
            (session_id, token["access_token"], token.get("refresh_token")),
        )
    session["oauth_session_id"] = session_id
    try:
        me = discord_get("/users/@me")
    except Exception:
        logger.exception("Could not fetch Discord profile after OAuth callback.")
        with db() as conn:
            conn.execute("DELETE FROM oauth_sessions WHERE session_id=%s", (session_id,))
        session.clear()
        return ("Discord đã xác thực bước đầu nhưng không cấp được thông tin tài khoản. "
                "Vui lòng kiểm tra OAuth2 scopes và thử đăng nhập lại."), 502
    with db() as conn:
        conn.execute("UPDATE oauth_sessions SET user_id=%s WHERE session_id=%s", (int(me["id"]), session_id))
    session["user"] = me
    return redirect(url_for("servers"))

@app.get("/servers")
@login_required
def servers():
    guilds = discord_get("/users/@me/guilds") or []
    manageable = [g for g in guilds if can_manage(g)]
    return render_template_string(SERVERS, user=session["user"], avatar_url=avatar_url(session["user"]), servers=manageable)

@app.route("/dashboard/<int:guild_id>", methods=["GET", "POST"])
@login_required
def dashboard(guild_id):
    guilds = discord_get("/users/@me/guilds") or []
    guild = next((g for g in guilds if int(g["id"]) == guild_id and can_manage(g)), None)
    if not guild:
        abort(403)
    section = request.args.get("section", "overview")
    if request.method == "POST":
        section = request.form.get("section", section)
    if section not in DASHBOARD_SECTIONS:
        abort(404)
    saved = False
    save_error = None
    if request.method == "POST":
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        try:
            updates = {key: key in request.form for key in SECTION_FEATURES.get(section, [])}
            for name in SECTION_FIELDS.get(section, []):
                if name in request.form:
                    raw = request.form.get(name, "").strip()
                    if name in {"ticket_name_prefix", "ticket_greeting", "ticket_panel_title", "ticket_panel_description", "ticket_button_label", "ticket_button_emoji"}:
                        updates[name] = raw
                    elif name == "ticket_panel_color":
                        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", raw or "#B026FF"):
                            raise ValueError("Màu bảng phải có dạng HEX, ví dụ #B026FF.")
                        updates[name] = raw or "#B026FF"
                    elif name == "ticket_max_open":
                        value = int(raw or "1")
                        if not 1 <= value <= 10:
                            raise ValueError("Số ticket mở tối đa phải từ 1 đến 10.")
                        updates[name] = value
                    else:
                        value = int(raw) if raw else None
                        if value is not None and value <= 0:
                            raise ValueError("ID Discord phải là số nguyên dương.")
                        updates[name] = value
            if section == "security":
                updates.update({
                    "spam_limit": max(3, min(20, int(request.form.get("spam_limit", 6)))),
                    "spam_window": max(2, min(30, int(request.form.get("spam_window", 5)))),
                    "spam_timeout": max(10, min(10080, int(request.form.get("spam_timeout", 60)))),
                    "caps_percent": max(50, min(100, int(request.form.get("caps_percent", 75)))),
                })
            if updates:
                columns = ["guild_id", "guild_name", *updates.keys()]
                placeholders = ",".join(["%s"] * len(columns))
                assignments = ",".join([f"{key}=EXCLUDED.{key}" for key in updates])
                sql = (f"INSERT INTO guild_settings ({','.join(columns)}) VALUES ({placeholders}) "
                       f"ON CONFLICT (guild_id) DO UPDATE SET guild_name=EXCLUDED.guild_name,{assignments},updated_at=NOW()")
                with db() as conn:
                    conn.execute(sql, [guild_id, guild["name"], *updates.values()])
            saved = True
        except ValueError as exc:
            save_error = str(exc) or "Dữ liệu nhập không hợp lệ. Hãy kiểm tra lại các ô ID và giới hạn."
    session["csrf"] = secrets.token_urlsafe(32)
    with db() as conn:
        settings = conn.execute("SELECT * FROM guild_settings WHERE guild_id=%s", (guild_id,)).fetchone()
    return render_template_string(
        DASHBOARD, guild=guild, settings=settings, features=FEATURES,
        sections=DASHBOARD_SECTIONS, feature_groups=SECTION_FEATURES,
        section=section, saved=saved, save_error=save_error, csrf=session["csrf"],
        user=session["user"], avatar_url=avatar_url(session["user"])
    )

@app.get("/switch-account")
def switch_account():
    # Xóa phiên Yami hiện tại rồi khởi động lại OAuth để người dùng chọn tài khoản Discord.
    sid = session.get("oauth_session_id")
    if sid:
        with db() as conn:
            conn.execute("DELETE FROM oauth_sessions WHERE session_id=%s", (sid,))
    session.clear()
    return redirect(url_for("login", switch="1"))


@app.get("/logout")
def logout():
    sid = session.get("oauth_session_id")
    if sid:
        with db() as conn:
            conn.execute("DELETE FROM oauth_sessions WHERE session_id=%s", (sid,))
    session.clear()
    return redirect(url_for("home"))

if __name__ == "__main__":
    if DATABASE_URL:
        init_db()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
