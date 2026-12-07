# app.py
import os
import json
import random
import string
import subprocess
from datetime import datetime
from pathlib import Path

from flask import (
    Flask, request, render_template, redirect,
    url_for, session, jsonify
)

app = Flask(__name__)
app.secret_key = ''.join(random.choices(string.ascii_letters + string.digits, k=32))

# ============================================================
# КОНФИГ
# ============================================================
HOST = "0.0.0.0"
PORT = 5375

GITHUB_USERNAME = os.environ.get("GH_USER", "YOUR_USERNAME")
GITHUB_REPO     = os.environ.get("GH_REPO", "Virtual-terminal")
GITHUB_BRANCH   = os.environ.get("GH_BRANCH", "main")
GITHUB_TOKEN    = os.environ.get("GH_TOKEN", "")

REPO_LOCAL_PATH = Path(os.environ.get("REPO_PATH", "./Virtual-terminal")).resolve()

# %TEMP% на винде → C:\Users\<user>\AppData\Local\Temp
TEMP_DIR = Path(os.environ.get("TEMP", os.environ.get("TMP", "/tmp")))
LOG_PATH = TEMP_DIR / "oplata_log.txt"

FIO_FILE = Path("./fio.txt")  # храним ФИО продавца

# ============================================================
# УТИЛИТЫ
# ============================================================
def write_log(entry: dict):
    """Пишет одну JSON-строку в %TEMP%\\oplata_log.txt"""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

def load_fio() -> str:
    if FIO_FILE.exists():
        return FIO_FILE.read_text(encoding="utf-8").strip() or "Не указан"
    return "Не указан"

def save_fio(fio: str):
    FIO_FILE.write_text(fio.strip(), encoding="utf-8")

# ============================================================
# ГЛАВНАЯ — ввод суммы и товара
# ============================================================
@app.route("/")
def index():
    return render_template("index.html", fio=load_fio())

@app.route("/set_order", methods=["POST"])
def set_order():
    amount_raw = request.form.get("amount", "").replace(",", ".").strip()
    item = request.form.get("item", "").strip()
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

# ============================================================
# ВЫБОР СПОСОБА ОПЛАТЫ
# ============================================================
@app.route("/pay")
def pay_choice():
    if "amount" not in session:
        return redirect(url_for("index"))
    return render_template(
        "pay.html",
        amount=session["amount"],
        item=session["item"],
    )

# ============================================================
# КАРТА — виртуальное окно, оплата НЕ проходит
# ============================================================
@app.route("/pay/card")
def pay_card():
    if "amount" not in session:
        return redirect(url_for("index"))
    return render_template(
        "card.html",
        amount=session["amount"],
        item=session["item"],
    )

@app.route("/pay/card/attempt", methods=["POST"])
def pay_card_attempt():
    # имитация: приложили карту → оплата не прошла
    session["pay_method"] = "card"
    session["pay_status"] = "failed"
    return redirect(url_for("pay_card_failed"))

@app.route("/pay/card/failed")
def pay_card_failed():
    if "amount" not in session:
        return redirect(url_for("index"))
    return render_template(
        "card_failed.html",
        amount=session["amount"],
        item=session["item"],
    )

# ============================================================
# НАЛИЧНЫЕ — подтверждение Да/Нет
# ============================================================
@app.route("/pay/cash")
def pay_cash():
    if "amount" not in session:
        return redirect(url_for("index"))
    return render_template(
        "cash.html",
        amount=session["amount"],
        item=session["item"],
    )

@app.route("/pay/cash/confirm", methods=["POST"])
def pay_cash_confirm():
    if "amount" not in session:
        return redirect(url_for("index"))
    session["pay_method"] = "cash"
    session["pay_status"] = "success"
    return redirect(url_for("pay_success"))

# ============================================================
# УСПЕХ — формируем чек, лог, публикация на github
# ============================================================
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
        "fio":        load_fio(),
    }

    # 1) локальный лог
    write_log(receipt)

    # 2) публикация на github
    try:
        link = publish_receipt(receipt)
    except Exception as e:
        link = f"Ошибка публикации: {e}"

    receipt["link"] = link

    # 3) рендер чека
    return render_template("receipt.html", r=receipt)

# ============================================================
# УСТАНОВКА ФИО (тройной тап в правый верхний угол)
# ============================================================
@app.route("/set_fio", methods=["POST"])
def set_fio():
    data = request.get_json(silent=True) or {}
    fio = (data.get("fio") or "").strip()
    if not fio:
        return jsonify({"ok": False, "error": "пусто"}), 400
    save_fio(fio)
    return jsonify({"ok": True, "fio": fio})

# ============================================================
# GITHUB PUBLISH
# ============================================================
def ensure_repo_local() -> Path:
    REPO_LOCAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not (REPO_LOCAL_PATH / ".git").exists():
        if GITHUB_TOKEN:
            url = f"https://{GITHUB_USERNAME}:{GITHUB_TOKEN}@github.com/{GITHUB_USERNAME}/{GITHUB_REPO}.git"
        else:
            url = f"https://github.com/{GITHUB_USERNAME}/{GITHUB_REPO}.git"
        subprocess.run(["git", "clone", url, str(REPO_LOCAL_PATH)], check=True)
    else:
        subprocess.run(
            ["git", "-C", str(REPO_LOCAL_PATH), "pull", "origin", GITHUB_BRANCH],
            check=False,
            capture_output=True,
        )
    return REPO_LOCAL_PATH

def build_receipt_html(r: dict) -> str:
    method_ru = "Наличные" if r["method"] == "cash" else "Карта"
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Чек {r['receipt_id']}</title>
<style>
  body {{ font-family: 'Courier New', monospace; background:#f5f5f5; margin:0; padding:20px; }}
  .receipt {{ max-width:420px; margin:40px auto; background:#fff; padding:28px 22px; border-radius:10px; box-shadow:0 2px 12px rgba(0,0,0,.1); }}
  h1 {{ font-size:18px; text-align:center; margin:0 0 6px; letter-spacing:1px; }}
  .sub {{ text-align:center; font-size:11px; color:#777; margin-bottom:20px; }}
  .row {{ display:flex; justify-content:space-between; font-size:13px; padding:6px 0; border-bottom:1px dashed #ddd; }}
  .row:last-child {{ border-bottom:none; }}
  .total {{ font-size:16px; font-weight:bold; padding-top:12px; border-top:2px solid #222; margin-top:10px; }}
  .label {{ color:#666; }}
  .footer {{ text-align:center; font-size:10px; color:#999; margin-top:22px; }}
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
    <div class="row total"><span>ИТОГО</span><span>{r['amount']:.2f} ₽</span></div>
    <div class="footer">Спасибо за покупку!</div>
  </div>
</body>
</html>"""

def publish_receipt(r: dict) -> str:
    repo = ensure_repo_local()

    # 1) перезаписываем index.html
    html = build_receipt_html(r)
    (repo / "index.html").write_text(html, encoding="utf-8")

    # 2) git add / commit / push
    subprocess.run(["git", "-C", str(repo), "add", "index.html"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", f"receipt {r['receipt_id']}"],
        check=False,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "push", "origin", GITHUB_BRANCH],
        check=True,
    )

    # 3) ссылка на github pages
    return f"https://{GITHUB_USERNAME}.github.io/{GITHUB_REPO}/"

# ============================================================
# СТАРТ
# ============================================================
if __name__ == "__main__":
    print(f"[worm shadow] запуск на http://0.0.0.0:{PORT}")
    app.run(host=HOST, port=PORT, debug=False)
