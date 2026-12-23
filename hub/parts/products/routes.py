"""Scanning products into the food log, for the apps."""

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ...events import publish
from ..meals import meals
from . import label, products

router = APIRouter()


class ScanIn(BaseModel):
    text: str
    kind: str = ""


class LabelIn(BaseModel):
    file: str
    code: Optional[str] = None


class SizeIn(BaseModel):
    amount: float
    unit: str


class ProductIn(BaseModel):
    id: Optional[int] = None
    code: Optional[str] = None
    name: str
    brand: str = ""
    basis: str
    serving: Optional[SizeIn] = None
    pack: Optional[SizeIn] = None
    values: dict
    photo: Optional[str] = None


class EatenIn(BaseModel):
    amount: float
    unit: str
    client_id: Optional[str] = None
    source: Optional[str] = None
    minutes_ago: Optional[int] = None


@router.post("/v1/products/scan")
def products_scan(body: ScanIn):
    """The product behind a scanned or typed code."""
    return products.scan(body.text, body.kind)


@router.post("/v1/products/label")
def products_label(body: LabelIn):
    """What a stored photo of a nutrition label says, as a draft he checks; nothing is kept here."""
    try:
        return products.read_label(body.file, body.code)
    except products.ProductError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except label.Unseen as error:
        raise HTTPException(status_code=502, detail=str(error))


@router.post("/v1/products")
def products_save(body: ProductIn):
    try:
        return {"product": products.save(body.model_dump())}
    except products.ProductError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.post("/v1/products/{product_id}/log")
def products_log(product_id: int, body: EatenIn):
    try:
        meal = products.log(product_id, body.amount, body.unit, client_id=body.client_id, source=(body.source or "app")[:20],
                            ago_min=body.minutes_ago)
    except products.ProductError as error:
        raise HTTPException(status_code=400, detail=str(error))
    publish({"kind": "panel", "modules": [meals.ID, "today"]})
    return {"meal": meal}
