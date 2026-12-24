import os
import re
import sys
import math
import time
import shutil
import sqlite3
import random
import string
import tempfile
import threading
import subprocess
from datetime import datetime


# --- অটো প্যাকেজ ইনস্টলার ফাংশন ---
def install_and_import(package_name, import_name=None):
    if import_name is None:
        import_name = package_name
    try:
        __import__(import_name)
    except ImportError:
        print(f"📦 {package_name} লাইব্রেরিটি পাওয়া যায়নি। অটো ইনস্টল করা হচ্ছে...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", package_name])
            print(f"✅ {package_name} সফলভাবে ইনস্টল হয়েছে!")
        except Exception as e:
            print(f"❌ {package_name} ইনস্টল করতে সমস্যা হয়েছে: {e}")
            sys.exit(1)


install_and_import("pyTelegramBotAPI", "telebot")
install_and_import("openpyxl", "openpyxl")

import telebot
from telebot import types
import openpyxl
from openpyxl.styles import Font, PatternFill

# --- কনফিগারেশন ---
BOT_NAME = "Meta Shop Pro"
BOT_TOKEN = "9183969576:AAHiQMZo_HLeGTmKuOGTZxL29V76Ji8VKnU"
BOT_USERNAME = "Meta_Shop_probot"
ADMIN_USERNAME = "MILONSHEIKH11"
GROUP_LINK = "https://t.me/Metashoppro77"
ADMIN_ID = 8488657960
ADMIN_ID_2 = 5465717106

# 🔥 আপনার Binance Pay ID এখানে দিন
BINANCE_PAY_ID = "123456789"
# ১ USDT = কত টাকা (ডিফল্ট রেট; অ্যাডমিন প্যানেল থেকে পরিবর্তন করা যাবে)
BINANCE_RATE_BDT = 120.0

DB_PATH = "bot_database.db"
XLSX_DIR = "xlsx_stocks"
os.makedirs(XLSX_DIR, exist_ok=True)

MIN_DEPOSIT = 10.0
MAX_DEPOSIT = 50000.0
MAX_ORDER_QTY = 500
MAX_PENDING_DEPOSITS = 2

# ⚡ মাল্টি-থ্রেডিং ও অ্যাটমিক লক
bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=8)
purchase_lock = threading.RLock()
admin_state = {}


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def html_escape(text):
    if text is None:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def ui_card(title, lines):
    """মোবাইল-সেফ কার্ড UI (কোনো side-border নেই, তাই text break হয় না)"""
    body = "\n".join(lines)
    return f"━━━━━━━━━━━━━━━━━━━━\n{title}\n━━━━━━━━━━━━━━━━━━━━\n{body}\n━━━━━━━━━━━━━━━━━━━━"


# --- ডাটাবেজ সেটআপ ও মাইগ্রেশন ---
def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute(
        """CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            balance REAL DEFAULT 0.0,
            referred_by INTEGER DEFAULT NULL,
            is_banned INTEGER DEFAULT 0,
            created_at TEXT
        )"""
    )
    for col_sql in [
        "ALTER TABLE users ADD COLUMN first_name TEXT",
        "ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN created_at TEXT",
    ]:
        try:
            cursor.execute(col_sql)
        except sqlite3.OperationalError:
            pass

    cursor.execute(
        """CREATE TABLE IF NOT EXISTS products (
            product_code TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            product_type TEXT NOT NULL DEFAULT 'with_2fa',
            price REAL NOT NULL DEFAULT 25.0,
            xlsx_path TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            sort_order INTEGER DEFAULT 0,
            created_at TEXT
        )"""
    )
    cursor.execute(
        """CREATE TABLE IF NOT EXISTS transactions (
            trx_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            method TEXT DEFAULT 'bKash/Nagad',
            photo_file_id TEXT,
            status TEXT DEFAULT 'Pending',
            reviewed_by INTEGER,
            created_at TEXT,
            reviewed_at TEXT
        )"""
    )
    for col_sql in [
        "ALTER TABLE transactions ADD COLUMN method TEXT DEFAULT 'bKash/Nagad'",
        "ALTER TABLE transactions ADD COLUMN photo_file_id TEXT",
        "ALTER TABLE transactions ADD COLUMN reviewed_by INTEGER",
        "ALTER TABLE transactions ADD COLUMN created_at TEXT",
        "ALTER TABLE transactions ADD COLUMN reviewed_at TEXT",
    ]:
        try:
            cursor.execute(col_sql)
        except sqlite3.OperationalError:
            pass

    cursor.execute(
        """CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            product_code TEXT,
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            total_cost REAL DEFAULT 0.0,
            details TEXT,
            status TEXT DEFAULT 'Delivered',
            created_at TEXT
        )"""
    )
    for col_sql in [
        "ALTER TABLE orders ADD COLUMN product_code TEXT",
        "ALTER TABLE orders ADD COLUMN total_cost REAL DEFAULT 0.0",
        "ALTER TABLE orders ADD COLUMN created_at TEXT",
    ]:
        try:
            cursor.execute(col_sql)
        except sqlite3.OperationalError:
            pass

    cursor.execute(
        """CREATE TABLE IF NOT EXISTS balance_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            amount REAL NOT NULL,
            balance_before REAL NOT NULL,
            balance_after REAL NOT NULL,
            note TEXT,
            created_at TEXT
        )"""
    )
    cursor.execute("CREATE TABLE IF NOT EXISTS admins (admin_id INTEGER PRIMARY KEY)")
    cursor.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")

    defaults = [
        ("bot_status", "on"),
        ("deposit_status", "on"),
        ("bkash_number", "01315107214"),
        ("nagad_number", "01986167048"),
        ("binance_id", BINANCE_PAY_ID),
        ("min_deposit", str(int(MIN_DEPOSIT))),
        ("binance_rate", str(BINANCE_RATE_BDT)),
    ]
    for k, v in defaults:
        cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    cursor.execute("INSERT OR IGNORE INTO admins (admin_id) VALUES (?)", (ADMIN_ID,))
    cursor.execute("INSERT OR IGNORE INTO admins (admin_id) VALUES (?)", (ADMIN_ID_2,))

    cursor.execute("SELECT COUNT(*) FROM products")
    if cursor.fetchone()[0] == 0:
        default_products = [
            (
                "with_2fa",
                "🔐 With 2FA Key (Number + Pass + 2FA)",
                "with_2fa",
                25.0,
                os.path.join(XLSX_DIR, "with_2fa.xlsx"),
                1,
                1,
                now_str(),
            ),
            (
                "without_2fa",
                "📱 Without 2FA Key (Number + Pass)",
                "without_2fa",
                15.0,
                os.path.join(XLSX_DIR, "without_2fa.xlsx"),
                1,
                2,
                now_str(),
            ),
        ]
        cursor.executemany(
            """INSERT OR IGNORE INTO products
               (product_code, display_name, product_type, price, xlsx_path, is_active, sort_order, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            default_products,
        )

    conn.commit()
    conn.close()
    print(f"✅ {BOT_NAME} Database & XLSX Engine Ready!")


def db_query(query, params=(), commit=False, fetchall=False, fetchone=False):
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL;")
        cursor = conn.cursor()
        cursor.execute(query, params)
        result = None
        if commit:
            conn.commit()
        if fetchall:
            result = cursor.fetchall()
        elif fetchone:
            result = cursor.fetchone()
        return result
    except sqlite3.IntegrityError as e:
        if commit:
            conn.rollback()
        print(f"⚠️ Database IntegrityError: {e}")
        return None
    except sqlite3.OperationalError as e:
        print(f"⚠️ Database OperationalError: {e}")
        return None
    finally:
        if conn:
            conn.close()


init_db()


# --- সেটিংস ও অ্যাডমিন হেল্পার ---
def get_setting(key, default_value=""):
    res = db_query("SELECT value FROM settings WHERE key=?", (key,), fetchone=True)
    return res[0] if res else default_value


def get_binance_rate():
    try:
        return float(get_setting("binance_rate", str(BINANCE_RATE_BDT)))
    except (ValueError, TypeError):
        return BINANCE_RATE_BDT


def get_all_admins():
    rows = db_query("SELECT admin_id FROM admins", fetchall=True)
    ids = {r[0] for r in rows} if rows else set()
    ids.add(ADMIN_ID)
    ids.add(ADMIN_ID_2)
    return list(ids)


def is_admin(user_id, username=None):
    if user_id in (ADMIN_ID, ADMIN_ID_2):
        return True
    admin = db_query("SELECT admin_id FROM admins WHERE admin_id=?", (user_id,), fetchone=True)
    if admin:
        return True
    if username and username.lower() == ADMIN_USERNAME.lower():
        db_query("INSERT OR IGNORE INTO admins (admin_id) VALUES (?)", (user_id,), commit=True)
        return True
    return False


def is_user_banned(user_id):
    row = db_query("SELECT is_banned FROM users WHERE user_id=?", (user_id,), fetchone=True)
    return bool(row and row[0] == 1)


def register_user(user_id, first_name, username):
    clean_username = username.replace("@", "").strip() if username else "N/A"
    safe_name = (first_name or "User").strip()
    user = db_query("SELECT user_id FROM users WHERE user_id=?", (user_id,), fetchone=True)
    if not user:
        db_query(
            "INSERT INTO users (user_id, first_name, username, balance, referred_by, is_banned, created_at) VALUES (?, ?, ?, 0.0, NULL, 0, ?)",
            (user_id, safe_name, clean_username, now_str()),
            commit=True,
        )
    else:
        db_query(
            "UPDATE users SET first_name=?, username=? WHERE user_id=?",
            (safe_name, clean_username, user_id),
            commit=True,
        )


# --- XLSX স্টক ইঞ্জিন ---
HEADER_KEYWORDS_A = {"number", "phone", "mobile", "num", "account", "id", "mail", "email", "user"}
HEADER_KEYWORDS_B = {"pass", "password", "pwd"}


def _clean_cell(val):
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _is_header_row(col_a, col_b):
    a_l = col_a.lower().strip()
    b_l = col_b.lower().strip()
    return a_l in HEADER_KEYWORDS_A or b_l in HEADER_KEYWORDS_B


def inspect_xlsx_file(xlsx_path, product_type):
    if not xlsx_path or not os.path.exists(xlsx_path):
        return []
    try:
        wb = openpyxl.load_workbook(xlsx_path, data_only=True)
        ws = wb.active
        rows = []
        for row_idx in range(1, ws.max_row + 1):
            col_a = _clean_cell(ws.cell(row=row_idx, column=1).value)
            col_b = _clean_cell(ws.cell(row=row_idx, column=2).value)
            col_c = _clean_cell(ws.cell(row=row_idx, column=3).value)
            if not col_a and not col_b and not col_c:
                continue
            if row_idx == 1 and _is_header_row(col_a, col_b):
                continue
            if not col_a or not col_b:
                continue
            if product_type == "with_2fa":
                two_fa = col_c if col_c else "N/A"
                rows.append((row_idx, col_a, col_b, two_fa))
            else:
                rows.append((row_idx, col_a, col_b, ""))
        wb.close()
        return rows
    except Exception as e:
        print(f"Error reading xlsx: {e}")
        return []


def get_xlsx_stock_count(xlsx_path, product_type):
    with purchase_lock:
        try:
            return len(inspect_xlsx_file(xlsx_path, product_type))
        except Exception:
            return 0


def atomic_save_workbook(wb, target_path):
    target_dir = os.path.dirname(os.path.abspath(target_path))
    os.makedirs(target_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(suffix=".xlsx", dir=target_dir)
    os.close(fd)
    try:
        wb.save(tmp_path)
        os.replace(tmp_path, target_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def pop_rows_from_xlsx(xlsx_path, product_type, quantity):
    with purchase_lock:
        if not xlsx_path or not os.path.exists(xlsx_path):
            return None, 0
        wb = openpyxl.load_workbook(xlsx_path)
        ws = wb.active
        valid_items = []
        for row_idx in range(1, ws.max_row + 1):
            col_a = _clean_cell(ws.cell(row=row_idx, column=1).value)
            col_b = _clean_cell(ws.cell(row=row_idx, column=2).value)
            col_c = _clean_cell(ws.cell(row=row_idx, column=3).value)
            if not col_a and not col_b and not col_c:
                continue
            if row_idx == 1 and _is_header_row(col_a, col_b):
                continue
            if not col_a or not col_b:
                continue
            if product_type == "with_2fa":
                two_fa = col_c if col_c else "N/A"
                valid_items.append((row_idx, col_a, col_b, two_fa))
            else:
                valid_items.append((row_idx, col_a, col_b, ""))
        available = len(valid_items)
        if available < quantity:
            wb.close()
            return None, available
        selected = valid_items[:quantity]
        for item in sorted(selected, key=lambda x: x[0], reverse=True):
            ws.delete_rows(item[0], 1)
        atomic_save_workbook(wb, xlsx_path)
        wb.close()
        return selected, available - quantity


def append_xlsx_rows(target_path, source_path, product_type):
    with purchase_lock:
        new_rows = inspect_xlsx_file(source_path, product_type)
        if not new_rows:
            return 0, 0
        existing_rows = inspect_xlsx_file(target_path, product_type) if os.path.exists(target_path) else []
        existing_numbers = {r[1] for r in existing_rows}
        if os.path.exists(target_path):
            wb = openpyxl.load_workbook(target_path)
            ws = wb.active
        else:
            wb = openpyxl.Workbook()
            ws = wb.active
        added = 0
        skipped_dup = 0
        for _, num, pwd, tfa in new_rows:
            if num in existing_numbers:
                skipped_dup += 1
                continue
            existing_numbers.add(num)
            if product_type == "with_2fa":
                ws.append([num, pwd, tfa])
            else:
                ws.append([num, pwd])
            added += 1
        atomic_save_workbook(wb, target_path)
        wb.close()
        return added, skipped_dup


def create_delivery_xlsx(order_id, product_type, items):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Accounts"
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    headers = ["Number", "Password", "2FA Key"] if product_type == "with_2fa" else ["Number", "Password"]
    ws.append(headers)
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
    for _, num, pwd, tfa in items:
        if product_type == "with_2fa":
            ws.append([num, pwd, tfa])
        else:
            ws.append([num, pwd])
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 18
    if product_type == "with_2fa":
        ws.column_dimensions["C"].width = 36
    out_path = os.path.join(tempfile.gettempdir(), f"MetaShopPro_{order_id}.xlsx")
    wb.save(out_path)
    wb.close()
    return out_path


# --- প্রোডাক্ট গেটার ---
def get_products(active_only=False):
    if active_only:
        return (
            db_query(
                "SELECT product_code, display_name, product_type, price, xlsx_path, is_active FROM products WHERE is_active=1 ORDER BY sort_order ASC, rowid ASC",
                fetchall=True,
            )
            or []
        )
    return (
        db_query(
            "SELECT product_code, display_name, product_type, price, xlsx_path, is_active FROM products ORDER BY sort_order ASC, rowid ASC",
            fetchall=True,
        )
        or []
    )


def get_product(product_code):
    return db_query(
        "SELECT product_code, display_name, product_type, price, xlsx_path, is_active FROM products WHERE product_code=?",
        (product_code,),
        fetchone=True,
    )


# --- মেইন রিপ্লাই কী-বোর্ড ---
MENU_BUTTONS = {
    "🛍️ 𝙱𝚄𝚈 𝙿𝚁𝙾𝙳𝚄𝙲𝚃𝚂",
    "👤 𝙼𝚈 𝙿𝚁𝙾𝙵𝙸𝙻𝙴",
    "💵 𝙳𝙴𝙿𝙾𝚂𝙸𝚃𝚂",
    "📜 𝙷𝙸𝚂𝚃𝙾𝚁𝚈",
    "💬 𝚂𝚄𝙿𝙿𝙾𝚁𝚃",
    "👥 𝙹𝙾𝙸𝙽 𝙲𝙾𝙼𝙼𝚄𝙽𝙸𝚃𝚈",
    "👑 𝙰𝙳𝙼𝙸𝙽 𝙿𝙰𝙽𝙴𝙻",
}


def main_keyboard(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.row(types.KeyboardButton("🛍️ 𝙱𝚄𝚈 𝙿𝚁𝙾𝙳𝚄𝙲𝚃𝚂"))
    markup.row(types.KeyboardButton("👤 𝙼𝚈 𝙿𝚁𝙾𝙵𝙸𝙻𝙴"), types.KeyboardButton("💵 𝙳𝙴𝙿𝙾𝚂𝙸𝚃𝚂"))
    markup.row(types.KeyboardButton("📜 𝙷𝙸𝚂𝚃𝙾𝚁𝚈"), types.KeyboardButton("💬 𝚂𝚄𝙿𝙿𝙾𝚁𝚃"))
    if is_admin(user_id):
        markup.row(types.KeyboardButton("👑 𝙰𝙳𝙼𝙸𝙽 𝙿𝙰𝙽𝙴𝙻"), types.KeyboardButton("👥 𝙹𝙾𝙸𝙽 𝙲𝙾𝙼𝙼𝚄𝙽𝙸𝚃𝚈"))
    else:
        markup.row(types.KeyboardButton("👥 𝙹𝙾𝙸𝙽 𝙲𝙾𝙼𝙼𝚄𝙽𝙸𝚃𝚈"))
    return markup


def is_menu_button(message):
    if message.text and (message.text in MENU_BUTTONS or message.text.startswith("/")):
        bot.clear_step_handler_by_chat_id(chat_id=message.chat.id)
        if message.text == "/start":
            start_cmd(message)
        else:
            handle_menu(message)
        return True
    return False


# --- স্টার্ট কমান্ড ---
@bot.message_handler(commands=["start"])
def start_cmd(message):
    user_id = message.from_user.id
    first_name = message.from_user.first_name or "User"
    username = message.from_user.username or "N/A"
    is_admin(user_id, username)
    register_user(user_id, first_name, username)
    admin_state.pop(user_id, None)

    if is_user_banned(user_id):
        ban_box = ui_card(
            "⛔ <b>ACCOUNT SUSPENDED</b>",
            [
                "🚫 আপনার অ্যাকাউন্টটি সাময়িকভাবে বন্ধ আছে।",
                f"💬 সাহায্যের জন্য যোগাযোগ করুন: @{ADMIN_USERNAME}",
            ],
        )
        bot.send_message(message.chat.id, ban_box, parse_mode="HTML")
        return

    welcome_banner = ui_card(
        "✨ <b>𝙼𝙴𝚃𝙰 𝚂𝙷𝙾𝙿 𝙿𝚁𝙾</b> ✨",
        [
            f"👋 স্বাগতম, <b>{html_escape(first_name)}</b>!",
            "🛡️ ১০০% অটোমেটিক ও বিশ্বস্ত ডিজিটাল স্টোর",
            "",
            "📦 <b>উপলব্ধ ক্যাটাগরি:</b>",
            "• 🔐 With 2FA — <code>Number | Pass | 2FA</code>",
            "• 📱 No 2FA — <code>Number | Pass</code>",
            "",
            "⚡ পেমেন্ট কনফার্ম হলেই ইনস্ট্যান্ট ডেলিভারি!",
        ],
    ) + "\n👇 নিচের মেনু থেকে আপনার অপশন বেছে নিন:"
    bot.send_message(
        message.chat.id,
        welcome_banner,
        reply_markup=main_keyboard(user_id),
        parse_mode="HTML",
    )


# --- প্রোডাক্ট লিস্ট ডিসপ্লে ---
def send_products_menu(chat_id, message_id=None):
    status = get_setting("bot_status", "on")
    if status == "off":
        notice = ui_card(
            "⚠️ <b>STORE PAUSED</b>",
            [
                "⛔ প্রোডাক্ট ক্রয় সাময়িকভাবে বন্ধ আছে",
                "✅ ডিপোজিট ও সাপোর্ট চালু আছে",
                "💡 <i>অ্যাডমিন স্টোর চালু করলে আবার কিনতে পারবেন।</i>",
            ],
        )
        if message_id:
            bot.edit_message_text(notice, chat_id, message_id, parse_mode="HTML")
        else:
            bot.send_message(chat_id, notice, parse_mode="HTML")
        return

    products = get_products(active_only=True)
    if not products:
        text = ui_card("⚠️ <b>NO PRODUCTS</b>", ["বর্তমানে কোনো প্রোডাক্ট সক্রিয় নেই।"])
        if message_id:
            bot.edit_message_text(text, chat_id, message_id, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, parse_mode="HTML")
        return

    markup = types.InlineKeyboardMarkup(row_width=1)
    lines = []
    for code, name, p_type, price, xlsx_path, _ in products:
        stock_cnt = get_xlsx_stock_count(xlsx_path, p_type)
        fmt_label = "Number + Pass + 2FA" if p_type == "with_2fa" else "Number + Pass"
        try:
            display_price = float(price)
        except Exception:
            display_price = 0.0
        stock_badge = "🟢 In Stock" if stock_cnt > 0 else "🔴 Out"
        lines.append(
            f"📦 <b>{html_escape(name)}</b>\n"
            f"   💵 <code>{display_price:.2f} Tk</code> • 📊 <code>{stock_cnt}</code> টি ({stock_badge})\n"
            f"   🧾 <i>{fmt_label}</i>"
        )
        btn_label = f"🛒 {name} • {round(display_price):.0f}৳ ({stock_cnt} টি)"
        markup.add(types.InlineKeyboardButton(btn_label, callback_data=f"buy|{code}"))

    text = ui_card("🛍️ <b>𝙼𝙴𝚃𝙰 𝚂𝙷𝙾𝙿 𝙿𝚁𝙾 • 𝚂𝙷𝙾𝙿</b>", lines) + "\n👇 <b>অর্ডার করতে নিচের প্রোডাক্টে ট্যাপ করুন:</b>"
    markup.add(types.InlineKeyboardButton("🔄 রিফ্রেশ স্টক", callback_data="refresh_shop"))

    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        except Exception:
            pass
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


# --- মেইন মেনু হ্যান্ডলার ---
@bot.message_handler(func=lambda m: m.text and (m.text in MENU_BUTTONS or m.text.startswith("/")))
def handle_menu(message):
    user_id = message.from_user.id
    first_name = message.from_user.first_name or "User"
    username = message.from_user.username or "N/A"
    is_admin(user_id, username)
    register_user(user_id, first_name, username)
    admin_state.pop(user_id, None)

    if is_user_banned(user_id) and not is_admin(user_id, username):
        bot.send_message(message.chat.id, "⛔ <b>আপনার অ্যাকাউন্টটি ব্যান করা হয়েছে।</b>", parse_mode="HTML")
        return

    text = message.text.strip()

    if text == "👤 𝙼𝚈 𝙿𝚁𝙾𝙵𝙸𝙻𝙴":
        user_data = db_query("SELECT first_name, username, balance FROM users WHERE user_id=?", (user_id,), fetchone=True)
        total_orders = db_query(
            "SELECT COUNT(*), COALESCE(SUM(quantity), 0) FROM orders WHERE user_id=? AND status='Delivered'",
            (user_id,),
            fetchone=True,
        )
        ord_cnt, id_cnt = total_orders if total_orders else (0, 0)
        if user_data:
            db_name, db_username, balance = user_data
            db_username_display = f"@{db_username}" if db_username and db_username != "N/A" else "N/A"
        else:
            db_name, db_username_display, balance = first_name, f"@{username}" if username != "N/A" else "N/A", 0.0

        profile_msg = ui_card(
            "⚡ <b>𝙼𝙴𝚃𝙰 𝚂𝙷𝙾𝙿 𝙿𝚁𝙾 • 𝙿𝚁𝙾𝙵𝙸𝙻𝙴</b>",
            [
                f"👤 <b>নাম:</b> <code>{html_escape(db_name)}</code>",
                f"🌐 <b>ইউজার:</b> <code>{html_escape(db_username_display)}</code>",
                f"🆔 <b>আইডি:</b> <code>{user_id}</code>",
                f"💰 <b>ব্যালেন্স:</b> <code>{balance:.2f} Tk</code>",
                f"🛒 <b>মোট অর্ডার:</b> <code>{ord_cnt}</code> টি (<code>{id_cnt}</code> Pcs)",
            ],
        )
        bot.send_message(message.chat.id, profile_msg, parse_mode="HTML")

    elif text == "🛍️ 𝙱𝚄𝚈 𝙿𝚁𝙾𝙳𝚄𝙲𝚃𝚂":
        send_products_menu(message.chat.id)

    elif text == "💵 𝙳𝙴𝙿𝙾𝚂𝙸𝚃𝚂":
        start_deposit_flow(message.chat.id, user_id)

    elif text == "📜 𝙷𝙸𝚂𝚃𝙾𝚁𝚈":
        orders = db_query(
            "SELECT order_id, product_name, quantity, total_cost, status, created_at FROM orders WHERE user_id=? ORDER BY ROWID DESC LIMIT 10",
            (user_id,),
            fetchall=True,
        )
        if not orders:
            bot.send_message(message.chat.id, "📭 <b>আপনার এখনো কোনো অর্ডার হিস্ট্রি নেই!</b>", parse_mode="HTML")
            return
        history_lines = []
        for o_id, p_name, qty, cost, status, _ in orders:
            badge = "🟢 Delivered" if status == "Delivered" else "🟡 Pending"
            history_lines.append(
                f"🆔 <code>#{o_id}</code> • {badge}\n"
                f"📦 {html_escape(p_name)}\n"
                f"🔢 <code>{qty}</code> টি | 💵 <code>{cost:.2f} Tk</code>\n"
                f"🔎 দেখুন: /order_{o_id}"
            )
        bot.send_message(message.chat.id, ui_card("📜 <b>আপনার শেষ ১০টি অর্ডার</b>", history_lines), parse_mode="HTML")

    elif text == "👑 𝙰𝙳𝙼𝙸𝙽 𝙿𝙰𝙽𝙴𝙻":
        if not is_admin(user_id, username):
            bot.send_message(
                user_id,
                "❌ <b>আপনার এই প্যানেলে অ্যাক্সেস নেই!</b>",
                reply_markup=main_keyboard(user_id),
                parse_mode="HTML",
            )
            return
        send_admin_panel(user_id)

    elif text == "💬 𝚂𝚄𝙿𝙿𝙾𝚁𝚃":
        support_text = ui_card(
            "💎 <b>কাস্টমার সাপোর্ট সেন্টার</b>",
            [
                "💬 সরাসরি অ্যাডমিনের সাথে কথা বলুন",
                "📦 বাল্ক অর্ডার বা পেমেন্ট সমস্যায় মেসেজ দিন",
                "🏪 <b>স্টোর:</b> Meta Shop Pro",
                "⏰ <b>সময়:</b> সকাল ১০টা – রাত ১১টা",
            ],
        )
        support_markup = types.InlineKeyboardMarkup()
        support_markup.add(types.InlineKeyboardButton("🚀 মেসেজ দিন (Admin)", url=f"https://t.me/{ADMIN_USERNAME}"))
        bot.send_message(message.chat.id, support_text, reply_markup=support_markup, parse_mode="HTML")

    elif text == "👥 𝙹𝙾𝙸𝙽 𝙲𝙾𝙼𝙼𝚄𝙽𝙸𝚃𝚈":
        group_text = ui_card(
            "📢 <b>অফিসিয়াল কমিউনিটি</b>",
            [
                "🎉 <b>Meta Shop Pro</b> পরিবারে স্বাগতম!",
                "✅ নতুন স্টক ও ফ্ল্যাশ অফার আপডেট",
                "💬 কাস্টমার রিভিউ ও হেল্প সাপোর্ট",
            ],
        )
        group_markup = types.InlineKeyboardMarkup()
        group_markup.add(types.InlineKeyboardButton("👥 জয়েন করুন (Official Group)", url=GROUP_LINK))
        bot.send_message(message.chat.id, group_text, reply_markup=group_markup, parse_mode="HTML")

    elif text.startswith("/order_"):
        order_id = text.replace("/order_", "", 1).strip()
        if not re.fullmatch(r"[A-Za-z0-9]{4,20}", order_id):
            bot.send_message(message.chat.id, "❌ <b>অবৈধ অর্ডার আইডি!</b>", parse_mode="HTML")
            return
        if is_admin(user_id, username):
            order_data = db_query(
                "SELECT product_name, quantity, total_cost, details, status FROM orders WHERE order_id=?",
                (order_id,),
                fetchone=True,
            )
        else:
            order_data = db_query(
                "SELECT product_name, quantity, total_cost, details, status FROM orders WHERE order_id=? AND user_id=?",
                (order_id, user_id),
                fetchone=True,
            )
        if not order_data:
            bot.send_message(message.chat.id, "❌ <b>অর্ডারটি খুঁজে পাওয়া যায়নি!</b>", parse_mode="HTML")
            return
        p_name, qty, cost, details, status = order_data
        header = ui_card(
            f"🧾 <b>ORDER #{order_id}</b>",
            [
                f"📦 <b>প্রোডাক্ট:</b> {html_escape(p_name)}",
                f"🔢 <b>পরিমাণ:</b> <code>{qty}</code> টি | 💵 <code>{cost:.2f} Tk</code>",
                f"⚡ <b>স্ট্যাটাস:</b> <code>{status}</code>",
            ],
        ) + "\n\n"
        full_msg = header + (details or "No details")
        if len(full_msg) > 3900:
            txt_path = os.path.join(tempfile.gettempdir(), f"Order_{order_id}.txt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(re.sub(r"<[^>]+>", "", full_msg))
            with open(txt_path, "rb") as f:
                bot.send_document(message.chat.id, f, caption=header, parse_mode="HTML")
        else:
            bot.send_message(message.chat.id, full_msg, parse_mode="HTML")

    elif text.startswith("/addtk"):
        if not is_admin(user_id, username):
            return
        parts = text.split()
        if len(parts) == 3:
            try:
                target_uid = int(parts[1])
                amt = float(parts[2])
                if math.isnan(amt) or math.isinf(amt) or amt == 0:
                    raise ValueError
                apply_admin_balance_change(message.chat.id, user_id, target_uid, "add" if amt > 0 else "sub", abs(amt))
                return
            except Exception:
                pass
        manage_user_control_init(message)

    elif text.startswith("/control"):
        if not is_admin(user_id, username):
            return
        manage_user_control_init(message)


# --- ডিপোজিট সিস্টেম (bKash/Nagad & Binance) ---
def start_deposit_flow(chat_id, user_id):
    dep_status = get_setting("deposit_status", "on")
    if dep_status == "off":
        bot.send_message(
            chat_id,
            ui_card("⚠️ <b>DEPOSIT PAUSED</b>", ["ডিপোজিট সিস্টেম বর্তমানে বন্ধ আছে।", "পরে চেষ্টা করুন বা অ্যাডমিনে নক দিন।"]),
            parse_mode="HTML",
        )
        return

    pending_count = db_query(
        "SELECT COUNT(*) FROM transactions WHERE user_id=? AND status='Pending'",
        (user_id,),
        fetchone=True,
    )[0]
    if pending_count >= MAX_PENDING_DEPOSITS:
        bot.send_message(
            chat_id,
            f"⏳ <b>আপনার ইতিমধ্যেই {pending_count}টি ডিপোজিট রিকোয়েস্ট পেন্ডিং আছে!</b>\nআগেরগুলো অ্যাপ্রুভ হওয়া পর্যন্ত অপেক্ষা করুন।",
            parse_mode="HTML",
        )
        return

    deposit_text = ui_card(
        "💳 <b>META SHOP PRO • DEPOSIT</b>",
        [
            "✨ দ্রুত ব্যালেন্স অ্যাড করতে মেথড বেছে নিন",
            "🛡️ ১০০% ভেরিফায়েড ম্যানুয়াল রিভিউ",
        ],
    )
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📲 bKash", callback_data="dep_method|bkash"),
        types.InlineKeyboardButton("📲 Nagad", callback_data="dep_method|nagad"),
    )
    markup.add(types.InlineKeyboardButton("🪙 Binance Pay (USDT)", callback_data="dep_method|binance"))
    bot.send_message(chat_id, deposit_text, reply_markup=markup, parse_mode="HTML")


def process_deposit_method(call, method):
    chat_id = call.message.chat.id
    if method == "binance":
        current_rate = get_binance_rate()
        text = ui_card(
            "🪙 <b>BINANCE PAY (USDT)</b>",
            [
                "📥 কত <b>USDT ($)</b> ডিপোজিট করবেন লিখুন",
                "💡 <i>উদাহরণ: 5 বা 10</i>",
                f"💱 <b>রেট:</b> <code>1 USDT = {current_rate} Tk</code>",
            ],
        )
        msg = bot.send_message(chat_id, text, parse_mode="HTML")
        bot.register_next_step_handler(msg, process_binance_amount)
    else:
        bkash = get_setting("bkash_number", "01315107214")
        nagad = get_setting("nagad_number", "01986167048")
        min_dep = float(get_setting("min_deposit", str(MIN_DEPOSIT)))
        num = bkash if method == "bkash" else nagad
        text = ui_card(
            f"💳 <b>{method.upper()} DEPOSIT</b>",
            [
                "⚠️ <b>SEND MONEY ONLY (PERSONAL)</b>",
                f"📱 <b>নাম্বার:</b> <code>{html_escape(num)}</code>",
                f"💵 <b>সীমা:</b> <code>{min_dep:.0f} Tk</code> – <code>{MAX_DEPOSIT:.0f} Tk</code>",
                "💡 <i>নাম্বারে ট্যাপ করলে কপি হবে</i>",
            ],
        ) + "\n\n📥 টাকা পাঠানোর পর <b>কত টাকা পাঠিয়েছেন</b> তা সংখ্যায় লিখুন:"
        msg = bot.send_message(chat_id, text, parse_mode="HTML")
        bot.register_next_step_handler(msg, process_deposit_amount, method)


def process_deposit_amount(message, method="bkash"):
    if is_menu_button(message):
        return
    raw = (message.text or "").strip()
    if not re.fullmatch(r"\d+(\.\d{1,2})?", raw):
        msg = bot.send_message(message.chat.id, "❌ শুধুমাত্র সঠিক সংখ্যা লিখুন (যেমন: 100 বা 500):")
        bot.register_next_step_handler(msg, process_deposit_amount, method)
        return
    amount = round(float(raw), 2)
    min_dep = float(get_setting("min_deposit", str(MIN_DEPOSIT)))
    if math.isnan(amount) or math.isinf(amount) or amount < min_dep or amount > MAX_DEPOSIT:
        msg = bot.send_message(
            message.chat.id,
            f"❌ ডিপোজিট অবশ্যই <b>{min_dep:.0f} Tk</b> থেকে <b>{MAX_DEPOSIT:.0f} Tk</b> এর মধ্যে হতে হবে। আবার লিখুন:",
            parse_mode="HTML",
        )
        bot.register_next_step_handler(msg, process_deposit_amount, method)
        return
    msg = bot.send_message(
        message.chat.id,
        f"📸 <b>{method.upper()} পেমেন্টের স্ক্রিনশট (Photo) পাঠান:</b>",
        parse_mode="HTML",
    )
    bot.register_next_step_handler(msg, process_deposit_screenshot, amount, method, None)


def process_deposit_screenshot(message, amount, method, binance_order_id=None):
    if is_menu_button(message):
        return
    if method == "binance":
        process_trx_id(message, amount, method, None, binance_order_id)
        return
    if not message.photo:
        bot.send_message(message.chat.id, "❌ অবশ্যই স্ক্রিনশট ফটো পাঠাতে হবে! ডিপোজিট বাতিল হয়েছে।")
        return
    photo_file_id = message.photo[-1].file_id
    msg = bot.send_message(
        message.chat.id,
        "📝 <b>এবার আপনার bKash / Nagad TrxID পাঠান:</b>\n<i>(যেমন: BGH7K92LM1)</i>",
        parse_mode="HTML",
    )
    bot.register_next_step_handler(msg, process_trx_id, amount, method, photo_file_id, None)


# --- Binance Amount & Order ID ---
def process_binance_amount(message):
    if is_menu_button(message):
        return
    raw = (message.text or "").strip()
    if not re.fullmatch(r"\d+(\.\d{1,2})?", raw):
        msg = bot.send_message(message.chat.id, "❌ শুধুমাত্র সঠিক সংখ্যা লিখুন (যেমন: 5 বা 10):")
        bot.register_next_step_handler(msg, process_binance_amount)
        return
    usdt_amount = round(float(raw), 2)
    current_rate = get_binance_rate()
    bdt_amount = round(usdt_amount * current_rate, 2)
    if bdt_amount < MIN_DEPOSIT:
        msg = bot.send_message(
            message.chat.id,
            f"❌ সর্বনিম্ন ডিপোজিট {MIN_DEPOSIT} Tk. আপনার {usdt_amount} USDT = {bdt_amount} Tk. বেশি দিন:",
            parse_mode="HTML",
        )
        bot.register_next_step_handler(msg, process_binance_amount)
        return
    binance_id = get_setting("binance_id", BINANCE_PAY_ID)
    text = ui_card(
        "🪙 <b>BINANCE PAY INVOICE</b>",
        [
            f"💵 <b>USDT:</b> <code>{usdt_amount} USDT</code>",
            f"💰 <b>BDT:</b> <code>{bdt_amount} Tk</code> (রেট: {current_rate})",
            f"🆔 <b>Pay ID:</b> <code>{binance_id}</code>",
            "1️⃣ Binance অ্যাপ → Pay > Send",
            f"2️⃣ <code>{usdt_amount} USDT</code> পাঠান",
        ],
    ) + "\n\n⚠️ পেমেন্ট শেষে <b>Order ID</b> পাঠান (স্ক্রিনশট লাগবে না):"
    msg = bot.send_message(message.chat.id, text, parse_mode="HTML")
    bot.register_next_step_handler(msg, process_binance_order_id, usdt_amount, bdt_amount)


def process_binance_order_id(message, usdt_amount, bdt_amount):
    if is_menu_button(message):
        return
    order_id = (message.text or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{10,30}", order_id):
        msg = bot.send_message(
            message.chat.id,
            "❌ <b>অবৈধ Order ID!</b>\nসঠিক Order ID দিন (স্পেস ছাড়া):",
            parse_mode="HTML",
        )
        bot.register_next_step_handler(msg, process_binance_order_id, usdt_amount, bdt_amount)
        return

    class DummyMessage:
        def __init__(self, chat_id, text, user_id, username):
            self.chat = type("obj", (object,), {"id": chat_id})
            self.text = text
            self.from_user = type("obj", (object,), {"id": user_id, "username": username})

    dummy_msg = DummyMessage(message.chat.id, order_id, message.from_user.id, message.from_user.username)
    process_trx_id(dummy_msg, bdt_amount, "binance", None, order_id, usdt_amount)


# --- মূল TRX ID হ্যান্ডলার ---
def process_trx_id(message, amount, method="bkash", photo_file_id=None, binance_trx=None, usdt_amount=None):
    if hasattr(message, "text") and message.text and is_menu_button(message):
        return
    trx_id = binance_trx if binance_trx else (message.text or "").strip().upper()
    if not binance_trx and not re.fullmatch(r"[A-Z0-9]{6,30}", trx_id):
        msg = bot.send_message(
            message.chat.id,
            "❌ <b>অবৈধ TrxID!</b> ৬-৩০ অক্ষরের ইংরেজি বর্ণ ও সংখ্যা দিন।",
            parse_mode="HTML",
        )
        bot.register_next_step_handler(msg, process_trx_id, amount, method, photo_file_id, binance_trx, usdt_amount)
        return

    user_id = message.from_user.id
    username = message.from_user.username
    username_display = f"@{username}" if username else "N/A"

    with purchase_lock:
        existing_trx = db_query("SELECT user_id, status FROM transactions WHERE trx_id=?", (trx_id,), fetchone=True)
        if existing_trx:
            prev_uid, prev_status = existing_trx
            bot.send_message(
                message.chat.id,
                f"🚫 <b>ডুপ্লিকেট TrxID!</b>\n🔑 <code>{trx_id}</code> ইতিপূর্বে ব্যবহৃত হয়েছে।\n🆔 ইউজার: <code>{prev_uid}</code> | <b>{prev_status}</b>",
                parse_mode="HTML",
            )
            return

        db_query(
            "INSERT INTO transactions (trx_id, user_id, amount, method, photo_file_id, status, created_at) VALUES (?, ?, ?, ?, ?, 'Pending', ?)",
            (trx_id, user_id, amount, method.capitalize(), photo_file_id, now_str()),
            commit=True,
        )

    bot.send_message(
        message.chat.id,
        ui_card(
            "⏳ <b>DEPOSIT SUBMITTED</b>",
            [
                f"💵 <b>পরিমাণ:</b> <code>{amount:.2f} Tk</code>",
                f"🪙 <b>মেথড:</b> <b>{method.upper()}</b>",
                f"🔑 <b>ID:</b> <code>{trx_id}</code>",
                "✅ অ্যাডমিন যাচাই করে ব্যালেন্স যোগ করবে।",
            ],
        ),
        parse_mode="HTML",
    )

    admin_markup = types.InlineKeyboardMarkup()
    admin_markup.add(
        types.InlineKeyboardButton("✅ Approve", callback_data=f"app|{trx_id}"),
        types.InlineKeyboardButton("❌ Reject", callback_data=f"rej|{trx_id}"),
    )
    method_display = "Binance Pay" if method == "binance" else method.upper()
    extra_lines = []
    if method == "binance" and usdt_amount:
        extra_lines.append(f"🪙 <b>USDT:</b> <code>{usdt_amount} USDT</code>")
    id_label = "Order ID" if method == "binance" else "TrxID"
    extra_lines.append(f"🔑 <b>{id_label}:</b> <code>{trx_id}</code>")

    admin_caption = ui_card(
        "🔔 <b>NEW DEPOSIT REQUEST</b>",
        [
            f"👤 <b>ইউজার:</b> <code>{user_id}</code> ({html_escape(username_display)})",
            f"💵 <b>পরিমাণ:</b> <code>{amount:.2f} Tk</code>",
            f"💳 <b>মেথড:</b> <b>{method_display}</b>",
            *extra_lines,
            f"🕒 <code>{now_str()}</code>",
        ],
    )

    for adm_id in get_all_admins():
        try:
            if photo_file_id:
                bot.send_photo(adm_id, photo_file_id, caption=admin_caption, reply_markup=admin_markup, parse_mode="HTML")
            else:
                bot.send_message(adm_id, admin_caption, reply_markup=admin_markup, parse_mode="HTML")
        except Exception:
            pass


# --- পরিমাণ নির্বাচন ও অ্যাটমিক অর্ডার প্রসেসিং ---
def ask_quantity(chat_id, product_code, current_qty=1, message_id=None):
    product = get_product(product_code)
    if not product or product[5] != 1:
        bot.send_message(chat_id, "⚠️ এই প্রোডাক্টটি বর্তমানে উপলব্ধ নয়।")
        return
    _, display_name, p_type, price, xlsx_path, _ = product
    stock_cnt = get_xlsx_stock_count(xlsx_path, p_type)
    if stock_cnt <= 0:
        notice = ui_card(
            "⚠️ <b>OUT OF STOCK</b>",
            [
                f"📦 <b>{html_escape(display_name)}</b>",
                "❌ বর্তমানে XLSX স্টক শেষ (0 টি)।",
            ],
        )
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("⬅️ শপে ফিরুন", callback_data="refresh_shop"))
        if message_id:
            bot.edit_message_text(notice, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, notice, reply_markup=markup, parse_mode="HTML")
        return

    current_qty = max(1, min(current_qty, stock_cnt, MAX_ORDER_QTY))
    total_cost = price * current_qty
    fmt_text = "📱 Number | 🔑 Pass | 🔐 2FA" if p_type == "with_2fa" else "📱 Number | 🔑 Pass"

    menu_text = ui_card(
        "🛒 <b>ORDER SUMMARY</b>",
        [
            f"📦 <b>{html_escape(display_name)}</b>",
            f"🧾 <b>ফরম্যাট:</b> {fmt_text}",
            f"📊 <b>স্টক:</b> <code>{stock_cnt}</code> টি",
            f"💠 <b>একক মূল্য:</b> <code>{price:.2f} Tk</code>",
            f"🔢 <b>পরিমাণ:</b> <code>{current_qty}</code> টি",
            f"💰 <b>মোট মূল্য:</b> <code>{total_cost:.2f} Tk</code>",
        ],
    )

    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton("➖", callback_data=f"qty|minus|{product_code}|{current_qty}"),
        types.InlineKeyboardButton(f"🔢 {current_qty} টি", callback_data="none"),
        types.InlineKeyboardButton("➕", callback_data=f"qty|plus|{product_code}|{current_qty}"),
    )
    markup.row(
        types.InlineKeyboardButton("5️⃣", callback_data=f"qty|set|{product_code}|5"),
        types.InlineKeyboardButton("🔟", callback_data=f"qty|set|{product_code}|10"),
        types.InlineKeyboardButton("25", callback_data=f"qty|set|{product_code}|25"),
        types.InlineKeyboardButton("50", callback_data=f"qty|set|{product_code}|50"),
    )
    markup.row(types.InlineKeyboardButton("📝 কাস্টম পরিমাণ", callback_data=f"qty|custom|{product_code}"))
    markup.row(
        types.InlineKeyboardButton("✅ কনফার্ম অর্ডার", callback_data=f"qty|confirm|{product_code}|{current_qty}"),
        types.InlineKeyboardButton("❌ বাতিল", callback_data="qty_cancel"),
    )

    if message_id:
        try:
            bot.edit_message_text(menu_text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        except Exception:
            pass
    else:
        bot.send_message(chat_id, menu_text, reply_markup=markup, parse_mode="HTML")


def execute_atomic_purchase(chat_id, user_id, product_code, quantity):
    if is_user_banned(user_id):
        bot.send_message(chat_id, "⛔ আপনার অ্যাকাউন্টটি ব্যান করা হয়েছে।")
        return
    if not isinstance(quantity, int) or quantity < 1 or quantity > MAX_ORDER_QTY:
        bot.send_message(chat_id, f"❌ পরিমাণ ১ থেকে {MAX_ORDER_QTY} এর মধ্যে হতে হবে।")
        return

    with purchase_lock:
        product = get_product(product_code)
        if not product or product[5] != 1:
            bot.send_message(chat_id, "⚠️ এই প্রোডাক্টটি বর্তমানে পাওয়া যাচ্ছে না।")
            return
        _, display_name, p_type, price, xlsx_path, _ = product
        available_stock = get_xlsx_stock_count(xlsx_path, p_type)
        if available_stock < quantity:
            bot.send_message(
                chat_id,
                f"⚠️ <b>পর্যাপ্ত স্টক নেই!</b>\n📦 {html_escape(display_name)}\n📊 স্টকে আছে: <code>{available_stock}</code> টি",
                parse_mode="HTML",
            )
            return

        total_cost = round(float(price) * quantity, 2)
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL;")
        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
            row = cursor.fetchone()
            current_balance = float(row[0]) if row else 0.0
            cursor.execute(
                "UPDATE users SET balance = ROUND(balance - ?, 2) WHERE user_id=? AND balance >= ?",
                (total_cost, user_id, total_cost),
            )
            if cursor.rowcount != 1:
                conn.rollback()
                conn.close()
                dep_markup = types.InlineKeyboardMarkup()
                dep_markup.add(types.InlineKeyboardButton("💰 ডিপোজিট করুন", callback_data="dep_redirect"))
                bot.send_message(
                    chat_id,
                    ui_card(
                        "⚠️ <b>INSUFFICIENT BALANCE</b>",
                        [
                            f"💵 <b>ব্যালেন্স:</b> <code>{current_balance:.2f} Tk</code>",
                            f"🛒 <b>প্রয়োজন:</b> <code>{total_cost:.2f} Tk</code>",
                        ],
                    ),
                    reply_markup=dep_markup,
                    parse_mode="HTML",
                )
                return

            popped_items, _ = pop_rows_from_xlsx(xlsx_path, p_type, quantity)
            if not popped_items or len(popped_items) != quantity:
                conn.rollback()
                conn.close()
                bot.send_message(chat_id, "⚠️ স্টক আপডেট হয়েছে! আপনার টাকা কাটা হয়নি।")
                return

            order_id = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
            formatted_blocks = []
            for idx, (_, num, pwd, tfa) in enumerate(popped_items, start=1):
                if p_type == "with_2fa":
                    formatted_blocks.append(
                        f"<b>#{idx}</b> 📱 <code>{html_escape(num)}</code> | 🔑 <code>{html_escape(pwd)}</code> | 🔐 <code>{html_escape(tfa)}</code>"
                    )
                else:
                    formatted_blocks.append(
                        f"<b>#{idx}</b> 📱 <code>{html_escape(num)}</code> | 🔑 <code>{html_escape(pwd)}</code>"
                    )
            delivery_details = "\n".join(formatted_blocks)
            cursor.execute(
                """INSERT INTO orders
                   (order_id, user_id, product_code, product_name, quantity, total_cost, details, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'Delivered', ?)""",
                (order_id, user_id, product_code, display_name, quantity, total_cost, delivery_details, now_str()),
            )
            conn.commit()
            new_balance = round(current_balance - total_cost, 2)
        except Exception as e:
            conn.rollback()
            conn.close()
            bot.send_message(chat_id, f"❌ অর্ডার সমস্যা: {html_escape(str(e))}", parse_mode="HTML")
            return
        finally:
            if conn:
                conn.close()

    summary_header = (
        ui_card(
            "✅ <b>DELIVERY SUCCESSFUL</b>",
            [
                f"🆔 <b>Order:</b> <code>#{order_id}</code>",
                f"📦 <b>প্রোডাক্ট:</b> {html_escape(display_name)}",
                f"🔢 <b>পরিমাণ:</b> <code>{quantity}</code> টি | 💸 <code>{total_cost:.2f} Tk</code>",
                f"💰 <b>বাকি ব্যালেন্স:</b> <code>{new_balance:.2f} Tk</code>",
            ],
        )
        + "\n\n"
    )
    new_order_markup = types.InlineKeyboardMarkup()
    new_order_markup.add(types.InlineKeyboardButton("🛍️ আরও কিনুন", callback_data="refresh_shop"))

    if quantity <= 12 and len(summary_header + delivery_details) < 3800:
        bot.send_message(chat_id, summary_header + delivery_details, reply_markup=new_order_markup, parse_mode="HTML")
    else:
        xlsx_out = create_delivery_xlsx(order_id, p_type, popped_items)
        try:
            with open(xlsx_out, "rb") as doc:
                bot.send_document(
                    chat_id,
                    doc,
                    caption=summary_header + "📎 সব আইডি Excel (.xlsx) ফাইলে যুক্ত আছে।",
                    reply_markup=new_order_markup,
                    parse_mode="HTML",
                )
        finally:
            if os.path.exists(xlsx_out):
                try:
                    os.remove(xlsx_out)
                except OSError:
                    pass


def process_custom_quantity(message, product_code):
    if is_menu_button(message):
        return
    raw = (message.text or "").strip()
    if not raw.isdigit():
        bot.send_message(message.chat.id, "❌ অনুগ্রহ করে সঠিক পূর্ণ সংখ্যা লিখুন।")
        return
    execute_atomic_purchase(message.chat.id, message.from_user.id, product_code, int(raw))


# --- অ্যাডমিন প্যানেল ---
def send_admin_panel(user_id, message_id=None):
    current_status = get_setting("bot_status", "on")
    dep_status = get_setting("deposit_status", "on")
    current_rate = get_binance_rate()

    status_btn = types.InlineKeyboardButton(
        "🟢 Store: ON" if current_status == "on" else "🔴 Store: OFF",
        callback_data="toggle_bot_status",
    )
    dep_btn = types.InlineKeyboardButton(
        "🟢 Deposit: ON" if dep_status == "on" else "🔴 Deposit: OFF",
        callback_data="toggle_dep_status",
    )

    admin_markup = types.InlineKeyboardMarkup(row_width=2)
    admin_markup.add(status_btn, dep_btn)
    admin_markup.add(
        types.InlineKeyboardButton("📦 PRODUCTS & XLSX", callback_data="adm_products"),
        types.InlineKeyboardButton("👤 USER BALANCE", callback_data="admin_user_control"),
    )
    admin_markup.add(
        types.InlineKeyboardButton("💵 PENDING DEPOSITS", callback_data="admin_pending_dep"),
        types.InlineKeyboardButton("🛒 RECENT ORDERS", callback_data="admin_recent_orders"),
    )
    admin_markup.add(
        types.InlineKeyboardButton("📞 PAYMENT NUMBERS", callback_data="admin_change_numbers"),
        types.InlineKeyboardButton(f"💲 RATE ({current_rate:g}৳)", callback_data="admin_dollar_rate"),
    )
    admin_markup.add(
        types.InlineKeyboardButton("📢 BROADCAST", callback_data="admin_broadcast"),
        types.InlineKeyboardButton("📊 BOT STATS", callback_data="admin_stats"),
    )
    admin_markup.add(types.InlineKeyboardButton("❌ CLOSE", callback_data="admin_close"))

    text = ui_card("👑 <b>𝙼𝙴𝚃𝙰 𝚂𝙷𝙾𝙿 𝙿𝚁𝙾 • 𝙰𝙳𝙼𝙸𝙽</b>", ["👇 কন্ট্রোল প্যানেল থেকে অপশন সিলেক্ট করুন:"])
    if message_id:
        try:
            bot.edit_message_text(text, user_id, message_id, reply_markup=admin_markup, parse_mode="HTML")
        except Exception:
            pass
    else:
        bot.send_message(user_id, text, reply_markup=admin_markup, parse_mode="HTML")


# --- অ্যাডমিন প্রোডাক্ট ও XLSX ম্যানেজার ---
def send_admin_products_menu(chat_id, message_id=None):
    products = get_products(active_only=False)
    markup = types.InlineKeyboardMarkup(row_width=1)
    lines = []
    for code, name, p_type, price, xlsx_path, is_active in products:
        cnt = get_xlsx_stock_count(xlsx_path, p_type)
        state_icon = "🟢" if is_active == 1 else "🔴"
        fmt_tag = "2FA" if p_type == "with_2fa" else "No 2FA"
        lines.append(f"{state_icon} <b>{html_escape(name)}</b>\n   💰 {price:.2f} Tk | 📊 {cnt} টি | {fmt_tag}")
        markup.add(types.InlineKeyboardButton(f"{state_icon} {name} ({cnt} টি | {price:.0f}৳)", callback_data=f"adm_prod|{code}"))
    markup.add(types.InlineKeyboardButton("➕ নতুন প্রোডাক্ট যোগ করুন", callback_data="adm_add_prod"))
    markup.add(types.InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="admin_back_panel"))
    text = ui_card("📦 <b>XLSX STOCK MANAGER</b>", lines)
    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        except Exception:
            pass
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


def send_single_product_admin(chat_id, product_code, message_id=None):
    prod = get_product(product_code)
    if not prod:
        bot.send_message(chat_id, "❌ প্রোডাক্ট পাওয়া যায়নি।")
        return
    code, name, p_type, price, xlsx_path, is_active = prod
    cnt = get_xlsx_stock_count(xlsx_path, p_type)
    fmt_label = "With 2FA" if p_type == "with_2fa" else "Without 2FA"
    status_label = "🟢 Active" if is_active == 1 else "🔴 Paused"
    text = ui_card(
        "🛠️ <b>PRODUCT CONTROL</b>",
        [
            f"📦 <b>{html_escape(name)}</b>",
            f"🆔 <code>{code}</code> • {status_label}",
            f"📋 {fmt_label} • 💰 <code>{price:.2f} Tk</code>",
            f"📊 স্টক: <code>{cnt}</code> টি",
        ],
    )
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📤 Upload (Replace)", callback_data=f"adm_xlsx_rep|{code}"),
        types.InlineKeyboardButton("➕ Append XLSX", callback_data=f"adm_xlsx_app|{code}"),
    )
    markup.add(
        types.InlineKeyboardButton("📥 Download XLSX", callback_data=f"adm_xlsx_dl|{code}"),
        types.InlineKeyboardButton("🗑️ Clear Stock", callback_data=f"adm_xlsx_clr|{code}"),
    )
    markup.add(
        types.InlineKeyboardButton("💰 Edit Price", callback_data=f"adm_edit_price|{code}"),
        types.InlineKeyboardButton("✏️ Edit Name", callback_data=f"adm_edit_name|{code}"),
    )
    markup.add(
        types.InlineKeyboardButton("🔄 Toggle 2FA", callback_data=f"adm_tog_fmt|{code}"),
        types.InlineKeyboardButton("⏸️ Pause / Active", callback_data=f"adm_tog_act|{code}"),
    )
    markup.add(types.InlineKeyboardButton("❌ Delete Product", callback_data=f"adm_del_prod|{code}"))
    markup.add(types.InlineKeyboardButton("⬅️ প্রোডাক্ট লিস্ট", callback_data="adm_products"))
    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        except Exception:
            pass
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


# --- Telegram Document (.xlsx) আপলোড হ্যান্ডলার ---
@bot.message_handler(content_types=["document"])
def handle_xlsx_upload(message):
    user_id = message.from_user.id
    username = message.from_user.username
    if not is_admin(user_id, username):
        return
    state = admin_state.get(user_id)
    if not state or state.get("action") not in ("upload_replace", "upload_append"):
        bot.send_message(user_id, "ℹ️ আগে <b>ADMIN PANEL → PRODUCTS & XLSX</b> থেকে Upload সিলেক্ট করুন।", parse_mode="HTML")
        return
    doc = message.document
    if not (doc.file_name or "").lower().endswith(".xlsx"):
        bot.send_message(user_id, "❌ শুধুমাত্র <b>.xlsx</b> ফাইল আপলোড করুন!", parse_mode="HTML")
        return
    product_code = state["product_code"]
    mode = state["action"]
    prod = get_product(product_code)
    if not prod:
        admin_state.pop(user_id, None)
        bot.send_message(user_id, "❌ প্রোডাক্ট পাওয়া যায়নি।")
        return
    _, display_name, p_type, _, xlsx_path, _ = prod
    tmp_dl = os.path.join(tempfile.gettempdir(), f"upload_{product_code}_{int(time.time())}.xlsx")
    try:
        file_info = bot.get_file(doc.file_id)
        downloaded = bot.download_file(file_info.file_path)
        with open(tmp_dl, "wb") as f:
            f.write(downloaded)
        if not inspect_xlsx_file(tmp_dl, p_type):
            bot.send_message(user_id, "❌ এই XLSX ফাইলে কোনো বৈধ আইডি পাওয়া যায়নি!")
            return
        if mode == "upload_replace":
            with purchase_lock:
                os.makedirs(os.path.dirname(os.path.abspath(xlsx_path)), exist_ok=True)
                shutil.copy2(tmp_dl, xlsx_path)
            total_now = get_xlsx_stock_count(xlsx_path, p_type)
            admin_state.pop(user_id, None)
            bot.send_message(user_id, f"✅ রিপ্লেস সম্পন্ন! স্টক: <code>{total_now}</code> টি", parse_mode="HTML")
        else:
            added, skipped = append_xlsx_rows(xlsx_path, tmp_dl, p_type)
            total_now = get_xlsx_stock_count(xlsx_path, p_type)
            admin_state.pop(user_id, None)
            bot.send_message(
                user_id,
                f"✅ অ্যাপেন্ড সম্পন্ন! ➕ <code>{added}</code> | ⏭️ <code>{skipped}</code> | 📊 <code>{total_now}</code>",
                parse_mode="HTML",
            )
        send_single_product_admin(user_id, product_code)
    except Exception as e:
        bot.send_message(user_id, f"❌ সমস্যা: {html_escape(str(e))}", parse_mode="HTML")
    finally:
        if os.path.exists(tmp_dl):
            try:
                os.remove(tmp_dl)
            except OSError:
                pass


# --- অ্যাডমিন এডিট ও অ্যাড প্রোডাক্ট স্টেপ হ্যান্ডলার ---
def step_edit_price(message, product_code):
    if is_menu_button(message):
        return
    try:
        new_price = round(float((message.text or "").strip()), 2)
        if math.isnan(new_price) or math.isinf(new_price) or new_price <= 0:
            raise ValueError
    except ValueError:
        bot.send_message(message.chat.id, "❌ সঠিক মূল্য লিখুন।")
        return
    db_query("UPDATE products SET price=? WHERE product_code=?", (new_price, product_code), commit=True)
    bot.send_message(message.chat.id, f"✅ প্রাইস আপডেট: <code>{new_price:.2f} Tk</code>", parse_mode="HTML")
    send_single_product_admin(message.chat.id, product_code)


def step_edit_name(message, product_code):
    if is_menu_button(message):
        return
    new_name = (message.text or "").strip()
    if len(new_name) < 2 or len(new_name) > 80:
        bot.send_message(message.chat.id, "❌ নাম ২-৮০ অক্ষরের মধ্যে হতে হবে।")
        return
    db_query("UPDATE products SET display_name=? WHERE product_code=?", (new_name, product_code), commit=True)
    bot.send_message(message.chat.id, f"✅ নাম আপডেট: <b>{html_escape(new_name)}</b>", parse_mode="HTML")
    send_single_product_admin(message.chat.id, product_code)


def step_add_product_name(message):
    if is_menu_button(message):
        return
    name = (message.text or "").strip()
    if len(name) < 2 or len(name) > 80:
        bot.send_message(message.chat.id, "❌ সঠিক নাম দিন।")
        return
    msg = bot.send_message(message.chat.id, f"💵 <b>{html_escape(name)}</b> এর মূল্য (Tk) লিখুন:", parse_mode="HTML")
    bot.register_next_step_handler(msg, step_add_product_price, name)


def step_add_product_price(message, name):
    if is_menu_button(message):
        return
    try:
        price = round(float((message.text or "").strip()), 2)
        if math.isnan(price) or math.isinf(price) or price <= 0:
            raise ValueError
    except ValueError:
        msg = bot.send_message(message.chat.id, "❌ সঠিক সংখ্যা লিখুন:")
        bot.register_next_step_handler(msg, step_add_product_price, name)
        return
    admin_state[message.from_user.id] = {"action": "new_prod_fmt", "name": name, "price": price}
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("🔐 With 2FA Key", callback_data="newprod_fmt|with_2fa"),
        types.InlineKeyboardButton("📱 Without 2FA Key", callback_data="newprod_fmt|without_2fa"),
    )
    bot.send_message(message.chat.id, "📋 ফরম্যাট সিলেক্ট করুন:", reply_markup=markup)


# --- 👤 অ্যাডমিন ইউজার ব্যালেন্স কন্ট্রোল ---
def manage_user_control_init(message):
    msg = bot.send_message(
        message.chat.id,
        "👤 <b>ইউজার কন্ট্রোল</b>\n🔎 User ID বা Username (@ ছাড়া) পাঠান:",
        parse_mode="HTML",
    )
    bot.register_next_step_handler(msg, process_user_control_search)


def process_user_control_search(message):
    if is_menu_button(message):
        return
    target_input = (message.text or "").replace("@", "").strip()
    if target_input.isdigit():
        target_user = db_query(
            "SELECT user_id, balance, first_name, username, is_banned FROM users WHERE user_id=?",
            (int(target_input),),
            fetchone=True,
        )
    else:
        target_user = db_query(
            "SELECT user_id, balance, first_name, username, is_banned FROM users WHERE LOWER(username)=LOWER(?)",
            (target_input,),
            fetchone=True,
        )
    if not target_user:
        bot.send_message(message.chat.id, "❌ ইউজার পাওয়া যায়নি।")
        return
    t_id, current_bal, f_name, t_username, banned = target_user
    t_username_display = f"@{t_username}" if t_username and t_username != "N/A" else "N/A"
    ban_btn_txt = "✅ Unban User" if banned else "🚫 Ban User"
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("➕ ব্যালেন্স যোগ", callback_data=f"usr_add|{t_id}"),
        types.InlineKeyboardButton("➖ ব্যালেন্স কাটুন", callback_data=f"usr_sub|{t_id}"),
    )
    markup.add(types.InlineKeyboardButton(ban_btn_txt, callback_data=f"usr_ban|{t_id}"))
    markup.add(types.InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="admin_back_panel"))
    control_text = ui_card(
        "👤 <b>USER CONTROL</b>",
        [
            f"👤 <code>{html_escape(f_name)}</code> • <code>{t_id}</code>",
            f"🌐 {html_escape(t_username_display)}",
            f"💰 <code>{current_bal:.2f} Tk</code>",
            f"🛡️ {'🚫 Banned' if banned else '🟢 Active'}",
        ],
    )
    bot.send_message(message.chat.id, control_text, reply_markup=markup, parse_mode="HTML")


def apply_admin_balance_change(chat_id, admin_id, target_uid, action, amount):
    with purchase_lock:
        target_user = db_query("SELECT balance, first_name FROM users WHERE user_id=?", (target_uid,), fetchone=True)
        if not target_user:
            bot.send_message(chat_id, "❌ ইউজার পাওয়া যায়নি।")
            return
        current_bal, f_name = float(target_user[0]), target_user[1]
        new_bal = round(current_bal + amount, 2) if action == "add" else round(max(0.0, current_bal - amount), 2)
        db_query("UPDATE users SET balance=? WHERE user_id=?", (new_bal, target_uid), commit=True)
        db_query(
            """INSERT INTO balance_logs
               (user_id, admin_id, action, amount, balance_before, balance_after, note, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'Admin Manual Adjust', ?)""",
            (target_uid, admin_id, action, amount, current_bal, new_bal, now_str()),
            commit=True,
        )
        sign = "+" if action == "add" else "-"
        bot.send_message(
            chat_id,
            f"✅ ব্যালেন্স আপডেট: {html_escape(f_name)} (<code>{target_uid}</code>) <code>{sign}{amount:.2f} Tk</code> → <code>{new_bal:.2f} Tk</code>",
            parse_mode="HTML",
        )
        try:
            bot.send_message(
                target_uid,
                f"🔔 <b>ব্যালেন্স আপডেট!</b>\n<code>{sign}{amount:.2f} Tk</code>\n💰 বর্তমান ব্যালেন্স: <code>{new_bal:.2f} Tk</code>",
                parse_mode="HTML",
            )
        except Exception:
            pass


def process_modify_balance(message, action, target_uid):
    if is_menu_button(message):
        return
    try:
        amount = round(float((message.text or "").strip()), 2)
        if math.isnan(amount) or math.isinf(amount) or amount <= 0:
            raise ValueError
    except ValueError:
        bot.send_message(message.chat.id, "❌ ০ এর চেয়ে বড় সঠিক সংখ্যা লিখুন।")
        return
    apply_admin_balance_change(message.chat.id, message.from_user.id, target_uid, action, amount)


# --- নাম্বার / Binance ID / Dollar Rate আপডেট ---
def process_change_number(message, method):
    if is_menu_button(message):
        return
    new_value = (message.text or "").strip()
    if method in ("bkash", "nagad"):
        if not re.fullmatch(r"01[3-9]\d{8}", new_value):
            bot.send_message(message.chat.id, "❌ ১১ ডিজিটের সঠিক বাংলাদেশি নাম্বার দিন।")
            return
        db_query("UPDATE settings SET value=? WHERE key=?", (new_value, f"{method}_number"), commit=True)
        bot.send_message(message.chat.id, f"✅ {method.upper()} আপডেট: <code>{new_value}</code>", parse_mode="HTML")
    elif method == "binance":
        if len(new_value) < 4 or len(new_value) > 60:
            bot.send_message(message.chat.id, "❌ সঠিক Binance Pay ID দিন।")
            return
        db_query("UPDATE settings SET value=? WHERE key='binance_id'", (new_value,), commit=True)
        bot.send_message(message.chat.id, f"✅ Binance ID আপডেট: <code>{html_escape(new_value)}</code>", parse_mode="HTML")
    send_admin_panel(message.chat.id)


def process_dollar_rate(message):
    if is_menu_button(message):
        return
    try:
        new_rate = round(float((message.text or "").strip()), 4)
        if math.isnan(new_rate) or math.isinf(new_rate) or new_rate <= 0 or new_rate > 10000:
            raise ValueError
    except ValueError:
        bot.send_message(message.chat.id, "❌ সঠিক রেট দিন।")
        return
    db_query("UPDATE settings SET value=? WHERE key='binance_rate'", (str(new_rate),), commit=True)
    bot.send_message(message.chat.id, f"✅ নতুন রেট: <code>1 USDT = {new_rate} Tk</code>", parse_mode="HTML")
    send_admin_panel(message.chat.id)


# --- ব্রডকাস্ট ---
def send_broadcast_to_all(message):
    if is_menu_button(message):
        return
    if message.text == "/cancel":
        bot.send_message(message.chat.id, "❌ ব্রডকাস্ট বাতিল হয়েছে।")
        return
    users = db_query("SELECT user_id FROM users", fetchall=True) or []
    success = fail = 0
    bot.send_message(message.chat.id, "🚀 <b>ব্রডকাস্ট শুরু হয়েছে...</b>", parse_mode="HTML")
    for (uid,) in users:
        try:
            bot.copy_message(chat_id=uid, from_chat_id=message.chat.id, message_id=message.message_id)
            success += 1
        except Exception:
            fail += 1
    bot.send_message(message.chat.id, f"📊 ✅ <b>{success}</b> | ❌ <b>{fail}</b>", parse_mode="HTML")


# --- কলব্যাক কুয়েরি হ্যান্ডলার ---
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    user_id = call.from_user.id
    username = call.from_user.username
    data = call.data or ""

    if data == "none":
        bot.answer_callback_query(call.id)
        return
    if data.startswith("dep_method|"):
        bot.answer_callback_query(call.id)
        method = data.split("|")[1]
        bot.delete_message(call.message.chat.id, call.message.id)
        process_deposit_method(call, method)
        return
    if data == "refresh_shop":
        bot.answer_callback_query(call.id)
        send_products_menu(call.message.chat.id, message_id=call.message.id)
        return
    if data.startswith("buy|"):
        if get_setting("bot_status", "on") == "off":
            bot.answer_callback_query(call.id, "⚠️ স্টোর বর্তমানে বন্ধ আছে!", show_alert=True)
            return
        product_code = data.split("|", 1)[1]
        bot.answer_callback_query(call.id)
        ask_quantity(call.message.chat.id, product_code, current_qty=1, message_id=call.message.id)
        return
    if data.startswith("qty|"):
        if get_setting("bot_status", "on") == "off":
            bot.answer_callback_query(call.id, "⚠️ স্টোর বর্তমানে বন্ধ আছে!", show_alert=True)
            return
        parts = data.split("|")
        action = parts[1]
        product_code = parts[2]
        if action == "plus":
            bot.answer_callback_query(call.id)
            ask_quantity(call.message.chat.id, product_code, int(parts[3]) + 1, message_id=call.message.id)
        elif action == "minus":
            cur = int(parts[3])
            if cur <= 1:
                bot.answer_callback_query(call.id, "⚠️ সর্বনিম্ন ১ টি!")
                return
            bot.answer_callback_query(call.id)
            ask_quantity(call.message.chat.id, product_code, cur - 1, message_id=call.message.id)
        elif action == "set":
            bot.answer_callback_query(call.id)
            ask_quantity(call.message.chat.id, product_code, int(parts[3]), message_id=call.message.id)
        elif action == "custom":
            bot.answer_callback_query(call.id)
            bot.delete_message(call.message.chat.id, call.message.id)
            prod = get_product(product_code)
            p_name = prod[1] if prod else product_code
            msg = bot.send_message(call.message.chat.id, f"📦 <b>{html_escape(p_name)}</b>\n✏️ পরিমাণ লিখুন:", parse_mode="HTML")
            bot.register_next_step_handler(msg, process_custom_quantity, product_code)
        elif action == "confirm":
            final_qty = int(parts[3])
            bot.answer_callback_query(call.id, "⏳ প্রসেসিং...")
            try:
                bot.edit_message_text("⏳ <b>অর্ডার প্রসেস হচ্ছে...</b>", call.message.chat.id, call.message.id, parse_mode="HTML")
            except Exception:
                pass
            execute_atomic_purchase(call.message.chat.id, user_id, product_code, final_qty)
        return
    if data == "qty_cancel":
        bot.answer_callback_query(call.id)
        send_products_menu(call.message.chat.id, message_id=call.message.id)
        return
    if data == "dep_redirect":
        bot.answer_callback_query(call.id)
        try:
            bot.delete_message(call.message.chat.id, call.message.id)
        except Exception:
            pass
        start_deposit_flow(call.message.chat.id, user_id)
        return

    if not is_admin(user_id, username):
        bot.answer_callback_query(call.id, "❌ অনুমতি নেই!", show_alert=True)
        return

    if data == "toggle_bot_status":
        new_status = "off" if get_setting("bot_status", "on") == "on" else "on"
        db_query("UPDATE settings SET value=? WHERE key='bot_status'", (new_status,), commit=True)
        bot.answer_callback_query(call.id, f"✅ Store: {new_status.upper()}")
        send_admin_panel(call.message.chat.id, message_id=call.message.id)
    elif data == "toggle_dep_status":
        new_status = "off" if get_setting("deposit_status", "on") == "on" else "on"
        db_query("UPDATE settings SET value=? WHERE key='deposit_status'", (new_status,), commit=True)
        bot.answer_callback_query(call.id, f"✅ Deposit: {new_status.upper()}")
        send_admin_panel(call.message.chat.id, message_id=call.message.id)
    elif data == "admin_back_panel":
        bot.answer_callback_query(call.id)
        admin_state.pop(user_id, None)
        send_admin_panel(call.message.chat.id, message_id=call.message.id)
    elif data == "admin_close":
        bot.answer_callback_query(call.id)
        bot.delete_message(call.message.chat.id, call.message.id)
    elif data == "admin_dollar_rate":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, f"💲 বর্তমান রেট: <code>{get_binance_rate()}</code>\nনতুন রেট লিখুন:", parse_mode="HTML")
        bot.register_next_step_handler(msg, process_dollar_rate)
    elif data == "adm_products":
        bot.answer_callback_query(call.id)
        admin_state.pop(user_id, None)
        send_admin_products_menu(call.message.chat.id, message_id=call.message.id)
    elif data.startswith("adm_prod|"):
        bot.answer_callback_query(call.id)
        send_single_product_admin(call.message.chat.id, data.split("|", 1)[1], message_id=call.message.id)
    elif data.startswith("adm_xlsx_rep|") or data.startswith("adm_xlsx_app|"):
        action_key, code = data.split("|", 1)
        prod = get_product(code)
        if not prod:
            return
        mode = "upload_replace" if action_key == "adm_xlsx_rep" else "upload_append"
        admin_state[user_id] = {"action": mode, "product_code": code}
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, f"📤 <b>{html_escape(prod[1])}</b> এর <b>.xlsx</b> ফাইল সেন্ড করুন:", parse_mode="HTML")
    elif data.startswith("adm_xlsx_dl|"):
        code = data.split("|", 1)[1]
        prod = get_product(code)
        if not prod or not os.path.exists(prod[4]):
            bot.answer_callback_query(call.id, "⚠️ ফাইল নেই!", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        with purchase_lock:
            with open(prod[4], "rb") as f:
                bot.send_document(call.message.chat.id, f, caption=f"📥 {prod[1]}")
    elif data.startswith("adm_xlsx_clr|"):
        code = data.split("|", 1)[1]
        prod = get_product(code)
        if prod and os.path.exists(prod[4]):
            with purchase_lock:
                os.remove(prod[4])
        bot.answer_callback_query(call.id, "🗑️ স্টক ক্লিয়ার!", show_alert=True)
        send_single_product_admin(call.message.chat.id, code, message_id=call.message.id)
    elif data.startswith("adm_edit_price|"):
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, "💰 নতুন প্রাইস লিখুন:")
        bot.register_next_step_handler(msg, step_edit_price, data.split("|", 1)[1])
    elif data.startswith("adm_edit_name|"):
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, "✏️ নতুন নাম লিখুন:")
        bot.register_next_step_handler(msg, step_edit_name, data.split("|", 1)[1])
    elif data.startswith("adm_tog_fmt|"):
        code = data.split("|", 1)[1]
        prod = get_product(code)
        if prod:
            new_fmt = "without_2fa" if prod[2] == "with_2fa" else "with_2fa"
            db_query("UPDATE products SET product_type=? WHERE product_code=?", (new_fmt, code), commit=True)
        bot.answer_callback_query(call.id, "✅ ফরম্যাট আপডেট!")
        send_single_product_admin(call.message.chat.id, code, message_id=call.message.id)
    elif data.startswith("adm_tog_act|"):
        code = data.split("|", 1)[1]
        prod = get_product(code)
        if prod:
            new_act = 0 if prod[5] == 1 else 1
            db_query("UPDATE products SET is_active=? WHERE product_code=?", (new_act, code), commit=True)
        bot.answer_callback_query(call.id, "✅ স্ট্যাটাস আপডেট!")
        send_single_product_admin(call.message.chat.id, code, message_id=call.message.id)
    elif data.startswith("adm_del_prod|"):
        code = data.split("|", 1)[1]
        markup = types.InlineKeyboardMarkup()
        markup.add(
            types.InlineKeyboardButton("✅ হ্যাঁ", callback_data=f"adm_del_yes|{code}"),
            types.InlineKeyboardButton("❌ না", callback_data=f"adm_prod|{code}"),
        )
        bot.answer_callback_query(call.id)
        bot.edit_message_text(f"⚠️ <code>{code}</code> ডিলিট করবেন?", call.message.chat.id, call.message.id, reply_markup=markup, parse_mode="HTML")
    elif data.startswith("adm_del_yes|"):
        code = data.split("|", 1)[1]
        prod = get_product(code)
        if prod and os.path.exists(prod[4]):
            with purchase_lock:
                try:
                    os.remove(prod[4])
                except OSError:
                    pass
        db_query("DELETE FROM products WHERE product_code=?", (code,), commit=True)
        bot.answer_callback_query(call.id, "✅ ডিলিট হয়েছে!")
        send_admin_products_menu(call.message.chat.id, message_id=call.message.id)
    elif data == "adm_add_prod":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, "➕ নতুন প্রোডাক্টের নাম লিখুন:")
        bot.register_next_step_handler(msg, step_add_product_name)
    elif data.startswith("newprod_fmt|"):
        fmt = data.split("|", 1)[1]
        st = admin_state.pop(user_id, None)
        if not st or st.get("action") != "new_prod_fmt":
            return
        slug = re.sub(r"[^a-z0-9]+", "_", st["name"].lower()).strip("_")[:20] or "prod"
        code = f"{slug}_{''.join(random.choices(string.ascii_lowercase + string.digits, k=4))}"
        xlsx_path = os.path.join(XLSX_DIR, f"{code}.xlsx")
        db_query(
            "INSERT INTO products (product_code, display_name, product_type, price, xlsx_path, is_active, sort_order, created_at) VALUES (?, ?, ?, ?, ?, 1, 10, ?)",
            (code, st["name"], fmt, st["price"], xlsx_path, now_str()),
            commit=True,
        )
        bot.answer_callback_query(call.id, "✅ যোগ হয়েছে!")
        send_single_product_admin(call.message.chat.id, code, message_id=call.message.id)
    elif data == "admin_user_control":
        bot.answer_callback_query(call.id)
        manage_user_control_init(call.message)
    elif data.startswith("usr_add|") or data.startswith("usr_sub|"):
        action, uid_str = data.split("|", 1)
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, f"💵 <code>{uid_str}</code> এর টাকা লিখুন:", parse_mode="HTML")
        bot.register_next_step_handler(msg, process_modify_balance, "add" if action == "usr_add" else "sub", int(uid_str))
    elif data.startswith("usr_ban|"):
        target_uid = int(data.split("|", 1)[1])
        row = db_query("SELECT is_banned FROM users WHERE user_id=?", (target_uid,), fetchone=True)
        if row:
            new_ban = 0 if row[0] == 1 else 1
            db_query("UPDATE users SET is_banned=? WHERE user_id=?", (new_ban, target_uid), commit=True)
            bot.answer_callback_query(call.id, "🚫 Banned" if new_ban else "✅ Unbanned", show_alert=True)
    elif data == "admin_change_numbers":
        bot.answer_callback_query(call.id)
        markup = types.InlineKeyboardMarkup()
        markup.add(
            types.InlineKeyboardButton("bKash", callback_data="num_edit_bkash"),
            types.InlineKeyboardButton("Nagad", callback_data="num_edit_nagad"),
            types.InlineKeyboardButton("Binance", callback_data="num_edit_binance"),
        )
        markup.add(types.InlineKeyboardButton("⬅️ অ্যাডমিন প্যানেল", callback_data="admin_back_panel"))
        bot.edit_message_text(
            ui_card(
                "📞 <b>PAYMENT NUMBERS</b>",
                [
                    f"bKash: <code>{get_setting('bkash_number')}</code>",
                    f"Nagad: <code>{get_setting('nagad_number')}</code>",
                    f"Binance: <code>{get_setting('binance_id')}</code>",
                ],
            ),
            call.message.chat.id,
            call.message.id,
            reply_markup=markup,
            parse_mode="HTML",
        )
    elif data.startswith("num_edit_"):
        method = data.replace("num_edit_", "")
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, f"📥 নতুন <b>{method.upper()}</b> লিখুন:", parse_mode="HTML")
        bot.register_next_step_handler(msg, process_change_number, method)
    elif data.startswith("app|") or data.startswith("rej|"):
        action, trx_id = data.split("|", 1)
        target_status = "Approved" if action == "app" else "Rejected"
        with purchase_lock:
            conn = sqlite3.connect(DB_PATH, timeout=30)
            conn.execute("PRAGMA journal_mode=WAL;")
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT user_id, amount, status FROM transactions WHERE trx_id=?", (trx_id,))
            row = cursor.fetchone()
            if not row:
                conn.rollback()
                conn.close()
                bot.answer_callback_query(call.id, "⚠️ পাওয়া যায়নি!", show_alert=True)
                return
            t_uid, amount, current_status = row
            if current_status != "Pending":
                conn.rollback()
                conn.close()
                bot.answer_callback_query(call.id, f"⚠️ ইতিমধ্যেই {current_status}!", show_alert=True)
                return
            cursor.execute(
                "UPDATE transactions SET status=?, reviewed_by=?, reviewed_at=? WHERE trx_id=? AND status='Pending'",
                (target_status, user_id, now_str(), trx_id),
            )
            if action == "app":
                cursor.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id=?", (amount, t_uid))
            conn.commit()
            conn.close()

        u_data = db_query("SELECT username FROM users WHERE user_id=?", (t_uid,), fetchone=True)
        u_disp = f"@{u_data[0]}" if u_data and u_data[0] != "N/A" else str(t_uid)
        if action == "app":
            bot.answer_callback_query(call.id, "✅ Approved!")
            new_cap = f"✅ <b>APPROVED</b>\n🔑 <code>{trx_id}</code>\n👤 {html_escape(u_disp)} (<code>{t_uid}</code>)\n💵 <code>{amount:.2f} Tk</code>"
            try:
                bot.edit_message_caption(new_cap, call.message.chat.id, call.message.id, parse_mode="HTML")
            except Exception:
                bot.edit_message_text(new_cap, call.message.chat.id, call.message.id, parse_mode="HTML")
            try:
                bot.send_message(t_uid, f"🎉 <b>ডিপোজিট অ্যাপ্রুভ হয়েছে!</b>\n💰 <b>+{amount:.2f} Tk</b> যোগ করা হয়েছে।", parse_mode="HTML")
            except Exception:
                pass
        else:
            bot.answer_callback_query(call.id, "❌ Rejected!")
            new_cap = f"❌ <b>REJECTED</b>\n🔑 <code>{trx_id}</code>\n👤 {html_escape(u_disp)} (<code>{t_uid}</code>)"
            try:
                bot.edit_message_caption(new_cap, call.message.chat.id, call.message.id, parse_mode="HTML")
            except Exception:
                bot.edit_message_text(new_cap, call.message.chat.id, call.message.id, parse_mode="HTML")
            try:
                bot.send_message(t_uid, f"❌ ডিপোজিট (<code>{trx_id}</code>) বাতিল করা হয়েছে।", parse_mode="HTML")
            except Exception:
                pass
    elif data == "admin_pending_dep":
        pending_deps = db_query("SELECT trx_id, user_id, amount, created_at FROM transactions WHERE status='Pending' ORDER BY ROWID DESC LIMIT 10", fetchall=True) or []
        if not pending_deps:
            bot.answer_callback_query(call.id, "কোনো পেন্ডিং ডিপোজিট নেই!")
            return
        bot.answer_callback_query(call.id)
        for t_id, u_id, amt, c_at in pending_deps:
            markup = types.InlineKeyboardMarkup()
            markup.add(
                types.InlineKeyboardButton("✅ Approve", callback_data=f"app|{t_id}"),
                types.InlineKeyboardButton("❌ Reject", callback_data=f"rej|{t_id}"),
            )
            bot.send_message(call.message.chat.id, f"💵 <code>{u_id}</code> | <code>{amt:.2f} Tk</code> | <code>{t_id}</code>", reply_markup=markup, parse_mode="HTML")
    elif data == "admin_recent_orders":
        ords = db_query("SELECT order_id, user_id, product_name, quantity, total_cost FROM orders ORDER BY ROWID DESC LIMIT 10", fetchall=True) or []
        if not ords:
            bot.answer_callback_query(call.id, "কোনো অর্ডার নেই!")
            return
        bot.answer_callback_query(call.id)
        lines = [f"🆔 #{o_id} | <code>{u_id}</code> | {html_escape(p_name)} × {qty} = <b>{cost:.2f} Tk</b>" for o_id, u_id, p_name, qty, cost in ords]
        bot.send_message(call.message.chat.id, ui_card("🛒 <b>RECENT ORDERS</b>", lines), parse_mode="HTML")
    elif data == "admin_broadcast":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(call.message.chat.id, "📢 ব্রডকাস্ট মেসেজ দিন (/cancel দিয়ে বাতিল):")
        bot.register_next_step_handler(msg, send_broadcast_to_all)
    elif data == "admin_stats":
        bot.answer_callback_query(call.id)
        total_users = db_query("SELECT COUNT(*) FROM users", fetchone=True)[0]
        total_balance = db_query("SELECT COALESCE(SUM(balance), 0) FROM users", fetchone=True)[0]
        total_orders, total_ids_sold, total_rev = db_query(
            "SELECT COUNT(*), COALESCE(SUM(quantity), 0), COALESCE(SUM(total_cost), 0) FROM orders WHERE status='Delivered'",
            fetchone=True,
        )
        stock_lines = [f"📦 {html_escape(name)}: <code>{get_xlsx_stock_count(xlsx_path, p_type)}</code> টি" for _, name, p_type, _, xlsx_path, _ in get_products(active_only=False)]
        stats_text = ui_card(
            "📊 <b>BOT STATISTICS</b>",
            [
                f"👥 ইউজার: <code>{total_users}</code>",
                f"💵 মোট ব্যালেন্স: <code>{total_balance:.2f} Tk</code>",
                f"🛒 অর্ডার: <code>{total_orders}</code> | 🪪 আইডি: <code>{total_ids_sold}</code>",
                f"💰 রেভিনিউ: <code>{total_rev:.2f} Tk</code>",
                f"💲 রেট: <code>1 USDT = {get_binance_rate()} Tk</code>",
                *stock_lines,
            ],
        )
        bot.send_message(call.message.chat.id, stats_text, parse_mode="HTML")


# --- বট রান ---
if __name__ == "__main__":
    print(f"🚀 {BOT_NAME} Bot is active and listening...")
    print(f"💵 Binance Rate: 1 USDT = {get_binance_rate()} Tk")
    while True:
        try:
            bot.polling(none_stop=True, interval=0, timeout=40)
        except Exception as e:
            print(f"⚠️ Error Detected: {e}")
            time.sleep(5)
