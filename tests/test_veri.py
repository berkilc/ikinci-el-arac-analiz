"""
Veri temizleme, SQLite veritabanı UPSERT/yaşlanma yönetimi ve model doğrulama birim testleri.
"""

import numpy as np
import pandas as pd
import pytest

from src.model import AracFiyatModeli
from src.veri import arac_sorgula, guncel_yil, ornek_veri_olustur, veri_temizle, yeni_arac_ekle
from src.veritabani import (
    ilanlari_kaydet_veya_guncelle,
    otomatik_guncelleme_gerekli_mi,
    senkronizasyon_kaydi_ekle,
    veritabani_istatistikleri,
    veritabanindan_df_oku,
)


def _test_icin_kirli_veri_olustur() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "marka": ["Toyota", "Renault", "Fiat", "Ford", "Volkswagen"],
            "model": ["Corolla", "Clio", "Egea", "Focus", "Passat"],
            "yil": [2020, 2018, 2022, 2019, 2021],
            "km": [55_000.0, -10_000.0, np.nan, 90_000.0, 720_000.0],
            "vites": ["Otomatik", "Manuel", np.nan, "Otomatik", "Otomatik"],
            "yakit": ["Benzin", "Dizel", "Benzin", np.nan, "Benzin"],
            "hasar_kaydi": [0.0, 15_000.0, np.nan, 20_000.0, 0.0],
            "fiyat": [1_300_000.0, 950_000.0, 920_000.0, 1_150_000.0, 1_650_000.0],
        }
    )


def test_negatif_ve_asiri_km_silinmeli():
    temiz_df = veri_temizle(_test_icin_kirli_veri_olustur())
    assert (temiz_df["km"] >= 0).all()
    assert (temiz_df["km"] <= 600_000).all()
    assert len(temiz_df) == 3


def test_eksik_deger_kalmamali():
    temiz_df = veri_temizle(_test_icin_kirli_veri_olustur())
    assert int(temiz_df.isna().sum().sum()) == 0


def test_arac_yasi_dinamik_yila_gore_eklenmeli():
    temiz_df = veri_temizle(_test_icin_kirli_veri_olustur())
    assert "arac_yasi" in temiz_df.columns
    assert (temiz_df["arac_yasi"] == (guncel_yil() - temiz_df["yil"])).all()


def test_egitilmemis_model_hata_firlatmali():
    model = AracFiyatModeli()
    with pytest.raises(RuntimeError):
        model.tahmin_et({"marka": "Toyota", "model": "Corolla", "yil": 2020, "km": 50_000, "vites": "Otomatik", "yakit": "Benzin", "hasar_kaydi": 0})


def test_sqlite_upsert_ve_fiyat_degisimi_takibi(tmp_path):
    """Aynı ilan_kodu tekrar geldiğinde kopya oluşturmadığını, fiyat değişimini kaydettiğini doğrular."""
    db_yolu = str(tmp_path / "test_piyasa.db")
    assert otomatik_guncelleme_gerekli_mi(db_yolu) is True

    ilk_ilan = [{
        "ilan_kodu": "araba_999",
        "marka": "Togg",
        "model": "T10X",
        "yil": 2024,
        "km": 18_000.0,
        "vites": "Otomatik",
        "yakit": "Elektrikli",
        "hasar_kaydi": 0.0,
        "fiyat": 1_850_000.0,
        "kaynak": "Canlı: Araba.com",
        "ilan_url": "https://www.araba.com/satilik-araba",
    }]
    sonuc1 = ilanlari_kaydet_veya_guncelle(db_yolu, ilk_ilan)
    assert sonuc1 == {"eklenen": 1, "guncellenen": 0}

    # Aynı ilan 6 ay sonra yeni fiyatla çekildiğinde
    guncel_ilan = [{**ilk_ilan[0], "fiyat": 1_950_000.0, "km": 24_000.0}]
    sonuc2 = ilanlari_kaydet_veya_guncelle(db_yolu, guncel_ilan)
    assert sonuc2 == {"eklenen": 0, "guncellenen": 1}

    senkronizasyon_kaydi_ekle(db_yolu, {"cekilen_ilan": 1, "yeni_eklenen": 0, "fiyat_guncellenen": 1, "usd_kuru": 36.5, "eur_kuru": 39.2, "piyasa_ort_fiyat": 1_950_000, "model_r2": 0.94, "model_mae": 75_000})
    ist = veritabani_istatistikleri(db_yolu)
    assert ist["toplam_ilan"] == 1
    assert ist["canli_ilan"] == 1
    assert ist["fiyat_degisim_sayisi"] == 1
    assert otomatik_guncelleme_gerekli_mi(db_yolu) is False

    df = veritabanindan_df_oku(db_yolu)
    assert float(df.iloc[0]["fiyat"]) == 1_950_000.0


def test_marka_model_sorgula_ve_model_kayit(tmp_path):
    gecici_csv = str(tmp_path / "test_araclar.csv")
    gecici_db = str(tmp_path / "test_araclar.db")
    gecici_model = str(tmp_path / "model.joblib")

    ham_df = ornek_veri_olustur(gecici_csv, satir_sayisi=120)
    temiz_df = veri_temizle(ham_df)

    yeni_arac_ekle(
        gecici_csv,
        {"marka": "Toyota", "model": "Corolla", "yil": 2023, "km": 25_000, "vites": "Otomatik", "yakit": "Hibrit", "hasar_kaydi": 0, "fiyat": 1_600_000},
        db_yolu=gecici_db,
    )
    assert veritabani_istatistikleri(gecici_db)["kullanici_ilan"] == 1

    filtreli = arac_sorgula(temiz_df, marka="Fiat", model="Egea")
    if len(filtreli) > 0:
        assert (filtreli["model"] == "Egea").all()

    model = AracFiyatModeli(agac_sayisi=40)
    model.egit_ve_degerlendir(temiz_df)
    model.kaydet(gecici_model)

    yuklenen = AracFiyatModeli()
    assert yuklenen.yukle(gecici_model) is True
    assert yuklenen.tahmin_et({"marka": "Volkswagen", "model": "Passat", "yil": 2021, "km": 50_000, "vites": "Otomatik", "yakit": "Benzin", "hasar_kaydi": 0}) > 0
