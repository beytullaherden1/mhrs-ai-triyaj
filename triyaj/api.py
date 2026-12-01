"""MHRS Modül 2 (AI Triyaj) REST API katmanı (FastAPI).

Çalıştırma:
    uvicorn triyaj.api:app --reload --port 8000
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from triyaj.servis import TriyajServisi
from triyaj.veri import brans_ozetlerini_getir, branslari_yukle, ornek_hastalari_getir

_WEB_INDEX = Path(__file__).resolve().parent / "web" / "index.html"

app = FastAPI(
    title="MHRS Ön Değerlendirme ve Poliklinik Yönlendirme API",
    description="Hasta şikayetlerini analiz ederek acil durum tespiti ve uygun poliklinik yönlendirmesi sunan REST servisi.",
    version="1.0.0",
)


class TriyajIstegi(BaseModel):
    metin: str = Field(..., min_length=3, max_length=1000, description="Hastanın şikayet metni")
    yas: int | None = Field(default=None, ge=0, le=120, description="Hasta yaşı (opsiyonel)")
    cinsiyet: Literal["K", "E", "Kadın", "Erkek"] | None = Field(
        default=None, description="Hasta cinsiyeti (opsiyonel)"
    )
    hasta_id: int | None = Field(default=None, ge=1, description="mhrs.db hastalar.hasta_id (opsiyonel)")
    il: str | None = Field(default=None, max_length=60, description="Hastane/doktor önerisi için il filtresi")
    doktor_onerisi_getir: bool = Field(default=True, description="Uygun aktif doktor/hastane listesi eklensin mi")


@lru_cache(maxsize=1)
def servis_al() -> TriyajServisi:
    return TriyajServisi()


@app.get("/", include_in_schema=False)
def ana_sayfa() -> FileResponse:
    return FileResponse(_WEB_INDEX)


@app.get("/saglik")
def saglik_kontrol() -> dict:
    return {"durum": "ok", "modul": "ai-triyaj", "surum": "1.0.0"}


@app.get("/triyaj/hastalar")
def hastalari_listele(limit: int = 30) -> list[dict]:
    return ornek_hastalari_getir(limit=min(max(limit, 1), 100))


@app.get("/triyaj/poliklinikler")
def poliklinikleri_listele() -> list[dict]:
    return brans_ozetlerini_getir()


@app.get("/triyaj/branslar")
def branslari_listele() -> list[dict]:
    branslar = branslari_yukle()
    return [
        {
            "brans_id": b.brans_id,
            "brans_adi": b.brans_adi,
            "ortalama_muayene_dk": b.ortalama_muayene_dk,
            "yas_min": b.yas_min,
            "yas_max": b.yas_max,
            "cinsiyet_kisiti": b.cinsiyet_kisiti,
        }
        for b in sorted(branslar.values(), key=lambda x: x.brans_id)
    ]


@app.post("/triyaj/analiz")
def sikayet_analiz_et(istek: TriyajIstegi) -> dict:
    try:
        servis = servis_al()
        sonuc = servis.analiz_et(
            metin=istek.metin,
            yas=istek.yas,
            cinsiyet=istek.cinsiyet,
            hasta_id=istek.hasta_id,
            il=istek.il,
            doktor_onerisi_getir=istek.doktor_onerisi_getir,
        )
        return sonuc.to_dict()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
