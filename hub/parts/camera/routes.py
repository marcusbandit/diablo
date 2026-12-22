"""The camera, live and still, for the apps."""

from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, StrictBool

from ... import closing
from . import camera

router = APIRouter()


@router.get("/v1/camera")
async def camera_status():
    return await camera.status()


class CameraPower(BaseModel):
    on: StrictBool


@router.post("/v1/camera/power")
async def camera_power(body: CameraPower):
    return await camera.power(body.on)


@router.get("/v1/camera/frame")
async def camera_frame(after: Optional[int] = None):
    jpeg, out = await camera.frame(after)
    if jpeg is None:
        return JSONResponse(status_code=503, content=out, headers={"Cache-Control": "no-store"})
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store", "X-Camera-Frame": str(out)})


@router.get("/v1/camera/stream")
async def camera_stream(fps: Optional[float] = None):
    frames, out = await camera.stream(fps)
    if frames is None:
        return JSONResponse(status_code=503, content=out, headers={"Cache-Control": "no-store"})
    return StreamingResponse(closing.cut(frames), media_type=camera.MEDIA, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/v1/camera/vision")
async def camera_vision(after: Optional[int] = None, wait: float = 0.0):
    return await camera.vision(after, wait)
