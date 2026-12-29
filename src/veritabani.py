"""
SQLite ilişkisel veritabanı yönetim modülü (data/arac_piyasasi.db).
İlanları tekil kodlarıyla (UPSERT) saklar, fiyat değişim geçmişini ve canlı
senkronizasyon/model evrim kayıtlarını kalıcı olarak yönetir.
"""

from datetime import datetime, timedelta
import os
import sqlite3
import pandas as pd


def _simdi_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def baglanti_ac(db_yolu: str) -> sqlite3.Connection:
    """Belirtilen SQLite veritabanına bağlanır ve tabloları hazırlar."""
    if klasor := os.path.dirname(db_yolu):
        os.makedirs(klasor, exist_ok=True)
    conn = sqlite3.connect(db_yolu)
    tablolari_hazirla(conn)
    return conn


def tablolari_hazirla(conn: sqlite3.Connection) -> None:
    """İlanlar, fiyat değişim geçmişi ve senkronizasyon geçmişi tablolarını oluşturur."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS ilanlar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ilan_kodu TEXT UNIQUE NOT NULL,
            marka TEXT NOT NULL,
            model TEXT NOT NULL,
            yil INTEGER NOT NULL,
            km REAL NOT NULL,
            vites TEXT NOT NULL,
            yakit TEXT NOT NULL,
            hasar_kaydi REAL DEFAULT 0,
            fiyat REAL NOT NULL,
            kaynak TEXT NOT NULL,
            ilan_url TEXT DEFAULT '',
            ilk_eklenme_tarihi TEXT NOT NULL,
            son_guncelleme_tarihi TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_ilanlar_marka_model ON ilanlar(marka, model);
        CREATE INDEX IF NOT EXISTS idx_ilanlar_kaynak ON ilanlar(kaynak);

        CREATE TABLE IF NOT EXISTS fiyat_degisim_gecmisi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ilan_kodu TEXT NOT NULL,
            arac_etiketi TEXT NOT NULL,
            eski_fiyat REAL NOT NULL,
            yeni_fiyat REAL NOT NULL,
            degisim_tarihi TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS senkronizasyon_gecmisi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tarih TEXT NOT NULL,
            kaynak_ozeti TEXT NOT NULL,
            cekilen_ilan INTEGER NOT NULL,
            yeni_eklenen INTEGER NOT NULL,
            fiyat_guncellenen INTEGER NOT NULL,
            usd_kuru REAL DEFAULT 0,
            eur_kuru REAL DEFAULT 0,
            piyasa_ort_fiyat REAL DEFAULT 0,
            model_r2 REAL DEFAULT 0,
            model_mae REAL DEFAULT 0
        );
        """
    )
    conn.commit()


def ilanlari_kaydet_veya_guncelle(db_yolu: str, kayitlar: list[dict]) -> dict[str, int]:
    """
    Gelen araç ilanlarını UPSERT mantığıyla SQLite veritabanına yazar.
    - Yeni ilan_kodu ise ekler.
    - Mevcut ilan_kodu ise son_guncelleme_tarihi'ni yeniler; fiyat değiştiyse fiyat geçmişine kaydeder.
    """
    if not kayitlar:
        return {"eklenen": 0, "guncellenen": 0}

    simdi = _simdi_str()
    eklenen = 0
    guncellenen = 0

    with baglanti_ac(db_yolu) as conn:
        cur = conn.cursor()
        for k in kayitlar:
            ilan_kodu = str(k["ilan_kodu"])
            yeni_fiyat = float(k["fiyat"])

            cur.execute("SELECT fiyat, marka, model, yil FROM ilanlar WHERE ilan_kodu = ?", (ilan_kodu,))
            mevcut = cur.fetchone()

            if mevcut is None:
                cur.execute(
                    """
                    INSERT INTO ilanlar (
                        ilan_kodu, marka, model, yil, km, vites, yakit,
                        hasar_kaydi, fiyat, kaynak, ilan_url,
                        ilk_eklenme_tarihi, son_guncelleme_tarihi
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ilan_kodu,
                        str(k["marka"]),
                        str(k["model"]),
                        int(k["yil"]),
                        float(k["km"]),
                        str(k["vites"]),
                        str(k["yakit"]),
                        float(k.get("hasar_kaydi", 0.0)),
                        yeni_fiyat,
                        str(k.get("kaynak", "Canlı Web")),
                        str(k.get("ilan_url", "")),
                        simdi,
                        simdi,
                    ),
                )
                eklenen += 1
            else:
                eski_fiyat = float(mevcut[0])
                if abs(eski_fiyat - yeni_fiyat) >= 500:
                    etiket = f"{mevcut[3]} {mevcut[1]} {mevcut[2]}"
                    cur.execute(
                        """
                        INSERT INTO fiyat_degisim_gecmisi (
                            ilan_kodu, arac_etiketi, eski_fiyat, yeni_fiyat, degisim_tarihi
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (ilan_kodu, etiket, eski_fiyat, yeni_fiyat, simdi),
                    )
                    guncellenen += 1

                cur.execute(
                    """
                    UPDATE ilanlar
                    SET km = ?, fiyat = ?, ilan_url = ?, son_guncelleme_tarihi = ?
                    WHERE ilan_kodu = ?
                    """,
                    (float(k["km"]), yeni_fiyat, str(k.get("ilan_url", "")), simdi, ilan_kodu),
                )
        conn.commit()

    return {"eklenen": eklenen, "guncellenen": guncellenen}


def eski_ilanlari_temizle(db_yolu: str, gun_limiti: int = 90) -> int:
    """
    Sistem 6-8 ay sonra açıldığında piyasadan kalkmış (90 günden uzun süredir
    güncellenmeyen) eski ilanları temizleyerek modelin güncel fiyatlarla kalmasını sağlar.
    """
    esik_tarih = (datetime.now() - timedelta(days=gun_limiti)).strftime("%Y-%m-%d %H:%M:%S")
    with baglanti_ac(db_yolu) as conn:
        cur = conn.execute(
            "DELETE FROM ilanlar WHERE son_guncelleme_tarihi < ? AND kaynak != 'Kullanıcı İlanı'",
            (esik_tarih,),
        )
        silinen = cur.rowcount
        conn.commit()
    return max(0, silinen)


def temel_havuzu_piyasaya_kalibre_et(db_yolu: str) -> float:
    """
    Canlı web ilanlarının marka ve model bazlı yaşa-uyumlu fiyatlarını referans alarak
    temel piyasa havuzundaki kayıtları güncel gerçek piyasa seviyesine birebir kalibre eder.
    """
    aktif_yil = datetime.now().year
    with baglanti_ac(db_yolu) as conn:
        canli_df = pd.read_sql_query(
            "SELECT marka, model, yil, fiyat FROM ilanlar WHERE kaynak LIKE 'Canlı:%'", conn
        )
        havuz_df = pd.read_sql_query(
            "SELECT id, marka, model, yil, fiyat FROM ilanlar WHERE kaynak = 'Piyasa Havuzu'", conn
        )

        if len(canli_df) < 20 or len(havuz_df) == 0:
            return 1.0

        # Yaş etkisinden arındırılmış tahmini sıfır-yaş taban eşdeğeri üzerinden marka/model oranları
        canli_yas = (aktif_yil - canli_df["yil"]).clip(lower=0, upper=18)
        havuz_yas = (aktif_yil - havuz_df["yil"]).clip(lower=0, upper=18)
        canli_df["baz"] = canli_df["fiyat"] / (1.0 - canli_yas * 0.033).clip(lower=0.38)
        havuz_df["baz"] = havuz_df["fiyat"] / (1.0 - havuz_yas * 0.033).clip(lower=0.38)

        canli_model_med = canli_df.groupby(["marka", "model"])["baz"].median().to_dict()
        havuz_model_med = havuz_df.groupby(["marka", "model"])["baz"].median().to_dict()
        canli_marka_med = canli_df.groupby("marka")["baz"].median().to_dict()
        havuz_marka_med = havuz_df.groupby("marka")["baz"].median().to_dict()
        genel_oran = float(canli_df["baz"].median() / max(1.0, havuz_df["baz"].median()))

        simdi = _simdi_str()
        guncellemeler = []
        for s in havuz_df.itertuples(index=False):
            anahtar = (s.marka, s.model)
            if anahtar in canli_model_med and anahtar in havuz_model_med and havuz_model_med[anahtar] > 0:
                oran = canli_model_med[anahtar] / havuz_model_med[anahtar]
            elif s.marka in canli_marka_med and s.marka in havuz_marka_med and havuz_marka_med[s.marka] > 0:
                oran = canli_marka_med[s.marka] / havuz_marka_med[s.marka]
            else:
                oran = genel_oran

            oran = max(0.65, min(2.20, float(oran)))
            yeni_fiyat = round((float(s.fiyat) * oran) / 1000.0) * 1000.0
            guncellemeler.append((max(320_000.0, yeni_fiyat), simdi, int(s.id)))

        conn.executemany(
            "UPDATE ilanlar SET fiyat = ?, son_guncelleme_tarihi = ? WHERE id = ?",
            guncellemeler,
        )
        conn.commit()
        return round(genel_oran, 3)


def veritabanindan_df_oku(db_yolu: str) -> pd.DataFrame:
    """SQLite veritabanındaki tüm aktif ilanları pandas DataFrame olarak döndürür."""
    with baglanti_ac(db_yolu) as conn:
        return pd.read_sql_query(
            """
            SELECT ilan_kodu, marka, model, yil, km, vites, yakit,
                   hasar_kaydi, fiyat, kaynak, ilan_url, son_guncelleme_tarihi
            FROM ilanlar
            ORDER BY id DESC
            """,
            conn,
        )


def senkronizasyon_kaydi_ekle(db_yolu: str, kayit: dict) -> None:
    """Tamamlanan canlı veri çekme ve model güncelleme özetini geçmiş tablosuna kaydeder."""
    with baglanti_ac(db_yolu) as conn:
        conn.execute(
            """
            INSERT INTO senkronizasyon_gecmisi (
                tarih, kaynak_ozeti, cekilen_ilan, yeni_eklenen, fiyat_guncellenen,
                usd_kuru, eur_kuru, piyasa_ort_fiyat, model_r2, model_mae
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _simdi_str(),
                str(kayit.get("kaynak_ozeti", "Araba.com + Otomerkezi")),
                int(kayit.get("cekilen_ilan", 0)),
                int(kayit.get("yeni_eklenen", 0)),
                int(kayit.get("fiyat_guncellenen", 0)),
                float(kayit.get("usd_kuru", 0.0)),
                float(kayit.get("eur_kuru", 0.0)),
                float(kayit.get("piyasa_ort_fiyat", 0.0)),
                float(kayit.get("model_r2", 0.0)),
                float(kayit.get("model_mae", 0.0)),
            ),
        )
        conn.commit()


def senkronizasyon_gecmisini_oku(db_yolu: str, limit: int = 25) -> pd.DataFrame:
    """Geçmiş canlı senkronizasyon ve model performans kayıtlarını döndürür."""
    with baglanti_ac(db_yolu) as conn:
        return pd.read_sql_query(
            f"SELECT * FROM senkronizasyon_gecmisi ORDER BY id DESC LIMIT {int(limit)}",
            conn,
        )


def veritabani_istatistikleri(db_yolu: str) -> dict:
    """Arayüzde gösterilecek canlı veritabanı özet metriklerini döndürür."""
    with baglanti_ac(db_yolu) as conn:
        cur = conn.cursor()
        toplam = cur.execute("SELECT COUNT(*) FROM ilanlar").fetchone()[0]
        canli = cur.execute("SELECT COUNT(*) FROM ilanlar WHERE kaynak LIKE 'Canlı:%'").fetchone()[0]
        kullanici = cur.execute("SELECT COUNT(*) FROM ilanlar WHERE kaynak = 'Kullanıcı İlanı'").fetchone()[0]
        degisim = cur.execute("SELECT COUNT(*) FROM fiyat_degisim_gecmisi").fetchone()[0]
        son_sync = cur.execute(
            "SELECT tarih, usd_kuru, eur_kuru FROM senkronizasyon_gecmisi ORDER BY id DESC LIMIT 1"
        ).fetchone()

    return {
        "toplam_ilan": int(toplam),
        "canli_ilan": int(canli),
        "kullanici_ilan": int(kullanici),
        "fiyat_degisim_sayisi": int(degisim),
        "son_senkronizasyon": son_sync[0] if son_sync else None,
        "usd_kuru": float(son_sync[1]) if son_sync else 0.0,
        "eur_kuru": float(son_sync[2]) if son_sync else 0.0,
    }


def otomatik_guncelleme_gerekli_mi(db_yolu: str, saat_esigi: int = 24) -> bool:
    """
    Hiç canlı web verisi çekilmediyse veya son senkronizasyonun üzerinden
    belirtilen saatten (varsayılan 24 saat) fazla geçtiyse True döndürür.
    """
    ozet = veritabani_istatistikleri(db_yolu)
    if ozet["canli_ilan"] == 0 or not ozet["son_senkronizasyon"]:
        return True
    try:
        son_tarih = datetime.strptime(ozet["son_senkronizasyon"], "%Y-%m-%d %H:%M:%S")
        return (datetime.now() - son_tarih) >= timedelta(hours=saat_esigi)
    except ValueError:
        return True
