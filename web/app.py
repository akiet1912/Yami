import os
from functools import wraps
from urllib.parse import urlencode

import psycopg
import requests
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template_string, request, session, url_for
from psycopg.rows import dict_row

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("WEB_SECRET_KEY", "change-this-before-deploying")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true")
DATABASE_URL = os.getenv("DATABASE_URL", "")
DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
DISCORD_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI", "http://127.0.0.1:5000/callback")
DISCORD_API = "https://discord.com/api/v10"

FEATURES = {
    "welcome_enabled": ("Chào mừng thành viên", "Gửi lời chào khi có thành viên mới."),
    "logging_enabled": ("Nhật ký hoạt động", "Lưu các sự kiện thành viên và kiểm duyệt."),
    "anti_spam_enabled": ("Chống spam", "Tự động xử lý tin nhắn lặp liên tục."),
    "leveling_enabled": ("Leveling", "Bật nền tảng tích lũy XP."),
    "ticket_enabled": ("Ticket", "Bật hệ thống hỗ trợ bằng ticket."),
    "giveaway_enabled": ("Giveaway", "Bật hệ thống sự kiện tặng quà."),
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
 welcome_channel_id BIGINT, log_channel_id BIGINT,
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
        abort(401)
    response = requests.get(DISCORD_API + path, headers={"Authorization": f"Bearer {token}"}, timeout=12)
    if response.status_code == 401:
        session.clear()
        return None
    response.raise_for_status()
    return response.json()

BASE_STYLE = """
:root{color-scheme:dark;--bg:#0c0d16;--panel:#151726;--panel2:#1b1e31;--line:#292d45;--muted:#9da3bd;--text:#f5f5ff;--purple:#9a7bff;--green:#55d6a0}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 15% 0%,#242044 0,transparent 38%),var(--bg);color:var(--text);font:15px Inter,system-ui,Arial,sans-serif}a{color:inherit;text-decoration:none}.wrap{max-width:1160px;margin:auto;padding:28px}.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:38px}.brand{font-size:21px;font-weight:800;letter-spacing:2px}.brand span{color:var(--purple)}.muted{color:var(--muted)}.btn{display:inline-flex;align-items:center;justify-content:center;border:0;border-radius:11px;padding:11px 16px;background:var(--purple);color:white;font-weight:700;cursor:pointer}.btn.secondary{background:#292d45}.hero{padding:35px 0 28px}.hero h1{font-size:clamp(32px,5vw,52px);margin:10px 0}.panel{background:linear-gradient(145deg,var(--panel),#121421);border:1px solid var(--line);border-radius:18px;padding:22px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}.server{display:flex;gap:14px;align-items:center}.avatar{width:48px;height:48px;border-radius:15px;background:#30294d;display:grid;place-items:center;font-size:20px;font-weight:800}.server h3{margin:0 0 5px}.tag{color:#c9baff;font-size:12px;letter-spacing:1.5px;font-weight:800}.feature{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:17px 0;border-bottom:1px solid var(--line)}.feature:last-child{border:0}.feature p{margin:5px 0 0;color:var(--muted);font-size:13px}.switch{position:relative;width:48px;height:27px;flex:none}.switch input{display:none}.slider{position:absolute;inset:0;border-radius:30px;background:#3a3d52;cursor:pointer;transition:.2s}.slider:before{content:'';position:absolute;width:19px;height:19px;left:4px;top:4px;border-radius:50%;background:white;transition:.2s}.switch input:checked+.slider{background:#8061ec}.switch input:checked+.slider:before{transform:translateX(21px)}.notice{padding:12px 15px;border-radius:10px;background:#24213c;color:#d8ceff;margin:14px 0}.foot{margin-top:35px;color:var(--muted);font-size:12px;text-align:center}@media(max-width:600px){.wrap{padding:18px}.top{align-items:flex-start;gap:12px}.feature{gap:10px}}
"""

HOME = """<!doctype html><html lang=vi><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Yami Dashboard</title><style>""" + BASE_STYLE + """</style></head><body><main class=wrap><nav class=top><div class=brand>YAMI<span>.</span></div><a class='btn secondary' href='{{ url_for("login") }}'>Đăng nhập Discord</a></nav><section class=hero><div class=tag>DISCORD SERVER MANAGEMENT</div><h1>Quản lý máy chủ<br><span style='color:var(--purple)'>đơn giản hơn.</span></h1><p class=muted>Điều khiển các tính năng Yami trong một dashboard hiện đại.</p><p style='margin-top:25px'><a class=btn href='{{ url_for("login") }}'>Bắt đầu với Discord →</a></p></section><section class=grid><div class=panel><div class=tag>SECURITY</div><h3>Bảo vệ máy chủ</h3><p class=muted>Quản lý chống spam và các công cụ kiểm duyệt.</p></div><div class=panel><div class=tag>COMMUNITY</div><h3>Xây dựng cộng đồng</h3><p class=muted>Chuẩn bị nền tảng leveling, chào mừng và sự kiện.</p></div><div class=panel><div class=tag>CONTROL</div><h3>Một nơi quản lý</h3><p class=muted>Cấu hình server và đồng bộ dữ liệu với bot.</p></div></section><div class=foot>Yami Management • Dashboard</div></main></body></html>"""

SERVERS = """<!doctype html><html lang=vi><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Chọn máy chủ • Yami</title><style>""" + BASE_STYLE + """</style></head><body><main class=wrap><nav class=top><a class=brand href='/'>YAMI<span>.</span></a><div>{{ user.username }} · <a class=muted href='/logout'>Đăng xuất</a></div></nav><div class=hero><div class=tag>YOUR SERVERS</div><h1>Chọn máy chủ</h1><p class=muted>Chỉ những server bạn có quyền quản lý mới có thể cấu hình.</p></div>{% if not servers %}<div class=panel>Không tìm thấy server phù hợp trong tài khoản Discord của bạn.</div>{% endif %}<div class=grid>{% for g in servers %}<a class=panel href='{{ url_for("dashboard", guild_id=g.id) }}'><div class=server><div class=avatar>{{ g.name[:1]|upper }}</div><div><h3>{{ g.name }}</h3><div class=muted>Quản lý máy chủ →</div></div></div></a>{% endfor %}</div><div class=foot>Yami Management</div></main></body></html>"""

DASHBOARD = """<!doctype html><html lang=vi><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{{ guild.name }} • Yami</title><style>""" + BASE_STYLE + """</style></head><body><main class=wrap><nav class=top><a class=brand href='/servers'>YAMI<span>.</span></a><a class=muted href='/servers'>← Tất cả máy chủ</a></nav><div class=hero><div class=tag>SERVER SETTINGS</div><h1>{{ guild.name }}</h1><p class=muted>Điều chỉnh các tính năng cho máy chủ này.</p></div>{% if saved %}<div class=notice>Đã lưu cấu hình thành công.</div>{% endif %}<form method=post class=panel><input type=hidden name=csrf value='{{ csrf }}'><h2 style='margin-top:0'>Tính năng</h2>{% for key, item in features.items() %}<div class=feature><div><strong>{{ item[0] }}</strong><p>{{ item[1] }}</p></div><label class=switch><input type=checkbox name='{{ key }}' {% if settings and settings[key] %}checked{% endif %}><span class=slider></span></label></div>{% endfor %}<div style='display:flex;justify-content:flex-end;margin-top:20px'><button class=btn type=submit>Lưu thay đổi</button></div></form><div class=foot>Thay đổi được lưu vào PostgreSQL và dùng chung với bot Yami.</div></main></body></html>"""

_schema_ready = False

@app.before_request
def ensure_schema():
    global _schema_ready
    if DATABASE_URL and not _schema_ready:
        init_db()
        _schema_ready = True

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
    if not DISCORD_CLIENT_ID or not DISCORD_CLIENT_SECRET:
        return "Thiếu DISCORD_CLIENT_ID hoặc DISCORD_CLIENT_SECRET trong biến môi trường.", 503
    state = os.urandom(24).hex()
    session["oauth_state"] = state
    params = {"client_id": DISCORD_CLIENT_ID, "redirect_uri": DISCORD_REDIRECT_URI, "response_type": "code", "scope": "identify guilds", "state": state}
    return redirect("https://discord.com/oauth2/authorize?" + urlencode(params))

@app.get("/callback")
def callback():
    if request.args.get("state") != session.pop("oauth_state", None):
        abort(400, "OAuth state không hợp lệ.")
    if request.args.get("error"):
        return redirect(url_for("home"))
    token_response = requests.post("https://discord.com/api/oauth2/token", data={"client_id": DISCORD_CLIENT_ID, "client_secret": DISCORD_CLIENT_SECRET, "grant_type": "authorization_code", "code": request.args.get("code"), "redirect_uri": DISCORD_REDIRECT_URI}, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=12)
    token_response.raise_for_status()
    token = token_response.json()
    session["access_token"] = token["access_token"]
    me = discord_get("/users/@me")
    if not me:
        abort(401)
    session["user"] = me
    return redirect(url_for("servers"))

@app.get("/servers")
@login_required
def servers():
    guilds = discord_get("/users/@me/guilds") or []
    manageable = [g for g in guilds if (int(g.get("permissions", "0")) & 0x20) == 0x20 or g.get("owner")]
    return render_template_string(SERVERS, user=session["user"], servers=manageable)

@app.route("/dashboard/<int:guild_id>", methods=["GET", "POST"])
@login_required
def dashboard(guild_id):
    guilds = discord_get("/users/@me/guilds") or []
    guild = next((g for g in guilds if int(g["id"]) == guild_id and ((int(g.get("permissions", "0")) & 0x20) == 0x20 or g.get("owner"))), None)
    if not guild:
        abort(403)
    saved = False
    if request.method == "POST":
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        values = {key: key in request.form for key in FEATURES}
        columns = ",".join(["guild_id", "guild_name", *FEATURES.keys()])
        placeholders = ",".join(["%s"] * (2 + len(FEATURES)))
        updates = ",".join([f"{key}=EXCLUDED.{key}" for key in FEATURES])
        with db() as conn:
            conn.execute(f"INSERT INTO guild_settings ({columns}) VALUES ({placeholders}) ON CONFLICT (guild_id) DO UPDATE SET guild_name=EXCLUDED.guild_name,{updates},updated_at=NOW()", [guild_id, guild["name"], *values.values()])
        saved = True
    session["csrf"] = os.urandom(24).hex()
    with db() as conn:
        settings = conn.execute("SELECT * FROM guild_settings WHERE guild_id=%s", (guild_id,)).fetchone()
    return render_template_string(DASHBOARD, guild=guild, settings=settings, features=FEATURES, saved=saved, csrf=session["csrf"])

@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

if __name__ == "__main__":
    if DATABASE_URL:
        init_db()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
