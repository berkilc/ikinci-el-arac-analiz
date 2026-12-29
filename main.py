"""
İkinci El Araç Fiyat Analizi ve Canlı Tahmin Sistemi - Ana Çalıştırma Dosyası.
SQLite veritabanı, canlı web veri çekme, görselleştirme, modelleme ve masaüstü arayüzünü yönetir.
"""

import os
import sys

from src.arayuz import arayuzu_baslat
from src.model import AracFiyatModeli
from src.utils import grafikleri_olustur
from src.veri import canli_piyasayi_senkronize_et, marka_ozeti, veritabani_hazirla_ve_oku
from src.veritabani import otomatik_guncelleme_gerekli_mi, veritabani_istatistikleri

PROJE_DIZINI = os.path.dirname(os.path.abspath(__file__))
DB_YOLU = os.path.join(PROJE_DIZINI, "data", "arac_piyasasi.db")
VERI_YOLU = os.path.join(PROJE_DIZINI, "data", "araclar.csv")
MODEL_YOLU = os.path.join(PROJE_DIZINI, "data", "arac_fiyat_modeli.joblib")
CIKTI_KLASORU = os.path.join(PROJE_DIZINI, "outputs")


def _yazdir(metin: str = "") -> None:
    if sys.stdout is not None:
        try:
            print(metin)
        except Exception:
            pass


def main() -> None:
    """Veritabanını hazırlar, gerekirse canlı web senkronizasyonunu çalıştırır, modeli eğitir ve GUI'yi açar."""
    ham_df, temiz_df = veritabani_hazirla_ve_oku(DB_YOLU, VERI_YOLU)
    fiyat_modeli = AracFiyatModeli()

    # --sync verildiyse veya CLI modunda veritabanı 24 saatten eskiyse canlı web verisini çek
    if "--sync" in sys.argv or ("--cli" in sys.argv and otomatik_guncelleme_gerekli_mi(DB_YOLU)):
        _yazdir("[CANLI] Türkiye araç sitelerinden güncel ilanlar ve döviz kurları çekiliyor...")
        rapor = canli_piyasayi_senkronize_et(DB_YOLU, VERI_YOLU, fiyat_modeli, model_kayit_yolu=MODEL_YOLU)
        temiz_df = rapor["temiz_df"]
        skorlar = rapor["skorlar"]
    else:
        skorlar = fiyat_modeli.egit_ve_degerlendir(temiz_df)
        fiyat_modeli.kaydet(MODEL_YOLU)

    grafikleri_olustur(temiz_df, cikti_klasoru=CIKTI_KLASORU)
    ist = veritabani_istatistikleri(DB_YOLU)

    ornek_arac = {"marka": "Volkswagen", "model": "Passat", "yil": 2021, "km": 65_000, "vites": "Otomatik", "yakit": "Benzin", "hasar_kaydi": 0}
    tahmini_fiyat = fiyat_modeli.tahmin_et(ornek_arac)

    _yazdir("=== İKİNCİ EL ARAÇ FİYAT ANALİZİ VE CANLI TAHMİN SİSTEMİ ===")
    _yazdir(f"[1] SQLite Veritabanı: {ist['toplam_ilan']} Aktif İlan ({ist['canli_ilan']} Gerçek Canlı Web İlanı)")
    _yazdir(f"[2] Marka Özeti (İlk 10):\n{marka_ozeti(temiz_df).head(10).to_string(index=False)}")
    _yazdir(f"\n[3] Model Performansı -> MAE: {skorlar['mae']:,.0f} TL | R²: {skorlar['r2']:.4f}".replace(",", "."))
    _yazdir(f"[4] Örnek Tahmin ({ornek_arac['yil']} {ornek_arac['marka']} {ornek_arac['model']}): {tahmini_fiyat:,.0f} TL".replace(",", "."))

    if "--cli" not in sys.argv:
        arayuzu_baslat(DB_YOLU, VERI_YOLU, MODEL_YOLU, CIKTI_KLASORU, temiz_df, fiyat_modeli, skorlar)


if __name__ == "__main__":
    main()
