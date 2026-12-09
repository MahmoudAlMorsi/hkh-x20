from datetime import date
import os
import secrets
import sqlite3
from functools import wraps
from threading import Lock
from time import monotonic

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from flask import Response
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix
import qrcode
import qrcode.image.svg

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "orders.db")
app = Flask(__name__)
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-secret-before-publishing"), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=PUBLIC_BASE_URL.startswith("https://"))
if os.environ.get("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
ADMIN_PIN = os.environ.get("ADMIN_PIN", "1234")
STAGES = ["تحت التجهيز", "يتم الرش", "جاهز"]
LOGIN_FAILURES = {}
LOGIN_FAILURES_LOCK = Lock()


def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    with connect_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                code TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                color TEXT NOT NULL,
                received_on TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
                description TEXT NOT NULL,
                stage TEXT NOT NULL DEFAULT 'تحت التجهيز'
            );
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('phone','')")
def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped


def new_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.before_request
def check_csrf_token():
    if request.method == "POST":
        expected = session.get("_csrf_token", "")
        submitted = request.form.get("_csrf_token", "")
        if not expected or not submitted or not secrets.compare_digest(expected, submitted):
            abort(400, description="انتهت صلاحية النموذج. أعد تحميل الصفحة وحاول مرة أخرى.")


def tracking_url(code):
    path = url_for("track", code=code)
    return f"{PUBLIC_BASE_URL}{path}" if PUBLIC_BASE_URL else url_for("track", code=code, _external=True)

def get_batches(db, client_id):
    batches = db.execute("SELECT * FROM batches WHERE client_id=? ORDER BY received_on DESC, id DESC",
                         (client_id,)).fetchall()
    result = []
    for batch in batches:
        items = db.execute("SELECT * FROM items WHERE batch_id=? ORDER BY id", (batch["id"],)).fetchall()
        result.append({"batch": batch, "items": items})
    return result


@app.context_processor
def global_settings():
    with connect_db() as db:
        phone = db.execute("SELECT value FROM settings WHERE key='phone'").fetchone()[0]
    def csrf_input():
        return Markup(f'<input type="hidden" name="_csrf_token" value="{new_csrf_token()}">')
    return {"company_phone": phone, "csrf_input": csrf_input, "tracking_url": tracking_url}


@app.route("/")
def home():
    return redirect(url_for("login") if session.get("admin") else url_for("track"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        remote = request.remote_addr or "unknown"
        now = monotonic()
        with LOGIN_FAILURES_LOCK:
            attempts, blocked_until = LOGIN_FAILURES.get(remote, (0, 0))
        if blocked_until > now:
            flash("محاولات كثيرة. انتظر قليلًا ثم حاول مرة أخرى.", "error")
            return render_template("login.html"), 429
        pin = request.form.get('pin', '').encode('utf-8')
        expected_pin = ADMIN_PIN.encode('utf-8')
        if secrets.compare_digest(pin, expected_pin):
            session["admin"] = True
            return redirect(url_for("dashboard"))
        with LOGIN_FAILURES_LOCK:
            attempts, _ = LOGIN_FAILURES.get(remote, (0, 0))
            attempts += 1
            LOGIN_FAILURES[remote] = (attempts, now + 600 if attempts >= 8 else 0)
        flash("رمز الإدارة غير صحيح", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("track"))


@app.route("/track", methods=["GET", "POST"])
def track():
    code = (request.values.get("code") or "").strip()
    client = None
    batches = []
    if code:
        with connect_db() as db:
            client = db.execute("SELECT * FROM clients WHERE code=?", (code,)).fetchone()
            if client:
                batches = get_batches(db, client["id"])
    return render_template("track.html", client=client, batches=batches, code=code)


@app.route("/admin")
@admin_required
def dashboard():
    with connect_db() as db:
        clients = db.execute("SELECT * FROM clients ORDER BY name COLLATE NOCASE").fetchall()
        data = [{"client": client, "batches": get_batches(db, client["id"])} for client in clients]
        phone = db.execute("SELECT value FROM settings WHERE key='phone'").fetchone()[0]
    return render_template("admin.html", data=data, phone=phone)


@app.route("/admin/client", methods=["POST"])
@admin_required
def add_client():
    name = request.form.get("name", "").strip()
    if not name:
        flash("اكتب اسم العميل أولًا", "error")
    else:
        code = secrets.token_urlsafe(6).upper()
        with connect_db() as db:
            db.execute("INSERT INTO clients(name,code) VALUES(?,?)", (name, code))
        flash(f"تمت إضافة {name} — كود المتابعة: {code}", "success")
    return redirect(url_for("dashboard"))


@app.route("/admin/client/<int:client_id>/rename", methods=["POST"])
@admin_required
def edit_client(client_id):
    name = request.form.get("name", "").strip()
    if not name:
        flash("اكتب اسم العميل أولًا", "error")
    else:
        with connect_db() as db:
            if not db.execute("SELECT id FROM clients WHERE id=?", (client_id,)).fetchone():
                abort(404)
            db.execute("UPDATE clients SET name=? WHERE id=?", (name, client_id))
        flash("تم تحديث اسم العميل", "success")
    return redirect(url_for("dashboard"))

@app.route("/admin/batch", methods=["POST"])
@admin_required
def add_batch():
    client_id = request.form.get("client_id", type=int)
    color = request.form.get("color", "").strip()
    received = request.form.get("received_on", "").strip() or date.today().isoformat()
    descriptions = [x.strip() for x in request.form.get("items", "").splitlines() if x.strip()]
    if not color or not descriptions:
        flash("اكتب كود اللون وقطاعًا واحدًا على الأقل", "error")
    else:
        with connect_db() as db:
            if not db.execute("SELECT id FROM clients WHERE id=?", (client_id,)).fetchone():
                abort(404)
            bid = db.execute("INSERT INTO batches(client_id,color,received_on) VALUES(?,?,?)",
                             (client_id, color, received)).lastrowid
            db.executemany("INSERT INTO items(batch_id,description) VALUES(?,?)",
                           [(bid, item) for item in descriptions])
        flash("تمت إضافة بيان اللون والقطاعات", "success")
    return redirect(url_for("dashboard"))


@app.route("/admin/item/<int:item_id>", methods=["POST"])
@admin_required
def update_item(item_id):
    stage = request.form.get("stage", "")
    if stage not in STAGES:
        abort(400)
    with connect_db() as db:
        db.execute("UPDATE items SET stage=? WHERE id=?", (stage, item_id))
    flash("تم تحديث مرحلة القطاع", "success")
    return redirect(url_for("dashboard"))


@app.route("/admin/phone", methods=["POST"])
@admin_required
def update_phone():
    phone = request.form.get("phone", "").strip()
    with connect_db() as db:
        db.execute("UPDATE settings SET value=? WHERE key='phone'", (phone,))
    flash("تم حفظ رقم الشركة", "success")
    return redirect(url_for("dashboard"))


@app.route("/admin/qr/<int:client_id>")
@admin_required
def client_qr(client_id):
    with connect_db() as db:
        client = db.execute("SELECT code FROM clients WHERE id=?", (client_id,)).fetchone()
    if not client:
        abort(404)
    link = tracking_url(client["code"])
    qr = qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    from io import BytesIO
    output = BytesIO()
    qr.save(output)
    return Response(output.getvalue(), mimetype="image/svg+xml",
                    headers={"Content-Disposition": f"inline; filename=customer-{client_id}.svg"})


@app.route("/admin/batch/<int:batch_id>/delete", methods=["POST"])
@admin_required
def delete_batch(batch_id):
    with connect_db() as db:
        db.execute("DELETE FROM batches WHERE id=?", (batch_id,))
    flash("تم حذف البيان", "success")
    return redirect(url_for("dashboard"))


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
