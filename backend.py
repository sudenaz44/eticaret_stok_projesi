import sqlite3
from datetime import datetime
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import requests

app = FastAPI(title="Mağaza Stok ve Yönetim API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class UrunEkleModel(BaseModel):
    ad: str
    sku: str
    fiyat_tl: float
    stok: int


class MusteriEkleModel(BaseModel):
    ad_soyad: str
    telefon: str = ""


class SiparisOlusturModel(BaseModel):
    musteri_id: int
    urun_id: int
    adet: int
    odeme_durumu: str = "ODENDI"  # ODENDI veya BORC


class TahsilatModel(BaseModel):
    musteri_id: int
    tutar_tl: float


class KargoGuncelleModel(BaseModel):
    kargo_durumu: str  # HAZIRLANIYOR, KARGODA, TESLIM_EDILDI


def db_hazirla():
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()

    imlec.execute("""
    CREATE TABLE IF NOT EXISTS urunler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ad TEXT NOT NULL,
        sku TEXT UNIQUE NOT NULL,
        fiyat_tl REAL NOT NULL,
        stok INTEGER NOT NULL
    )
    """)

    imlec.execute("""
    CREATE TABLE IF NOT EXISTS musteriler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ad_soyad TEXT NOT NULL,
        telefon TEXT,
        bakiye_borc_tl REAL NOT NULL DEFAULT 0.0
    )
    """)

    imlec.execute("""
    CREATE TABLE IF NOT EXISTS siparisler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tarih_saat TEXT NOT NULL,
        musteri_id INTEGER NOT NULL,
        urun_id INTEGER NOT NULL,
        adet INTEGER NOT NULL,
        birim_fiyat_tl REAL NOT NULL,
        toplam_tl REAL NOT NULL,
        odeme_durumu TEXT NOT NULL,
        kargo_durumu TEXT NOT NULL DEFAULT 'HAZIRLANIYOR'
    )
    """)

    baglanti.commit()
    baglanti.close()


db_hazirla()


def kurlari_al():
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=5).json()
        usd = float(r["rates"]["TRY"])
        eur = usd / float(r["rates"]["EUR"])
        cad = usd / float(r["rates"]["CAD"])
        return {"USD": round(usd, 2), "EUR": round(eur, 2), "CAD": round(cad, 2)}
    except Exception:
        return {"USD": 50.97, "EUR": 55.16, "CAD": 35.73}


@app.get("/")
def durum():
    return {"mesaj": "Proje 2 Stok ve Siparis API calisiyor"}


@app.get("/kurlar")
def kurlar():
    return kurlari_al()


@app.get("/urunler")
def urunleri_listele():
    kurlar_tl = kurlari_al()
    baglanti = sqlite3.connect("magaza.db")
    baglanti.row_factory = sqlite3.Row
    imlec = baglanti.cursor()
    imlec.execute("SELECT * FROM urunler ORDER BY id DESC")
    veriler = []
    for row in imlec.fetchall():
        d = dict(row)
        d["fiyat_usd"] = round(d["fiyat_tl"] / kurlar_tl["USD"], 2)
        d["fiyat_eur"] = round(d["fiyat_tl"] / kurlar_tl["EUR"], 2)
        d["fiyat_cad"] = round(d["fiyat_tl"] / kurlar_tl["CAD"], 2)
        veriler.append(d)
    baglanti.close()
    return {"urunler": veriler, "kurlar": kurlar_tl}


@app.post("/urunler")
def urun_ekle(urun: UrunEkleModel):
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()
    try:
        imlec.execute(
            "INSERT INTO urunler (ad, sku, fiyat_tl, stok) VALUES (?, ?, ?, ?)",
            (urun.ad.strip(), urun.sku.strip().upper(), urun.fiyat_tl, urun.stok),
        )
        baglanti.commit()
        yeni_id = imlec.lastrowid
        baglanti.close()
        return {"ok": True, "id": yeni_id}
    except sqlite3.IntegrityError:
        baglanti.close()
        return {"ok": False, "mesaj": "Bu SKU kodu zaten kayitli."}


@app.delete("/urunler/{urun_id}")
def urun_sil(urun_id: int):
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()
    imlec.execute("DELETE FROM urunler WHERE id = ?", (urun_id,))
    baglanti.commit()
    baglanti.close()
    return {"ok": True}


@app.get("/musteriler")
def musterileri_listele():
    baglanti = sqlite3.connect("magaza.db")
    baglanti.row_factory = sqlite3.Row
    imlec = baglanti.cursor()
    imlec.execute("SELECT * FROM musteriler ORDER BY id DESC")
    veriler = [dict(row) for row in imlec.fetchall()]
    baglanti.close()
    return {"musteriler": veriler}


@app.post("/musteriler")
def musteri_ekle(m: MusteriEkleModel):
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()
    imlec.execute(
        "INSERT INTO musteriler (ad_soyad, telefon, bakiye_borc_tl) VALUES (?, ?, 0.0)",
        (m.ad_soyad.strip(), m.telefon.strip()),
    )
    baglanti.commit()
    yeni_id = imlec.lastrowid
    baglanti.close()
    return {"ok": True, "id": yeni_id}


@app.post("/musteriler/tahsilat")
def tahsilat_al(t: TahsilatModel):
    if t.tutar_tl <= 0:
        return {"ok": False, "mesaj": "Tutar 0'dan buyuk olmali."}
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()
    imlec.execute("SELECT bakiye_borc_tl FROM musteriler WHERE id = ?", (t.musteri_id,))
    row = imlec.fetchone()
    if not row:
        baglanti.close()
        return {"ok": False, "mesaj": "Musteri bulunamadi."}
    yeni_borc = max(0.0, round(row[0] - t.tutar_tl, 2))
    imlec.execute("UPDATE musteriler SET bakiye_borc_tl = ? WHERE id = ?", (yeni_borc, t.musteri_id))
    baglanti.commit()
    baglanti.close()
    return {"ok": True, "yeni_borc_tl": yeni_borc}


@app.get("/siparisler")
def siparisleri_listele():
    baglanti = sqlite3.connect("magaza.db")
    baglanti.row_factory = sqlite3.Row
    imlec = baglanti.cursor()
    imlec.execute("""
        SELECT s.*, m.ad_soyad AS musteri_adi, u.ad AS urun_adi
        FROM siparisler s
        LEFT JOIN musteriler m ON s.musteri_id = m.id
        LEFT JOIN urunler u ON s.urun_id = u.id
        ORDER BY s.id DESC
    """)
    veriler = [dict(row) for row in imlec.fetchall()]
    baglanti.close()
    return {"siparisler": veriler}


@app.get("/siparisler/{siparis_id}/kargo")
def kargo_sorgula(siparis_id: int):
    baglanti = sqlite3.connect("magaza.db")
    baglanti.row_factory = sqlite3.Row
    imlec = baglanti.cursor()
    imlec.execute("SELECT id, kargo_durumu, odeme_durumu, toplam_tl FROM siparisler WHERE id = ?", (siparis_id,))
    row = imlec.fetchone()
    baglanti.close()
    if not row:
        return {"ok": False, "mesaj": "Siparis bulunamadi."}
    return {"ok": True, "siparis": dict(row)}


@app.post("/siparisler")
def siparis_olustur(s: SiparisOlusturModel):
    if s.adet <= 0:
        return {"ok": False, "mesaj": "Adet 0'dan buyuk olmali."}

    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()

    imlec.execute("SELECT fiyat_tl, stok FROM urunler WHERE id = ?", (s.urun_id,))
    urun = imlec.fetchone()
    if not urun:
        baglanti.close()
        return {"ok": False, "mesaj": "Urun bulunamadi."}

    birim_fiyat, mevcut_stok = urun[0], urun[1]
    if mevcut_stok < s.adet:
        baglanti.close()
        return {"ok": False, "mesaj": f"Yetersiz stok! Mevcut stok: {mevcut_stok}"}

    imlec.execute("SELECT bakiye_borc_tl FROM musteriler WHERE id = ?", (s.musteri_id,))
    musteri = imlec.fetchone()
    if not musteri:
        baglanti.close()
        return {"ok": False, "mesaj": "Musteri bulunamadi."}

    toplam_tl = round(birim_fiyat * s.adet, 2)
    yeni_stok = mevcut_stok - s.adet
    simdi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    durum_temiz = s.odeme_durumu.strip().upper()

    imlec.execute("UPDATE urunler SET stok = ? WHERE id = ?", (yeni_stok, s.urun_id))

    if durum_temiz == "BORC":
        yeni_borc = round(musteri[0] + toplam_tl, 2)
        imlec.execute("UPDATE musteriler SET bakiye_borc_tl = ? WHERE id = ?", (yeni_borc, s.musteri_id))

    imlec.execute("""
        INSERT INTO siparisler (
            tarih_saat, musteri_id, urun_id, adet, birim_fiyat_tl, toplam_tl, odeme_durumu, kargo_durumu
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'HAZIRLANIYOR')
    """, (simdi, s.musteri_id, s.urun_id, s.adet, birim_fiyat, toplam_tl, durum_temiz))

    baglanti.commit()
    yeni_id = imlec.lastrowid
    baglanti.close()
    return {"ok": True, "id": yeni_id, "toplam_tl": toplam_tl, "kalan_stok": yeni_stok}


@app.patch("/siparisler/{siparis_id}/kargo")
def kargo_guncelle(siparis_id: int, g: KargoGuncelleModel):
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()
    imlec.execute(
        "UPDATE siparisler SET kargo_durumu = ? WHERE id = ?",
        (g.kargo_durumu.strip().upper(), siparis_id),
    )
    baglanti.commit()
    baglanti.close()
    return {"ok": True}


@app.get("/rapor/satis")
def satis_raporu():
    baglanti = sqlite3.connect("magaza.db")
    imlec = baglanti.cursor()
    imlec.execute("SELECT COUNT(*), COALESCE(SUM(toplam_tl), 0) FROM siparisler")
    adet_siparis, toplam_ciro = imlec.fetchone()
    imlec.execute("SELECT COALESCE(SUM(bakiye_borc_tl), 0) FROM musteriler")
    toplam_alacak = imlec.fetchone()[0]
    baglanti.close()
    return {
        "toplam_siparis": adet_siparis,
        "toplam_ciro_tl": round(float(toplam_ciro), 2),
        "toplam_musteri_borcu_tl": round(float(toplam_alacak), 2),
    }