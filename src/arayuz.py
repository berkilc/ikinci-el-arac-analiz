"""CustomTkinter tabanlı, SQLite ve Canlı Web Senkronizasyonlu masaüstü arayüzü."""

import ctypes
import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser
import customtkinter as ctk
import pandas as pd
from PIL import Image

from src.model import AracFiyatModeli
from src.utils import grafikleri_olustur
from src.veri import (
    arac_sorgula,
    canli_piyasayi_senkronize_et,
    dinamik_marka_modelleri,
    guncel_yil,
    veri_temizle,
    yeni_arac_ekle,
)
from src.veritabani import (
    otomatik_guncelleme_gerekli_mi,
    senkronizasyon_gecmisini_oku,
    veritabani_istatistikleri,
    veritabanindan_df_oku,
)

ARKAPLAN, KART, KENAR, YUZEY = "#0b0f17", "#111722", "#1e293b", "#161f30"
ANA, HOVER, BASARI, BASARI_HOVER = "#00b4d8", "#0077b6", "#10b981", "#059669"
VURGU, ALTIN, SOLUK = "#38bdf8", "#eab308", "#94a3b8"

VITESLER = ["Otomatik", "Manuel", "Yarı Otomatik"]
YAKITLAR = ["Benzin", "Dizel", "Hibrit", "Elektrikli", "LPG"]
KAYNAKLAR = ["Tümü", "Sadece Canlı Web İlanları", "Canlı: Araba.com", "Canlı: Otomerkezi", "Kullanıcı İlanı", "Piyasa Havuzu"]


def _sayi(deger: float) -> str:
    return f"{deger:,.0f}".replace(",", ".")


def _tl(deger: float) -> str:
    return f"{_sayi(deger)} TL"


class AracAnalizUygulamasi(ctk.CTk):
    """İkinci El Araç Fiyat Analizi, SQLite Veritabanı ve Canlı Piyasa Sistemi."""

    def __init__(
        self,
        db_yolu: str,
        veri_yolu: str,
        model_yolu: str,
        cikti_klasoru: str,
        temiz_df: pd.DataFrame,
        fiyat_modeli: AracFiyatModeli,
        skorlar: dict,
        otomatik_kontrol: bool = True,
    ):
        super().__init__()
        if sys.platform == "win32":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("mbu.ikinciel.arac.canli.v3")
            except Exception:
                pass

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.db_yolu = db_yolu
        self.veri_yolu = veri_yolu
        self.model_yolu = model_yolu
        self.cikti_klasoru = cikti_klasoru
        self.temiz_df = temiz_df
        self.fiyat_modeli = fiyat_modeli
        self.skorlar = skorlar
        self.senkronizasyon_aktif = False
        self.katalog = dinamik_marka_modelleri(self.temiz_df)
        self.satir_url_haritasi: dict[str, str] = {}

        self.title("İkinci El Araç Fiyat Analizi ve Canlı Piyasa Tahmin Sistemi")
        self.geometry("1230x780")
        self.minsize(1100, 700)
        self.configure(fg_color=ARKAPLAN)

        ikon_yolu = os.path.join(cikti_klasoru, "arac_ikon.ico")
        if os.path.exists(ikon_yolu):
            try:
                self.iconbitmap(ikon_yolu)
            except Exception:
                pass

        self._tablo_stili_kur()
        self._ust_baslik_kur()
        self._sekmeleri_kur()

        if otomatik_kontrol:
            self.after(600, self._baslangic_tazelik_kontrolu)

    def _markalar(self) -> list[str]:
        return list(self.katalog.keys())

    def _modeller(self, marka: str) -> list[str]:
        return self.katalog.get(marka, ["Standart"])

    def _tablo_stili_kur(self) -> None:
        stil = ttk.Style()
        stil.theme_use("clam")
        stil.configure("Arac.Treeview", background=ARKAPLAN, foreground="#e2e8f0", fieldbackground=ARKAPLAN, rowheight=29, borderwidth=0, font=("Segoe UI", 10))
        stil.configure("Arac.Treeview.Heading", background=YUZEY, foreground=VURGU, font=("Segoe UI", 10, "bold"), borderwidth=1)
        stil.map("Arac.Treeview", background=[("selected", HOVER)], foreground=[("selected", "#ffffff")])

    # ------------------------------------------------------------------
    # ÜST BAŞLIK VE CANLI VERİTABANI ROZETLERİ
    # ------------------------------------------------------------------
    def _ust_baslik_kur(self) -> None:
        ust = ctk.CTkFrame(self, fg_color=KART, border_color=KENAR, border_width=1, corner_radius=12)
        ust.pack(fill="x", padx=18, pady=(12, 8))

        logo_yol = os.path.join(self.cikti_klasoru, "arac_logo.png")
        if os.path.exists(logo_yol):
            with Image.open(logo_yol) as lg:
                kopya = lg.copy()
            logo_img = ctk.CTkImage(light_image=kopya, dark_image=kopya, size=(44, 44))
            lbl_logo = ctk.CTkLabel(ust, image=logo_img, text="")
            lbl_logo.image = logo_img
            lbl_logo.pack(side="left", padx=(16, 4), pady=10)

        sol = ctk.CTkFrame(ust, fg_color="transparent")
        sol.pack(side="left", padx=10, pady=10)
        ctk.CTkLabel(sol, text="İkinci El Araç Fiyat Analizi ve Canlı Tahmin Sistemi", font=ctk.CTkFont(size=19, weight="bold")).pack(anchor="w")
        self.lbl_alt_durum = ctk.CTkLabel(sol, text="", font=ctk.CTkFont(size=12), text_color=SOLUK)
        self.lbl_alt_durum.pack(anchor="w")

        sag = ctk.CTkFrame(ust, fg_color="transparent")
        sag.pack(side="right", padx=14, pady=10)
        self.lbl_ilan = self._rozet(sag, "SQLite Veritabanı")
        self.lbl_canli = self._rozet(sag, "Canlı Web İlanı", renk=BASARI)
        self.lbl_r2 = self._rozet(sag, "Model Başarısı (R²)")
        self.lbl_mae = self._rozet(sag, "Ort. Hata (MAE)")
        self._rozetleri_guncelle()

    def _rozet(self, ebeveyn: ctk.CTkFrame, baslik: str, renk: str = VURGU) -> ctk.CTkLabel:
        kart = ctk.CTkFrame(ebeveyn, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=10)
        kart.pack(side="left", padx=5)
        ctk.CTkLabel(kart, text=baslik, font=ctk.CTkFont(size=11), text_color=SOLUK).pack(padx=12, pady=(5, 0))
        etiket = ctk.CTkLabel(kart, text="", font=ctk.CTkFont(size=14, weight="bold"), text_color=renk)
        etiket.pack(padx=12, pady=(0, 5))
        return etiket

    def _rozetleri_guncelle(self) -> None:
        ist = veritabani_istatistikleri(self.db_yolu)
        self.lbl_ilan.configure(text=f"{len(self.temiz_df)} Araç")
        self.lbl_canli.configure(text=f"{ist['canli_ilan']} Gerçek İlan")
        self.lbl_r2.configure(text=f"%{self.skorlar['r2'] * 100:.1f} ({self.skorlar['r2']:.3f})")
        self.lbl_mae.configure(text=f"± {_tl(self.skorlar['mae'])}")

        son_sync = ist["son_senkronizasyon"] or "Henüz çekilmedi"
        kur_bilgi = f"  •  USD: {ist['usd_kuru']:.2f} TL | EUR: {ist['eur_kuru']:.2f} TL" if ist["usd_kuru"] > 0 else ""
        self.lbl_alt_durum.configure(text=f"SQLite Bağlı (arac_piyasasi.db)  •  Son Canlı Güncelleme: {son_sync}{kur_bilgi}")

    # ------------------------------------------------------------------
    # SEKMELER
    # ------------------------------------------------------------------
    def _sekmeleri_kur(self) -> None:
        self.sekmeler = ctk.CTkTabview(
            self,
            fg_color=KART,
            segmented_button_fg_color=YUZEY,
            segmented_button_selected_color=ANA,
            segmented_button_selected_hover_color=HOVER,
            border_color=KENAR,
            border_width=1,
            corner_radius=12,
        )
        self.sekmeler.pack(fill="both", expand=True, padx=18, pady=(0, 14))

        self.sekme_tahmin = self.sekmeler.add("Canlı Fiyat Tahmini")
        self.sekme_sorgu = self.sekmeler.add("İlan Sorgula & Filtrele")
        self.sekme_canli = self.sekmeler.add("Canlı Veri & Veritabanı")
        self.sekme_ekle = self.sekmeler.add("Yeni İlan Ekle")
        self.sekme_grafik = self.sekmeler.add("Analiz Grafikleri")

        self._tahmin_sekmesi_kur()
        self._sorgu_sekmesi_kur()
        self._canli_sekmesi_kur()
        self._ekle_sekmesi_kur()
        self._grafik_sekmesi_kur()

    def _giris_satiri(self, ebeveyn: ctk.CTkFrame, etiket: str, varsayilan: str) -> ctk.CTkEntry:
        satir = ctk.CTkFrame(ebeveyn, fg_color="transparent")
        satir.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(satir, text=etiket, width=140, anchor="w", font=ctk.CTkFont(size=13)).pack(side="left")
        giris = ctk.CTkEntry(satir, fg_color=ARKAPLAN, border_color=KENAR, height=33)
        giris.insert(0, varsayilan)
        giris.pack(side="right", fill="x", expand=True)
        return giris

    def _secim_satiri(self, ebeveyn: ctk.CTkFrame, etiket: str, secenekler: list[str], varsayilan: str, komut=None) -> ctk.CTkOptionMenu:
        satir = ctk.CTkFrame(ebeveyn, fg_color="transparent")
        satir.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(satir, text=etiket, width=140, anchor="w", font=ctk.CTkFont(size=13)).pack(side="left")
        menu = ctk.CTkOptionMenu(satir, values=secenekler, fg_color=ARKAPLAN, button_color=ANA, button_hover_color=HOVER, height=33, command=komut)
        menu.set(varsayilan if varsayilan in secenekler else secenekler[0])
        menu.pack(side="right", fill="x", expand=True)
        return menu

    # ------------------------------------------------------------------
    # 1. SEKME: CANLI FİYAT TAHMİNİ
    # ------------------------------------------------------------------
    def _tahmin_sekmesi_kur(self) -> None:
        alan = ctk.CTkFrame(self.sekme_tahmin, fg_color="transparent")
        alan.pack(fill="both", expand=True, padx=10, pady=10)
        alan.grid_columnconfigure(0, weight=5)
        alan.grid_columnconfigure(1, weight=7)
        alan.grid_rowconfigure(0, weight=1)

        form = ctk.CTkFrame(alan, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=12)
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        ctk.CTkLabel(form, text="Araç Özelliklerini Giriniz", font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", padx=20, pady=(14, 8))

        varsayilan_marka = "Volkswagen" if "Volkswagen" in self._markalar() else self._markalar()[0]
        varsayilan_model = "Passat" if "Passat" in self._modeller(varsayilan_marka) else self._modeller(varsayilan_marka)[0]

        self.cmb_t_marka = self._secim_satiri(form, "Marka:", self._markalar(), varsayilan_marka, komut=self._tahmin_marka_degisti)
        self.cmb_t_model = self._secim_satiri(form, "Model / Seri:", self._modeller(varsayilan_marka), varsayilan_model)
        self.ent_t_yil = self._giris_satiri(form, "Model Yılı:", str(guncel_yil() - 4))
        self.ent_t_km = self._giris_satiri(form, "Kilometre (km):", "65000")
        self.cmb_t_vites = self._secim_satiri(form, "Vites Tipi:", VITESLER, "Otomatik")
        self.cmb_t_yakit = self._secim_satiri(form, "Yakıt Tipi:", YAKITLAR, "Benzin")
        self.ent_t_hasar = self._giris_satiri(form, "Hasar Kaydı (TL):", "0")

        ctk.CTkButton(
            form,
            text="Fiyatı Tahmin Et ve Canlı Piyasayla Kıyasla",
            fg_color=ANA,
            hover_color=HOVER,
            height=42,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._tahmin_hesapla,
        ).pack(fill="x", padx=20, pady=(16, 14))

        sonuc = ctk.CTkFrame(alan, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=12)
        sonuc.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(sonuc, text="Yapay Zeka Canlı Değerleme Raporu", font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", padx=24, pady=(18, 4))
        self.lbl_arac_ozet = ctk.CTkLabel(sonuc, text="", font=ctk.CTkFont(size=13, weight="bold"), text_color=ALTIN)
        self.lbl_arac_ozet.pack(anchor="w", padx=24, pady=(0, 12))

        fiyat_kutu = ctk.CTkFrame(sonuc, fg_color=ARKAPLAN, border_color=ANA, border_width=1, corner_radius=12)
        fiyat_kutu.pack(fill="x", padx=24, pady=6)
        ctk.CTkLabel(fiyat_kutu, text="TAHMİNİ GÜNCEL PİYASA DEĞERİ", font=ctk.CTkFont(size=12, weight="bold"), text_color=SOLUK).pack(pady=(14, 2))
        self.lbl_tahmin = ctk.CTkLabel(fiyat_kutu, text="", font=ctk.CTkFont(size=34, weight="bold"), text_color=BASARI)
        self.lbl_tahmin.pack(pady=2)
        self.lbl_aralik = ctk.CTkLabel(fiyat_kutu, text="", font=ctk.CTkFont(size=13), text_color=VURGU)
        self.lbl_aralik.pack(pady=(2, 14))

        kutu = ctk.CTkFrame(sonuc, fg_color=KART, border_color=KENAR, border_width=1, corner_radius=12)
        kutu.pack(fill="both", expand=True, padx=24, pady=16)
        ctk.CTkLabel(kutu, text="SQLite Veritabanındaki Benzer Araçlarla Karşılaştırma", font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=18, pady=(14, 8))

        self.lbl_b_adet = ctk.CTkLabel(kutu, text="", font=ctk.CTkFont(size=13))
        self.lbl_b_adet.pack(anchor="w", padx=18, pady=3)
        self.lbl_b_fiyat = ctk.CTkLabel(kutu, text="", font=ctk.CTkFont(size=13))
        self.lbl_b_fiyat.pack(anchor="w", padx=18, pady=3)
        self.lbl_b_km = ctk.CTkLabel(kutu, text="", font=ctk.CTkFont(size=13))
        self.lbl_b_km.pack(anchor="w", padx=18, pady=3)
        self.lbl_yorum = ctk.CTkLabel(kutu, text="", font=ctk.CTkFont(size=13, weight="bold"), text_color=VURGU, wraplength=540, justify="left")
        self.lbl_yorum.pack(anchor="w", padx=18, pady=(10, 12))

        self._tahmin_hesapla()

    def _tahmin_marka_degisti(self, secilen_marka: str) -> None:
        yeni_modeller = self._modeller(secilen_marka)
        self.cmb_t_model.configure(values=yeni_modeller)
        self.cmb_t_model.set(yeni_modeller[0])

    def _tahmin_hesapla(self) -> None:
        maks_yil = guncel_yil() + 1
        try:
            yil = int(self.ent_t_yil.get().strip())
            km = float(self.ent_t_km.get().strip().replace(".", ""))
            hasar = float(self.ent_t_hasar.get().strip().replace(".", ""))
            if not (1990 <= yil <= maks_yil) or km < 0 or hasar < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Geçersiz Giriş", f"Model yılı (1990-{maks_yil}), kilometre ve hasar kaydını sayısal giriniz.")
            return

        arac = {
            "marka": self.cmb_t_marka.get(),
            "model": self.cmb_t_model.get(),
            "yil": yil,
            "km": km,
            "vites": self.cmb_t_vites.get(),
            "yakit": self.cmb_t_yakit.get(),
            "hasar_kaydi": hasar,
        }
        rapor = self.fiyat_modeli.detayli_tahmin_et(arac, self.temiz_df)
        canli_not = f" ({rapor['canli_benzer_adet']} tanesi canlı web ilanı)" if rapor["canli_benzer_adet"] > 0 else ""

        self.lbl_arac_ozet.configure(text=f"{yil} {arac['marka']} {arac['model']}  •  {_sayi(km)} km  •  {arac['vites']}  •  {arac['yakit']}  •  Hasar: {_tl(hasar)}")
        self.lbl_tahmin.configure(text=_tl(rapor["tahmini_fiyat"]))
        self.lbl_aralik.configure(text=f"Beklenen Piyasa Aralığı (Q1 - Q3):  {_tl(rapor['alt_sinir'])}  —  {_tl(rapor['ust_sinir'])}")
        self.lbl_b_adet.configure(text=f"• İncelenen Benzer İlan Sayısı : {rapor['benzer_adet']} adet {rapor['tam_ad']}{canli_not}")
        self.lbl_b_fiyat.configure(text=f"• Benzer İlanların Ortalama Fiyatı : {_tl(rapor['benzer_ort_fiyat'])}")
        self.lbl_b_km.configure(text=f"• Benzer İlanların Ortalama Km'si : {_sayi(rapor['benzer_ort_km'])} km")
        self.lbl_yorum.configure(text=f"Değerlendirme: {rapor['piyasa_yorumu']}")

    # ------------------------------------------------------------------
    # 2. SEKME: İLAN SORGULA & FİLTRELE (SQLite + GERÇEK WEB LİNKİ)
    # ------------------------------------------------------------------
    def _sorgu_sekmesi_kur(self) -> None:
        bar = ctk.CTkFrame(self.sekme_sorgu, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=10)
        bar.pack(fill="x", padx=10, pady=8)

        ust = ctk.CTkFrame(bar, fg_color="transparent")
        ust.pack(fill="x", padx=12, pady=(10, 6))
        self.cmb_f_kaynak = self._filtre_menu(ust, "Kaynak:", KAYNAKLAR, genislik=175)
        self.cmb_f_marka = self._filtre_menu(ust, "Marka:", ["Tümü"] + self._markalar(), komut=self._filtre_marka_degisti)
        self.cmb_f_model = self._filtre_menu(ust, "Model:", ["Tümü"])
        self.cmb_f_vites = self._filtre_menu(ust, "Vites:", ["Tümü"] + VITESLER, genislik=120)
        self.cmb_f_yakit = self._filtre_menu(ust, "Yakıt:", ["Tümü"] + YAKITLAR, genislik=110)

        alt = ctk.CTkFrame(bar, fg_color="transparent")
        alt.pack(fill="x", padx=12, pady=(2, 10))
        self.ent_f_yil = self._filtre_giris(alt, "Min. Yıl:", "Örn: 2019")
        self.ent_f_km = self._filtre_giris(alt, "Maks. Km:", "Örn: 120000")
        self.ent_f_butce = self._filtre_giris(alt, "Maks. Bütçe (TL):", "Örn: 1600000")

        ctk.CTkButton(alt, text="Sorgula", width=105, fg_color=ANA, hover_color=HOVER, font=ctk.CTkFont(weight="bold"), command=self._tabloyu_filtrele).pack(side="left", padx=(10, 6))
        ctk.CTkButton(alt, text="Sıfırla", width=85, fg_color="#334155", hover_color="#475569", command=self._filtreleri_sifirla).pack(side="left", padx=4)

        cerceve = ctk.CTkFrame(self.sekme_sorgu, fg_color=ARKAPLAN, corner_radius=10)
        cerceve.pack(fill="both", expand=True, padx=10, pady=4)

        basliklar = [
            ("no", "#", 45),
            ("kaynak", "Veri Kaynağı", 130),
            ("marka", "Marka", 105),
            ("model", "Model / Seri", 115),
            ("yil", "Yıl", 65),
            ("km", "Kilometre", 105),
            ("vites", "Vites", 105),
            ("yakit", "Yakıt", 85),
            ("hasar", "Hasar Kaydı", 105),
            ("fiyat", "İlan Fiyatı", 130),
        ]
        self.tablo = ttk.Treeview(cerceve, columns=[b[0] for b in basliklar], show="headings", style="Arac.Treeview")
        for kod, metin, genislik in basliklar:
            self.tablo.heading(kod, text=metin)
            self.tablo.column(kod, width=genislik, anchor="center")

        kaydirma = ttk.Scrollbar(cerceve, orient="vertical", command=self.tablo.yview)
        self.tablo.configure(yscrollcommand=kaydirma.set)
        self.tablo.pack(side="left", fill="both", expand=True)
        kaydirma.pack(side="right", fill="y")
        self.tablo.bind("<Double-1>", lambda _: self._secili_araci_aktar())

        alt_bar = ctk.CTkFrame(self.sekme_sorgu, fg_color="transparent")
        alt_bar.pack(fill="x", padx=12, pady=(4, 6))
        self.lbl_sorgu = ctk.CTkLabel(alt_bar, text="", font=ctk.CTkFont(size=13, weight="bold"), text_color=VURGU)
        self.lbl_sorgu.pack(side="left")

        ctk.CTkButton(alt_bar, text="Tahmin Ekranına Aktar (Çift Tık)", fg_color=BASARI, hover_color=BASARI_HOVER, height=32, command=self._secili_araci_aktar).pack(side="right", padx=(8, 0))
        ctk.CTkButton(alt_bar, text="Seçili Canlı İlanı Web Tarayıcısında Aç", fg_color=ANA, hover_color=HOVER, height=32, command=self._secili_ilani_webde_ac).pack(side="right")

        self._tabloyu_filtrele()

    def _filtre_marka_degisti(self, secilen_marka: str) -> None:
        secenekler = ["Tümü"] if secilen_marka == "Tümü" else ["Tümü"] + self._modeller(secilen_marka)
        self.cmb_f_model.configure(values=secenekler)
        self.cmb_f_model.set("Tümü")

    def _filtre_menu(self, ebeveyn: ctk.CTkFrame, etiket: str, secenekler: list[str], komut=None, genislik: int = 130) -> ctk.CTkOptionMenu:
        ctk.CTkLabel(ebeveyn, text=etiket, font=ctk.CTkFont(size=12)).pack(side="left", padx=3)
        menu = ctk.CTkOptionMenu(ebeveyn, values=secenekler, width=genislik, height=30, fg_color=ARKAPLAN, button_color=ANA, button_hover_color=HOVER, command=komut)
        menu.set("Tümü")
        menu.pack(side="left", padx=(0, 10))
        return menu

    def _filtre_giris(self, ebeveyn: ctk.CTkFrame, etiket: str, ipucu: str) -> ctk.CTkEntry:
        ctk.CTkLabel(ebeveyn, text=etiket, font=ctk.CTkFont(size=12)).pack(side="left", padx=3)
        giris = ctk.CTkEntry(ebeveyn, placeholder_text=ipucu, width=125, height=30, fg_color=ARKAPLAN, border_color=KENAR)
        giris.pack(side="left", padx=(0, 12))
        return giris

    def _opsiyonel_sayi(self, giris: ctk.CTkEntry) -> float | None:
        metin = giris.get().strip().replace(".", "")
        return float(metin) if metin else None

    def _tabloyu_filtrele(self) -> None:
        try:
            min_yil = self._opsiyonel_sayi(self.ent_f_yil)
            maks_km = self._opsiyonel_sayi(self.ent_f_km)
            maks_butce = self._opsiyonel_sayi(self.ent_f_butce)
        except ValueError:
            messagebox.showwarning("Geçersiz Filtre", "Yıl, kilometre ve bütçe alanlarına yalnızca sayı giriniz.")
            return

        filtreli = arac_sorgula(
            self.temiz_df,
            marka=self.cmb_f_marka.get(),
            model=self.cmb_f_model.get(),
            vites=self.cmb_f_vites.get(),
            yakit=self.cmb_f_yakit.get(),
            min_yil=int(min_yil) if min_yil is not None else None,
            maks_km=maks_km,
            maks_fiyat=maks_butce,
            kaynak=self.cmb_f_kaynak.get(),
        )

        self.tablo.delete(*self.tablo.get_children())
        self.satir_url_haritasi.clear()

        for i, s in filtreli.iterrows():
            satir_id = f"row_{i}"
            self.satir_url_haritasi[satir_id] = str(s.get("ilan_url") or "")
            self.tablo.insert(
                "",
                "end",
                iid=satir_id,
                values=(
                    i + 1,
                    s.get("kaynak", "Piyasa Havuzu"),
                    s["marka"],
                    s["model"],
                    int(s["yil"]),
                    f"{_sayi(s['km'])} km",
                    s["vites"],
                    s["yakit"],
                    _tl(s["hasar_kaydi"]),
                    _tl(s["fiyat"]),
                ),
            )

        if len(filtreli):
            self.lbl_sorgu.configure(text=f"Bulunan İlan: {len(filtreli)} adet  •  Filtre Ortalama Fiyatı: {_tl(filtreli['fiyat'].mean())}")
        else:
            self.lbl_sorgu.configure(text="Kriterlere uygun araç ilanı bulunamadı.")

    def _filtreleri_sifirla(self) -> None:
        self.cmb_f_kaynak.set("Tümü")
        self.cmb_f_marka.set("Tümü")
        self._filtre_marka_degisti("Tümü")
        self.cmb_f_vites.set("Tümü")
        self.cmb_f_yakit.set("Tümü")
        for giris in (self.ent_f_yil, self.ent_f_km, self.ent_f_butce):
            giris.delete(0, tk.END)
        self._tabloyu_filtrele()

    def _secili_araci_aktar(self) -> None:
        secim = self.tablo.selection()
        if not secim:
            messagebox.showinfo("Bilgi", "Lütfen önce tablodan bir araç satırı seçiniz.")
            return
        d = self.tablo.item(secim[0], "values")
        marka, seri = str(d[2]), str(d[3])
        if marka in self._markalar():
            self.cmb_t_marka.set(marka)
            self._tahmin_marka_degisti(marka)
        if seri in self._modeller(marka):
            self.cmb_t_model.set(seri)

        for giris, metin in [
            (self.ent_t_yil, str(d[4])),
            (self.ent_t_km, str(d[5]).replace(" km", "").replace(".", "")),
            (self.ent_t_hasar, str(d[8]).replace(" TL", "").replace(".", "")),
        ]:
            giris.delete(0, tk.END)
            giris.insert(0, metin)
        self.cmb_t_vites.set(str(d[6]))
        self.cmb_t_yakit.set(str(d[7]))
        self.sekmeler.set("Canlı Fiyat Tahmini")
        self._tahmin_hesapla()

    def _secili_ilani_webde_ac(self) -> None:
        secim = self.tablo.selection()
        if not secim:
            messagebox.showinfo("Bilgi", "Lütfen önce tablodan canlı bir web ilanı seçiniz.")
            return
        url = self.satir_url_haritasi.get(secim[0], "")
        if not url.startswith("http"):
            messagebox.showinfo("Bilgi", "Seçilen kayıt yerel veritabanı ilanıdır. 'Kaynak: Sadece Canlı Web İlanları' seçerek gerçek web ilanlarını açabilirsiniz.")
            return
        webbrowser.open(url)

    # ------------------------------------------------------------------
    # 3. SEKME: CANLI VERİ ÇEKME & SQLITE VERİTABANI MERKEZİ
    # ------------------------------------------------------------------
    def _canli_sekmesi_kur(self) -> None:
        ust_panel = ctk.CTkFrame(self.sekme_canli, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=12)
        ust_panel.pack(fill="x", padx=12, pady=(10, 8))

        baslik_satir = ctk.CTkFrame(ust_panel, fg_color="transparent")
        baslik_satir.pack(fill="x", padx=18, pady=(14, 8))

        sol_bilgi = ctk.CTkFrame(baslik_satir, fg_color="transparent")
        sol_bilgi.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            sol_bilgi,
            text="Canlı Web Veri Çekme, SQLite Veritabanı ve Otomatik Model Yenileme Merkezi",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w")
        ctk.CTkLabel(
            sol_bilgi,
            text="Araba.com (Carvak) ve Otomerkezi.net üzerinden anlık Türkiye ilanlarını ve USD/EUR kurunu çeker; SQLite UPSERT ile fiyat değişimlerini izler ve modeli yeniden eğitir.",
            font=ctk.CTkFont(size=12),
            text_color=SOLUK,
        ).pack(anchor="w", pady=(2, 0))

        self.btn_canli_cek = ctk.CTkButton(
            baslik_satir,
            text="Şimdi Canlı Sitelerden Veri Çek ve Yapay Zekayı Güncelle",
            fg_color=BASARI,
            hover_color=BASARI_HOVER,
            height=42,
            width=370,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda: self._canli_senkronizasyon_baslat(otomatik=False),
        )
        self.btn_canli_cek.pack(side="right", padx=(12, 0))

        self.ilerleme_cubugu = ctk.CTkProgressBar(ust_panel, fg_color=ARKAPLAN, progress_color=ANA, height=12)
        self.ilerleme_cubugu.pack(fill="x", padx=18, pady=(4, 4))
        self.ilerleme_cubugu.set(0.0)

        self.lbl_canli_durum = ctk.CTkLabel(
            ust_panel,
            text="Hazır • Uygulama 24 saatten eski veriyi açılışta otomatik yeniler (6-8 ay sonra da güncel kalır).",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=VURGU,
        )
        self.lbl_canli_durum.pack(anchor="w", padx=18, pady=(0, 12))

        # 4'lü Bilgi Kartları
        kartlar = ctk.CTkFrame(self.sekme_canli, fg_color="transparent")
        kartlar.pack(fill="x", padx=12, pady=4)
        for i in range(4):
            kartlar.grid_columnconfigure(i, weight=1)

        self.lbl_db_kart1 = self._bilgi_karti(kartlar, 0, "SQLite İlişkisel Veritabanı")
        self.lbl_db_kart2 = self._bilgi_karti(kartlar, 1, "Canlı Web İlan Havuzu")
        self.lbl_db_kart3 = self._bilgi_karti(kartlar, 2, "Canlı Döviz & Piyasa Endeksi")
        self.lbl_db_kart4 = self._bilgi_karti(kartlar, 3, "Yaşam Döngüsü (6-8 Ay Sonra)")

        # Geçmiş Senkronizasyon Tablosu
        ctk.CTkLabel(
            self.sekme_canli,
            text="SQLite Senkronizasyon ve Yapay Zeka Model Evrim Geçmişi (senkronizasyon_gecmisi tablosu)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=14, pady=(10, 4))

        gecmis_cerceve = ctk.CTkFrame(self.sekme_canli, fg_color=ARKAPLAN, corner_radius=10)
        gecmis_cerceve.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        g_basliklar = [
            ("id", "#", 45),
            ("tarih", "Senkronizasyon Tarihi", 155),
            ("kaynak", "Canlı Kaynaklar", 210),
            ("cekilen", "Çekilen İlan", 95),
            ("yeni", "Yeni Eklenen", 95),
            ("degisen", "Fiyatı Değişen", 105),
            ("kur", "USD / EUR", 145),
            ("ort", "Piyasa Ort. Fiyat", 135),
            ("r2", "Model R²", 90),
        ]
        self.tablo_gecmis = ttk.Treeview(gecmis_cerceve, columns=[b[0] for b in g_basliklar], show="headings", style="Arac.Treeview")
        for kod, metin, genislik in g_basliklar:
            self.tablo_gecmis.heading(kod, text=metin)
            self.tablo_gecmis.column(kod, width=genislik, anchor="center")
        self.tablo_gecmis.pack(fill="both", expand=True)

        self._veritabani_panelini_yenile()

    def _bilgi_karti(self, ebeveyn: ctk.CTkFrame, sutun: int, baslik: str) -> ctk.CTkLabel:
        k = ctk.CTkFrame(ebeveyn, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=10)
        k.grid(row=0, column=sutun, sticky="nsew", padx=5, pady=4)
        ctk.CTkLabel(k, text=baslik, font=ctk.CTkFont(size=12, weight="bold"), text_color=ALTIN).pack(anchor="w", padx=14, pady=(10, 4))
        icerik = ctk.CTkLabel(k, text="", font=ctk.CTkFont(size=12), text_color="#e2e8f0", justify="left")
        icerik.pack(anchor="w", padx=14, pady=(0, 10))
        return icerik

    def _veritabani_panelini_yenile(self) -> None:
        ist = veritabani_istatistikleri(self.db_yolu)
        ort_fiyat = float(self.temiz_df["fiyat"].mean()) if len(self.temiz_df) else 0.0

        self.lbl_db_kart1.configure(
            text=f"Dosya: data/arac_piyasasi.db\nToplam Aktif Kayıt: {ist['toplam_ilan']} araç\nİzlenen Fiyat Değişimi: {ist['fiyat_degisim_sayisi']}"
        )
        self.lbl_db_kart2.configure(
            text=f"Canlı Çekilen: {ist['canli_ilan']} gerçek ilan\nKullanıcı Eklenen: {ist['kullanici_ilan']} ilan\nToplam Marka Çeşidi: {len(self._markalar())} marka"
        )
        kur_metni = f"USD: {ist['usd_kuru']:.2f} TL | EUR: {ist['eur_kuru']:.2f} TL" if ist["usd_kuru"] > 0 else "İlk canlı çekimde güncellenir"
        self.lbl_db_kart3.configure(
            text=f"{kur_metni}\nGenel Ort. Fiyat: {_tl(ort_fiyat)}\nEnflasyon Kalibrasyonu: Aktif"
        )
        self.lbl_db_kart4.configure(
            text=f"Dinamik Takvim Yılı: {guncel_yil()}\nOtomatik Yenileme: >24 Saat\nBayat İlan Temizliği: >90 Gün"
        )

        self.tablo_gecmis.delete(*self.tablo_gecmis.get_children())
        gecmis_df = senkronizasyon_gecmisini_oku(self.db_yolu, limit=20)
        for _, s in gecmis_df.iterrows():
            kur_str = f"{s['usd_kuru']:.2f} / {s['eur_kuru']:.2f} TL" if s["usd_kuru"] > 0 else "—"
            self.tablo_gecmis.insert(
                "",
                "end",
                values=(
                    int(s["id"]),
                    s["tarih"],
                    s["kaynak_ozeti"],
                    int(s["cekilen_ilan"]),
                    f"+{int(s['yeni_eklenen'])}",
                    int(s["fiyat_guncellenen"]),
                    kur_str,
                    _tl(s["piyasa_ort_fiyat"]),
                    f"%{s['model_r2'] * 100:.1f}",
                ),
            )

    def _baslangic_tazelik_kontrolu(self) -> None:
        if otomatik_guncelleme_gerekli_mi(self.db_yolu, saat_esigi=24):
            self._canli_senkronizasyon_baslat(otomatik=True)

    def _canli_senkronizasyon_baslat(self, otomatik: bool = False) -> None:
        if self.senkronizasyon_aktif:
            return
        self.senkronizasyon_aktif = True
        self.btn_canli_cek.configure(state="disabled", text="Canlı Veriler Çekiliyor ve Model Eğitiliyor...")
        self.ilerleme_cubugu.set(0.05)
        on_ek = "[Otomatik Tazelik Güncellemesi] " if otomatik else ""
        self.lbl_canli_durum.configure(text=f"{on_ek}Türkiye araç platformlarına bağlanılıyor...")

        def arka_plan_gorevi():
            def ilerleme_bildir(oran: float, mesaj: str):
                self.after(0, lambda: self._canli_ilerleme_guncelle(oran, on_ek + mesaj))

            try:
                rapor = canli_piyasayi_senkronize_et(
                    db_yolu=self.db_yolu,
                    csv_yolu=self.veri_yolu,
                    fiyat_modeli=self.fiyat_modeli,
                    model_kayit_yolu=self.model_yolu,
                    ilerleme_cb=ilerleme_bildir,
                )
                grafikleri_olustur(rapor["temiz_df"], cikti_klasoru=self.cikti_klasoru)
                self.after(0, lambda: self._canli_senkronizasyon_bitti(rapor))
            except Exception as hata:
                self.after(0, lambda: self._canli_senkronizasyon_hatasi(str(hata)))

        threading.Thread(target=arka_plan_gorevi, daemon=True).start()

    def _canli_ilerleme_guncelle(self, oran: float, mesaj: str) -> None:
        self.ilerleme_cubugu.set(max(0.0, min(1.0, oran)))
        self.lbl_canli_durum.configure(text=mesaj)

    def _katalog_menulerini_yenile(self) -> None:
        self.katalog = dinamik_marka_modelleri(self.temiz_df)
        markalar = self._markalar()

        for cmb_m, cmb_s in [(self.cmb_t_marka, self.cmb_t_model), (self.cmb_e_marka, self.cmb_e_model)]:
            mevcut_m = cmb_m.get()
            cmb_m.configure(values=markalar)
            secili_m = mevcut_m if mevcut_m in markalar else markalar[0]
            cmb_m.set(secili_m)
            modeller = self._modeller(secili_m)
            mevcut_s = cmb_s.get()
            cmb_s.configure(values=modeller)
            cmb_s.set(mevcut_s if mevcut_s in modeller else modeller[0])

        self.cmb_f_marka.configure(values=["Tümü"] + markalar)

    def _canli_senkronizasyon_bitti(self, rapor: dict) -> None:
        self.senkronizasyon_aktif = False
        self.btn_canli_cek.configure(state="normal", text="Şimdi Canlı Sitelerden Veri Çek ve Yapay Zekayı Güncelle")
        self.ilerleme_cubugu.set(1.0)

        self.temiz_df = rapor["temiz_df"]
        self.skorlar = rapor["skorlar"]
        self._katalog_menulerini_yenile()
        self._rozetleri_guncelle()
        self._veritabani_panelini_yenile()
        self._tabloyu_filtrele()
        self._tahmin_hesapla()
        self._secili_grafigi_goster(self.seg_grafik.get())

        if rapor["basarili"]:
            self.lbl_canli_durum.configure(
                text=f"Tamamlandı! {rapor['kaynak_ozeti']} üzerinden {rapor['cekilen_ilan']} canlı ilan çekildi "
                f"(+{rapor['yeni_eklenen']} yeni, {rapor['fiyat_guncellenen']} fiyat değişimi) ve model yeniden eğitildi."
            )
        else:
            self.lbl_canli_durum.configure(text="İnternet bağlantısına ulaşılamadı; yerel SQLite veritabanı ile çalışmaya devam ediliyor.")

    def _canli_senkronizasyon_hatasi(self, hata_mesaji: str) -> None:
        self.senkronizasyon_aktif = False
        self.btn_canli_cek.configure(state="normal", text="Şimdi Canlı Sitelerden Veri Çek ve Yapay Zekayı Güncelle")
        self.lbl_canli_durum.configure(text=f"Çevrimdışı mod (Yerel SQLite aktif): {hata_mesaji}")

    # ------------------------------------------------------------------
    # 4. SEKME: YENİ İLAN EKLE (SQLITE + CSV)
    # ------------------------------------------------------------------
    def _ekle_sekmesi_kur(self) -> None:
        kart = ctk.CTkFrame(self.sekme_ekle, fg_color=YUZEY, border_color=KENAR, border_width=1, corner_radius=12)
        kart.pack(expand=True, fill="x", padx=140, pady=12)

        ctk.CTkLabel(kart, text="SQLite Veritabanına ve CSV'ye Yeni Araç İlanı Ekle", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w", padx=28, pady=(14, 2))
        ctk.CTkLabel(kart, text="Eklenen kayıt hem data/arac_piyasasi.db veritabanına hem araclar.csv dosyasına yazılır ve model anında güncellenir.", font=ctk.CTkFont(size=12), text_color=SOLUK).pack(anchor="w", padx=28, pady=(0, 8))

        varsayilan_m = "Toyota" if "Toyota" in self._markalar() else self._markalar()[0]
        varsayilan_s = "Corolla" if "Corolla" in self._modeller(varsayilan_m) else self._modeller(varsayilan_m)[0]

        self.cmb_e_marka = self._secim_satiri(kart, "Marka:", self._markalar(), varsayilan_m, komut=self._ekle_marka_degisti)
        self.cmb_e_model = self._secim_satiri(kart, "Model / Seri:", self._modeller(varsayilan_m), varsayilan_s)
        self.ent_e_yil = self._giris_satiri(kart, "Model Yılı:", str(guncel_yil() - 3))
        self.ent_e_km = self._giris_satiri(kart, "Kilometre (km):", "42000")
        self.cmb_e_vites = self._secim_satiri(kart, "Vites Tipi:", VITESLER, "Otomatik")
        self.cmb_e_yakit = self._secim_satiri(kart, "Yakıt Tipi:", YAKITLAR, "Hibrit")
        self.ent_e_hasar = self._giris_satiri(kart, "Hasar Kaydı (TL):", "0")
        self.ent_e_fiyat = self._giris_satiri(kart, "İlan Fiyatı (TL):", "1520000")

        butonlar = ctk.CTkFrame(kart, fg_color="transparent")
        butonlar.pack(fill="x", padx=20, pady=(12, 8))
        ctk.CTkButton(butonlar, text="Modelin Önerdiği Fiyatı Doldur", fg_color="#334155", hover_color="#475569", height=38, command=self._onerilen_fiyati_doldur).pack(side="left", expand=True, fill="x", padx=(0, 8))
        ctk.CTkButton(butonlar, text="SQLite Veritabanına Kaydet ve Modeli Güncelle", fg_color=BASARI, hover_color=BASARI_HOVER, height=38, font=ctk.CTkFont(size=14, weight="bold"), command=self._yeni_ilani_kaydet).pack(side="left", expand=True, fill="x", padx=(8, 0))

        self.lbl_ekle_durum = ctk.CTkLabel(kart, text="", font=ctk.CTkFont(size=13, weight="bold"), text_color=BASARI)
        self.lbl_ekle_durum.pack(pady=(2, 12))

    def _ekle_marka_degisti(self, secilen_marka: str) -> None:
        yeni_modeller = self._modeller(secilen_marka)
        self.cmb_e_model.configure(values=yeni_modeller)
        self.cmb_e_model.set(yeni_modeller[0])

    def _ekle_formu_oku(self) -> dict:
        return {
            "marka": self.cmb_e_marka.get(),
            "model": self.cmb_e_model.get(),
            "yil": int(self.ent_e_yil.get().strip()),
            "km": float(self.ent_e_km.get().strip().replace(".", "")),
            "vites": self.cmb_e_vites.get(),
            "yakit": self.cmb_e_yakit.get(),
            "hasar_kaydi": float(self.ent_e_hasar.get().strip().replace(".", "")),
        }

    def _onerilen_fiyati_doldur(self) -> None:
        try:
            oneri = round(self.fiyat_modeli.tahmin_et(self._ekle_formu_oku()) / 1000) * 1000
            self.ent_e_fiyat.delete(0, tk.END)
            self.ent_e_fiyat.insert(0, str(int(oneri)))
        except ValueError:
            messagebox.showwarning("Uyarı", "Önce model yılı, kilometre ve hasar kaydını sayısal giriniz.")

    def _yeni_ilani_kaydet(self) -> None:
        try:
            kayit = self._ekle_formu_oku()
            kayit["fiyat"] = float(self.ent_e_fiyat.get().strip().replace(".", ""))
            yeni_arac_ekle(self.veri_yolu, kayit, db_yolu=self.db_yolu)
        except ValueError as hata:
            messagebox.showwarning("Geçersiz Veri", f"Kayıt eklenemedi:\n{hata}")
            return

        self.temiz_df = veri_temizle(veritabanindan_df_oku(self.db_yolu))
        self.skorlar = self.fiyat_modeli.egit_ve_degerlendir(self.temiz_df)
        self.fiyat_modeli.kaydet(self.model_yolu)
        grafikleri_olustur(self.temiz_df, cikti_klasoru=self.cikti_klasoru)

        self._katalog_menulerini_yenile()
        self._rozetleri_guncelle()
        self._veritabani_panelini_yenile()
        self._tabloyu_filtrele()
        self._secili_grafigi_goster(self.seg_grafik.get())
        self.lbl_ekle_durum.configure(text=f"Kaydedildi: {kayit['yil']} {kayit['marka']} {kayit['model']} ({_tl(kayit['fiyat'])}) SQLite veritabanına işlendi!")

    # ------------------------------------------------------------------
    # 5. SEKME: ANALİZ GRAFİKLERİ
    # ------------------------------------------------------------------
    def _grafik_sekmesi_kur(self) -> None:
        self.grafikler = {
            "Marka Fiyat Dağılımı (Boxplot)": "marka_fiyat_dagilimi.png",
            "Km - Fiyat İlişkisi (Scatterplot)": "km_fiyat_iliskisi.png",
            "Korelasyon Isı Haritası (Heatmap)": "korelasyon_haritasi.png",
        }
        ilk = next(iter(self.grafikler))
        self.seg_grafik = ctk.CTkSegmentedButton(self.sekme_grafik, values=list(self.grafikler.keys()), selected_color=ANA, selected_hover_color=HOVER, command=self._secili_grafigi_goster)
        self.seg_grafik.pack(pady=10)
        self.seg_grafik.set(ilk)

        kart = ctk.CTkFrame(self.sekme_grafik, fg_color=ARKAPLAN, border_color=KENAR, border_width=1, corner_radius=12)
        kart.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self.lbl_grafik = ctk.CTkLabel(kart, text="")
        self.lbl_grafik.pack(expand=True, pady=8)
        self._secili_grafigi_goster(ilk)

    def _secili_grafigi_goster(self, secenek: str) -> None:
        tam_yol = os.path.join(self.cikti_klasoru, self.grafikler.get(secenek, "marka_fiyat_dagilimi.png"))
        if not os.path.exists(tam_yol):
            grafikleri_olustur(self.temiz_df, cikti_klasoru=self.cikti_klasoru)
        with Image.open(tam_yol) as ham:
            kopya = ham.copy()
        yukseklik = 460
        genislik = int(yukseklik * (kopya.width / kopya.height))
        gorsel = ctk.CTkImage(light_image=kopya, dark_image=kopya, size=(genislik, yukseklik))
        self.lbl_grafik.configure(image=gorsel, text="")
        self.lbl_grafik.image = gorsel


def arayuzu_baslat(
    db_yolu: str,
    veri_yolu: str,
    model_yolu: str,
    cikti_klasoru: str,
    temiz_df: pd.DataFrame,
    fiyat_modeli: AracFiyatModeli,
    skorlar: dict,
) -> None:
    """Masaüstü uygulamasını başlatır."""
    AracAnalizUygulamasi(db_yolu, veri_yolu, model_yolu, cikti_klasoru, temiz_df, fiyat_modeli, skorlar).mainloop()
