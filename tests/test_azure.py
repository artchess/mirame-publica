"""Los adaptadores de Azure dentro del servicio completo.

- Contra el emulador Azurite, si `MIRAME_PUBLICA_PRUEBAS_AZURITE` trae su cadena de conexión.
- La firma con identidad administrada no se puede probar en el emulador: aquí se comprueba
  con un servicio simulado que el enlace se firma con clave de delegación y que la clave se reutiliza.
"""

import os
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from mirame_publica.dominio.modelos import RangoParte, TipoFicha, ahora_utc
from mirame_publica.principal import crear_app

from .conftest import URL_PRUEBA, Entorno, ajustes_locales, archivos_de_prueba, declarar

pytestmark = pytest.mark.anyio

CADENA_AZURITE = os.environ.get("MIRAME_PUBLICA_PRUEBAS_AZURITE")
con_azurite = pytest.mark.skipif(not CADENA_AZURITE, reason="define MIRAME_PUBLICA_PRUEBAS_AZURITE para probar Azure")
API = "/api/v1/publicaciones"


@pytest.fixture
async def entorno_azure(tmp_path: Path) -> AsyncIterator[Entorno]:
    ajustes = ajustes_locales(
        tmp_path,
        almacen="azure_blob",
        almacen_azure_contenedor=f"pruebas-{secrets.token_hex(6)}",
        catalogo="azure_tablas",
        catalogo_azure_prefijo=f"pruebas{secrets.token_hex(6)}",
        azure_credencial="cadena",
        azure_cadena_conexion=CADENA_AZURITE,
    )
    app = crear_app(ajustes)  # con el reloj real: el emulador comprueba la vigencia de los enlaces
    async with app.router.lifespan_context(app):
        servicios = app.state.servicios
        await servicios.almacen.preparar()
        await servicios.catalogo.preparar()
        _, clave = await servicios.publicadores.crear("Ana")
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=URL_PRUEBA) as cliente:
                yield Entorno(cliente=cliente, servicios=servicios, reloj=None, clave=clave)
        finally:
            await servicios.almacen._servicio.delete_container(ajustes.almacen_azure_contenedor)
            for tipo in TipoFicha:
                await servicios.catalogo._servicio.delete_table(servicios.catalogo.nombre_tabla(tipo))


@con_azurite
async def test_publicar_ver_actualizar_y_despublicar_con_azure(entorno_azure: Entorno) -> None:
    entorno = entorno_azure
    archivos = archivos_de_prueba()

    publicacion = await entorno.publicar(archivos)
    ruta = f"/p/{publicacion['id']}"

    # Las rutas del almacén local no existen: los enlaces apuntan al almacén de Azure.
    assert (await entorno.cliente.put("/almacen-local/partes/x", content=b"x")).status_code in (404, 405)
    assert (await entorno.entrar(publicacion["id"])).status_code == 303
    reporte = await entorno.cliente.get(f"{ruta}/")
    assert reporte.content == archivos["reporte.html"]

    video = await entorno.cliente.get(f"{ruta}/video.mp4")
    enlace = video.headers["location"]
    assert video.status_code == 307 and not enlace.startswith(URL_PRUEBA)
    firma = parse_qs(urlsplit(enlace).query)
    assert firma["sp"] == ["r"] and firma["sr"] == ["b"], "solo lectura y solo ese archivo"
    async with httpx.AsyncClient() as navegador:
        descarga = await navegador.get(enlace)
        assert descarga.content == archivos["video.mp4"] and descarga.headers["content-type"] == "video/mp4"
        salto = await navegador.get(enlace, headers={"Range": "bytes=1000-1999"})
        assert salto.status_code == 206 and salto.content == archivos["video.mp4"][1000:2000]
        # Sin la firma, el almacén no entrega nada: el contenedor es privado.
        assert (await navegador.get(enlace.split("?")[0])).status_code in (403, 404, 409)

    # Actualizar: solo sube el reporte.
    nuevos = {**archivos, "reporte.html": b"<!doctype html><title>Corregido</title>"}
    plan = (
        await entorno.cliente.post(
            f"{API}/{publicacion['id']}/subidas", json={"archivos": declarar(nuevos)}, headers=entorno.cabeceras
        )
    ).json()
    assert [archivo["nombre"] for archivo in plan["archivos"]] == ["reporte.html"]
    permiso = parse_qs(urlsplit(plan["archivos"][0]["partes"][0]["url"]).query)["sp"]
    assert permiso == ["w"], "el enlace de subida solo deja escribir"
    await entorno.subir(plan, nuevos)
    await entorno.confirmar(publicacion["id"], plan["subida"])
    assert (await entorno.cliente.get(f"{ruta}/")).content == nuevos["reporte.html"]
    objetos = [info.objeto async for info in entorno.servicios.almacen.listar("publicaciones/")]
    assert len(objetos) == 2

    # Despublicar: no queda nada, y el enlace del video deja de servir.
    assert (await entorno.cliente.delete(f"{API}/{publicacion['id']}", headers=entorno.cabeceras)).status_code == 204
    assert [info async for info in entorno.servicios.almacen.listar("publicaciones/")] == []
    async with httpx.AsyncClient() as navegador:
        assert (await navegador.get(enlace)).status_code == 404
    resumen = await entorno.servicios.limpieza.limpiar()
    assert (resumen.publicaciones_borradas, resumen.objetos_borrados) == (0, 0)


@con_azurite
async def test_reanudar_una_subida_con_azure(entorno_azure: Entorno) -> None:
    entorno = entorno_azure
    archivos = archivos_de_prueba()
    cuerpo = {"titulo": "Sermón", "contrasena": "contraseña-de-prueba", "archivos": declarar(archivos)}
    creada = (await entorno.cliente.post(API, json=cuerpo, headers=entorno.cabeceras)).json()
    identificador, subida = creada["publicacion"]["id"], creada["plan"]["subida"]
    segunda = creada["plan"]["archivos"][1]["partes"][1]
    trozo = archivos["video.mp4"][segunda["desde"] : segunda["desde"] + segunda["tamano"]]
    assert (await entorno.pedir("PUT", segunda["url"], content=trozo)).status_code == 201

    confirmar = await entorno.cliente.post(
        f"{API}/{identificador}/subidas/{subida}/confirmar", headers=entorno.cabeceras
    )
    assert confirmar.status_code == 409

    plan = (await entorno.cliente.get(f"{API}/{identificador}/subidas/{subida}", headers=entorno.cabeceras)).json()
    assert [parte["recibida"] for parte in plan["archivos"][1]["partes"]] == [False, True, False]
    assert await entorno.subir(plan, archivos) == 3
    assert (await entorno.confirmar(identificador, subida))["estado"] == "activa"


class _ServicioSimulado:
    """Lo mínimo de `BlobServiceClient` para firmar: nombre de cuenta y clave de delegación."""

    account_name = "cuentadeprueba"

    def __init__(self) -> None:
        self.claves_pedidas: list[tuple[datetime, datetime]] = []

    def get_container_client(self, contenedor: str):
        from azure.storage.blob.aio import ContainerClient

        return ContainerClient(f"https://{self.account_name}.blob.core.windows.net", contenedor)

    async def get_user_delegation_key(self, key_start_time: datetime, key_expiry_time: datetime):
        from azure.storage.blob import UserDelegationKey

        self.claves_pedidas.append((key_start_time, key_expiry_time))
        clave = UserDelegationKey()
        clave.signed_oid = "00000000-0000-0000-0000-000000000001"
        clave.signed_tid = "00000000-0000-0000-0000-000000000002"
        clave.signed_start = key_start_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        clave.signed_expiry = key_expiry_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        clave.signed_service = "b"
        clave.signed_version = "2025-11-05"
        clave.value = "Y2xhdmUtZGUtZGVsZWdhY2lvbi1kZS1wcnVlYmE="
        return clave


async def test_con_identidad_los_enlaces_se_firman_con_clave_de_delegacion() -> None:
    from mirame_publica.almacen.azure_blob import AlmacenAzureBlob

    ahora = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
    servicio = _ServicioSimulado()
    almacen = AlmacenAzureBlob(servicio, "publicaciones", credencial=None, reloj=lambda: ahora)
    objeto = "publicaciones/abc/objetos/ff.mp4"

    lectura = await almacen.enlace_lectura(objeto, timedelta(hours=8))
    subida = (await almacen.enlaces_subida(objeto, [RangoParte(1, 0, 10)], timedelta(hours=1)))[1].url

    firma = parse_qs(urlsplit(lectura).query)
    assert lectura.startswith(f"https://cuentadeprueba.blob.core.windows.net/publicaciones/{objeto}?")
    assert firma["skoid"] == ["00000000-0000-0000-0000-000000000001"], (
        "firmado con clave de delegación, sin llave de cuenta"
    )
    assert firma["sp"] == ["r"] and firma["se"] == ["2026-11-27T20:00:00Z"]
    assert parse_qs(urlsplit(subida).query)["sp"] == ["w"]
    assert "comp=block" in subida and "blockid=MDAwMDAx" in subida
    assert len(servicio.claves_pedidas) == 1, "la clave se pide una vez y se reutiliza"
    assert servicio.claves_pedidas[0][1] == ahora + timedelta(hours=16), "por el doble de lo necesario"

    await almacen.enlace_lectura(objeto, timedelta(hours=20))
    assert len(servicio.claves_pedidas) == 2, "si no alcanza, se pide otra"
    await almacen.enlace_lectura(objeto, timedelta(days=6))
    tope = ahora + timedelta(days=7) - timedelta(minutes=15)
    assert servicio.claves_pedidas[-1][1] == tope, "nunca más de 7 días, con margen por si los relojes no coinciden"

    # Una sesión de 168 horas, el máximo: el enlace vence un poco antes, junto con la clave.
    semana = await almacen.enlace_lectura(objeto, timedelta(hours=168))
    assert parse_qs(urlsplit(semana).query)["se"] == ["2026-12-04T11:45:00Z"]
    assert servicio.claves_pedidas[-1][1] == tope


def test_sin_el_extra_de_azure_se_explica(monkeypatch: pytest.MonkeyPatch) -> None:
    from mirame_publica.azure_comun import falta_extra

    error = falta_extra(ImportError("No module named 'azure'", name="azure"))
    assert "mirame-publica[azure]" in str(error)
    assert ahora_utc().tzinfo is UTC
