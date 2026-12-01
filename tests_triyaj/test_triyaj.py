"""MHRS Modül 2 (AI Triyaj) birim, kural, veri sızıntısı ve API testleri."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from triyaj.api import app, servis_al
from triyaj.egit import egit_ve_kaydet
from triyaj.kurallar import ACIL_UYARI_MESAJI, acil_durum_kontrol
from triyaj.model import VARSAYILAN_MODEL_YOLU
from triyaj.servis import TriyajServisi
from triyaj.veri import branslari_yukle, egitim_test_ayir, triyaj_verisini_yukle


class TriyajTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not VARSAYILAN_MODEL_YOLU.exists():
            egit_ve_kaydet()
        cls.servis = TriyajServisi()
        cls.df = triyaj_verisini_yukle()
        cls.branslar = branslari_yukle()

    def test_kalip_no_sizintisi_yok(self) -> None:
        egitim_df, test_df = egitim_test_ayir(self.df, test_orani=0.2, tohum=42)
        ortak_kalip = set(egitim_df["kalip_no"]).intersection(set(test_df["kalip_no"]))
        self.assertEqual(len(ortak_kalip), 0, "Aynı kalip_no hem eğitim hem test setine düşmemeli")

    def test_odev_ornegi_kardiyoloji(self) -> None:
        sonuc = self.servis.analiz_et(
            "Gözlerimde kararma var, merdiven çıkarken göğsüm sıkışıyor",
            yas=45,
            cinsiyet="E",
        )
        self.assertFalse(sonuc.acil_mi)
        self.assertIsNotNone(sonuc.onerilen_brans)
        self.assertEqual(sonuc.onerilen_brans.brans_adi, "Kardiyoloji")
        self.assertIn(sonuc.aciliyet, ("ONCELIKLI", "RUTIN"))
        self.assertGreaterEqual(sonuc.aciliyet_puani, 1)
        self.assertLessEqual(sonuc.aciliyet_puani, 5)

    def test_odev_ornegi_acil_durum(self) -> None:
        sonuc = self.servis.analiz_et("Sol kolum uyuştu, şiddetli göğüs ağrım var")
        self.assertTrue(sonuc.acil_mi)
        self.assertEqual(sonuc.aciliyet, "ACIL")
        self.assertEqual(sonuc.aciliyet_puani, 5)
        self.assertIsNone(sonuc.onerilen_brans)
        self.assertEqual(sonuc.acil_uyari, ACIL_UYARI_MESAJI)

    def test_nefes_alamiyorum_baglam_ayrimi(self) -> None:
        # KBB rutin vakası yanlışlıkla ACİL sayılmamalı
        kbb = self.servis.analiz_et("Burnum sürekli tıkalı, nefes alamıyorum", yas=30)
        self.assertFalse(kbb.acil_mi)
        self.assertIsNotNone(kbb.onerilen_brans)
        self.assertEqual(kbb.onerilen_brans.brans_adi, "Kulak Burun Boğaz")

        # Siyanozlu solunum sıkıntısı kesin ACİL olmalı
        acil = self.servis.analiz_et("Nefes alamıyorum, dudaklarım morardı")
        self.assertTrue(acil.acil_mi)
        self.assertEqual(acil.aciliyet, "ACIL")

    def test_yazim_hatali_acil_yakalanir(self) -> None:
        acil_mi, _ = acil_durum_kontrol("sol kolum uyustu siddetli gogus agrim var")
        self.assertTrue(acil_mi)

    def test_cinsiyet_kisiti_alternatif_bransi_da_suzebilir(self) -> None:
        sonuc = self.servis.analiz_et("İdrarımı tutmakta zorlanıyorum", yas=55, cinsiyet="E")
        self.assertFalse(sonuc.acil_mi)
        self.assertIsNotNone(sonuc.onerilen_brans)
        self.assertNotEqual(sonuc.onerilen_brans.brans_adi, "Kadın Hastalıkları ve Doğum")
        if sonuc.alternatif_brans:
            self.assertNotEqual(sonuc.alternatif_brans.brans_adi, "Kadın Hastalıkları ve Doğum")

    def test_cocuk_hasta_yetiskin_bransina_gitmez(self) -> None:
        sonuc = self.servis.analiz_et("Sürekli halsizim ve çabuk yoruluyorum", yas=8, cinsiyet="K")
        self.assertFalse(sonuc.acil_mi)
        self.assertIsNotNone(sonuc.onerilen_brans)
        self.assertEqual(sonuc.onerilen_brans.brans_adi, "Çocuk Sağlığı ve Hastalıkları")
        self.assertTrue(len(sonuc.kisit_uyarilari) > 0)

    def test_kisa_metin_hata_verir(self) -> None:
        with self.assertRaises(ValueError):
            self.servis.analiz_et("ab")

    def test_mhrs_db_doktor_ve_hasta_entegrasyonu(self) -> None:
        sonuc = self.servis.analiz_et(
            "Gözlerim kızarıyor, yanma ve batma var",
            hasta_id=1,
            doktor_onerisi_getir=True,
        )
        self.assertFalse(sonuc.acil_mi)
        self.assertIsNotNone(sonuc.onerilen_brans)
        self.assertEqual(sonuc.onerilen_brans.brans_adi, "Göz Hastalıkları")
        self.assertGreater(len(sonuc.uygun_doktorlar), 0)

    def test_fastapi_endpointleri(self) -> None:
        servis_al.cache_clear()
        client = TestClient(app)

        r_saglik = client.get("/saglik")
        self.assertEqual(r_saglik.status_code, 200)
        self.assertEqual(r_saglik.json()["durum"], "ok")

        r_brans = client.get("/triyaj/branslar")
        self.assertEqual(r_brans.status_code, 200)
        self.assertEqual(len(r_brans.json()), 16)

        r_acil = client.post(
            "/triyaj/analiz",
            json={"metin": "Sol kolum uyuştu, şiddetli göğüs ağrım var"},
        )
        self.assertEqual(r_acil.status_code, 200)
        veri_acil = r_acil.json()
        self.assertTrue(veri_acil["acil_mi"])
        self.assertEqual(veri_acil["acil_uyari"], ACIL_UYARI_MESAJI)

        r_kard = client.post(
            "/triyaj/analiz",
            json={
                "metin": "Gözlerimde kararma var, merdiven çıkarken göğsüm sıkışıyor",
                "yas": 50,
                "cinsiyet": "E",
            },
        )
        self.assertEqual(r_kard.status_code, 200)
        veri_kard = r_kard.json()
        self.assertFalse(veri_kard["acil_mi"])
        self.assertEqual(veri_kard["onerilen_brans"]["brans_adi"], "Kardiyoloji")

        r_kisa = client.post("/triyaj/analiz", json={"metin": "a"})
        self.assertEqual(r_kisa.status_code, 422)


if __name__ == "__main__":
    unittest.main()
