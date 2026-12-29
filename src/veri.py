"""Veri üretimi, SQLite/CSV senkronizasyonu, temizleme, sorgulama ve yeni kayıt modülü."""

from datetime import datetime
import os
import time
import numpy as np
import pandas as pd

from src.canli_veri import tum_canli_ilanlari_cek
from src.veritabani import (
    eski_ilanlari_temizle,
    ilanlari_kaydet_veya_guncelle,
    senkronizasyon_kaydi_ekle,
    temel_havuzu_piyasaya_kalibre_et,
    veritabani_istatistikleri,
    veritabanindan_df_oku,
)


def guncel_yil() -> int:
    """Sabit yıl yerine işletim sisteminin güncel takvim yılını döndürür (6-8 ay veya yıllar sonra da güncel kalır)."""
    return datetime.now().year


GUNCEL_YIL = guncel_yil()

# Başlangıç referans markaları ve yaygın serileri (Canlı çekilen yeni marka/modeller bunun üzerine dinamik eklenir)
MARKA_MODELLERI: dict[str, dict[str, int]] = {
    "Fiat": {"Egea": 980_000, "Linea": 740_000, "Fiorino": 870_000, "500X": 1_240_000},
    "Renault": {"Clio": 1_060_000, "Megane": 1_360_000, "Taliant": 990_000, "Austral": 1_920_000},
    "Hyundai": {"i20": 1_050_000, "Bayon": 1_250_000, "Elantra": 1_420_000, "Tucson": 1_820_000},
    "Ford": {"Fiesta": 960_000, "Focus": 1_380_000, "Puma": 1_520_000, "Kuga": 1_860_000},
    "Toyota": {"Yaris": 1_160_000, "Corolla": 1_460_000, "C-HR": 1_780_000},
    "Honda": {"City": 1_180_000, "Civic": 1_580_000, "HR-V": 1_850_000},
    "Volkswagen": {"Polo": 1_260_000, "Golf": 1_590_000, "Passat": 1_960_000, "Tiguan": 2_280_000},
    "BMW": {"118i": 1_960_000, "320i": 2_780_000, "X1": 2_950_000, "520i": 3_480_000},
}


def dinamik_marka_modelleri(df: pd.DataFrame | None = None) -> dict[str, list[str]]:
    """
    Başlangıç kataloğu ile SQLite veritabanındaki canlı çekilmiş tüm yeni marka ve modelleri
    (Togg, Mercedes-Benz, Peugeot, Skoda, Audi vb.) birleştirerek dinamik menü sözlüğü üretir.
    """
    harita: dict[str, set[str]] = {m: set(modeller.keys()) for m, modeller in MARKA_MODELLERI.items()}
    if df is not None and {"marka", "model"}.issubset(df.columns):
        for marka, model in df[["marka", "model"]].dropna().drop_duplicates().itertuples(index=False):
            m_str, s_str = str(marka).strip(), str(model).strip()
            if m_str and s_str:
                harita.setdefault(m_str, set()).add(s_str)
    return {m: sorted(harita[m]) for m in sorted(harita.keys())}


def ornek_veri_olustur(dosya_yolu: str, satir_sayisi: int = 600) -> pd.DataFrame:
    """Başlangıç/çevrimdışı referans araç havuzunu üretir ve CSV olarak kaydeder."""
    rng = np.random.default_rng(42)
    aktif_yil = guncel_yil()

    vites_farki = {"Otomatik": 110_000, "Yarı Otomatik": 55_000, "Manuel": 0}
    yakit_farki = {"Elektrikli": 220_000, "Hibrit": 140_000, "Dizel": 45_000, "Benzin": 0, "LPG": -35_000}

    marka_listesi = list(MARKA_MODELLERI.keys())
    markalar = rng.choice(marka_listesi, size=satir_sayisi, p=[0.17, 0.17, 0.12, 0.12, 0.13, 0.10, 0.12, 0.07])
    modeller = np.array([rng.choice(list(MARKA_MODELLERI[m].keys())) for m in markalar])
    taban_fiyatlar = np.array([MARKA_MODELLERI[m][s] for m, s in zip(markalar, modeller)], dtype=float)

    yillar = rng.integers(aktif_yil - 14, aktif_yil, size=satir_sayisi)
    yaslar = aktif_yil - yillar
    km = (yaslar * rng.integers(9_000, 22_000, size=satir_sayisi) + rng.integers(2_000, 15_000, size=satir_sayisi)).astype(float)
    vitesler = rng.choice(["Otomatik", "Yarı Otomatik", "Manuel"], size=satir_sayisi, p=[0.55, 0.15, 0.30])
    yakitlar = rng.choice(["Elektrikli", "Hibrit", "Dizel", "Benzin", "LPG"], size=satir_sayisi, p=[0.04, 0.08, 0.33, 0.43, 0.12])

    hasar = np.where(
        rng.random(satir_sayisi) < 0.35,
        np.round(rng.uniform(10_000, 120_000, size=satir_sayisi), -3),
        0.0,
    )

    df = pd.DataFrame({
        "marka": markalar,
        "model": modeller,
        "yil": yillar,
        "km": km,
        "vites": vitesler,
        "yakit": yakitlar,
        "hasar_kaydi": hasar,
    })

    ham_fiyat = (
        taban_fiyatlar * (1.0 - yaslar * 0.033)
        - df["km"] * 1.25
        + df["vites"].map(vites_farki)
        + df["yakit"].map(yakit_farki)
        - df["hasar_kaydi"] * 1.15
        + rng.normal(0, 45_000, size=satir_sayisi)
    )
    df["fiyat"] = np.maximum(320_000, np.round(ham_fiyat / 1000) * 1000).astype(float)

    eksik_plan = {
        "km": [5, 28, 74, 150, 290],
        "vites": [12, 95, 184, 310],
        "yakit": [33, 120, 245, 360],
        "hasar_kaydi": [47, 199, 330],
        "fiyat": [88, 275],
    }
    for sutun, indeksler in eksik_plan.items():
        gecerli = [idx for idx in indeksler if idx < satir_sayisi]
        if gecerli:
            df.loc[gecerli, sutun] = np.nan

    if satir_sayisi > 15:
        df.loc[15, "km"] = -15_000.0
    if satir_sayisi > 20:
        df.loc[210 if satir_sayisi > 210 else 20, "km"] = 750_000.0

    if klasor := os.path.dirname(dosya_yolu):
        os.makedirs(klasor, exist_ok=True)
    df.to_csv(dosya_yolu, index=False, encoding="utf-8")
    return df


def veri_yukle(dosya_yolu: str) -> pd.DataFrame:
    """CSV dosyasını okur; dosya yoksa veya eski şemadaysa güncel örnek veriyi oluşturur."""
    if not os.path.exists(dosya_yolu):
        return ornek_veri_olustur(dosya_yolu)
    df = pd.read_csv(dosya_yolu, encoding="utf-8")
    if "model" not in df.columns:
        return ornek_veri_olustur(dosya_yolu)
    return df


def veri_temizle(df: pd.DataFrame) -> pd.DataFrame:
    """Hatalı ve aşırı uç (süper lüks/tekil) satırları temizler, eksikleri doldurur ve arac_yasi türetir."""
    aktif_yil = guncel_yil()
    temiz = df.dropna(subset=["fiyat"]).copy()
    # Binek otomobil ana piyasa bandı (0 veya negatif hatalı kayıtlar ile 3.8M TL üstü tekil süper lüks uçları filtrele)
    temiz = temiz[temiz["fiyat"].between(300_000, 3_800_000)]
    temiz = temiz[temiz["km"].isna() | temiz["km"].between(0, 450_000)].copy()

    sayisal_hedefler = [s for s in ["yil", "km", "hasar_kaydi", "fiyat"] if s in temiz.columns]
    for sutun in sayisal_hedefler:
        if temiz[sutun].isna().any():
            temiz[sutun] = temiz[sutun].fillna(temiz[sutun].median())

    kategorik_hedefler = [s for s in ["marka", "model", "vites", "yakit"] if s in temiz.columns]
    for sutun in kategorik_hedefler:
        if temiz[sutun].isna().any():
            temiz[sutun] = temiz[sutun].fillna(temiz[sutun].mode()[0])

    # Yalnızca tek 1 ilanı olan nadir serileri ve model içi aşırı uç (IQR) fiyat anomalilerini temizle
    if "model" in temiz.columns and len(temiz) >= 30:
        seri_sayilari = temiz.groupby(["marka", "model"])["fiyat"].transform("count")
        temiz = temiz[seri_sayilari >= 2].copy()

        grup_fiyat = temiz.groupby(["marka", "model"])["fiyat"]
        q1 = grup_fiyat.transform(lambda s: s.quantile(0.25))
        q3 = grup_fiyat.transform(lambda s: s.quantile(0.75))
        iqr = (q3 - q1).clip(lower=180_000)
        temiz = temiz[temiz["fiyat"].between(q1 - 1.5 * iqr, q3 + 1.5 * iqr)].copy()

    temiz["arac_yasi"] = np.maximum(0, aktif_yil - temiz["yil"].astype(int))
    if "kaynak" not in temiz.columns:
        temiz["kaynak"] = "Piyasa Havuzu"
    if "ilan_url" not in temiz.columns:
        temiz["ilan_url"] = ""
    return temiz.reset_index(drop=True)


def veritabani_hazirla_ve_oku(db_yolu: str, csv_yolu: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    SQLite veritabanını hazırlar. İlk kurulumda başlangıç havuzunu temizleyip SQLite'a aktarır,
    90 günden eski bayat kayıtları temizler ve (ham_df, temiz_df) döndürür.
    """
    ham_csv = veri_yukle(csv_yolu)
    ozet = veritabani_istatistikleri(db_yolu)

    if ozet["toplam_ilan"] == 0:
        temiz_baslangic = veri_temizle(ham_csv)
        kayitlar = []
        for idx, s in temiz_baslangic.iterrows():
            kayitlar.append(
                {
                    "ilan_kodu": f"havuz_{idx + 1}",
                    "marka": s["marka"],
                    "model": s["model"],
                    "yil": int(s["yil"]),
                    "km": float(s["km"]),
                    "vites": s["vites"],
                    "yakit": s["yakit"],
                    "hasar_kaydi": float(s["hasar_kaydi"]),
                    "fiyat": float(s["fiyat"]),
                    "kaynak": str(s.get("kaynak", "Piyasa Havuzu")),
                    "ilan_url": str(s.get("ilan_url", "")),
                }
            )
        ilanlari_kaydet_veya_guncelle(db_yolu, kayitlar)

    eski_ilanlari_temizle(db_yolu, gun_limiti=90)
    db_df = veritabanindan_df_oku(db_yolu)
    return ham_csv, veri_temizle(db_df)


def canli_piyasayi_senkronize_et(
    db_yolu: str,
    csv_yolu: str,
    fiyat_modeli,
    model_kayit_yolu: str | None = None,
    ilerleme_cb=None,
) -> dict:
    """
    Canlı web sitelerinden (Araba.com / Carvak ve Otomerkezi.net) gerçek ilanları ve döviz kurlarını çeker,
    SQLite veritabanına UPSERT eder, enflasyon kalibrasyonunu uygular ve yapay zekayı yeniden eğitir.
    """
    cekilen = tum_canli_ilanlari_cek(ilerleme_cb=ilerleme_cb)
    canli_ilanlar = cekilen["ilanlar"]

    if ilerleme_cb:
        ilerleme_cb(0.80, "İlanlar SQLite veritabanına (UPSERT) işleniyor...")

    upsert_sonuc = ilanlari_kaydet_veya_guncelle(db_yolu, canli_ilanlar)
    silinen_eski = eski_ilanlari_temizle(db_yolu, gun_limiti=90)
    enflasyon_katsayisi = temel_havuzu_piyasaya_kalibre_et(db_yolu)

    if ilerleme_cb:
        ilerleme_cb(0.90, "Random Forest modeli güncel veritabanıyla yeniden eğitiliyor...")

    guncel_db_df = veritabanindan_df_oku(db_yolu)
    temiz_df = veri_temizle(guncel_db_df)

    # CSV yedeğini de güncel tut
    csv_sutunlar = ["marka", "model", "yil", "km", "vites", "yakit", "hasar_kaydi", "fiyat", "kaynak", "ilan_url"]
    mevcut_sutunlar = [s for s in csv_sutunlar if s in temiz_df.columns]
    temiz_df[mevcut_sutunlar].to_csv(csv_yolu, index=False, encoding="utf-8")

    skorlar = fiyat_modeli.egit_ve_degerlendir(temiz_df)
    if model_kayit_yolu:
        fiyat_modeli.kaydet(model_kayit_yolu)

    ort_fiyat = float(temiz_df["fiyat"].mean()) if len(temiz_df) else 0.0
    if len(canli_ilanlar) > 0:
        senkronizasyon_kaydi_ekle(
            db_yolu,
            {
                "kaynak_ozeti": cekilen["kaynak_ozeti"],
                "cekilen_ilan": len(canli_ilanlar),
                "yeni_eklenen": upsert_sonuc["eklenen"],
                "fiyat_guncellenen": upsert_sonuc["guncellenen"],
                "usd_kuru": cekilen["usd_kuru"],
                "eur_kuru": cekilen["eur_kuru"],
                "piyasa_ort_fiyat": ort_fiyat,
                "model_r2": skorlar["r2"],
                "model_mae": skorlar["mae"],
            },
        )

    if ilerleme_cb:
        ilerleme_cb(1.0, "Senkronizasyon ve yapay zeka güncellemesi tamamlandı!")

    return {
        "basarili": len(canli_ilanlar) > 0,
        "temiz_df": temiz_df,
        "skorlar": skorlar,
        "cekilen_ilan": len(canli_ilanlar),
        "yeni_eklenen": upsert_sonuc["eklenen"],
        "fiyat_guncellenen": upsert_sonuc["guncellenen"],
        "silinen_eski": silinen_eski,
        "enflasyon_katsayisi": enflasyon_katsayisi,
        "kaynak_ozeti": cekilen["kaynak_ozeti"],
        "usd_kuru": cekilen["usd_kuru"],
        "eur_kuru": cekilen["eur_kuru"],
    }


def marka_ozeti(df: pd.DataFrame) -> pd.DataFrame:
    """Markalara göre ilan sayısı, ortalama fiyat ve ortalama kilometre tablosu döndürür."""
    ozet = (
        df.groupby("marka", as_index=False)
        .agg(ilan_sayisi=("fiyat", "count"), ortalama_fiyat=("fiyat", "mean"), ortalama_km=("km", "mean"))
        .sort_values(by="ortalama_fiyat", ascending=False)
        .reset_index(drop=True)
    )
    ozet[["ortalama_fiyat", "ortalama_km"]] = ozet[["ortalama_fiyat", "ortalama_km"]].round(0).astype(int)
    return ozet


def arac_sorgula(
    df: pd.DataFrame,
    marka: str | None = None,
    model: str | None = None,
    vites: str | None = None,
    yakit: str | None = None,
    min_yil: int | None = None,
    maks_km: float | None = None,
    maks_fiyat: float | None = None,
    kaynak: str | None = None,
) -> pd.DataFrame:
    """Seçilen marka, model, kaynak ve diğer kriterlere göre araç veri setini filtreler."""
    sonuc = df.copy()
    if kaynak and kaynak != "Tümü" and "kaynak" in sonuc.columns:
        if kaynak == "Sadece Canlı Web İlanları":
            sonuc = sonuc[sonuc["kaynak"].astype(str).str.startswith("Canlı:")]
        else:
            sonuc = sonuc[sonuc["kaynak"] == kaynak]

    for sutun, deger in [("marka", marka), ("model", model), ("vites", vites), ("yakit", yakit)]:
        if deger and deger != "Tümü" and sutun in sonuc.columns:
            sonuc = sonuc[sonuc[sutun] == deger]
    if min_yil is not None:
        sonuc = sonuc[sonuc["yil"] >= int(min_yil)]
    if maks_km is not None:
        sonuc = sonuc[sonuc["km"] <= float(maks_km)]
    if maks_fiyat is not None:
        sonuc = sonuc[sonuc["fiyat"] <= float(maks_fiyat)]
    return sonuc.sort_values(by="fiyat", ascending=True).reset_index(drop=True)


def yeni_arac_ekle(dosya_yolu: str, yeni_arac: dict, db_yolu: str | None = None) -> pd.DataFrame:
    """Yeni araç ilanını doğrular, varsa SQLite veritabanına ve CSV dosyasına kalıcı olarak ekler."""
    aktif_yil = guncel_yil() + 1
    yil, km = int(yeni_arac["yil"]), float(yeni_arac["km"])
    hasar, fiyat = float(yeni_arac["hasar_kaydi"]), float(yeni_arac["fiyat"])
    marka = str(yeni_arac["marka"])
    model = str(yeni_arac.get("model") or next(iter(MARKA_MODELLERI.get(marka, {"Standart": 0}))))

    if not (1990 <= yil <= aktif_yil):
        raise ValueError(f"Model yılı 1990-{aktif_yil} aralığında olmalıdır.")
    if not (0 <= km <= 600_000):
        raise ValueError("Kilometre 0-600.000 aralığında olmalıdır.")
    if hasar < 0 or fiyat <= 0:
        raise ValueError("Hasar kaydı negatif olamaz ve fiyat 0'dan büyük olmalıdır.")

    kayit_dict = {
        "ilan_kodu": f"kullanici_{int(time.time() * 1000)}",
        "marka": marka,
        "model": model,
        "yil": yil,
        "km": km,
        "vites": str(yeni_arac["vites"]),
        "yakit": str(yeni_arac["yakit"]),
        "hasar_kaydi": hasar,
        "fiyat": fiyat,
        "kaynak": "Kullanıcı İlanı",
        "ilan_url": "",
    }

    if db_yolu:
        ilanlari_kaydet_veya_guncelle(db_yolu, [kayit_dict])

    mevcut_df = veri_yukle(dosya_yolu)
    yeni_satir = pd.DataFrame([{k: v for k, v in kayit_dict.items() if k in mevcut_df.columns or k in ("marka", "model", "yil", "km", "vites", "yakit", "hasar_kaydi", "fiyat")}])
    guncel_df = pd.concat([mevcut_df, yeni_satir], ignore_index=True)
    guncel_df.to_csv(dosya_yolu, index=False, encoding="utf-8")
    return guncel_df
