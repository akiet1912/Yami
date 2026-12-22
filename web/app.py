import os
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)
app.secret_key = os.getenv("WEB_SECRET_KEY", "dev-only-change-me")

PAGE = """
<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yami Dashboard</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#10101a;color:#f4f2ff;font:16px Arial,sans-serif}
main{max-width:900px;margin:8vh auto;padding:24px}
.panel{background:#1b1a2b;border:1px solid #34304e;border-radius:18px;padding:28px}
small{color:#aaa5c4}.tag{display:inline-block;background:#30294d;padding:7px 12px;border-radius:99px;color:#c9b8ff}
</style></head>
<body><main><div class="panel"><span class="tag">YAMI • MANAGEMENT</span>
<h1>Dashboard Yami</h1><p>Website đã hoạt động.</p>
<small>Đây là phiên bản nền tảng. Đăng nhập Discord và quản lý cấu hình sẽ được bổ sung ở bước tiếp theo.</small>
</div></main></body></html>
"""

@app.get("/")
def home():
    return render_template_string(PAGE)

@app.get("/health")
def health():
    return jsonify(status="ok", app="Yami Dashboard")
