import html
import sqlite3
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "orders.db"
OUTPUT_PATH = BASE_DIR / "outputs" / "customer-preview.html"
STAGES = ("تحت التجهيز", "يتم الرش", "جاهز")


def escape(value):
    return html.escape(str(value), quote=True)


def render_item(item):
    stage = item["stage"]
    stage_index = STAGES.index(stage) if stage in STAGES else -1
    progress = []

    for index, label in enumerate(STAGES):
        state = "step-current" if index == stage_index else "step-done" if index < stage_index else ""
        progress.append(f'<span class="{state}">{escape(label)}</span>')
        if index < len(STAGES) - 1:
            line_state = "filled" if stage_index > index else ""
            progress.append(f'<i class="{line_state}"></i>')

    return (
        '<article class="item-card">'
        '<div class="item-top">'
        f'<strong>{escape(item["description"])}</strong>'
        f'<span class="status-label">{escape(stage)}</span>'
        '</div>'
        f'<div class="progress" aria-label="{escape(stage)}">{"".join(progress)}</div>'
        '</article>'
    )


def render_batch(batch, items, is_first):
    open_attribute = " open" if is_first else ""
    rendered_items = "".join(render_item(item) for item in items)
    ready_note = ""
    if any(item["stage"] == "جاهز" for item in items):
        ready_note = (
            '<div class="ready-note"><span>✓</span><div>'
            '<strong>توجد قطاعات جاهزة للاستلام</strong>'
            '</div></div>'
        )

    return (
        f'<details class="batch-card"{open_attribute}>'
        '<summary><span class="color-dot"></span>'
        f'<span class="batch-title">لون {escape(batch["color"])}'
        f'<small>تاريخ الدخول {escape(batch["received_on"])}</small></span>'
        f'<span class="item-count">{len(items)} قطاعات</span>'
        '<span class="chevron">⌄</span></summary>'
        f'<div class="batch-content">{rendered_items}{ready_note}</div>'
        '</details>'
    )


def render_client(client, batches, is_first):
    open_attribute = " open" if is_first else ""
    rendered_batches = "".join(
        render_batch(batch, items, batch_index == 0)
        for batch_index, (batch, items) in enumerate(batches)
    )
    if not batches:
        rendered_batches = '<div class="empty-state">لا توجد بيانات ألوان مضافة لهذا العميل.</div>'

    return (
        f'<details class="client-card"{open_attribute}>'
        '<summary>'
        f'<span class="avatar">{escape(client["name"][:1])}</span>'
        f'<span class="client-name">{escape(client["name"])}'
        f'<small>{len(batches)} بيانات ألوان</small></span>'
        f'<span class="code-pill">كود {escape(client["code"])}</span>'
        '<span class="chevron">⌄</span>'
        '</summary>'
        f'<div class="client-content">{rendered_batches}</div>'
        '</details>'
    )


def main():
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        clients = db.execute(
            "SELECT * FROM clients ORDER BY name COLLATE NOCASE"
        ).fetchall()
        phone_row = db.execute(
            "SELECT value FROM settings WHERE key='phone'"
        ).fetchone()
        phone = phone_row["value"] if phone_row else ""

        rendered_clients = []
        for index, client in enumerate(clients):
            batches = db.execute(
                "SELECT * FROM batches WHERE client_id=? "
                "ORDER BY received_on DESC, id DESC",
                (client["id"],),
            ).fetchall()
            client_batches = []
            for batch in batches:
                items = db.execute(
                    "SELECT * FROM items WHERE batch_id=? ORDER BY id",
                    (batch["id"],),
                ).fetchall()
                client_batches.append((batch, items))
            rendered_clients.append(
                render_client(client, client_batches, index == 0)
            )

    clients_html = "".join(rendered_clients)
    if not clients_html:
        clients_html = '<div class="empty-state">لا توجد بيانات عملاء مسجلة.</div>'

    footer_phone = (
        f'<a href="tel:{escape(phone)}">{escape(phone)}</a>'
        if phone
        else "لم يُسجّل رقم الشركة."
    )
    document = f"""<!doctype html>
<html lang="ar" dir="rtl">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="color-scheme" content="light">
    <title>معاينة بيانات العملاء — شركة عكا</title>
    <link rel="stylesheet" href="../static/style.css">
  </head>
  <body>
    <header class="topbar">
      <a class="brand" href="#">
        <span class="brand-mark">م</span>
        <span>شركه عكا<small>لتلوين قطاعات الالموتال</small></span>
      </a>
      <span class="top-link">معاينة محلية</span>
    </header>
    <main class="container">
      <section class="hero">
        <div class="eyebrow">معاينة بيانات المشروع</div>
        <h1>بيانات العملاء،<br><span>كما هي مسجلة.</span></h1>
        <p>تُعرض البيانات المحفوظة حاليًا على هذا الجهاز دون تعديلها.</p>
      </section>
      <section class="clients-section">
        <div class="section-heading">
          <div><div class="eyebrow">قاعدة بيانات المشروع</div><h2>العملاء والبيانات</h2></div>
          <span class="count-pill">{len(clients)} عملاء</span>
        </div>
        {clients_html}
      </section>
    </main>
    <footer>للاستفسار أو الاستلام اتصل بنا {footer_phone}</footer>
  </body>
</html>
"""
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(document, encoding="utf-8")
    print(f"Preview generated: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
