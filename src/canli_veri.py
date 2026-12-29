"""
Türkiye ikinci el araç platformlarından (Araba.com / Carvak ve Otomerkezi.net)
ve açık döviz kuru servisinden gerçek zamanlı veri çeken senkronizasyon motoru.
Yalnızca herkese açık standart HTTP 200 sayfalarını okur.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import re
import urllib.request

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Çok kelimeli veya büyük/küçük harf farklılığı olan markaların standart isim eşlemesi
MARKA_STANDART = {
    "bmw": "BMW",
    "vw": "Volkswagen",
    "volkswagen": "Volkswagen",
    "mercedes benz": "Mercedes-Benz",
    "mercedes-benz": "Mercedes-Benz",
    "mercedes": "Mercedes-Benz",
    "fiat": "Fiat",
    "renault": "Renault",
    "hyundai": "Hyundai",
    "ford": "Ford",
    "toyota": "Toyota",
    "honda": "Honda",
    "peugeot": "Peugeot",
    "opel": "Opel",
    "citroen": "Citroen",
    "skoda": "Skoda",
    "seat": "Seat",
    "audi": "Audi",
    "kia": "Kia",
    "nissan": "Nissan",
    "togg": "Togg",
    "volvo": "Volvo",
    "dacia": "Dacia",
    "chery": "Chery",
    "mg": "MG",
    "mini": "Mini",
    "cupra": "Cupra",
    "jaecoo": "Jaecoo",
    "ds automobiles": "DS Automobiles",
}


def _url_oku(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as yanit:
        return yanit.read().decode("utf-8", errors="ignore")


def _model_temizle(marka: str, ham_model: str) -> str:
    """Farklı sitelerden gelen model adlarını ('320I'->'320i', 'I20'->'i20', 'Passat Variant'->'Passat') standartlaştırır."""
    m = " ".join(ham_model.strip().split())
    if not m:
        return "Standart"
    k = m.lower()

    # Hyundai i-serisi ve BMW i/d harf standardı
    if k in ("i10", "i20", "i30"):
        return k
    if marka == "BMW" and re.fullmatch(r"[1-8][0-9]{2}[id]", k):
        return k

    eslemeler = [
        ("passat", "Passat"),
        ("tiguan", "Tiguan"),
        ("corolla", "Corolla"),
        ("egea", "Egea"),
        ("doblo", "Doblo"),
        ("c3aircross", "C3 Aircross"),
        ("c3 aircross", "C3 Aircross"),
        ("c5aircross", "C5 Aircross"),
        ("c5 aircross", "C5 Aircross"),
        ("tourneo", "Tourneo"),
        ("transit", "Transit"),
        ("cooper", "Cooper"),
    ]
    for aranan, hedef in eslemeler:
        if k.startswith(aranan):
            return hedef

    if k in ("c-hr", "hr-v", "t10x", "500x", "x1", "x2", "x3", "x5", "a3", "a4", "a6", "q2", "q3", "q5", "c3", "c4", "c5"):
        return k.upper()
    return m.title()


def _marka_model_ayir(tam_isim: str) -> tuple[str, str]:
    """'Mercedes Benz C 200' veya 'Volkswagen Passat' metnini (Marka, Model) olarak ayırır."""
    temiz = " ".join(tam_isim.strip().split())
    kucuk = temiz.lower()

    for anahtar in ("mercedes benz", "mercedes-benz", "ds automobiles", "alfa romeo", "range rover", "land rover"):
        if kucuk.startswith(anahtar):
            kalan = temiz[len(anahtar):].strip() or "Seri"
            marka = MARKA_STANDART.get(anahtar, anahtar.title())
            return marka, _model_temizle(marka, kalan)

    parcalar = temiz.split(" ", 1)
    ham_marka = parcalar[0]
    ham_model = parcalar[1].strip() if len(parcalar) > 1 else "Standart"
    marka = MARKA_STANDART.get(ham_marka.lower(), ham_marka.title())
    return marka, _model_temizle(marka, ham_model)


def _vites_normallestir(metin: str) -> str:
    m = metin.lower()
    if "yarı" in m or "yari" in m or "semi" in m:
        return "Yarı Otomatik"
    if "manuel" in m or "manual" in m or "düz" in m:
        return "Manuel"
    return "Otomatik"


def _yakit_normallestir(metin: str) -> str:
    m = metin.lower()
    if "elektrik" in m or "electric" in m:
        return "Elektrikli"
    if "hibrit" in m or "hybrid" in m:
        return "Hibrit"
    if "dizel" in m or "diesel" in m:
        return "Dizel"
    if "lpg" in m:
        return "LPG"
    return "Benzin"


def canli_doviz_kuru_cek() -> dict[str, float]:
    """Açık kur servisinden güncel USD/TRY ve EUR/TRY kurlarını çeker."""
    try:
        icerik = _url_oku("https://open.er-api.com/v6/latest/USD", timeout=6)
        veri = json.loads(icerik)
        oranlar = veri.get("rates", {})
        usd_try = float(oranlar.get("TRY", 0.0))
        usd_eur = float(oranlar.get("EUR", 1.0))
        eur_try = (usd_try / usd_eur) if usd_eur else 0.0
        return {"usd_try": round(usd_try, 2), "eur_try": round(eur_try, 2)}
    except Exception:
        return {"usd_try": 0.0, "eur_try": 0.0}


def _araba_com_sayfa_cek(sayfa: int) -> list[dict]:
    """Araba.com / Carvak üzerindeki tek bir ilan sayfasını ayrıştırır."""
    url = "https://www.araba.com/satilik-araba" if sayfa == 1 else f"https://www.araba.com/satilik-araba?page={sayfa}"
    html = _url_oku(url, timeout=9)
    eslesme = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not eslesme:
        return []

    agac = json.loads(eslesme.group(1))
    araclar = (
        agac.get("props", {})
        .get("pageProps", {})
        .get("data", {})
        .get("vehicles", {})
        .get("vehicles", [])
    )

    guncel_yil = datetime.now().year + 1
    sonuc: list[dict] = []
    for a in araclar:
        try:
            fiyat = float(a.get("price") or 0)
            opsiyonlar = [p.strip() for p in str(a.get("options", "")).split("|")]
            if not (250_000 <= fiyat <= 3_800_000) or len(opsiyonlar) < 4:
                continue

            yil = int(re.sub(r"[^0-9]", "", opsiyonlar[0]))
            vites = _vites_normallestir(opsiyonlar[1])
            yakit = _yakit_normallestir(opsiyonlar[2])
            km_rakam = re.sub(r"[^0-9]", "", opsiyonlar[3])
            km = float(km_rakam) if km_rakam else 0.0

            if not (2010 <= yil <= guncel_yil) or not (0 <= km <= 450_000):
                continue

            marka, model = _marka_model_ayir(str(a.get("name", "")))
            arac_id = str(a.get("vehicleId") or a.get("id"))
            ilan_url = str(a.get("href") or url)
            if ilan_url.startswith("/"):
                ilan_url = "https://www.araba.com" + ilan_url

            sonuc.append(
                {
                    "ilan_kodu": f"araba_{arac_id}",
                    "marka": marka,
                    "model": model,
                    "yil": yil,
                    "km": km,
                    "vites": vites,
                    "yakit": yakit,
                    "hasar_kaydi": 0.0,
                    "fiyat": fiyat,
                    "kaynak": "Canlı: Araba.com",
                    "ilan_url": ilan_url,
                }
            )
        except Exception:
            continue
    return sonuc


def _otomerkezi_sayfa_cek(sayfa: int) -> list[dict]:
    """Otomerkezi.net üzerindeki tek bir ilan sayfasındaki araç JSON bloklarını ayrıştırır."""
    url = "https://www.otomerkezi.net/ikinci-el" if sayfa == 1 else f"https://www.otomerkezi.net/ikinci-el?page={sayfa}"
    html = _url_oku(url, timeout=9).replace('\\"', '"')

    cozucu = json.JSONDecoder()
    arac_anahtari = '"vehicle":{'
    baslangic = 0
    guncel_yil = datetime.now().year + 1
    gorulen: set[str] = set()
    sonuc: list[dict] = []

    while True:
        konum = html.find(arac_anahtari, baslangic)
        if konum == -1:
            break
        json_bas = konum + len('"vehicle":')
        baslangic = json_bas + 1
        try:
            arac, _ = cozucu.raw_decode(html, json_bas)
        except Exception:
            continue

        try:
            arac_id = str(arac.get("id", "")).strip()
            if not arac_id or arac_id in gorulen:
                continue
            gorulen.add(arac_id)

            fiyat = float(arac.get("pricePerDay") or arac.get("price") or 0)
            yil = int(arac.get("year") or 0)
            km = float(arac.get("mileage") or 0)
            if not (250_000 <= fiyat <= 3_800_000) or not (2010 <= yil <= guncel_yil) or not (0 <= km <= 450_000):
                continue

            ham_marka = str(arac.get("brand") or "").strip()
            ham_model = str(arac.get("model") or "").strip()
            if not ham_marka:
                continue

            marka = MARKA_STANDART.get(ham_marka.lower(), ham_marka.title())
            if not ham_model or ham_model.lower() == marka.lower():
                _, model = _marka_model_ayir(str(arac.get("name", "")))
            else:
                model = _model_temizle(marka, ham_model)

            ozellikler = arac.get("specs") or {}
            vites = _vites_normallestir(str(ozellikler.get("transmission", "Otomatik")))
            yakit = _yakit_normallestir(str(ozellikler.get("fuelType", "Benzin")))
            hasar = float(arac.get("tramerAmount") or 0.0)

            sonuc.append(
                {
                    "ilan_kodu": f"otomerkezi_{arac_id}",
                    "marka": marka,
                    "model": model,
                    "yil": yil,
                    "km": km,
                    "vites": vites,
                    "yakit": yakit,
                    "hasar_kaydi": max(0.0, hasar),
                    "fiyat": fiyat,
                    "kaynak": "Canlı: Otomerkezi",
                    "ilan_url": f"https://www.otomerkezi.net/ikinci-el/{ham_marka.lower()}",
                }
            )
        except Exception:
            continue

    return sonuc


def tum_canli_ilanlari_cek(araba_sayfa: int = 14, otomerkezi_sayfa: int = 19, ilerleme_cb=None) -> dict:
    """
    Araba.com (Carvak) ve Otomerkezi.net kaynaklarından paralel iş parçacıklarıyla
    güncel Türkiye araç ilanlarını ve canlı döviz kurlarını çeker.
    """
    if ilerleme_cb:
        ilerleme_cb(0.08, "Canlı döviz kurları (USD/TRY, EUR/TRY) alınıyor...")
    kurlar = canli_doviz_kuru_cek()

    gorevler = []
    for s in range(1, araba_sayfa + 1):
        gorevler.append(("Araba.com", s, _araba_com_sayfa_cek))
    for s in range(1, otomerkezi_sayfa + 1):
        gorevler.append(("Otomerkezi", s, _otomerkezi_sayfa_cek))

    tekil_ilanlar: dict[str, dict] = {}
    kaynak_sayaci = {"Araba.com": 0, "Otomerkezi": 0}
    toplam_gorev = len(gorevler)
    tamamlanan = 0

    with ThreadPoolExecutor(max_workers=6) as havuz:
        gelecekler = {havuz.submit(fn, sayfa): kaynak for kaynak, sayfa, fn in gorevler}
        for gelecek in as_completed(gelecekler):
            kaynak = gelecekler[gelecek]
            tamamlanan += 1
            try:
                liste = gelecek.result()
                for ilan in liste:
                    kod = ilan["ilan_kodu"]
                    if kod not in tekil_ilanlar:
                        tekil_ilanlar[kod] = ilan
                        kaynak_sayaci[kaynak] += 1
            except Exception:
                pass

            if ilerleme_cb:
                oran = 0.10 + (tamamlanan / toplam_gorev) * 0.65
                ilerleme_cb(
                    oran,
                    f"Canlı ilanlar çekiliyor ({tamamlanan}/{toplam_gorev} sayfa) • Bulunan: {len(tekil_ilanlar)} araç",
                )

    aktif_kaynaklar = [f"{k} ({v})" for k, v in kaynak_sayaci.items() if v > 0]
    return {
        "ilanlar": list(tekil_ilanlar.values()),
        "kaynak_ozeti": " + ".join(aktif_kaynaklar) if aktif_kaynaklar else "Çevrimdışı",
        "usd_kuru": kurlar["usd_try"],
        "eur_kuru": kurlar["eur_try"],
    }
