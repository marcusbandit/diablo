"""The lamps, for the apps."""

from fastapi import APIRouter

from ... import hue
from ...events import publish

router = APIRouter()


@router.get("/v1/lights")
def lights_state():
    return {"lamps": db_lamps()}


@router.post("/v1/lights")
def lights_control(body: dict):
    result = hue.hue_light(
        str(body.get("action") or "toggle"),
        str(body.get("target") or "all"),
        body.get("brightness"), body.get("color"), body.get("temperature"),
    )
    publish({"kind": "panel", "modules": ["lights", "today"]})
    return {"result": result, "lamps": db_lamps()}


def db_lamps():
    from ... import hue
    return hue.lamp_states()
