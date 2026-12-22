"""The routes of the turns running now (hub/liveturns.py, docs/api.md)."""

from fastapi import APIRouter, Depends

from . import liveturns


def router(require_token, for_desk):
    """The routes, behind the hub's own token check. for_desk scrubs what a streamed desk would show."""
    routes = APIRouter(prefix="/v1/turns")

    @routes.get("")
    async def turns(caller: dict = Depends(require_token)):
        return for_desk(caller, liveturns.snapshot())

    return routes
