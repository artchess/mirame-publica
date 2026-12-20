"""La ruta que consultan las sondas de Container Apps."""

from fastapi import APIRouter

from mirame_publica import __version__

enrutador = APIRouter(tags=["Salud"])


@enrutador.get("/salud", summary="Dice si el servicio está en pie")
async def salud() -> dict[str, str]:
    return {"estado": "ok", "version": __version__}
