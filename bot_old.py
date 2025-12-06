import os
import io
import logging
import asyncio
import requests
import calendar
from datetime import datetime, date
from typing import Dict, List

from fpdf import FPDF
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    InputFile
)
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)


# ========================
# CONFIG
# ========================
BOT_TOKEN = "6689934197:AAHpqffaDts2EyrlMgQMfzT0UIe4WsRfpZ0"

# WAJIB: gunakan domain server kamu / ngrok
API_BASE = "http://127.0.0.1:5000/api"  

logging.basicConfig(level=logging.ERROR)
logger = logging.getLogger(__name__)

USER_STORE: Dict[int, Dict] = {}   # chat_id → data user


# ========================
# API helper
# ========================
def api_get_sync(path, params=None):
    url = API_BASE.rstrip("/") + "/" + path.lstrip("/")
    r = requests.get(url, params=params, timeout=10)
    r.raise_for_status()
    try:
        return r.json()
    except:
        return {"raw": r.text}

def api_post_sync(path, data=None, json_body=None):
    url = API_BASE.rstrip("/") + "/" + path.lstrip("/")
    r = requests.post(url, data=data, json=json_body, timeout=10)
    r.raise_for_status()
    try:
        return r.json()
    except:
        return {"raw": r.text}

async def api_get(path, params=None):
    try:
        return await asyncio.to_thread(api_get_sync, path, params)
    except Exception as e:
        return {"error": str(e)}

async def api_post(path, json_body=None, data=None):
    try:
        return await asyncio.to_thread(api_post_sync, path, data, json_body)
    except Exception as e:
        return {"error": str(e)}


# ========================
# PDF generator
# ========================
def make_pdf(rows: List[Dict], title: str):
    pdf = FPDF("P", "mm", "A4")
    pdf.set_auto_page_break(True, 12)
    pdf.add_page()

    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 8, title, ln=True, align="C")
    pdf.ln(5)

    pdf.set_font("Arial", "B", 10)
    colw = [35, 28, 28, 28, 28]
    header = ["Tanggal", "Shubuh", "Dzuhur", "Maghrib", "Isya"]

    for i, h in enumerate(header):
        pdf.cell(colw[i], 8, h, border=1, align="C")
    pdf.ln(8)

    pdf.set_font("Arial", "", 10)
    for r in rows:
        pdf.cell(colw[0], 7, r.get("tanggal", "-"), border=1)
        pdf.cell(colw[1], 7, r.get("fajr", "-"), border=1, align="C")
        pdf.cell(colw[2], 7, r.get("dhuhr", "-"), border=1, align="C")
        pdf.cell(colw[3], 7, r.get("maghrib", "-"), border=1, align="C")
        pdf.cell(colw[4], 7, r.get("isha", "-"), border=1, align="C")
        pdf.ln(7)

    raw = pdf.output(dest="S")
    if isinstance(raw, bytearray):
        raw = bytes(raw)
    else:
        raw = raw.encode("latin-1")

    buf = io.BytesIO(raw)
    buf.seek(0)
    return buf


# ========================
# UI Elements
# ========================
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🕌 Jadwal Harian", callback_data="daily")],
        [InlineKeyboardButton("🗓 Jadwal Bulanan", callback_data="monthly")],
        [InlineKeyboardButton("📡 Set Lokasi", callback_data="setloc")],
        [InlineKeyboardButton("🔁 Konversi Kalender", callback_data="conv_menu")],
        [InlineKeyboardButton("📤 Export PDF Bulanan", callback_data="pdf")],
    ])

def conv_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Masehi → Hijriah", callback_data="m2h")],
        [InlineKeyboardButton("Hijriah → Masehi", callback_data="h2m")],
        [InlineKeyboardButton("Masehi → JD", callback_data="m2jd")],
        [InlineKeyboardButton("Hijriah → JD", callback_data="h2jd")],
        [InlineKeyboardButton("JD → Masehi", callback_data="jd2m")],
        [InlineKeyboardButton("JD → Hijriah", callback_data="jd2h")],
        [InlineKeyboardButton("⬅️ Kembali", callback_data="back")],
    ])


# ========================
# Start Command
# ========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    USER_STORE.setdefault(update.effective_chat.id, {})
    await update.message.reply_text(
        "Assalamualaikum! Selamat datang di Bot Jadwal Sholat.",
        reply_markup=main_menu()
    )


# ========================
# Callback Handler
# ========================
async def cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    chat_id = q.message.chat.id

    USER_STORE.setdefault(chat_id, {})

    # ==================
    # SET LOCATION MENU
    # ==================
    if data == "setloc":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📍 Kirim Lokasi GPS", callback_data="loc_gps")],
            [InlineKeyboardButton("📝 Input Manual (lat,lon)", callback_data="loc_manual")],
            [InlineKeyboardButton("⬅️ Kembali", callback_data="back")]
        ])
        return await q.edit_message_text("Pilih metode set lokasi:", reply_markup=kb)

    if data == "loc_gps":
        USER_STORE[chat_id]["await_loc"] = "gps"
        return await q.edit_message_text("Kirim lokasi menggunakan fitur kirim lokasi Telegram.")

    if data == "loc_manual":
        USER_STORE[chat_id]["await_loc"] = "manual"
        return await q.edit_message_text(
            "Masukkan koordinat dengan format:\n`lat,lon`\nContoh: `-6.2, 106.8`",
            parse_mode="Markdown"
        )

    # ==================
    # DAILY
    # ==================
    if data == "daily":
        u = USER_STORE[chat_id]
        lat, lon = u.get("lat"), u.get("lon")

        if lat is None or lon is None:
            return await q.edit_message_text(
                "Lokasi belum diset.\nGunakan menu *Set Lokasi*.",
                parse_mode="Markdown",
                reply_markup=main_menu()
            )

        today = datetime.now().strftime("%Y-%m-%d")

        resp = await api_post("/sholat", json_body={
            "date": today,
            "lat": lat,
            "lon": lon,
            "tz_offset_minutes": 420,
            "criteria": "indonesia"
        })

        if "error" in resp:
            return await q.edit_message_text("Error API: " + resp["error"])

        times = resp.get("times", {})

        txt = (
            f"📅 *Jadwal Sholat Hari Ini*\n"
            f"Tanggal: {today}\n"
            f"Lokasi: `{lat}, {lon}`\n\n"
            f"Subuh: {times.get('Shubuh')}\n"
            f"Terbit: {times.get('Terbit')}\n"
            f"Dzuhur: {times.get('Dzuhur')}\n"
            f"Ashar: {times.get('Ashar')}\n"
            f"Maghrib: {times.get('Maghrib')}\n"
            f"Isya: " + str(times.get("Isya") or times.get("Isya'")) + "\n"
        )
        return await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=main_menu())

    # ==================
    # MONTHLY
    # ==================
    if data == "monthly":
        now = datetime.now()
        year, mon = now.year, now.month
        u = USER_STORE[chat_id]
        lat, lon = u.get("lat"), u.get("lon")

        if lat is None or lon is None:
            return await q.edit_message_text("Set lokasi dulu.", reply_markup=main_menu())

        days = calendar.monthrange(year, mon)[1]
        rows = []

        for d in range(1, days + 1):
            iso = f"{year}-{mon:02d}-{d:02d}"
            resp = await api_post("/sholat", json_body={
                "date": iso,
                "lat": lat,
                "lon": lon,
                "tz_offset_minutes": 420,
                "criteria": "indonesia"
            })
            t = resp.get("times", {})
            rows.append({
                "tanggal": iso,
                "fajr": t.get("Shubuh"),
                "dhuhr": t.get("Dzuhur"),
                "maghrib": t.get("Maghrib"),
                "isha": t.get("Isya'") or t.get("Isya")
            })

        USER_STORE[chat_id]["month_rows"] = rows
        USER_STORE[chat_id]["month_year"] = year
        USER_STORE[chat_id]["month_mon"] = mon

        preview = "\n".join([
            f"{r['tanggal']} | {r['fajr']} | {r['dhuhr']} | {r['maghrib']} | {r['isha']}"
            for r in rows[:30]
        ])

        return await q.edit_message_text(
            f"*Jadwal Bulan {mon}-{year}*\n\n{preview}\n\nGunakan *Export PDF* untuk file lengkap.",
            parse_mode="Markdown",
            reply_markup=main_menu()
        )

    # ==================
    # EXPORT PDF
    # ==================
    if data == "pdf":
        u = USER_STORE[chat_id]
        rows = u.get("month_rows")
        if not rows:
            return await q.edit_message_text("Belum ada data bulanan.", reply_markup=main_menu())

        year = u["month_year"]
        mon = u["month_mon"]

        buf = make_pdf(rows, f"Jadwal Sholat {mon}-{year}")
        return await q.message.reply_document(
            document=InputFile(buf, filename=f"jadwal_{year}_{mon}.pdf")
        )

    # ==================
    # CONVERSION MENU
    # ==================
    if data == "conv_menu":
        return await q.edit_message_text("Pilih jenis konversi:", reply_markup=conv_menu())

    # store conversion mode
    if data in ["m2h", "h2m", "m2jd", "h2jd", "jd2m", "jd2h"]:
        context.user_data["conv_mode"] = data

        msg = {
            "m2h": (
                "📅 *Masehi → Hijriah*\n"
                "Masukkan tanggal Masehi dalam format:\n"
                "`YYYY-MM-DD`\n"
                "Contoh: `2025-02-18`"
            ),

            "h2m": (
                "🕋 *Hijriah → Masehi*\n"
                "Masukkan tanggal Hijriah dalam format:\n"
                "`hari bulan tahun`\n"
                "Contoh: `10 9 1446`"
            ),

            "m2jd": (
                "📅 *Masehi → JD*\n"
                "Masukkan tanggal Masehi (YYYY-MM-DD)\n"
                "Contoh: `2025-02-18`"
            ),

            "h2jd": (
                "🕋 *Hijriah → JD*\n"
                "Masukkan tanggal Hijriah (hari bulan tahun)\n"
                "Contoh: `10 9 1446`"
            ),

            "jd2m": (
                "🧮 *JD → Masehi*\n"
                "Masukkan angka Julian Day (JD)\n"
                "Contoh: `2460700.5`"
            ),

            "jd2h": (
                "🧮 *JD → Hijriah*\n"
                "Masukkan angka Julian Day (JD)\n"
                "Contoh: `2460700.5`"
            ),
        }[data]

        return await q.edit_message_text(msg, reply_markup=conv_menu())

    if data == "back":
        return await q.edit_message_text("Menu utama:", reply_markup=main_menu())

    return await q.edit_message_text("Perintah tidak dikenal.", reply_markup=main_menu())


# ========================
# TEXT HANDLER (CONVERSION + LOCATION)
# ========================
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    u = USER_STORE.setdefault(chat_id, {})

    # =========================
    # 1. SET LOCATION MANUAL
    # =========================
    if u.get("await_loc") == "manual":
        txt = update.message.text.strip()
        if "," not in txt:
            return await update.message.reply_text("Format salah. Gunakan `lat,lon`", parse_mode="Markdown")

        try:
            lat, lon = map(float, txt.split(","))
        except:
            return await update.message.reply_text("Koordinat tidak valid.")

        u["lat"] = lat
        u["lon"] = lon
        u["await_loc"] = None

        return await update.message.reply_text(
            f"Lokasi disimpan:\n`{lat}, {lon}`",
            parse_mode="Markdown",
            reply_markup=main_menu()
        )

    # =========================
    # 2. KONVERSI KALENDER
    # =========================
    mode = context.user_data.get("conv_mode")
    if not mode:
        return await update.message.reply_text("Gunakan menu utama.", reply_markup=main_menu())

    val = update.message.text.strip()

    # --- Masehi YYYY-MM-DD ---
    if mode in ("m2h", "m2jd"):
        params = {"tanggal": val}

    # --- JD ---
    elif mode in ("jd2m", "jd2h"):
        params = {"jd": val}

    # --- Hijriah d m y ---
    elif mode in ("h2m", "h2jd"):
        parts = val.replace("-", " ").split()
        if len(parts) != 3:
            return await update.message.reply_text(
                "Input Hijriah harus berupa: `hari bulan tahun`\nContoh: `10 9 1446`",
                parse_mode="Markdown"
            )
        try:
            d, m, y = map(int, parts)
        except:
            return await update.message.reply_text("Format Hijriah tidak valid.")

        params = {"hari": d, "bulan": m, "tahun": y}

    else:
        return await update.message.reply_text("Mode konversi tidak dikenal.")

    # =========================
    # 3. ROUTE (TANPA /api)
    # =========================
    route_map = {
        "m2h":  "/masehi-ke-hijriah",
        "h2m":  "/hijriah-ke-masehi",
        "m2jd": "/masehi-ke-jd",
        "h2jd": "/hijriah-ke-jd",
        "jd2m": "/jd-ke-masehi",
        "jd2h": "/jd-ke-hijriah",
    }

    ep = route_map[mode]
    resp = await api_post(ep, data=params)

    # =========================
    # 4. TAMPILAN TELEGRAM FORMAT CANTIK
    # =========================

    if not resp or "error" in resp:
        msg = f"❌ Error: {resp.get('error') if resp else 'Tidak ada respon'}"
    else:
        # --- MODE 1: Masehi → Hijriah ---
        if mode == "m2h":
            msg = (
                f"📅 *Masehi → Hijriah*\n"
                f"{resp['input_masehi']} → *{resp['hijriah_str']}*"
            )

        # --- MODE 2: Hijriah → Masehi ---
        elif mode == "h2m":
            msg = (
                f"🕋 *Hijriah → Masehi*\n"
                f"{resp['input_hijriah']} → *{resp['masehi_str']}*"
            )

        # --- MODE 3: Masehi → JD ---
        elif mode == "m2jd":
            msg = (
                f"📅 *Masehi → JD*\n"
                f"{resp['input_masehi']} → *{resp['jd']}*"
            )

        # --- MODE 4: JD → Masehi ---
        elif mode == "jd2m":
            msg = (
                f"🧮 *JD → Masehi*\n"
                f"{resp['input_jd']} → *{resp['masehi_str']}*"
            )

        # --- MODE 5: Hijriah → JD ---
        elif mode == "h2jd":
            msg = (
                f"🕋 *Hijriah → JD*\n"
                f"{resp['input_hijriah']} → *{resp['jd']}*"
            )

        # --- MODE 6: JD → Hijriah ---
        elif mode == "jd2h":
            msg = (
                f"🧮 *JD → Hijriah*\n"
                f"{resp['input_jd']} → *{resp['hijriah_str']}*"
            )

        else:
            msg = f"Tanpa format handler.\nRaw:\n{resp}"

    # reset mode
    context.user_data["conv_mode"] = None

    return await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=main_menu())

# ========================
# LOCATION HANDLER (GPS)
# ========================
async def location_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    u = USER_STORE.setdefault(chat_id, {})

    loc = update.message.location
    if loc:
        u["lat"] = loc.latitude
        u["lon"] = loc.longitude
        u["await_loc"] = None

        return await update.message.reply_text(
            f"Lokasi disimpan:\n`{loc.latitude}, {loc.longitude}`",
            parse_mode="Markdown",
            reply_markup=main_menu()
        )


# ========================
# BOOT
# ========================
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(cb))

    app.add_handler(MessageHandler(filters.LOCATION, location_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()