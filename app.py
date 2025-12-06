from flask import Flask, render_template, request, jsonify
import math
from datetime import datetime, timedelta

app = Flask(__name__)
app.jinja_env.globals.update(enumerate=enumerate)

# Hijriah
JD0 = 1948439.5
kabisat_hijriah = {2, 5, 7, 10, 13, 16, 18, 21, 24, 26, 29}
jml_hari_30tahunan = 10631
bulan_hijriah = [30, 29, 30, 29, 30, 29, 30, 29, 30, 29, 30, 29]

bulan_masehi_nama = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember"
]

bulan_hijriah_nama = [
    "Muharram", "Safar", "Rabiul Awwal", "Rabiul Akhir",
    "Jumadil Awwal", "Jumadil Akhir", "Rajab", "Sya'ban",
    "Ramadhan", "Syawwal", "Dzulqa'dah", "Dzulhijjah"
]

adopsi_gregorian = {
    "italia": ((1582, 10, 4), (1582, 10, 15)),
    "inggris": ((1752, 9, 2), (1752, 9, 14)),
    "russia": ((1918, 1, 31), (1918, 2, 14)),
    "yunani": ((1923, 2, 15), (1923, 3, 1)),
}

KRITERIA_SHOLAT = {
    "indonesia": {
        "label": "Indonesia (Kemenag RI)",
        "fajr_angle": 20.0,
        "isha_angle": 18.0,
        "asr_factor": 1.0,
    },
    "mesir": {
        "label": "Mesir (Egyptian General Authority)",
        "fajr_angle": 19.5,
        "isha_angle": 17.5,
        "asr_factor": 1.0,
    },
    "isna": {
        "label": "ISNA (North America)",
        "fajr_angle": 15.0,
        "isha_angle": 15.0,
        "asr_factor": 1.0,
    },
    "ummalqura": {
        "label": "Umm al-Qura, Makkah",
        "fajr_angle": 18.5,
        "isha_angle": 0.0,  # 90 menit setelah Maghrib
        "asr_factor": 1.0,
    },
    "hanafi": {
        "label": "Hanafi (Asr Factor 2)",
        "fajr_angle": 18.0,
        "isha_angle": 17.0,
        "asr_factor": 2.0,
    }
}


def tahun_kabisat_masehi(Y):
    return (Y % 4 == 0 and (Y % 100 != 0 or Y % 400 == 0))

def cek_adopsi(Y, M, D, negara="italia"):
    if negara not in adopsi_gregorian:
        return (Y, M, D)
    last_jul, first_greg = adopsi_gregorian[negara]
    if (Y, M, int(D)) == last_jul:
        return first_greg
    return (Y, M, D)

def gjd(Y, M, D, kalender="gregorian"):
    if M <= 2:
        Y -= 1
        M += 12

    A = int(Y / 100)
    B = 2 + int(A / 4) - A if kalender.lower() == "gregorian" else 0

    JD = 1720994.5 + int(365.25 * Y) + int(30.6001 * (M + 1)) + B + D
    return JD

def jdg(JD):
    JD1 = JD + 0.5
    Z = int(JD1)
    F = JD1 - Z

    if Z < 2299161:
        A = Z
    else:
        AA = int((Z - 1867216.25) / 36524.25)
        A = Z + 1 + AA - int(AA / 4)

    B = A + 1524
    C = int((B - 122.1) / 365.25)
    D = int(365.25 * C)
    E = int((B - D) / 30.6001)
    day = B - D - int(30.6001 * E) + F
    if E == 14 or E == 15:
        month = E - 13
    else:
        month = E - 1

    if month == 1 or month == 2:
        year = C - 4715
    else:
        year = C - 4716

    return int(year), int(month), day

def jdh(JD):
    djd = int(JD - JD0)
    siklus = djd // jml_hari_30tahunan
    y = siklus * 30
    siklus_hari = djd % jml_hari_30tahunan

    i = 1
    while True:
        jml_hari_setahun = 355 if i in kabisat_hijriah else 354
        if siklus_hari < jml_hari_setahun:
            break
        siklus_hari -= jml_hari_setahun
        i += 1
    y += i

    m = 1
    for idx in range(12):
        if idx == 11 and (i in kabisat_hijriah):
            maks_hari = 30
        else:
            maks_hari = bulan_hijriah[idx]
        if siklus_hari < maks_hari:
            break
        siklus_hari -= maks_hari
        m += 1
    d = siklus_hari + 1
    return int(d), int(m), int(y)

def hjd(D, M, Y):
    siklus30 = (Y - 1) // 30
    JD_total = JD0 + siklus30 * jml_hari_30tahunan

    siklus_tahun_berjalan = (Y - 1) % 30
    for i in range(1, siklus_tahun_berjalan + 1):
        JD_total += 355 if i in kabisat_hijriah else 354

    for idx in range(M - 1):
        if idx == 11 and (Y % 30) in kabisat_hijriah:
            JD_total += 30
        else:
            JD_total += bulan_hijriah[idx]

    JD_total += (D - 1)
    return JD_total

def masehi_ke_hijriah(Y, M, D, negara="italia"):
    Y, M, D = cek_adopsi(Y, M, D, negara.lower())
    JD = gjd(Y, M, D, "gregorian")
    return jdh(JD)

def hijriah_ke_masehi(d, m, y):
    JD = hjd(d, m, y)
    return jdg(JD)

# ---------------------------
# Fungsi perhitungan waktu sholat
# ---------------------------
def _deg2rad(d): return math.radians(d)
def _rad2deg(r): return math.degrees(r)
def _clamp01(x): return min(1.0, max(-1.0, x))

def hitung_sudut_tanggal(JD_local):
    T = 2.0 * math.pi * (JD_local - 2451545.0) / 365.25
    return T

def hitung_deklinasi(T):
    deg1 = 57.297 * T - 79.547
    deg2 = 2.0 * 57.297 * T - 82.682
    deg3 = 3.0 * 57.297 * T - 59.722
    # convert to radians for math.sin
    s1 = math.sin(_deg2rad(deg1))
    s2 = math.sin(_deg2rad(deg2))
    s3 = math.sin(_deg2rad(deg3))
    decl = 0.37877 + (23.264 * s1) + (0.3812 * s2) + (0.17132 * s3)
    return decl  # degrees

def hitung_equation_of_time(JD):
    U = (JD - 2451545.0) / 36525.0
    L0 = 280.46607 + (36000.7698 * U)
    # convert angles to radians in sin/cos
    L0r = _deg2rad(L0)
    term = 0.0
    term += -(1789 + 237 * U) * math.sin(L0r)
    term += -(7146 - 62 * U) * math.cos(L0r)
    term += (9934 - 14 * U) * math.sin(2 * L0r)
    term += -(29 + 5 * U) * math.cos(2 * L0r)
    term += (74 + 10 * U) * math.sin(3 * L0r)
    term += (320 - 4 * U) * math.cos(3 * L0r)
    term += -212 * math.sin(4 * L0r)
    ET = term / 1000.0  # minutes
    return ET

def hitung_transit(lon, tz_hours, ET_minutes):
    transit_local = 12.0 + tz_hours - (lon / 15.0) - (ET_minutes / 60.0)
    transit_local = transit_local % 24.0
    return transit_local

def acot(x):
    if x == 0:
        return math.pi / 2.0
    return math.atan(1.0 / x)

def hitung_h_dan_HA(lat_deg, decl_deg, mode, asr_factor=1.0, elevation_m=0.0, angle_deg=None):
    phi = _deg2rad(lat_deg)
    delta = _deg2rad(decl_deg)

    if mode == 'ashar':
        inner = asr_factor + math.tan(abs(delta - phi))
        h_rad = acot(inner)
        h_deg = _rad2deg(h_rad)
    elif mode == 'maghrib':
        H = max(0.0, float(elevation_m))
        h_deg = -0.8333 - 0.0347 * math.sqrt(H)
    elif mode == 'isya':
        if angle_deg is None:
            raise ValueError("angle_deg required for isya")
        h_deg = -abs(float(angle_deg))
    elif mode == 'subuh':
        if angle_deg is None:
            raise ValueError("angle_deg required for subuh")
        h_deg = -abs(float(angle_deg))
    else:
        raise ValueError("unknown mode for hitung_h_dan_HA")

    h_rad = _deg2rad(h_deg)
    numerator = math.sin(h_rad) - math.sin(phi) * math.sin(delta)
    denominator = math.cos(phi) * math.cos(delta)
    # guard numerics
    val = numerator / denominator if denominator != 0 else 0.0
    val = _clamp01(val)
    HA_rad = math.acos(val)
    HA_deg = _rad2deg(HA_rad)
    return h_deg, HA_deg

def compute_prayer_times_for_date(date_ymd, lat, lon, tz_offset_minutes=0,
                                  criteria_cfg=None, elevation_m=0.0,
                                  fajr_angle=None, isha_angle=None, asr_factor=None):
    if isinstance(date_ymd, str):
        Y, M, D = map(int, date_ymd.split("-"))
    else:
        Y, M, D = date_ymd

    cfg = criteria_cfg or KRITERIA_SHOLAT.get("indonesia")
    fajr_ang = fajr_angle if fajr_angle is not None else cfg["fajr_angle"]
    isha_ang = isha_angle if isha_angle is not None else cfg["isha_angle"]
    asr_f = asr_factor if asr_factor is not None else cfg["asr_factor"]

    JD0_for_day = gjd(Y, M, D, kalender="gregorian")  # JD at 0 UT
    JD_local = JD0_for_day + (tz_offset_minutes / 1440.0) 

    T = hitung_sudut_tanggal(JD_local)
    decl_deg = hitung_deklinasi(T)
    ET_min = hitung_equation_of_time(JD0_for_day)
    tz_hours = tz_offset_minutes / 60.0
    transit_local_h = hitung_transit(lon, tz_hours, ET_min)

    h_mag_deg, HA_mag_deg = hitung_h_dan_HA(lat, decl_deg, 'maghrib', elevation_m=elevation_m)
    h_fajr_deg, HA_fajr_deg = hitung_h_dan_HA(lat, decl_deg, 'subuh', angle_deg=fajr_ang)
    h_isha_deg, HA_isha_deg = hitung_h_dan_HA(lat, decl_deg, 'isya', angle_deg=isha_ang) if isha_ang != 0.0 else ( - (1.5), None ) 
    h_asr_deg, HA_asr_deg = hitung_h_dan_HA(lat, decl_deg, 'ashar', asr_factor=asr_f)

    def ha_to_hours(ha_deg): return ha_deg / 15.0

    dhuhr_local = transit_local_h 
    fajr_local = (transit_local_h - ha_to_hours(HA_fajr_deg)) % 24.0
    terbit_local = (transit_local_h - ha_to_hours(HA_mag_deg)) % 24.0
    asr_local = (transit_local_h + ha_to_hours(HA_asr_deg)) % 24.0
    maghrib_local = (transit_local_h + ha_to_hours(HA_mag_deg)) % 24.0

    if isha_ang == 0.0:
        isha_local = (maghrib_local + 1.5) % 24.0
    else:
        isha_local = (transit_local_h + ha_to_hours(HA_isha_deg)) % 24.0

    """
    def fmt_hm(h):
        hh = int(math.floor(h)) % 24
        mm = int(round((h - math.floor(h)) * 60))
        if mm == 60:
            mm = 0
            hh = (hh + 1) % 24
        return f"{hh:02d}:{mm:02d}"
    """    
    def fmt_hm(h):
        # Pastikan dalam rentang 0-24
        h = h % 24  

        # Ambil jam
        hh = int(math.floor(h))

        # Ambil menit
        minutes_full = (h - hh) * 60
        mm = int(math.floor(minutes_full))

        # Ambil detik
        ss = int(round((minutes_full - mm) * 60))

        # Koreksi jika detik = 60
        if ss == 60:
            ss = 0
            mm += 1

        # Koreksi jika menit = 60
        if mm == 60:
            mm = 0
            hh = (hh + 1) % 24

        return f"{hh:02d}:{mm:02d}:{ss:02d}"

    times = {
        "Shubuh": fmt_hm(fajr_local),
        "Terbit": fmt_hm(terbit_local),
        "Dzuhur": fmt_hm(dhuhr_local),
        "Ashar": fmt_hm(asr_local),
        "Maghrib": fmt_hm(maghrib_local),
        "Isya'": fmt_hm(isha_local)
    }

    meta = {
        "JD0_UT": JD0_for_day,
        "JD_local": JD_local,
        "T_rad": T,
        "declination_deg": decl_deg,
        "equation_of_time_min": ET_min,
        "transit_local_h": transit_local_h,
        "h_mag_deg": h_mag_deg,
        "HA_mag_deg": HA_mag_deg,
        "h_asr_deg": h_asr_deg,
        "HA_asr_deg": HA_asr_deg,
    }

    return {"times": times, "meta": meta}

###############################################################
@app.route("/")
def index():
    return render_template("index.html")

# Masehi -> Hijriah
@app.route("/masehi-ke-hijriah", methods=["GET", "POST"])
#@app.route("/api/masehi-ke-hijriah", methods=["GET", "POST"])
def page_masehi_ke_hijriah():
    hasil = None
    if request.method == "POST":
        tanggal = request.form.get("tanggal")
        if tanggal:
            Y, M, D = map(int, tanggal.split("-"))
            d, m, y = masehi_ke_hijriah(Y, M, D)
            hasil = f"{d} {bulan_hijriah_nama[m-1]} {y} H"
    return render_template("masehi_ke_hijriah.html", hasil=hasil)

# Hijriah -> Masehi
@app.route("/hijriah-ke-masehi", methods=["GET", "POST"])
#@app.route("/api/hijriah-ke-masehi", methods=["GET", "POST"])
def page_hijriah_ke_masehi():
    hasil = None
    if request.method == "POST":
        d = int(request.form.get("hari"))
        m = int(request.form.get("bulan"))
        y = int(request.form.get("tahun"))
        Y, M, D = hijriah_ke_masehi(d, m, y)
        hasil = f"{int(D)} {bulan_masehi_nama[M-1]} {Y} M"
    return render_template("hijriah_ke_masehi.html", hasil=hasil, bulan_hijriah_nama=bulan_hijriah_nama)

# Masehi -> JD
@app.route("/masehi-ke-jd", methods=["GET", "POST"])
#@app.route("/api/masehi-ke-jd", methods=["GET", "POST"])
def page_masehi_ke_jd():
    hasil = None
    if request.method == "POST":
        tanggal = request.form.get("tanggal")
        if tanggal:
            Y, M, D = map(int, tanggal.split("-"))
            hasil = gjd(Y, M, D)
    return render_template("masehi_ke_jd.html", hasil=hasil)

# JD -> Masehi
@app.route("/jd-ke-masehi", methods=["GET", "POST"])
#@app.route("/api/jd-ke-masehi", methods=["GET", "POST"])
def page_jd_ke_masehi():
    hasil = None
    if request.method == "POST":
        jd = float(request.form.get("jd"))
        Y, M, D = jdg(jd)
        hasil = f"{int(D)} {bulan_masehi_nama[M-1]} {Y} M"
    return render_template("jd_ke_masehi.html", hasil=hasil)

# Hijriah -> JD
@app.route("/hijriah-ke-jd", methods=["GET", "POST"])
#@app.route("/api/hijriah-ke-jd", methods=["GET", "POST"])
def page_hijriah_ke_jd():
    hasil = None
    if request.method == "POST":
        d = int(request.form.get("hari"))
        m = int(request.form.get("bulan"))
        y = int(request.form.get("tahun"))
        hasil = hjd(d, m, y)
    return render_template("hijriah_ke_jd.html", hasil=hasil, bulan_hijriah_nama=bulan_hijriah_nama)

# JD -> Hijriah
@app.route("/jd-ke-hijriah", methods=["GET", "POST"])
#@app.route("/api/jd-ke-hijriah", methods=["GET", "POST"])
def page_jd_ke_hijriah():
    hasil = None
    if request.method == "POST":
        jd = float(request.form.get("jd"))
        d, m, y = jdh(jd)
        hasil = f"{d} {bulan_hijriah_nama[m-1]} {y} H"
    return render_template("jd_ke_hijriah.html", hasil=hasil)

# Jadual Sholat
@app.route("/sholat")
def page_sholat():
    return render_template("sholat.html")

@app.route("/sholatbulanan")
def page_sholatbulanan():
    return render_template("bulanan.html",  current_year=datetime.now().year)

@app.route("/api/sholat", methods=["POST"])
def api_sholat():
    data = request.get_json() or {}
    date = data.get("date")
    lat = float(data.get("lat", 0.0))
    lon = float(data.get("lon", 0.0))
    tz_off = int(data.get("tz_offset_minutes", 0))
    elevation = float(data.get("elevation_m", 0.0))

    criteria = data.get("criteria", "indonesia")
    cfg = KRITERIA_SHOLAT.get(criteria, KRITERIA_SHOLAT["indonesia"])

    # allow overrides from request (if empty string or None -> use cfg)
    fajr_angle = data.get("fajr_angle")
    fajr_angle = float(fajr_angle) if (fajr_angle is not None and str(fajr_angle) != "") else cfg["fajr_angle"]
    isha_angle = data.get("isha_angle")
    isha_angle = float(isha_angle) if (isha_angle is not None and str(isha_angle) != "") else cfg["isha_angle"]
    asr_factor = data.get("asr_factor")
    asr_factor = float(asr_factor) if (asr_factor is not None and str(asr_factor) != "") else cfg["asr_factor"]

    if not date:
        return jsonify({"error": "missing date"}), 400

    try:
        out = compute_prayer_times_for_date(date, lat, lon, tz_off,
                                            criteria_cfg=cfg,
                                            elevation_m=elevation,
                                            fajr_angle=fajr_angle,
                                            isha_angle=isha_angle,
                                            asr_factor=asr_factor)
        out["criteria_used"] = cfg["label"]
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    return jsonify(out)

###################################################
# =============================
#          API JSON
# =============================

@app.route("/api/masehi-ke-hijriah", methods=["POST"])
def api_masehi_ke_hijriah():
    data = request.form or request.json or {}
    tanggal = data.get("tanggal")

    if not tanggal:
        return jsonify({"error": "tanggal diperlukan (YYYY-MM-DD)"}), 400

    try:
        Y, M, D = map(int, tanggal.split("-"))
        d, m, y = masehi_ke_hijriah(Y, M, D)
        return jsonify({
            "input_masehi": tanggal,
            "hijriah_str": f"{d} {bulan_hijriah_nama[m-1]} {y} H",
            "d": d, "m": m, "y": y
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/hijriah-ke-masehi", methods=["POST"])
def api_hijriah_ke_masehi():
    data = request.form or request.json or {}
    d = data.get("hari")
    m = data.get("bulan")
    y = data.get("tahun")

    if not (d and m and y):
        return jsonify({"error": "hari, bulan, tahun diperlukan"}), 400

    try:
        d = int(d); m = int(m); y = int(y)
        Y, M, D = hijriah_ke_masehi(d, m, y)
        return jsonify({
            "input_hijriah": f"{d}-{m}-{y}",
            "masehi_str": f"{int(D)} {bulan_masehi_nama[M-1]} {Y} M",
            "Y": Y, "M": M, "D": int(D)
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/masehi-ke-jd", methods=["POST"])
def api_masehi_ke_jd():
    data = request.form or request.json or {}
    tanggal = data.get("tanggal")

    if not tanggal:
        return jsonify({"error": "tanggal diperlukan (YYYY-MM-DD)"}), 400

    try:
        Y, M, D = map(int, tanggal.split("-"))
        jd = gjd(Y, M, D)
        return jsonify({
            "input_masehi": tanggal,
            "jd": jd
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/jd-ke-masehi", methods=["POST"])
def api_jd_ke_masehi():
    data = request.form or request.json or {}
    jd = data.get("jd")

    if jd is None:
        return jsonify({"error": "jd diperlukan"}), 400

    try:
        jd = float(jd)
        Y, M, D = jdg(jd)
        return jsonify({
            "input_jd": jd,
            "masehi_str": f"{int(D)} {bulan_masehi_nama[M-1]} {Y} M",
            "Y": Y, "M": M, "D": int(D)
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/hijriah-ke-jd", methods=["POST"])
def api_hijriah_ke_jd():
    data = request.form or request.json or {}
    d = data.get("hari")
    m = data.get("bulan")
    y = data.get("tahun")

    if not (d and m and y):
        return jsonify({"error": "hari, bulan, tahun diperlukan"}), 400

    try:
        d = int(d); m = int(m); y = int(y)
        jd = hjd(d, m, y)
        return jsonify({
            "input_hijriah": f"{d}-{m}-{y}",
            "jd": jd
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/jd-ke-hijriah", methods=["POST"])
def api_jd_ke_hijriah():
    data = request.form or request.json or {}
    jd = data.get("jd")

    if jd is None:
        return jsonify({"error": "jd diperlukan"}), 400

    try:
        jd = float(jd)
        d, m, y = jdh(jd)
        return jsonify({
            "input_jd": jd,
            "hijriah_str": f"{d} {bulan_hijriah_nama[m-1]} {y} H",
            "d": d, "m": m, "y": y
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(debug=True)

