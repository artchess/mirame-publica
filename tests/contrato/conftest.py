"""Las pruebas de contrato corren iguales contra cada implementación.

- `local`: siempre.
- `azure`: contra el emulador Azurite, solo si `MIRAME_PUBLICA_PRUEBAS_AZURITE`
  trae su cadena de conexión. Sin ella se omiten.

Una implementación nueva (por ejemplo `s3`) se agrega a los parámetros de abajo
y tiene que pasar las mismas pruebas.
"""

import os
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from mirame_publica.almacen.local import RUTA_OBJETOS, RUTA_PARTES, AlmacenLocal
from mirame_publica.catalogo.local import CatalogoLocal
from mirame_publica.dominio.modelos import InstruccionSubida, TipoFicha
from mirame_publica.dominio.puertos import Almacen, Catalogo
from mirame_publica.seguridad.firmas import Firmante

from ..conftest import CLAVE_SESIONES_PRUEBA, URL_PRUEBA, RelojFalso

# Se lee al importar: las pruebas limpian después las variables MIRAME_PUBLICA_*.
CADENA_AZURITE = os.environ.get("MIRAME_PUBLICA_PRUEBAS_AZURITE")

IMPLEMENTACIONES = [
    "local",
    pytest.param(
        "azure",
        marks=pytest.mark.skipif(not CADENA_AZURITE, reason="define MIRAME_PUBLICA_PRUEBAS_AZURITE para probar Azure"),
    ),
]

Subir = Callable[[InstruccionSubida, bytes], Awaitable[None]]
Descargar = Callable[[str], Awaitable[bytes]]


@pytest.fixture(params=IMPLEMENTACIONES)
async def almacen(request: pytest.FixtureRequest, tmp_path: Path, reloj: RelojFalso) -> AsyncIterator[Almacen]:
    if request.param == "local":
        almacen: Almacen = AlmacenLocal(
            tmp_path / "archivos", URL_PRUEBA, Firmante(CLAVE_SESIONES_PRUEBA, reloj), reloj
        )
        await almacen.preparar()
        yield almacen
        return

    from azure.storage.blob.aio import BlobServiceClient

    from mirame_publica.almacen.azure_blob import AlmacenAzureBlob

    servicio = BlobServiceClient.from_connection_string(CADENA_AZURITE)
    contenedor = f"pruebas-{secrets.token_hex(6)}"
    # Con el reloj real: el emulador comprueba la vigencia de los enlaces con el suyo.
    almacen = AlmacenAzureBlob(servicio, contenedor, llave_cuenta=servicio.credential.account_key)
    await almacen.preparar()
    try:
        yield almacen
    finally:
        await servicio.delete_container(contenedor)
        await almacen.cerrar()


@pytest.fixture
def subir(almacen: Almacen) -> Subir:
    """Envía una parte como lo haría la app: siguiendo la instrucción."""

    async def subir(instruccion: InstruccionSubida, datos: bytes) -> None:
        if isinstance(almacen, AlmacenLocal):
            ficha = instruccion.url.removeprefix(f"{URL_PRUEBA}{RUTA_PARTES}/")

            async def trozos() -> AsyncIterator[bytes]:
                yield datos

            await almacen.recibir_parte(ficha, trozos())
            return
        async with httpx.AsyncClient() as cliente:
            respuesta = await cliente.request(
                instruccion.metodo, instruccion.url, content=datos, headers=dict(instruccion.cabeceras)
            )
            respuesta.raise_for_status()

    return subir


@pytest.fixture
def descargar(almacen: Almacen) -> Descargar:
    """Abre un enlace de lectura como lo haría el navegador."""

    async def descargar(enlace: str) -> bytes:
        if isinstance(almacen, AlmacenLocal):
            encontrado = almacen.ruta_de_lectura(enlace.removeprefix(f"{URL_PRUEBA}{RUTA_OBJETOS}/"))
            assert encontrado is not None, "el enlace de lectura no abrió nada"
            return encontrado[1].read_bytes()
        async with httpx.AsyncClient() as cliente:
            respuesta = await cliente.get(enlace)
            respuesta.raise_for_status()
            return respuesta.content

    return descargar


@pytest.fixture(params=IMPLEMENTACIONES)
async def catalogo(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Catalogo]:
    if request.param == "local":
        catalogo: Catalogo = CatalogoLocal(tmp_path / "fichas")
        await catalogo.preparar()
        yield catalogo
        return

    from azure.data.tables.aio import TableServiceClient

    from mirame_publica.catalogo.azure_tablas import CatalogoAzureTablas

    servicio = TableServiceClient.from_connection_string(CADENA_AZURITE)
    catalogo = CatalogoAzureTablas(servicio, f"pruebas{secrets.token_hex(6)}")
    await catalogo.preparar()
    try:
        yield catalogo
    finally:
        for tipo in TipoFicha:
            await servicio.delete_table(catalogo.nombre_tabla(tipo))
        await catalogo.cerrar()
