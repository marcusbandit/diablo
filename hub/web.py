"""What the hub's routes share: who may call one."""

from typing import Optional

from fastapi import Header, HTTPException

from . import devices


def require_token(x_diablo_token: Optional[str] = Header(default=None)) -> dict:
    caller = devices.authorized(x_diablo_token)
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    return caller


def require_api_token(
    x_diablo_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    supplied = x_diablo_token
    if not supplied and authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            supplied = value.strip()
    caller = devices.authorized(supplied)
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    return caller
