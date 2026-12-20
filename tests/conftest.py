"""Piezas comunes de las pruebas: un reloj que se puede adelantar y un servicio con estrategias `local`."""

import hashlib
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from mirame_publica.config import PREFIJO_ENTORNO, Ajustes
from mirame_publica.principal import Servicios, crear_app

URL_PRUEBA = "http://prueba"
CLAVE_SESIONES_PRUEBA = "clave-de-sesiones-solo-para-las-pruebas-0123456789"
CONTRASENA = "contraseña-de-prueba"
MB = 1024 * 1024


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las pruebas no dependen de las variables que tenga quien las corre."""
    for nombre in list(os.environ):
        if nombre.startswith(PREFIJO_ENTORNO):
            monkeypatch.delenv(nombre)


class RelojFalso:
    def __init__(self) -> None:
        self.ahora = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.ahora

    def avanzar(self, **cuanto: float) -> None:
        self.ahora += timedelta(**cuanto)


@pytest.fixture
def reloj() -> RelojFalso:
    return RelojFalso()


def ajustes_locales(carpeta: Path, **cambios: object) -> Ajustes:
    valores: dict[str, object] = {
        "url_publica": URL_PRUEBA,
        "clave_sesiones": CLAVE_SESIONES_PRUEBA,
        "almacen": "local",
        "almacen_local_carpeta": str(carpeta / "archivos"),
        "catalogo": "local",
        "catalogo_local_carpeta": str(carpeta / "fichas"),
        # Huella barata y partes pequeñas: las pruebas no necesitan el costo real.
        "argon2_memoria_kib": 8,
        "argon2_iteraciones": 1,
        "argon2_paralelismo": 1,
        "parte_mb": 1,
    }
    valores.update(cambios)
    return Ajustes(**valores)  # type: ignore[arg-type]


@pytest.fixture
def ajustes(tmp_path: Path) -> Ajustes:
    return ajustes_locales(tmp_path)


@dataclass
class Entorno:
    """Un servicio en marcha con un cliente HTTP y un publicador dado de alta."""

    cliente: httpx.AsyncClient
    servicios: Servicios
    reloj: RelojFalso
    clave: str

    @property
    def cabeceras(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.clave}"}

    def otro_cliente(self) -> httpx.AsyncClient:
        """Otro navegador: sin las cookies del primero."""
        return httpx.AsyncClient(transport=self.cliente._transport, base_url=self.cliente.base_url)

    async def publicar(self, archivos: dict[str, bytes], **datos: object) -> dict:
        """Crea, sube y confirma. Devuelve la publicación."""
        cuerpo = {"titulo": "Sermón de prueba", "contrasena": CONTRASENA, "archivos": declarar(archivos), **datos}
        respuesta = await self.cliente.post("/api/v1/publicaciones", json=cuerpo, headers=self.cabeceras)
        assert respuesta.status_code == 201, respuesta.text
        creada = respuesta.json()
        await self.subir(creada["plan"], archivos)
        return await self.confirmar(creada["publicacion"]["id"], creada["plan"]["subida"])

    async def subir(self, plan: dict, archivos: dict[str, bytes]) -> int:
        """Sigue el plan, como lo hace la app. Devuelve cuántas partes envió."""
        enviadas = 0
        for archivo in plan["archivos"]:
            contenido = archivos[archivo["nombre"]]
            for parte in archivo["partes"]:
                if parte["recibida"]:
                    continue
                trozo = contenido[parte["desde"] : parte["desde"] + parte["tamano"]]
                respuesta = await self.pedir(parte["metodo"], parte["url"], content=trozo, headers=parte["cabeceras"])
                assert respuesta.status_code in (201, 204), respuesta.text
                enviadas += 1
        return enviadas

    async def pedir(self, metodo: str, url: str, **opciones: object) -> httpx.Response:
        """Sigue un enlace: al propio servicio si apunta a él; si no, sale a la red (el emulador de Azure)."""
        if url.startswith(str(self.cliente.base_url).rstrip("/")):
            return await self.cliente.request(metodo, url, **opciones)
        async with httpx.AsyncClient() as externo:
            return await externo.request(metodo, url, **opciones)

    async def confirmar(self, publicacion_id: str, subida_id: str) -> dict:
        respuesta = await self.cliente.post(
            f"/api/v1/publicaciones/{publicacion_id}/subidas/{subida_id}/confirmar", headers=self.cabeceras
        )
        assert respuesta.status_code == 200, respuesta.text
        return respuesta.json()

    async def entrar(self, publicacion_id: str, contrasena: str = CONTRASENA, cliente: httpx.AsyncClient | None = None):
        return await (cliente or self.cliente).post(f"/p/{publicacion_id}/entrar", data={"contrasena": contrasena})


def declarar(archivos: dict[str, bytes]) -> list[dict[str, object]]:
    return [
        {"nombre": nombre, "tamano": len(contenido), "sha256": hashlib.sha256(contenido).hexdigest()}
        for nombre, contenido in archivos.items()
    ]


def archivos_de_prueba(reporte: bytes = b"<!doctype html><title>Reporte</title>", semilla: int = 1) -> dict[str, bytes]:
    """Un reporte pequeño y un «video» de dos partes y media."""
    video = bytes((semilla * 31 + indice) % 251 for indice in range(1000)) * (2 * MB // 1000 + 600)
    return {"reporte.html": reporte, "video.mp4": video}


@pytest.fixture
async def entorno(ajustes: Ajustes, reloj: RelojFalso) -> AsyncIterator[Entorno]:
    app = crear_app(ajustes, reloj)
    async with app.router.lifespan_context(app):
        servicios: Servicios = app.state.servicios
        _, clave = await servicios.publicadores.crear("Ana")
        transporte = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transporte, base_url=URL_PRUEBA) as cliente:
            yield Entorno(cliente=cliente, servicios=servicios, reloj=reloj, clave=clave)
