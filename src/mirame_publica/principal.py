"""Arma la aplicación: lee la configuración, elige almacén y catálogo, y los entrega a los servicios."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI

from mirame_publica import __version__
from mirame_publica.almacen.fabrica import crear_almacen
from mirame_publica.catalogo.fabrica import crear_catalogo
from mirame_publica.config import Ajustes, cargar_ajustes
from mirame_publica.dominio.modelos import Reloj, ahora_utc
from mirame_publica.dominio.puertos import Almacen, Catalogo
from mirame_publica.dominio.reglas import Reglas
from mirame_publica.seguridad.firmas import Firmante
from mirame_publica.seguridad.huellas import HuellasContrasena
from mirame_publica.seguridad.sesiones import Sesiones
from mirame_publica.servicios.acceso import ServicioAcceso
from mirame_publica.servicios.fichas import Fichas
from mirame_publica.servicios.limpieza import ServicioLimpieza
from mirame_publica.servicios.publicaciones import ServicioPublicaciones
from mirame_publica.servicios.publicadores import ServicioPublicadores

registro = logging.getLogger("mirame_publica")

TITULO_API = "Mírame Publica"
DESCRIPCION_API = "Servicio de publicaciones de Mírame: comparte un análisis con un enlace y una contraseña."


@dataclass(frozen=True)
class Servicios:
    """Todo lo que la API y el comando de administración necesitan, ya armado."""

    ajustes: Ajustes
    reglas: Reglas
    almacen: Almacen
    catalogo: Catalogo
    publicadores: ServicioPublicadores
    publicaciones: ServicioPublicaciones
    acceso: ServicioAcceso
    limpieza: ServicioLimpieza
    reloj: Reloj

    async def cerrar(self) -> None:
        await self.almacen.cerrar()
        await self.catalogo.cerrar()


def crear_servicios(ajustes: Ajustes, reloj: Reloj = ahora_utc) -> Servicios:
    reglas = ajustes.reglas()
    firmante = Firmante(ajustes.clave_sesiones.get_secret_value(), reloj)
    almacen = crear_almacen(ajustes, firmante, reloj)
    catalogo = crear_catalogo(ajustes)
    fichas = Fichas(catalogo)
    huellas = HuellasContrasena(
        memoria_kib=ajustes.argon2_memoria_kib,
        iteraciones=ajustes.argon2_iteraciones,
        paralelismo=ajustes.argon2_paralelismo,
    )
    return Servicios(
        ajustes=ajustes,
        reglas=reglas,
        almacen=almacen,
        catalogo=catalogo,
        publicadores=ServicioPublicadores(fichas, reglas, reloj),
        publicaciones=ServicioPublicaciones(fichas, almacen, huellas, reglas, reloj),
        acceso=ServicioAcceso(fichas, almacen, huellas, Sesiones(firmante), reglas, reloj),
        limpieza=ServicioLimpieza(fichas, almacen, reglas, reloj),
        reloj=reloj,
    )


def crear_app(ajustes: Ajustes | None = None, reloj: Reloj = ahora_utc) -> FastAPI:
    """La aplicación web. Sin `ajustes`, los lee del entorno."""
    from mirame_publica.api import almacen_local, publicador, salud, visitante
    from mirame_publica.api.errores import registrar_errores

    ajustes = ajustes or cargar_ajustes()

    @asynccontextmanager
    async def vida(app: FastAPI) -> AsyncIterator[None]:
        servicios = crear_servicios(ajustes, reloj)
        app.state.servicios = servicios
        registro.info("Mírame Publica %s. Configuración efectiva:", __version__)
        for nombre, valor in ajustes.describir().items():
            registro.info("  %s=%s", nombre, valor)
        try:
            yield
        finally:
            await servicios.cerrar()

    app = FastAPI(
        title=TITULO_API,
        description=DESCRIPCION_API,
        version=__version__,
        lifespan=vida,
        docs_url="/docs" if ajustes.documentacion else None,
        openapi_url="/openapi.json" if ajustes.documentacion else None,
        redoc_url=None,
    )
    registrar_errores(app)
    app.include_router(salud.enrutador)
    app.include_router(publicador.enrutador)
    app.include_router(publicador.enrutador_limites)
    if ajustes.almacen == "local":
        # Con el almacén local no hay otro lugar a donde subir: los enlaces apuntan al propio servicio.
        app.include_router(almacen_local.enrutador)
    app.include_router(visitante.enrutador)
    return app
