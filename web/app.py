import os
import secrets
from functools import wraps
from urllib.parse import urlencode

import psycopg
import requests
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template_string, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from psycopg.rows import dict_row

load_dotenv()
app = Flask(__name__)
# Render/other reverse proxies terminate HTTPS before forwarding to Gunicorn.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.secret_key = os.getenv("WEB_SECRET_KEY", "")
if not app.secret_key:
    raise RuntimeError("Thiếu WEB_SECRET_KEY.")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "true").lower() == "true",
    PERMANENT_SESSION_LIFETIME=3600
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

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
 guild_id BIGINT PRIMARY KEY, guild_name TEXT NOT NULL DEFAULT '',
 welcome_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 logging_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 anti_spam_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 leveling_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 ticket_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 giveaway_enabled BOOLEAN NOT NULL DEFAULT FALSE,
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

def discord_get(path):
    token = session.get("access_token")
    if not token:
        session.clear()
        abort(401, "Phiên đăng nhập Discord đã hết hạn. Vui lòng đăng nhập lại.")
    try:
        response = requests.get(
            DISCORD_API + path,
            headers={"Authorization": f"Bearer {token}"},
            timeout=15
        )
    except requests.RequestException as exc:
        app.logger.exception("Không thể kết nối Discord API (%s)", path)
        raise RuntimeError("Không thể kết nối Discord. Vui lòng thử lại sau.") from exc
    if response.status_code == 401:
        session.clear()
        abort(401, "Discord đã hết hạn phiên cấp quyền. Vui lòng đăng nhập lại.")
    if not response.ok:
        app.logger.error("Discord API lỗi %s tại %s: %s", response.status_code, path, response.text[:1000])
        raise RuntimeError(f"Discord API trả về lỗi {response.status_code}. Vui lòng đăng nhập lại hoặc thử sau.")
    try:
        return response.json()
    except ValueError as exc:
        app.logger.error("Discord API trả về dữ liệu không hợp lệ tại %s", path)
        raise RuntimeError("Discord trả về dữ liệu không hợp lệ.") from exc

def can_manage(guild):
    return guild.get("owner") or (int(guild.get("permissions", "0")) & 0x20) == 0x20

ERROR_PAGE = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Có lỗi • Yami</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0d17;color:#f5f5ff;font:15px system-ui,Arial;padding:20px}.box{max-width:620px;background:#151827;border:1px solid #2a2e46;border-radius:18px;padding:28px}.muted{color:#a4a9c1;line-height:1.7}.btn{display:inline-block;background:#9878ff;padding:11px 16px;border-radius:10px;color:white;text-decoration:none;font-weight:700;margin-top:12px}</style><div class=box><h1>Không thể hoàn tất yêu cầu</h1><p class=muted>{{ message }}</p><a class=btn href='/'>Quay về trang chủ</a> <a class=btn href='/logout'>Đăng nhập lại</a></div></html>"""

STYLE = """
:root{color-scheme:dark;--bg:#0b0d17;--panel:#151827;--line:#2a2e46;--muted:#a4a9c1;--text:#f5f5ff;--purple:#9878ff;--green:#55d6a0}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 12% 0%,#252044 0,transparent 40%),var(--bg);color:var(--text);font:15px Inter,system-ui,Arial}.wrap{max-width:1100px;margin:auto;padding:26px}a{color:inherit;text-decoration:none}.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:32px}.brand{font-weight:900;font-size:22px;letter-spacing:2px}.brand span{color:var(--purple)}.muted{color:var(--muted)}.hero{padding:28px 0}.hero h1{font-size:clamp(32px,5vw,48px);margin:8px 0}.tag{font-size:11px;letter-spacing:2px;color:#c9bbff;font-weight:800}.panel{background:linear-gradient(145deg,#191c2e,#121522);border:1px solid var(--line);border-radius:17px;padding:22px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}.btn{display:inline-block;background:var(--purple);padding:11px 16px;border-radius:10px;color:white;font-weight:700;border:0;cursor:pointer}.btn.secondary{background:#2a2e46}.server{display:flex;align-items:center;gap:14px}.avatar{width:48px;height:48px;border-radius:14px;background:#30294d;display:grid;place-items:center;font-size:20px}.feature{display:grid;grid-template-columns:1fr auto;gap:16px;padding:16px 0;border-bottom:1px solid var(--line);align-items:center}.feature:last-child{border:0}.feature p{margin:5px 0 0;color:var(--muted);font-size:13px}.switch{width:48px;height:27px;position:relative}.switch input{display:none}.slider{position:absolute;inset:0;border-radius:20px;background:#41445a;cursor:pointer}.slider:before{content:'';position:absolute;width:19px;height:19px;left:4px;top:4px;background:white;border-radius:50%;transition:.2s}.switch input:checked+.slider{background:#8061ec}.switch input:checked+.slider:before{transform:translateX(21px)}.field{display:grid;gap:7px;margin:14px 0}.field input{width:100%;background:#0d1020;border:1px solid var(--line);border-radius:9px;padding:11px;color:var(--text)}.notice{background:#25213d;padding:12px 15px;border-radius:10px;margin:12px 0;color:#ddd3ff}.foot{text-align:center;color:var(--muted);font-size:12px;margin:28px 0}@media(max-width:600px){.wrap{padding:17px}.top{gap:12px;align-items:flex-start}}
"""

HOME = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Yami Dashboard</title><style>""" + STYLE + """</style><main class=wrap><nav class=top><div class=brand>YAMI<span>.</span></div><a class='btn secondary' href='/login'>Đăng nhập Discord</a></nav><section class=hero><div class=tag>DISCORD SERVER MANAGEMENT</div><h1>Quản lý máy chủ<br><span style='color:var(--purple)'>trong một nơi.</span></h1><p class=muted>Điều khiển bảo vệ, kiểm duyệt và cộng đồng bằng dashboard Yami.</p><p><a class=btn href='/login'>Bắt đầu với Discord →</a></p></section><section class=grid><div class=panel><h3>🛡️ Bảo vệ</h3><p class=muted>Anti-Spam, Anti-Link, Anti-Caps và nhật ký.</p></div><div class=panel><h3>👥 Cộng đồng</h3><p class=muted>Chào mừng, role tự động và cấp độ.</p></div><div class=panel><h3>🎫 Hỗ trợ</h3><p class=muted>Ticket riêng cho thành viên.</p></div></section><div class=foot>Yami Management</div></main></html>"""

SERVERS = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Máy chủ • Yami</title><style>""" + STYLE + """</style><main class=wrap><nav class=top><a class=brand href='/'>YAMI<span>.</span></a><div>{{ user.username }} · <a href='/logout' class=muted>Đăng xuất</a></div></nav><section class=hero><div class=tag>YOUR SERVERS</div><h1>Chọn máy chủ</h1><p class=muted>Chỉ server bạn sở hữu hoặc có quyền Quản lý máy chủ mới được hiển thị.</p></section>{% if not servers %}<div class=panel>Không tìm thấy máy chủ phù hợp.</div>{% endif %}<div class=grid>{% for g in servers %}<a class=panel href='{{ url_for("dashboard",guild_id=g.id) }}'><div class=server><div class=avatar>{{ g.name[:1]|upper }}</div><div><strong>{{ g.name }}</strong><div class=muted>Thiết lập Yami →</div></div></div></a>{% endfor %}</div></main></html>"""

DASHBOARD = """<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{{ guild.name }} • Yami</title><style>""" + STYLE + """</style><main class=wrap><nav class=top><a class=brand href='/servers'>YAMI<span>.</span></a><a href='/servers' class=muted>← Máy chủ</a></nav><section class=hero><div class=tag>SERVER CONTROL</div><h1>{{ guild.name }}</h1><p class=muted>Thay đổi được lưu vào PostgreSQL và bot sẽ đọc cấu hình này.</p></section>{% if saved %}<div class=notice>Đã lưu cấu hình thành công.</div>{% endif %}<form method=post class=panel><input type=hidden name=csrf value='{{ csrf }}'><h2>Hệ thống</h2>{% for key,item in features.items() %}<div class=feature><div><strong>{{ item[0] }}</strong><p>{{ item[1] }}</p></div><label class=switch><input type=checkbox name='{{ key }}' {% if settings and settings[key] %}checked{% endif %}><span class=slider></span></label></div>{% endfor %}<h2 style='margin-top:28px'>Cấu hình chi tiết</h2><div class=grid><label class=field>Kênh chào mừng (ID)<input name=welcome_channel_id type=number min=1 value='{{ settings.welcome_channel_id if settings and settings.welcome_channel_id else "" }}' placeholder='Để trống = kênh mặc định'></label><label class=field>Kênh nhật ký (ID)<input name=log_channel_id type=number min=1 value='{{ settings.log_channel_id if settings and settings.log_channel_id else "" }}' placeholder='Nhập ID kênh log'></label><label class=field>Role tự động (ID)<input name=auto_role_id type=number min=1 value='{{ settings.auto_role_id if settings and settings.auto_role_id else "" }}' placeholder='Nhập ID role'></label><label class=field>Số tin nhắn spam<input name=spam_limit type=number min=3 max=20 value='{{ settings.spam_limit if settings else 6 }}'></label><label class=field>Cửa sổ chống spam (giây)<input name=spam_window type=number min=2 max=30 value='{{ settings.spam_window if settings else 5 }}'></label><label class=field>Timeout spam (giây)<input name=spam_timeout type=number min=10 max=10080 value='{{ settings.spam_timeout if settings else 60 }}'></label><label class=field>Tỷ lệ chữ HOA (%)<input name=caps_percent type=number min=50 max=100 value='{{ settings.caps_percent if settings else 75 }}'></label></div><p class=muted style='font-size:12px'>Có thể bật/tắt từng module. Bot cần được cấp quyền phù hợp và role bot phải cao hơn role tự động cấp.</p><div style='text-align:right;margin-top:18px'><button class=btn type=submit>Lưu cấu hình</button></div></form><div class=foot>Yami Management • Dashboard</div></main></html>"""

_schema_ready = False

@app.before_request
def ensure_schema():
    global _schema_ready
    # OAuth and server selection should still work even if PostgreSQL is temporarily down.
    # Database is required only by dashboard data routes.
    if DATABASE_URL and not _schema_ready and request.endpoint == "dashboard":
        try:
            init_db()
            _schema_ready = True
        except Exception:
            app.logger.exception("Không thể khởi tạo/kết nối PostgreSQL")
            return render_template_string(ERROR_PAGE, message="Không kết nối được PostgreSQL. Kiểm tra DATABASE_URL và trạng thái database trong Render."), 503

@app.get("/")
def home():
    return render_template_string(HOME)

@app.get("/health")
def health():
    try:
        with db() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok", "app": "Yami Dashboard", "database": "connected"}
    except Exception:
        return {"status": "degraded", "app": "Yami Dashboard", "database": "unavailable"}, 503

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
    return redirect("https://discord.com/oauth2/authorize?" + urlencode(params))

@app.get("/callback")
def callback():
    # Discord returns an error query when the user cancels authorization.
    if request.args.get("error"):
        app.logger.warning("Discord OAuth bị từ chối: %s", request.args.get("error_description", request.args.get("error")))
        return render_template_string(ERROR_PAGE, message="Bạn đã hủy đăng nhập Discord. Hãy quay lại trang chủ và thử lại."), 400

    expected = session.pop("oauth_state", None)
    if not expected or request.args.get("state") != expected:
        app.logger.warning("OAuth state không hợp lệ hoặc cookie phiên không được gửi về callback.")
        return render_template_string(ERROR_PAGE, message="Phiên đăng nhập không hợp lệ hoặc cookie bị chặn. Hãy bật cookie, truy cập bằng đúng một domain HTTPS rồi đăng nhập lại."), 400

    code = request.args.get("code")
    if not code:
        return render_template_string(ERROR_PAGE, message="Discord không trả về mã xác thực. Vui lòng đăng nhập lại."), 400

    try:
        response = requests.post(
            "https://discord.com/api/v10/oauth2/token",
            data={
                "client_id": DISCORD_CLIENT_ID,
                "client_secret": DISCORD_CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": DISCORD_REDIRECT_URI
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15
        )
        if not response.ok:
            app.logger.error("OAuth token exchange lỗi %s: %s", response.status_code, response.text[:1200])
            return render_template_string(ERROR_PAGE, message="Discord không xác thực được ứng dụng. Kiểm tra Client ID, Client Secret và Redirect URI trong cấu hình Render/Discord Developer Portal."), 502
        token = response.json()
        if not token.get("access_token"):
            app.logger.error("OAuth response thiếu access_token: %s", response.text[:1000])
            return render_template_string(ERROR_PAGE, message="Discord không cấp access token. Vui lòng kiểm tra cấu hình OAuth2."), 502
        session["access_token"] = token["access_token"]
        me = discord_get("/users/@me")
        session["user"] = me
        session.permanent = True
        return redirect(url_for("servers"))
    except HTTPException:
        raise
    except requests.RequestException:
        app.logger.exception("Lỗi mạng trong Discord OAuth callback")
        return render_template_string(ERROR_PAGE, message="Không thể kết nối Discord để hoàn tất đăng nhập. Vui lòng thử lại."), 502
    except Exception:
        app.logger.exception("Lỗi không xác định trong Discord OAuth callback")
        return render_template_string(ERROR_PAGE, message="Đăng nhập chưa hoàn tất do lỗi máy chủ. Hãy kiểm tra log của dịch vụ web để xem chi tiết."), 500

@app.get("/servers")
@login_required
def servers():
    try:
        guilds = discord_get("/users/@me/guilds") or []
        manageable = [g for g in guilds if can_manage(g)]
        return render_template_string(SERVERS, user=session.get("user", {}), servers=manageable)
    except HTTPException:
        raise
    except Exception as exc:
        app.logger.exception("Không tải được danh sách server Discord")
        return render_template_string(ERROR_PAGE, message=str(exc)), 502

@app.route("/dashboard/<int:guild_id>", methods=["GET", "POST"])
@login_required
def dashboard(guild_id):
    guilds = discord_get("/users/@me/guilds") or []
    guild = next((g for g in guilds if int(g["id"]) == guild_id and can_manage(g)), None)
    if not guild:
        abort(403)
    saved = False
    if request.method == "POST":
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        def optional_id(name):
            raw = request.form.get(name, "").strip()
            return int(raw) if raw else None
        values = {
            key: key in request.form for key in FEATURES
        }
        config = {
            "welcome_channel_id": optional_id("welcome_channel_id"),
            "log_channel_id": optional_id("log_channel_id"),
            "auto_role_id": optional_id("auto_role_id"),
            "spam_limit": max(3, min(20, int(request.form.get("spam_limit", 6)))),
            "spam_window": max(2, min(30, int(request.form.get("spam_window", 5)))),
            "spam_timeout": max(10, min(10080, int(request.form.get("spam_timeout", 60)))),
            "caps_percent": max(50, min(100, int(request.form.get("caps_percent", 75))))
        }
        all_values = {**values, **config}
        columns = ["guild_id", "guild_name", *all_values.keys()]
        placeholders = ",".join(["%s"] * len(columns))
        updates = ",".join([f"{key}=EXCLUDED.{key}" for key in all_values])
        sql = (
            f"INSERT INTO guild_settings ({','.join(columns)}) VALUES ({placeholders}) "
            f"ON CONFLICT (guild_id) DO UPDATE SET guild_name=EXCLUDED.guild_name,"
            f"{updates},updated_at=NOW()"
        )
        with db() as conn:
            conn.execute(sql, [guild_id, guild["name"], *all_values.values()])
        saved = True
    session["csrf"] = secrets.token_urlsafe(32)
    with db() as conn:
        settings = conn.execute(
            "SELECT * FROM guild_settings WHERE guild_id=%s", (guild_id,)
        ).fetchone()
    return render_template_string(
        DASHBOARD, guild=guild, settings=settings, features=FEATURES,
        saved=saved, csrf=session["csrf"]
    )

@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("HTTP 500 tại dashboard", exc_info=error)
    return render_template_string(ERROR_PAGE, message="Máy chủ gặp lỗi nội bộ. Hãy mở Logs của dịch vụ web để xem dòng traceback; trang đã ghi nhận lỗi thay vì hiển thị trang lỗi chung."), 500

@app.errorhandler(503)
def service_unavailable(error):
    return render_template_string(ERROR_PAGE, message=getattr(error, "description", "Dịch vụ tạm thời không khả dụng.")), 503

@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

if __name__ == "__main__":
    if DATABASE_URL:
        init_db()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
