import atexit
import csv
import io
import json
import os
import re
import socket
import subprocess
import threading
import time
import webbrowser
from datetime import datetime
import qrcode
import qrcode.image.svg
from flask import Flask, jsonify, request, send_from_directory, Response
from werkzeug.utils import secure_filename

DB_LOCK = threading.Lock()
ONLINE_URL = ""
TUNNEL_PROC = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
UPLOADS_DIR = os.path.join(DATA_DIR, "uploads")
STATIC_DIR = os.path.join(BASE_DIR, "static")
DB_FILE = os.path.join(DATA_DIR, "veritabani.json")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)
os.makedirs(STATIC_DIR, exist_ok=True)

app = Flask(__name__, static_folder="static")

BOLGELER = [
    "Boyun ve Ense",
    "Omuzlar",
    "Üst Sırt",
    "Bel (Alt Sırt)",
    "Kalça / Oturma Kemikleri",
    "Uyluk ve Diz Arkası",
]

DEFAULT_DATA = {
    "adminPassword": "1234",
    "modeller": [{"name": "Örnek Sandalye - Model A", "image": ""}],
    "modelNotlari": {},
    "sorular": [
        {"id": "S1", "metin": "Oturma minderinin sertlik/yumuşaklık dengesi vücut ağırlığımı rahatça taşıyor.", "mudahale": "Oturum Süngeri: Sünger dansitesi (DNS) ve kalınlığı artırılmalı.", "zorunlu": True, "aktif": True},
        {"id": "S2", "metin": "Sırtımı yasladığımda, oturum yüzeyinin ön kenarı diz arkama baskı yapmadan yeterli boşluk bırakıyor.", "mudahale": "Oturum Derinliği: Oturum tablası 2-4 cm kısaltılmalı veya derinlik ayarı eklenmeli.", "zorunlu": True, "aktif": True},
        {"id": "S3", "metin": "Oturum alanı kalça ve basen bölgem için yeterli genişlik sunuyor.", "mudahale": "Oturum Genişliği: Oturum kalıbı genişletilmeli veya kolçaklar dışa açılmalı.", "zorunlu": True, "aktif": True},
        {"id": "S4", "metin": "Oturumun ön kenar eğimi bacaklarımda baskı veya kesilme hissi yaratmıyor.", "mudahale": "Ön Kenar Formu: Şelale kenar radüsü yumuşatılmalı, ön iskelet aşağı çekilmeli.", "zorunlu": True, "aktif": True},
        {"id": "S5", "metin": "Kaplama malzemesi (kumaş/deri/file) ilk temasta cilde hoş geliyor ve kayma/yapışma hissi oluşturmuyor.", "mudahale": "Döşeme Malzemesi: Daha nefes alan, sürtünmesi dengeli kumaş/fileye geçilmeli.", "zorunlu": True, "aktif": True},
        {"id": "S6", "metin": "Sırtlığın bel kavisimle teması bel boşluğumu boşluk bırakmadan destekliyor.", "mudahale": "Bel (Lomber) Desteği: Bel çıkıntısı yüksekliği (15-22 cm) ve derinliği revize edilmeli.", "zorunlu": True, "aktif": True},
        {"id": "S7", "metin": "Sırtlık yapısı gövdemi güvenli şekilde kavrıyor.", "mudahale": "Sırtlık Formu: Sırtlık yan kavrama eğimi artırılmalı.", "zorunlu": True, "aktif": True},
        {"id": "S8", "metin": "Sırtlığın üst bitiş noktası kürek kemiklerime baskı yapmıyor ve omuz hareketlerimi kısıtlamıyor.", "mudahale": "Sırtlık Üst Formu: Üst kısım daraltılmalı veya sırt yüksekliği ayarlanmalı.", "zorunlu": True, "aktif": True},
        {"id": "S9", "metin": "Kolçaklar, omuzlarımı yukarı kaldırmadan ön kolumu rahatça dinlendirmemi sağlıyor.", "mudahale": "Kolçak Yüksekliği: Oturumdan 20-23 cm bandına çekilmeli veya kademe artırılmalı.", "zorunlu": False, "aktif": True},
        {"id": "S10", "metin": "Baş/boyun desteği başımı geriye veya öne itmeden boynumu rahatlatıyor.", "mudahale": "Başlık Açısı: Başlık açısı ve yüksekliği nötr boyun pozisyonuna göre ayarlanmalı.", "zorunlu": False, "aktif": True},
        {"id": "S11", "metin": "Oturduğumda ayaklarım zemine tam ve dengeli basıyor.", "mudahale": "Oturum Yüksekliği: Sabitse ayak boyu 1-2 cm düşürülmeli; koltuksa kısa amortisör kullanılmalı.", "zorunlu": True, "aktif": True},
        {"id": "S12", "metin": "Sandalyeyi masadan kolayca çekip tekrar yerine itebiliyorum.", "mudahale": "Manevra / Ağırlık: İskelet hafifletilmeli, teflon/keçe pabuç veya PU sessiz tekerlek takılmalı.", "zorunlu": True, "aktif": True},
        {"id": "S13", "metin": "Otururken hafifçe pozisyon değiştirmek (öne eğilmek / geriye yaslanmak) için ekstra çaba harcamıyorum.", "mudahale": "Mekanizma: Sırt esneme tansiyonu ve hareket akıcılığı iyileştirilmeli.", "zorunlu": True, "aktif": True},
        {"id": "S14", "metin": "Sandalye ağırlığım altında esneme, gıcırdama veya dengesizlik hissi vermiyor.", "mudahale": "Yapısal Sağlamlık (KRİTİK): Kaynak/bağlantı noktaları ve iskelet rijitliği güçlendirilmeli.", "zorunlu": True, "aktif": True},
    ],
    "yanitlar": [],
}


def normalize_db(data):
    """Eski string model listesini yeni {name, image} formatina cevirir."""
    normalized = []
    for m in data.get("modeller", []):
        if isinstance(m, str):
            normalized.append({"name": m, "image": ""})
        elif isinstance(m, dict) and m.get("name"):
            normalized.append({"name": m["name"], "image": m.get("image", "")})
    data["modeller"] = normalized
    if not data.get("adminPassword"):
        data["adminPassword"] = "1234"
    if not isinstance(data.get("modelNotlari"), dict):
        data["modelNotlari"] = {}
    return data


def public_db(data):
    return {
        "modeller": data["modeller"],
        "sorular": data["sorular"],
        "yanitlar": data["yanitlar"],
        "modelNotlari": data.get("modelNotlari", {}),
    }


def load_db():
    with DB_LOCK:
        if not os.path.exists(DB_FILE):
            with open(DB_FILE, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_DATA, f, ensure_ascii=False, indent=2)
            return json.loads(json.dumps(DEFAULT_DATA))
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return normalize_db(json.load(f))


def save_db(data):
    with DB_LOCK:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def save_uploaded_image(file_storage):
    if not file_storage or not file_storage.filename:
        return ""
    ext = os.path.splitext(secure_filename(file_storage.filename))[1].lower()
    if ext not in [".png", ".jpg", ".jpeg", ".webp", ".gif"]:
        ext = ".jpg"
    fname = f"chair_{int(time.time() * 1000)}{ext}"
    file_storage.save(os.path.join(UPLOADS_DIR, fname))
    return fname


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOADS_DIR, filename)


@app.route("/api/data", methods=["GET"])
def api_get_data():
    return jsonify(public_db(load_db()))


@app.route("/api/auth/verify", methods=["POST"])
def api_verify_password():
    body = request.get_json(force=True)
    pwd = (body.get("password") or "").strip()
    db = load_db()
    if pwd == str(db.get("adminPassword", "1234")):
        return jsonify({"ok": True})
    return jsonify({"error": "Hatalı şifre!"}), 401


@app.route("/api/auth/change-password", methods=["POST"])
def api_change_password():
    body = request.get_json(force=True)
    old_pwd = (body.get("oldPassword") or "").strip()
    new_pwd = (body.get("newPassword") or "").strip()
    if not new_pwd or len(new_pwd) < 3:
        return jsonify({"error": "Yeni şifre en az 3 karakter olmalıdır."}), 400
    db = load_db()
    if old_pwd != str(db.get("adminPassword", "1234")):
        return jsonify({"error": "Mevcut şifre hatalı."}), 401
    db["adminPassword"] = new_pwd
    save_db(db)
    return jsonify({"ok": True})


@app.route("/api/models", methods=["POST"])
def api_add_model():
    name = (request.form.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Model adı boş olamaz."}), 400
    db = load_db()
    if any(m["name"].lower() == name.lower() for m in db["modeller"]):
        return jsonify({"error": "Bu model zaten kayıtlı."}), 400
    img_name = save_uploaded_image(request.files.get("image"))
    db["modeller"].append({"name": name, "image": img_name})
    save_db(db)
    return jsonify(db)


@app.route("/api/models/<int:idx>/image", methods=["POST"])
def api_update_model_image(idx):
    db = load_db()
    if not (0 <= idx < len(db["modeller"])):
        return jsonify({"error": "Model bulunamadı."}), 404
    img_name = save_uploaded_image(request.files.get("image"))
    if not img_name:
        return jsonify({"error": "Lütfen geçerli bir fotoğraf seçin."}), 400
    db["modeller"][idx]["image"] = img_name
    save_db(db)
    return jsonify(db)


@app.route("/api/models/<int:idx>", methods=["DELETE"])
def api_delete_model(idx):
    db = load_db()
    if 0 <= idx < len(db["modeller"]):
        db["modeller"].pop(idx)
        save_db(db)
    return jsonify(db)


@app.route("/api/questions", methods=["POST"])
def api_add_question():
    body = request.get_json(force=True)
    metin = (body.get("metin") or "").strip()
    mudahale = (body.get("mudahale") or "").strip() or "İlgili tasarım/ergonomi detayı gözden geçirilmeli."
    zorunlu = bool(body.get("zorunlu", True))
    if not metin:
        return jsonify({"error": "Soru metni boş olamaz."}), 400
    db = load_db()
    nums = [int(s["id"][1:]) for s in db["sorular"] if s["id"].startswith("S") and s["id"][1:].isdigit()]
    next_id = f"S{(max(nums) + 1) if nums else 1}"
    db["sorular"].append({
        "id": next_id,
        "metin": metin,
        "mudahale": mudahale,
        "zorunlu": zorunlu,
        "aktif": True,
    })
    save_db(db)
    return jsonify(db)


@app.route("/api/questions/<qid>/toggle", methods=["POST"])
def api_toggle_question(qid):
    db = load_db()
    for s in db["sorular"]:
        if s["id"] == qid:
            s["aktif"] = not s["aktif"]
            break
    save_db(db)
    return jsonify(db)


@app.route("/api/questions/<qid>", methods=["PUT"])
def api_update_question(qid):
    body = request.get_json(force=True)
    metin = (body.get("metin") or "").strip()
    mudahale = (body.get("mudahale") or "").strip() or "İlgili tasarım/ergonomi detayı gözden geçirilmeli."
    zorunlu = bool(body.get("zorunlu", True))
    if not metin:
        return jsonify({"error": "Soru metni boş olamaz."}), 400
    db = load_db()
    for s in db["sorular"]:
        if s["id"] == qid:
            s["metin"] = metin
            s["mudahale"] = mudahale
            s["zorunlu"] = zorunlu
            break
    save_db(db)
    return jsonify(public_db(db))


@app.route("/api/questions/<qid>", methods=["DELETE"])
def api_delete_question(qid):
    db = load_db()
    db["sorular"] = [s for s in db["sorular"] if s["id"] != qid]
    save_db(db)
    return jsonify(db)


@app.route("/api/responses", methods=["POST"])
def api_add_response():
    body = request.get_json(force=True)
    db = load_db()
    kayit = {
        "id": int(datetime.now().timestamp() * 1000),
        "tarih": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "model": body.get("model"),
        "cinsiyet": body.get("cinsiyet"),
        "egitim": body.get("egitim") or "",
        "yas": int(body.get("yas", 0)),
        "boy": int(body.get("boy", 0)),
        "kilo": int(body.get("kilo", 0)),
        "sure": body.get("sure"),
        "hassasiyet": body.get("hassasiyet"),
        "genelPuan": int(body.get("genelPuan", 0)),
        "rahatlama": int(body.get("rahatlama", 0)),
        "yorum": (body.get("yorum") or "").strip(),
        "likert": body.get("likert") or {},
        "baski": body.get("baski") or {},
    }
    db["yanitlar"].append(kayit)
    save_db(db)
    return jsonify({"ok": True, "data": db})


@app.route("/api/responses/<int:rid>", methods=["DELETE"])
def api_delete_response(rid):
    db = load_db()
    db["yanitlar"] = [y for y in db["yanitlar"] if y["id"] != rid]
    save_db(db)
    return jsonify(db)


@app.route("/api/model-notes", methods=["POST"])
def api_save_model_note():
    body = request.get_json(force=True)
    model = (body.get("model") or "").strip()
    key = (body.get("key") or "").strip()
    note = (body.get("note") or "").strip()
    if not model or not key:
        return jsonify({"error": "Model ve anahtar gerekli."}), 400
    db = load_db()
    db.setdefault("modelNotlari", {}).setdefault(model, {})[key] = note
    save_db(db)
    return jsonify(public_db(db))


@app.route("/api/export/csv", methods=["GET"])
def api_export_csv():
    db = load_db()
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    q_ids = [s["id"] for s in db["sorular"]]
    writer.writerow(["Tarih", "Model", "Cinsiyet", "EgitimDurumu", "Yas", "Boy", "Kilo", "OturmaSuresi", "Hassasiyet", "GenelPuan", "Rahatlama", "Yorum"] + q_ids + BOLGELER)
    for r in db["yanitlar"]:
        row = [
            r["tarih"], r["model"], r["cinsiyet"], r.get("egitim", ""), r["yas"], r["boy"], r["kilo"],
            r["sure"], r["hassasiyet"], r["genelPuan"], r["rahatlama"], r.get("yorum", "")
        ]
        row += [r.get("likert", {}).get(qid, "") for qid in q_ids]
        row += [r.get("baski", {}).get(b, "") for b in BOLGELER]
        writer.writerow(row)
    csv_bytes = ("\ufeff" + out.getvalue()).encode("utf-8")
    return Response(
        csv_bytes,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=Sandalye_Konfor_Yanitlari.csv"},
    )


def start_cloudflared_tunnel(port=5055):
    global ONLINE_URL, TUNNEL_PROC
    cf_path = os.path.join(BASE_DIR, "cloudflared.exe")
    if not os.path.exists(cf_path):
        return
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        TUNNEL_PROC = subprocess.Popen(
            [cf_path, "tunnel", "--url", f"http://127.0.0.1:{port}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=flags,
        )
        atexit.register(lambda: TUNNEL_PROC.terminate() if TUNNEL_PROC else None)

        def _read_output():
            global ONLINE_URL
            for line in TUNNEL_PROC.stdout:
                if not ONLINE_URL:
                    m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
                    if m:
                        ONLINE_URL = m.group(0)

        threading.Thread(target=_read_output, daemon=True).start()
    except Exception:
        pass


@app.route("/api/qr", methods=["GET"])
def api_qr():
    data = request.args.get("data", "").strip()
    if not data:
        port = int(os.environ.get("PORT", 5055))
        data = f"http://{get_local_ip()}:{port}/?mod=anket"
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(buf.getvalue(), mimetype="image/svg+xml")


@app.route("/api/network-info", methods=["GET"])
def api_network_info():
    port = 5055
    hostname = socket.gethostname()
    ip = get_local_ip()
    return jsonify({
        "hostnameUrl": f"http://{hostname}:{port}",
        "ipUrl": f"http://{ip}:{port}",
        "onlineUrl": f"{ONLINE_URL}/?mod=anket" if ONLINE_URL else "",
        "onlineAdminUrl": ONLINE_URL,
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    if "PORT" not in os.environ:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
