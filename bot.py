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

# ========== Reverse geocode helper (Nominatim) ==========
# Use requests in thread to avoid blocking
def reverse_geocode_sync(lat: float, lon: float, timeout: int = 10) -> str:
    try:
        url = "https://nominatim.openstreetmap.org/reverse"
        r = requests.get(url, params={"format": "json", "lat": lat, "lon": lon, "zoom": 10, "addressdetails": 1},
                         headers={"User-Agent": "SholatBot/1.0"}, timeout=timeout)
        r.raise_for_status()
        j = r.json()
        return j.get("display_name") or f"{lat:.6f},{lon:.6f}"
    except Exception:
        return f"{lat:.6f},{lon:.6f}"

async def reverse_geocode(lat: float, lon: float) -> str:
    return await asyncio.to_thread(reverse_geocode_sync, lat, lon)

# ========== PDF helper (FPDF compat) ==========
def make_pdf(rows: List[Dict], title: str) -> io.BytesIO:
    pdf = FPDF("P", "mm", "A4")
    pdf.set_auto_page_break(True, margin=12)
    pdf.add_page()
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 8, title, ln=True, align="C")
    pdf.ln(6)

    pdf.set_font("Arial", "B", 10)
    col_w = [36, 30, 30, 30, 30]  # tanggal, subuh, dzuhur, maghrib, isya (plus asr optional)
    headers = ["Tanggal", "Subuh", "Dzuhur", "Maghrib", "Isya"]
    for i, h in enumerate(headers):
        pdf.cell(col_w[i], 8, h, border=1, align="C")
    pdf.ln(8)

    pdf.set_font("Arial", "", 10)
    for r in rows:
        pdf.cell(col_w[0], 7, r.get("tanggal", "-"), border=1)
        pdf.cell(col_w[1], 7, str(r.get("fajr", "-")), border=1, align="C")
        pdf.cell(col_w[2], 7, str(r.get("dhuhr", "-")), border=1, align="C")
        pdf.cell(col_w[3], 7, str(r.get("maghrib", "-")), border=1, align="C")
        pdf.cell(col_w[4], 7, str(r.get("isha", "-")), border=1, align="C")
        pdf.ln(7)

    out = pdf.output(dest="S")
    if isinstance(out, bytearray):
        raw = bytes(out)
    else:
        raw = out.encode("latin-1")
    bio = io.BytesIO(raw)
    bio.seek(0)
    return bio

# ========== UI helpers ==========
def main_menu():
    kb = [
        [InlineKeyboardButton("🕌 Jadwal Harian", callback_data="daily")],
        [InlineKeyboardButton("🗓 Jadwal Bulanan", callback_data="monthly")],
        [InlineKeyboardButton("📡 Set Lokasi", callback_data="setloc")],
        [InlineKeyboardButton("🔁 Konversi Kalender", callback_data="conv_menu")],
        [InlineKeyboardButton("📤 Export PDF Bulanan", callback_data="pdf")],
    ]
    return InlineKeyboardMarkup(kb)

def conv_menu():
    kb = [
        [InlineKeyboardButton("Masehi → Hijriah", callback_data="m2h")],
        [InlineKeyboardButton("Hijriah → Masehi", callback_data="h2m")],
        [InlineKeyboardButton("Masehi → JD", callback_data="m2jd")],
        [InlineKeyboardButton("Hijriah → JD", callback_data="h2jd")],
        [InlineKeyboardButton("JD → Masehi", callback_data="jd2m")],
        [InlineKeyboardButton("JD → Hijriah", callback_data="jd2h")],
        [InlineKeyboardButton("⬅️ Kembali", callback_data="back")],
    ]
    return InlineKeyboardMarkup(kb)

# ========== Handlers ==========

# Start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    USER_STORE.setdefault(update.effective_chat.id, {})
    await update.message.reply_text(
        "Assalamualaikum! Selamat datang di Bot Jadwal Sholat.",
        reply_markup=main_menu()
    )

# Callback router
async def cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    chat_id = q.message.chat.id

    USER_STORE.setdefault(chat_id, {})

    # ---- set location menu ----
    if data == "setloc":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📍 Kirim Lokasi GPS", callback_data="loc_gps")],
            [InlineKeyboardButton("📝 Input Manual (lat,lon)", callback_data="loc_manual")],
            [InlineKeyboardButton("⬅️ Kembali", callback_data="back")]
        ])
        return await q.edit_message_text("Pilih metode set lokasi:", reply_markup=kb)

    if data == "loc_gps":
        USER_STORE[chat_id]["await_loc"] = "gps"
        return await q.edit_message_text("Silakan kirim lokasi menggunakan fitur kirim lokasi Telegram (📎 ➜ Lokasi).")

    if data == "loc_manual":
        USER_STORE[chat_id]["await_loc"] = "manual"
        return await q.edit_message_text(
            "Masukkan koordinat dengan format:\n`lat,lon`\nContoh: `-6.200000,106.816666`",
            parse_mode="Markdown"
        )

    # ---- daily ----
    if data == "daily":
        u = USER_STORE.get(chat_id, {})
        lat, lon = u.get("lat"), u.get("lon")
        addr = u.get("address")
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
            "criteria": u.get("criteria", "indonesia")
        })

        if not resp or "error" in resp:
            return await q.edit_message_text("Error API: " + str(resp.get("error") if isinstance(resp, dict) else resp))

        times = resp.get("times", {}) or {}
        crit = resp.get("criteria_used") or resp.get("criteria") or "Tidak diketahui"

        addr_text = addr or f"{lat:.6f}, {lon:.6f}"

        txt = (
            f"📅 *Jadwal Sholat Hari Ini*\n"
            f"Tanggal: {today}\n\n"
            f"📍 *Lokasi:* {addr_text}\n"
            f"`{lat:.6f}, {lon:.6f}`\n\n"
            f"Subuh: {times.get('Shubuh')}\n"
            f"Terbit: {times.get('Terbit')}\n"
            f"Dzuhur: {times.get('Dzuhur')}\n"
            f"Ashar: {times.get('Ashar')}\n"
            f"Maghrib: {times.get('Maghrib')}\n"
            f"Isya: " + str(times.get("Isya") or times.get("Isya'")) + "\n"
            f"📐 *Kriteria:* {crit}"
        )
        return await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=main_menu())

    # ---- monthly: choose month ----
    if data == "monthly":
        # show month buttons (vertical)
        kb = []
        months_names = ["Januari","Februari","Maret","April","Mei","Juni","Juli","Agustus","September","Oktober","November","Desember"]
        for i in range(1,13):
            kb.append([InlineKeyboardButton(f"{i}. {months_names[i-1]}", callback_data=f"mon|{i}")])
        kb.append([InlineKeyboardButton("⬅️ Kembali", callback_data="back")])
        return await q.edit_message_text("Pilih bulan untuk jadwal bulanan:", reply_markup=InlineKeyboardMarkup(kb))

    # user picked month -> ask year
    if data and data.startswith("mon|"):
        _, mon_str = data.split("|",1)
        mon = int(mon_str)
        context.user_data["sel_month"] = mon
        now = datetime.now().year
        kb = []
        # choose years: now-3 .. now+2
        for y in range(now-3, now+3):
            kb.append([InlineKeyboardButton(str(y), callback_data=f"yr|{y}")])
        kb.append([InlineKeyboardButton("⬅️ Kembali", callback_data="monthly")])
        return await q.edit_message_text("Pilih tahun:", reply_markup=InlineKeyboardMarkup(kb))

    # user picked year -> fetch month
    if data and data.startswith("yr|"):
        year = int(data.split("|",1)[1])
        mon = context.user_data.get("sel_month")
        if not mon:
            return await q.edit_message_text("Bulan tidak ditemukan. Coba lagi.", reply_markup=main_menu())

        u = USER_STORE.get(chat_id, {})
        lat, lon = u.get("lat"), u.get("lon")
        addr = u.get("address")
        if lat is None or lon is None:
            return await q.edit_message_text("Set lokasi dulu.", reply_markup=main_menu())

        days = calendar.monthrange(year, mon)[1]
        rows: List[Dict] = []
        criteria_used = None

        # fetch per day (could be optimized but simple and robust)
        for d in range(1, days+1):
            iso = f"{year}-{mon:02d}-{d:02d}"
            resp = await api_post("/sholat", json_body={
                "date": iso,
                "lat": lat,
                "lon": lon,
                "tz_offset_minutes": 420,
                "criteria": u.get("criteria", "indonesia")
            })
            if not resp or "error" in resp:
                # add empty row
                rows.append({"tanggal": iso, "fajr": "-", "dhuhr": "-", "maghrib": "-", "isha": "-"})
                continue

            times = resp.get("times", {}) or {}
            if not criteria_used:
                criteria_used = resp.get("criteria_used") or resp.get("criteria")

            rows.append({
                "tanggal": iso,
                "fajr": times.get("Shubuh", times.get("fajr", "-")),
                "dhuhr": times.get("Dzuhur", times.get("dhuhr", "-")),
                "maghrib": times.get("Maghrib", times.get("maghrib", "-")),
                "isha": times.get("Isya'") or times.get("Isya") or times.get("isha") or "-"
            })

        # save for export
        USER_STORE[chat_id]["month_rows"] = rows
        USER_STORE[chat_id]["month_year"] = year
        USER_STORE[chat_id]["month_mon"] = mon
        USER_STORE[chat_id]["month_address"] = addr
        USER_STORE[chat_id]["month_criteria"] = criteria_used or "Tidak diketahui"

        preview = "\n".join([f"{r['tanggal']} | {r['fajr']} | {r['dhuhr']} | {r['maghrib']} | {r['isha']}" for r in rows[:30]])
        addr_text = addr or f"{lat:.6f}, {lon:.6f}"

        return await q.edit_message_text(
            f"*Jadwal Bulan {mon}-{year}*\n"
            f"📍 Lokasi: {addr_text}\n"
            f"📐 Metode: {USER_STORE[chat_id]['month_criteria']}\n\n"
            f"{preview}\n\n"
            f"Gunakan tombol *Export PDF Bulanan* pada menu utama untuk mengunduh file lengkap.",
            parse_mode="Markdown",
            reply_markup=main_menu()
        )

    # ---- export pdf (send saved month rows) ----
    if data == "pdf":
        u = USER_STORE.get(chat_id, {})
        rows = u.get("month_rows")
        if not rows:
            return await q.edit_message_text("Belum ada data bulanan. Jalankan menu Bulanan dulu.", reply_markup=main_menu())

        year = u.get("month_year")
        mon = u.get("month_mon")
        addr_text = u.get("month_address") or (f"{u.get('lat',0):.6f}, {u.get('lon',0):.6f}")
        criteria_text = u.get("month_criteria", "Tidak diketahui")

        title = f"Jadwal Sholat {mon}-{year}"
        buf = make_pdf(rows, title)
        filename = f"jadwal_sholat_{year}_{mon:02d}.pdf"

        # send PDF then show confirmation with meta
        await q.message.reply_document(document=InputFile(buf, filename=filename))
        return await q.edit_message_text(f"PDF dikirim: `{filename}`\nLokasi: {addr_text}\nKriteria: {criteria_text}", parse_mode="Markdown", reply_markup=main_menu())

    # ---- conversion menu ----
    if data == "conv_menu":
        return await q.edit_message_text("Pilih jenis konversi:", reply_markup=conv_menu())

    # store conversion mode and prompt user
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
        return await q.edit_message_text(msg, parse_mode="Markdown", reply_markup=conv_menu())

    if data == "back":
        return await q.edit_message_text("Menu utama:", reply_markup=main_menu())

    return await q.edit_message_text("Perintah tidak dikenal.", reply_markup=main_menu())

# Text handler (conversion + manual location)
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    u = USER_STORE.setdefault(chat_id, {})

    # manual location input
    if u.get("await_loc") == "manual":
        txt = update.message.text.strip()
        if "," not in txt:
            return await update.message.reply_text("Format salah. Gunakan `lat,lon`", parse_mode="Markdown")
        try:
            lat, lon = map(float, txt.split(",",1))
        except Exception:
            return await update.message.reply_text("Koordinat tidak valid.")
        u["lat"] = lat
        u["lon"] = lon
        # reverse geocode address (async)
        addr = await reverse_geocode(lat, lon)
        u["address"] = addr
        u["await_loc"] = None
        return await update.message.reply_text(f"Lokasi disimpan:\n{addr}\n`{lat:.6f}, {lon:.6f}`", parse_mode="Markdown", reply_markup=main_menu())

    # conversion flow
    mode = context.user_data.get("conv_mode")
    if not mode:
        return await update.message.reply_text("Gunakan menu utama.", reply_markup=main_menu())

    val = update.message.text.strip()

    # prepare params based on mode
    if mode in ("m2h", "m2jd"):
        params = {"tanggal": val}
    elif mode in ("jd2m", "jd2h"):
        params = {"jd": val}
    elif mode in ("h2m", "h2jd"):
        # expect "d m y"
        parts = val.replace("-", " ").split()
        if len(parts) != 3:
            return await update.message.reply_text("Input Hijriah harus berupa: `hari bulan tahun` (contoh: `10 9 1446`)", parse_mode="Markdown")
        try:
            d, m, y = map(int, parts)
        except Exception:
            return await update.message.reply_text("Format Hijriah tidak valid.")
        params = {"hari": d, "bulan": m, "tahun": y}
    else:
        return await update.message.reply_text("Mode konversi tidak dikenal.")

    # routes (without /api prefix per request)
    route_map = {
        "m2h":  "/masehi-ke-hijriah",
        "h2m":  "/hijriah-ke-masehi",
        "m2jd": "/masehi-ke-jd",
        "h2jd": "/hijriah-ke-jd",
        "jd2m": "/jd-ke-masehi",
        "jd2h": "/jd-ke-hijriah",
    }

    ep = route_map.get(mode)
    resp = await api_post(ep, data=params)

    # reset mode
    context.user_data["conv_mode"] = None

    if not resp or "error" in resp:
        return await update.message.reply_text(f"❌ Error: {resp.get('error') if isinstance(resp, dict) else resp}", reply_markup=main_menu())

    # build friendly message according to mode and API response format
    if mode == "m2h":
        # resp: { "input_masehi":..., "hijriah_str":..., "d":..., "m":..., "y":... }
        msg = f"📅 *Masehi → Hijriah*\n{resp.get('input_masehi')} → *{resp.get('hijriah_str')}*"
    elif mode == "h2m":
        # resp: { "input_hijriah": "d-m-y", "masehi_str": "...", "Y":..., "M":..., "D":... }
        msg = f"🕋 *Hijriah → Masehi*\n{resp.get('input_hijriah')} → *{resp.get('masehi_str')}*"
    elif mode == "m2jd":
        msg = f"📅 *Masehi → JD*\n{resp.get('input_masehi')} → *{resp.get('jd')}*"
    elif mode == "jd2m":
        msg = f"🧮 *JD → Masehi*\n{resp.get('input_jd')} → *{resp.get('masehi_str')}*"
    elif mode == "h2jd":
        msg = f"🕋 *Hijriah → JD*\n{resp.get('input_hijriah')} → *{resp.get('jd')}*"
    elif mode == "jd2h":
        msg = f"🧮 *JD → Hijriah*\n{resp.get('input_jd')} → *{resp.get('hijriah_str')}*"
    else:
        msg = f"Respons:\n{resp}"

    return await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=main_menu())

# location handler (GPS share)
async def location_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    u = USER_STORE.setdefault(chat_id, {})

    loc = update.message.location
    if loc:
        lat = float(loc.latitude)
        lon = float(loc.longitude)
        u["lat"] = lat
        u["lon"] = lon
        # reverse geocode address
        addr = await reverse_geocode(lat, lon)
        u["address"] = addr
        u["await_loc"] = None
        return await update.message.reply_text(
            f"Lokasi disimpan:\n{addr}\n`{lat:.6f}, {lon:.6f}`",
            parse_mode="Markdown",
            reply_markup=main_menu()
        )

# ========== Boot ==========
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(cb))

    # handlers for location and messages
    app.add_handler(MessageHandler(filters.LOCATION, location_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    logger.info("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()