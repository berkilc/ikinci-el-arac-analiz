"""İkinci el araç fiyat tahmini için yaş-duyarlı segment kodlamalı RandomForestRegressor sınıfı."""

from datetime import datetime
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split

MODEL_GIRIS_SUTUNLARI = ["marka", "model", "yil", "km", "vites", "yakit", "hasar_kaydi", "arac_yasi"]
YILLIK_YIPRANMA_KATSAYISI = 0.036


class AracFiyatModeli:
    """Kategorik özellikleri ve yaşa göre normalize edilmiş segment referansını kullanan model sınıfı."""

    def __init__(self, agac_sayisi: int = 220, random_state: int = 42):
        self.model = RandomForestRegressor(
            n_estimators=agac_sayisi,
            min_samples_leaf=1,
            max_features=0.75,
            random_state=random_state,
            n_jobs=-1,
        )
        self.ozellik_sutunlari: list[str] = []
        self.model_baz_haritasi: dict[str, float] = {}
        self.marka_baz_haritasi: dict[str, float] = {}
        self.genel_baz_fiyat: float = 1_600_000.0
        self.egitildi_mi: bool = False
        self.son_egitim_tarihi: str | None = None
        self.son_skorlar: dict[str, float] = {"mae": 0.0, "r2": 0.0}

    @staticmethod
    def _yas_carpani(arac_yasi: pd.Series) -> pd.Series:
        return (1.0 - arac_yasi.clip(lower=0, upper=20) * YILLIK_YIPRANMA_KATSAYISI).clip(lower=0.32)

    def _muhendislik_ozellikleri_ekle(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Eğitim verisinden öğrenilen 0-yaş baz segment fiyatını aracın kendi yaşına göre
        ölçekler ve yıllık ortalama kilometre (yillik_km) özelliğini türetir.
        """
        kopya = df.copy()
        anahtar = kopya["marka"].astype(str) + "|" + kopya.get("model", pd.Series("", index=kopya.index)).astype(str)
        baz_deger = (
            anahtar.map(self.model_baz_haritasi)
            .fillna(kopya["marka"].astype(str).map(self.marka_baz_haritasi))
            .fillna(self.genel_baz_fiyat)
        )

        yas_carpani = self._yas_carpani(kopya["arac_yasi"])
        kopya["yas_uyumlu_segment_fiyati"] = baz_deger * yas_carpani
        kopya["yillik_ortalama_km"] = kopya["km"] / np.maximum(1.0, kopya["arac_yasi"])
        return kopya

    def _sayisallastir(self, ozellik_df: pd.DataFrame) -> pd.DataFrame:
        aktif_yil = datetime.now().year
        df_kopya = ozellik_df.copy()
        if "arac_yasi" not in df_kopya.columns and "yil" in df_kopya.columns:
            df_kopya["arac_yasi"] = np.maximum(0, aktif_yil - df_kopya["yil"].astype(int))

        secili_sutunlar = [s for s in MODEL_GIRIS_SUTUNLARI if s in df_kopya.columns]
        df_kopya = self._muhendislik_ozellikleri_ekle(df_kopya[secili_sutunlar])

        kategorik = df_kopya.select_dtypes(include=["object", "string", "category"]).columns.tolist()
        return pd.get_dummies(df_kopya, columns=kategorik, dtype=int)

    def _tek_arac_hazirla(self, arac_dict: dict) -> pd.DataFrame:
        if not self.egitildi_mi:
            raise RuntimeError("Model henüz eğitilmedi! Önce egit_ve_degerlendir() metodunu çalıştırınız.")
        sayisal = self._sayisallastir(pd.DataFrame([arac_dict]))
        return sayisal.reindex(columns=self.ozellik_sutunlari, fill_value=0)

    def egit_ve_degerlendir(self, df: pd.DataFrame) -> dict[str, float]:
        """Veriyi %80 eğitim / %20 test olarak ayırır, sızıntısız yaş-bazlı segment kodlamasıyla eğitir."""
        aktif_yil = datetime.now().year
        ham_ozellikler = df.drop(columns=["fiyat"]).copy()
        if "arac_yasi" not in ham_ozellikler.columns and "yil" in ham_ozellikler.columns:
            ham_ozellikler["arac_yasi"] = np.maximum(0, aktif_yil - ham_ozellikler["yil"].astype(int))
        y = df["fiyat"].copy()

        X_ham_egitim, X_ham_test, y_egitim, y_test = train_test_split(
            ham_ozellikler, y, test_size=0.20, random_state=42
        )

        # Veri sızıntısı olmaması için 0-yaş baz fiyat haritaları YALNIZCA eğitim setinden hesaplanır
        egitim_yas_carpani = self._yas_carpani(X_ham_egitim["arac_yasi"])
        sifir_yas_esdeger_fiyat = y_egitim / egitim_yas_carpani

        self.genel_baz_fiyat = float(sifir_yas_esdeger_fiyat.median())
        egitim_anahtar = X_ham_egitim["marka"].astype(str) + "|" + X_ham_egitim.get("model", "").astype(str)
        self.model_baz_haritasi = sifir_yas_esdeger_fiyat.groupby(egitim_anahtar).median().to_dict()
        self.marka_baz_haritasi = sifir_yas_esdeger_fiyat.groupby(X_ham_egitim["marka"].astype(str)).median().to_dict()

        X_egitim = self._sayisallastir(X_ham_egitim)
        self.ozellik_sutunlari = list(X_egitim.columns)
        X_test = self._sayisallastir(X_ham_test).reindex(columns=self.ozellik_sutunlari, fill_value=0)

        self.model.fit(X_egitim, y_egitim)
        self.egitildi_mi = True
        self.son_egitim_tarihi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        tahminler = self.model.predict(X_test)
        self.son_skorlar = {
            "mae": float(mean_absolute_error(y_test, tahminler)),
            "r2": float(r2_score(y_test, tahminler)),
        }
        return self.son_skorlar

    def kaydet(self, dosya_yolu: str) -> None:
        if klasor := os.path.dirname(dosya_yolu):
            os.makedirs(klasor, exist_ok=True)
        joblib.dump(
            {
                "model": self.model,
                "ozellik_sutunlari": self.ozellik_sutunlari,
                "model_baz_haritasi": self.model_baz_haritasi,
                "marka_baz_haritasi": self.marka_baz_haritasi,
                "genel_baz_fiyat": self.genel_baz_fiyat,
                "son_egitim_tarihi": self.son_egitim_tarihi,
                "son_skorlar": self.son_skorlar,
            },
            dosya_yolu,
        )

    def yukle(self, dosya_yolu: str) -> bool:
        if not os.path.exists(dosya_yolu):
            return False
        veri = joblib.load(dosya_yolu)
        self.model = veri["model"]
        self.ozellik_sutunlari = veri["ozellik_sutunlari"]
        self.model_baz_haritasi = veri.get("model_baz_haritasi", {})
        self.marka_baz_haritasi = veri.get("marka_baz_haritasi", {})
        self.genel_baz_fiyat = veri.get("genel_baz_fiyat", 1_600_000.0)
        self.son_egitim_tarihi = veri.get("son_egitim_tarihi")
        self.son_skorlar = veri.get("son_skorlar", {"mae": 0.0, "r2": 0.0})
        self.egitildi_mi = True
        return True

    def tahmin_et(self, arac_dict: dict) -> float:
        return float(self.model.predict(self._tek_arac_hazirla(arac_dict))[0])

    def detayli_tahmin_et(self, arac_dict: dict, referans_df: pd.DataFrame) -> dict:
        vektor = self._tek_arac_hazirla(arac_dict)
        tahmini_fiyat = float(self.model.predict(vektor)[0])

        dizi = vektor.to_numpy()
        agac_tahminleri = np.array([agac.predict(dizi)[0] for agac in self.model.estimators_])
        alt_sinir, ust_sinir = np.percentile(agac_tahminleri, [25, 75])

        marka = arac_dict["marka"]
        seri = arac_dict.get("model")
        yil = int(arac_dict["yil"])
        tam_ad = f"{marka} {seri}".strip() if seri else marka

        if seri and "model" in referans_df.columns:
            benzer = referans_df[
                (referans_df["marka"] == marka)
                & (referans_df["model"] == seri)
                & (referans_df["yil"].between(yil - 3, yil + 3))
            ]
            if len(benzer) < 3:
                benzer = referans_df[(referans_df["marka"] == marka) & (referans_df["model"] == seri)]
        else:
            benzer = referans_df[(referans_df["marka"] == marka) & (referans_df["yil"].between(yil - 2, yil + 2))]

        if len(benzer) < 2:
            benzer = referans_df[referans_df["marka"] == marka]

        benzer_adet = len(benzer)
        canli_benzer = int(benzer["kaynak"].astype(str).str.startswith("Canlı:").sum()) if ("kaynak" in benzer.columns and benzer_adet) else 0
        ort_fiyat = float(benzer["fiyat"].mean()) if benzer_adet else tahmini_fiyat
        ort_km = float(benzer["km"].mean()) if benzer_adet else float(arac_dict["km"])
        fark = ((tahmini_fiyat - ort_fiyat) / ort_fiyat) * 100.0 if ort_fiyat else 0.0

        if fark < -3:
            yorum = f"Benzer {tam_ad} ortalamasından %{abs(fark):.1f} daha uygun (km/yaş/hasar etkisi)."
        elif fark > 3:
            yorum = f"Benzer {tam_ad} ortalamasından %{fark:.1f} daha değerli (düşük km/yeni model etkisi)."
        else:
            yorum = f"Benzer {tam_ad} ilanlarının piyasa ortalamasıyla uyumlu dengeli fiyat."

        return {
            "tahmini_fiyat": tahmini_fiyat,
            "alt_sinir": float(alt_sinir),
            "ust_sinir": float(ust_sinir),
            "benzer_adet": benzer_adet,
            "canli_benzer_adet": canli_benzer,
            "benzer_ort_fiyat": ort_fiyat,
            "benzer_ort_km": ort_km,
            "fark_yuzde": fark,
            "piyasa_yorumu": yorum,
            "tam_ad": tam_ad,
        }
