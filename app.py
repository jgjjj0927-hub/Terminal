# app.py
import os
import io
import json
import random
import string
import base64
import requests
import qrcode
from datetime import datetime, timedelta
from pathlib import Path

from flask import (
    Flask, request, render_template, redirect,
    url_for, session, jsonify
)

app = Flask(__name__)
app.secret_key = "worm-shadow-fixed-key-2026"

# ============================================================
# КОНФИГ
# ============================================================
HOST = "0.0.0.0"
PORT = 5375

GITHUB_USERNAME = "jgjjj0927-hub"
GITHUB_REPO     = "Virtual-terminal"
GITHUB_BRANCH   = "main"
GITHUB_TOKEN    = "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"

TELEGRAM_BOT_TOKEN = "9131807079:AAHWLPUiGMS7R7CpzykamBD8dYQUP6JjcBs"
TELEGRAM_CHAT_ID   = "8224529558"

TEMP_DIR = Path(os.environ.get("TEMP", os.environ.get("TMP", "/tmp")))
LOG_PATH = TEMP_DIR / "oplata_log.txt"

FIO_FILE     = Path("./fio.txt")
ADDRESS_FILE = Path("./address.txt")
SBP_FILE     = Path("./sbp.txt")

GH_API = "https://api.github.com"

# ============================================================
# УТИЛИТЫ
# ============================================================
TEMP_DIR.mkdir(parents=True, exist_ok=True)

def write_log(entry: dict):
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

def load_text(path: Path, default: str = "Не указан") -> str:
    if path.exists():
        return path.read_text(encoding="utf-8").strip() or default
    return default

def save_text(path: Path, value: str):
    path.write_text(value.strip(), encoding="utf-8")

def qr_data_uri(text: str) -> str:
    qr = qrcode.QRCode(box_size=10, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

def read_recent_sales(hours: int = 24):
    if not LOG_PATH.exists():
        return []
    cutoff = datetime.now() - timedelta(hours=hours)
    result = []
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                paid = datetime.strptime(rec["paid_at"], "%Y-%m-%d %H:%M:%S")
                if paid >= cutoff:
                    result.append(rec)
            except Exception:
                continue
    return result

# ============================================================
# GITHUB API
# ============================================================
def gh_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

def gh_get_sha(path_in_repo: str):
    url = f"{GH_API}/repos/{GITHUB_USERNAME}/{GITHUB_REPO}/contents/{path_in_repo}"
    r = requests.get(url, headers=gh_headers(), params={"ref": GITHUB_BRANCH}, timeout=15)
    if r.status_code == 200:
        return r.json().get("sha")
    return None

def gh_put_file(path_in_repo: str, content: str, message: str):
    url = f"{GH_API}/repos/{GITHUB_USERNAME}/{GITHUB_REPO}/contents/{path_in_repo}"
    payload = {
        "message": message,
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "branch": GITHUB_BRANCH,
    }
    sha = gh_get_sha(path_in_repo)
    if sha:
        payload["sha"] = sha
    r = requests.put(url, headers=gh_headers(), json=payload, timeout=20)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"GitHub {r.status_code}: {r.text[:300]}")
    return r.json()

# ============================================================
# TELEGRAM
# ============================================================
def telegram_send_document(svg_text: str, caption: str):
    if not TELEGRAM_BOT_TOKEN or ":" not in TELEGRAM_BOT_TOKEN:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
    files = {"document": ("receipt.svg", io.BytesIO(svg_text.encode("utf-8")), "image/svg+xml")}
    data = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption}
    try:
        r = requests.post(url, data=data, files=files, timeout=20)
        return r.ok
    except Exception:
        return False

# ============================================================
# SVG-ЧЕК
# ============================================================
def build_receipt_svg(r: dict) -> str:
    method_ru = "Наличные" if r["method"] == "cash" else "Карта"
    lines = [
        ("Товар",         r["item"]),
        ("Сумма",         f"{r['amount']:.2f} RUB"),
        ("Способ оплаты", method_ru),
        ("Заказ",         r["order_time"]),
        ("Оплата",        r["paid_at"]),
        ("Продавец",      r["fio"]),
        ("Адрес",         r["address"]),
    ]
    width, height = 420, 580
    header = 90
    row_h = 40
    footer = 90
    svg_rows = ""
    y = header + 20
    for label, value in lines:
        svg_rows += f'''
        <text x="24" y="{y}" font-family="Courier New, monospace" font-size="13" fill="#666">{label}</text>
        <text x="{width-24}" y="{y}" text-anchor="end" font-family="Courier New, monospace" font-size="13" fill="#111">{value}</text>
        <line x1="24" y1="{y+10}" x2="{width-24}" y2="{y+10}" stroke="#cccccc" stroke-width="1"/>
        '''
        y += row_h
    total_y = y + 20
    link = r.get("link", "")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height + footer}" viewBox="0 0 {width} {height + footer}">
  <rect width="100%" height="100%" fill="#ffffff"/>
  <text x="{width/2}" y="40" text-anchor="middle" font-family="Courier New, monospace" font-size="18" font-weight="bold" fill="#111">КАССОВЫЙ ЧЕК</text>
  <text x="{width/2}" y="62" text-anchor="middle" font-family="Courier New, monospace" font-size="11" fill="#777">№ {r['receipt_id']}</text>
  {svg_rows}
  <line x1="24" y1="{total_y-20}" x2="{width-24}" y2="{total_y-20}" stroke="#111111" stroke-width="2"/>
  <text x="24" y="{total_y}" font-family="Courier New, monospace" font-size="16" font-weight="bold" fill="#111">ИТОГО</text>
  <text x="{width-24}" y="{total_y}" text-anchor="end" font-family="Courier New, monospace" font-size="16" font-weight="bold" fill="#111">{r['amount']:.2f} RUB</text>
  <text x="{width/2}" y="{total_y + 40}" text-anchor="middle" font-family="Courier New, monospace" font-size="10" fill="#999">Спасибо за покупку!</text>
  <text x="{width/2}" y="{total_y + 60}" text-anchor="middle" font-family="Courier New, monospace" font-size="8" fill="#aaaaaa">{link}</text>
</svg>'''

def build_receipt_html(r: dict, svg_url: str) -> str:
    method_ru = "Наличные" if r["method"] == "cash" else "Карта"
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Чек {r['receipt_id']}</title>
<style>
  body {{ font-family:'Courier New', monospace; background:#f5f5f5; margin:0; padding:20px; }}
  .receipt {{ max-width:420px; margin:40px auto; background:#fff; padding:28px 22px; border-radius:10px; box-shadow:0 2px 12px rgba(0,0,0,.1); }}
  h1 {{ font-size:18px; text-align:center; margin:0 0 6px; letter-spacing:1px; }}
  .sub {{ text-align:center; font-size:11px; color:#777; margin-bottom:20px; }}
  .row {{ display:flex; justify-content:space-between; font-size:13px; padding:6px 0; border-bottom:1px solid #ddd; }}
  .row:last-child {{ border-bottom:none; }}
  .total {{ font-size:16px; font-weight:bold; padding-top:12px; border-top:2px solid #222; margin-top:10px; }}
  .label {{ color:#666; }}
  .footer {{ text-align:center; font-size:10px; color:#999; margin-top:22px; }}
  .receipt-img {{ width:100%; max-width:420px; display:block; margin:20px auto; border-radius:10px; }}
  .btn {{ display:block; text-align:center; background:#4a8cff; color:#fff; padding:14px; border-radius:10px; text-decoration:none; font-weight:600; margin:16px auto; max-width:420px; }}
</style>
</head>
<body>
  <div class="receipt">
    <h1>КАССОВЫЙ ЧЕК</h1>
    <div class="sub">№ {r['receipt_id']}</div>
    <div class="row"><span class="label">Товар</span><span>{r['item']}</span></div>
    <div class="row"><span class="label">Сумма</span><span>{r['amount']:.2f} ₽</span></div>
    <div class="row"><span class="label">Способ оплаты</span><span>{method_ru}</span></div>
    <div class="row"><span class="label">Время заказа</span><span>{r['order_time']}</span></div>
    <div class="row"><span class="label">Время оплаты</span><span>{r['paid_at']}</span></div>
    <div class="row"><span class="label">Продавец</span><span>{r['fio']}</span></div>
    <div class="row"><span class="label">Адрес магазина</span><span>{r['address']}</span></div>
    <div class="row total"><span>ИТОГО</span><span>{r['amount']:.2f} ₽</span></div>
    <div class="footer">Спасибо за покупку!</div>
  </div>
  <img src="{svg_url}" alt="Чек" class="receipt-img">
  <a href="{svg_url}" download="receipt_{r['receipt_id']}.svg" class="btn">Скачать чек (SVG)</a>
</body>
</html>"""

# ============================================================
# ГЛАВНАЯ
# ============================================================
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/set_order", methods=["POST"])
def set_order():
    amount_raw = request.form.get("amount", "").replace(",", ".").strip()
    item = request.form.get("item", "").strip()

    # --- спец-функция «Выгрузка» ---
    if item.lower() == "выгрузка" and amount_raw == "800000":
        sales = read_recent_sales(24)
        total = sum(s["amount"] for s in sales)
        return render_template(
            "vygruzka.html",
            sales=sales,
            total=total,
            count=len(sales),
        )

    try:
        amount = float(amount_raw)
    except ValueError:
        return "Неверная сумма", 400
    if amount <= 0:
        return "Сумма должна быть больше нуля", 400

    session["amount"] = amount
    session["item"]   = item or "Без названия"
    session["time"]   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return redirect(url_for("pay_choice"))

@app.route("/pay")
def pay_choice():
    if "amount" not in session:
        return redirect(url_for("index"))
    return render_template("pay.html", amount=session["amount"], item=session["item"])

@app.route("/pay/card")
def pay_card():
    if "amount" not in session:
        return redirect(url_for("index"))
    sbp = load_text(SBP_FILE, "")
    qr = qr_data_uri(sbp) if sbp else ""
    return render_template("card.html", amount=session["amount"], item=session["item"], qr=qr, sbp_link=sbp)

@app.route("/pay/card/paid", methods=["POST"])
def pay_card_paid():
    session["pay_method"] = "card"
    session["pay_status"] = "success"
    return redirect(url_for("pay_success"))

@app.route("/pay/cash")
def pay_cash():
    if "amount" not in session:
        return redirect(url_for("index"))
    return render_template("cash.html", amount=session["amount"], item=session["item"])

@app.route("/pay/cash/confirm", methods=["POST"])
def pay_cash_confirm():
    if "amount" not in session:
        return redirect(url_for("index"))
    session["pay_method"] = "cash"
    session["pay_status"] = "success"
    return redirect(url_for("pay_success"))

@app.route("/pay/success")
def pay_success():
    if "amount" not in session or session.get("pay_status") != "success":
        return redirect(url_for("index"))

    receipt = {
        "receipt_id": ''.join(random.choices(string.ascii_uppercase + string.digits, k=10)),
        "amount":     round(float(session["amount"]), 2),
        "item":       session["item"],
        "order_time": session["time"],
        "paid_at":    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "method":     session.get("pay_method", "unknown"),
        "fio":        load_text(FIO_FILE),
        "address":    load_text(ADDRESS_FILE, "Не указан"),
    }

    write_log(receipt)

    pages_url = f"https://{GITHUB_USERNAME}.github.io/{GITHUB_REPO}/"
    svg_file  = f"receipt_{receipt['receipt_id']}.svg"
    svg_url   = f"{pages_url}{svg_file}"
    receipt["link"] = pages_url
    receipt["svg_url"] = svg_url
    receipt["published"] = False
    receipt["error"] = ""

    svg_text  = build_receipt_svg(receipt)
    html_text = build_receipt_html(receipt, svg_url)

    try:
        gh_put_file("index.html", html_text, f"receipt {receipt['receipt_id']}")
        gh_put_file(svg_file, svg_text, f"svg {receipt['receipt_id']}")
        receipt["published"] = True
    except Exception as e:
        receipt["error"] = str(e)

    telegram_send_document(svg_text, f"Чек {receipt['receipt_id']} — {receipt['amount']:.2f} RUB")

    return render_template("receipt.html", r=receipt)

# ============================================================
# ПРОСТРАНСТВЕННОЕ ОКНО
# ============================================================
@app.route("/space")
def space_window():
    return render_template("space.html")

# ============================================================
# ФИО / АДРЕС / СБП
# ============================================================
@app.route("/set_fio", methods=["POST"])
def set_fio():
    data = request.get_json(silent=True) or {}
    fio = (data.get("fio") or "").strip()
    if not fio:
        return jsonify({"ok": False}), 400
    save_text(FIO_FILE, fio)
    return jsonify({"ok": True, "fio": fio})

@app.route("/set_address", methods=["POST"])
def set_address():
    data = request.get_json(silent=True) or {}
    addr = (data.get("address") or "").strip()
    if not addr:
        return jsonify({"ok": False}), 400
    save_text(ADDRESS_FILE, addr)
    return jsonify({"ok": True, "address": addr})

@app.route("/set_sbp", methods=["POST"])
def set_sbp():
    data = request.get_json(silent=True) or {}
    link = (data.get("sbp") or "").strip()
    if not link:
        return jsonify({"ok": False}), 400
    save_text(SBP_FILE, link)
    return jsonify({"ok": True, "sbp": link})

# ============================================================
if __name__ == "__main__":
    print(f"[worm shadow] запуск на http://0.0.0.0:{PORT}")
    app.run(host=HOST, port=PORT, debug=False)
