# İkinci El Araç Fiyat Analizi ve Canlı Piyasa Tahmin Sistemi

Bu proje, Türkiye ikinci el otomobil piyasasını gerçek zamanlı olarak takip eden, **SQLite ilişkisel veritabanı**, **çok kaynaklı canlı web veri çekme motoru**, **otomatik yeniden eğitilen `RandomForestRegressor` makine öğrenmesi modeli** ve **CustomTkinter masaüstü arayüzüne** sahip uçtan uca bir veri bilimi uygulamasıdır.

---

## Sistem 6-8 Ay Sonra Nasıl Kendini Güncel Tutuyor?

1. **Canlı Web Veri Çekme (`src/canli_veri.py`):** Herkese açık Türkiye ikinci el araç platformlarından (**Araba.com / Carvak** ve **Otomerkezi.net**) güncel araç ilanlarını ve açık döviz servisinden canlı **`USD/TRY` – `EUR/TRY`** kurlarını paralel iş parçacıklarıyla (`ThreadPoolExecutor`) çeker.
2. **SQLite `UPSERT` ve Fiyat Değişim İzleme (`src/veritabani.py`):** Çekilen her ilan tekil `ilan_kodu` ile `data/arac_piyasasi.db` veritabanına yazılır. Aynı ilanın fiyatı değiştiyse eski ve yeni fiyat `fiyat_degisim_gecmisi` tablosuna kaydedilir; yeni çıkan marka ve modeller (*Togg T10X, Mercedes-Benz, Peugeot, Skoda, Elektrikli araçlar* vb.) menülere dinamik olarak dahil edilir.
3. **Otomatik Tazelik ve Yaşlanma Politikası:**
   * Uygulama açıldığında son senkronizasyonun üzerinden **24 saatten fazla geçtiyse** arka planda otomatik canlı veri çekimini başlatır.
   * Piyasadan kalkmış (**90 günden uzun süredir güncellenmeyen**) bayat ilanları otomatik temizler ve referans havuzu canlı web medyan fiyatlarına göre enflasyona kalibre eder.
   * Sabit yıl yerine işletim sisteminin dinamik takvim yılını (`datetime.now().year`) kullanır.
4. **Otomatik Model Yeniden Eğitimi (`src/model.py`):** Her canlı senkronizasyon sonrasında `RandomForestRegressor` modeli güncel SQLite veritabanı üzerinde sıfırdan eğitilir, `.joblib` olarak diske kaydedilir ve modelin yeni `R² / MAE` performansı `senkronizasyon_gecmisi` tablosuna işlenir.

---

## Proje Mimarisi

```text
ikinci-el-arac-analiz/
├── main.py                         # Ana akış yöneticisi
├── Baslat.bat                      # Tek tıkla konsolsuz masaüstü başlatıcı
├── requirements.txt                # Kütüphane bağımlılıkları
├── data/
│   ├── arac_piyasasi.db            # SQLite ilişkisel veritabanı (ilanlar, fiyat ve sync geçmişi)
│   ├── arac_fiyat_modeli.joblib    # Kaydedilmiş güncel Random Forest modeli
│   └── araclar.csv                 # Güncel veri setinin CSV yedeği
├── outputs/                        # Otomatik güncellenen PNG analiz grafikleri ve ikonlar
├── src/
│   ├── veritabani.py               # SQLite UPSERT, yaşlanma ve geçmiş tabloları yönetimi
│   ├── canli_veri.py               # Araba.com, Otomerkezi.net ve Döviz API canlı veri motoru
│   ├── veri.py                     # Temizleme, dinamik katalog ve senkronizasyon orkestrasyonu
│   ├── model.py                    # AracFiyatModeli (RandomForestRegressor + Q1-Q3 bandı)
│   ├── utils.py                    # Seaborn & Matplotlib görselleştirme modülü
│   └── arayuz.py                   # 5 sekmeli CustomTkinter masaüstü arayüzü
├── tests/
│   └── test_veri.py                # Pytest birim testleri (SQLite UPSERT, temizleme, model)
└── notebooks/
    └── kesif.ipynb                 # Keşifsel Veri Analizi (EDA) defteri
```

---

## Çalıştırma

* **Masaüstü Uygulaması:** Masaüstündeki **`İkinci El Araç Analiz`** kısayoluna veya `Baslat.bat` dosyasına çift tıklayın.
* **Terminalden Canlı Senkronizasyon + Konsol Özeti:**
  ```powershell
  .\.venv\Scripts\python.exe main.py --cli --sync
  ```
* **Birim Testleri:**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -v
  ```
