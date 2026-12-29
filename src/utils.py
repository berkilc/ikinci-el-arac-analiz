"""Veri görselleştirme ve PNG grafik kaydetme modülü."""

import os
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import pandas as pd
import seaborn as sns


def _kaydet(klasor: str, dosya_adi: str) -> str:
    yol = os.path.join(klasor, dosya_adi)
    plt.tight_layout()
    plt.savefig(yol, dpi=150)
    plt.close()
    return yol


def grafikleri_olustur(df: pd.DataFrame, cikti_klasoru: str = "outputs") -> list[str]:
    """Boxplot, Scatterplot ve Korelasyon Isı Haritası grafiklerini üretip PNG olarak kaydeder."""
    os.makedirs(cikti_klasoru, exist_ok=True)
    sns.set_theme(style="whitegrid")
    tl_fmt = ticker.FuncFormatter(lambda x, _: f"{int(x):,}".replace(",", ".") + " TL")
    sayi_fmt = ticker.FuncFormatter(lambda x, _: f"{int(x):,}".replace(",", "."))

    # 1. En Çok İlanı Olan İlk 12 Markaya Göre Fiyat Dağılımı (Boxplot)
    plt.figure(figsize=(10.5, 6))
    en_yaygin_markalar = df["marka"].value_counts().head(12).index
    df_kutu = df[df["marka"].isin(en_yaygin_markalar)]
    sira = df_kutu.groupby("marka")["fiyat"].median().sort_values(ascending=False).index
    ax1 = sns.boxplot(data=df_kutu, x="marka", y="fiyat", hue="marka", order=sira, palette="Set2", legend=False)
    ax1.yaxis.set_major_formatter(tl_fmt)
    plt.title("Markalara Göre İkinci El Araç Fiyat Dağılımı (En Yaygın 12 Marka)", fontsize=13, fontweight="bold")
    plt.xlabel("Marka")
    plt.ylabel("Fiyat (TL)")
    plt.xticks(rotation=22)
    yol1 = _kaydet(cikti_klasoru, "marka_fiyat_dagilimi.png")

    # 2. Kilometre - Fiyat İlişkisi (Scatterplot)
    plt.figure(figsize=(10, 6))
    ax2 = sns.scatterplot(data=df, x="km", y="fiyat", hue="vites", palette="deep", alpha=0.8, s=60)
    ax2.yaxis.set_major_formatter(tl_fmt)
    ax2.xaxis.set_major_formatter(sayi_fmt)
    plt.title("Kilometre ve Fiyat İlişkisi (Vites Tipine Göre)", fontsize=13, fontweight="bold")
    plt.xlabel("Kilometre (km)")
    plt.ylabel("Fiyat (TL)")
    plt.legend(title="Vites Tipi")
    yol2 = _kaydet(cikti_klasoru, "km_fiyat_iliskisi.png")

    # 3. Sayısal Değişkenler Korelasyon Isı Haritası (Heatmap)
    plt.figure(figsize=(8, 6))
    hedef_sutunlar = [s for s in ["yil", "km", "hasar_kaydi", "fiyat", "arac_yasi"] if s in df.columns]
    etiketler = {"yil": "Model Yılı", "km": "Kilometre", "hasar_kaydi": "Hasar Kaydı", "fiyat": "Fiyat", "arac_yasi": "Araç Yaşı"}
    korelasyon = df[hedef_sutunlar].rename(columns=etiketler).corr()
    sns.heatmap(korelasyon, annot=True, fmt=".2f", cmap="coolwarm", linewidths=0.5, vmin=-1.0, vmax=1.0)
    plt.title("Sayısal Değişkenler Korelasyon Isı Haritası", fontsize=13, fontweight="bold")
    yol3 = _kaydet(cikti_klasoru, "korelasyon_haritasi.png")

    return [yol1, yol2, yol3]
