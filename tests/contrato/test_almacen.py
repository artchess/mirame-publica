"""Contrato del almacén: lo que cualquier implementación de `Almacen` debe cumplir."""

from datetime import timedelta

import pytest

from mirame_publica.dominio.errores import ObjetoNoEncontrado, SubidaIncompleta
from mirame_publica.dominio.modelos import dividir_en_partes
from mirame_publica.dominio.puertos import Almacen

from .conftest import Descargar, Subir

pytestmark = pytest.mark.anyio

VIGENCIA = timedelta(minutes=10)
TIPO = "video/mp4"
OBJETO = "publicaciones/abc-123_X/objetos/0f0f.mp4"
TAMANO_PARTE = 64 * 1024
CONTENIDO = bytes(range(256)) * 640  # 160 KiB: dos partes y media


async def _subir_todo(almacen: Almacen, subir: Subir, objeto: str = OBJETO, contenido: bytes = CONTENIDO):
    partes = dividir_en_partes(len(contenido), TAMANO_PARTE)
    enlaces = await almacen.enlaces_subida(objeto, partes, VIGENCIA)
    for parte in partes:
        await subir(enlaces[parte.numero], contenido[parte.desde : parte.desde + parte.tamano])
    return partes


async def _leer(almacen: Almacen, objeto: str) -> bytes:
    lectura = await almacen.leer(objeto)
    contenido = b"".join([trozo async for trozo in lectura.trozos])
    assert lectura.tamano == len(contenido)
    return contenido


async def test_un_objeto_que_no_existe(almacen: Almacen) -> None:
    assert await almacen.info(OBJETO) is None
    assert await almacen.partes_recibidas(OBJETO) == {}
    await almacen.borrar(OBJETO)  # no falla
    await almacen.descartar_subida(OBJETO)  # no falla
    with pytest.raises(ObjetoNoEncontrado):
        await almacen.leer(OBJETO)


async def test_subir_en_partes_confirmar_y_leer(almacen: Almacen, subir: Subir) -> None:
    partes = await _subir_todo(almacen, subir)
    assert len(partes) == 3
    assert await almacen.partes_recibidas(OBJETO) == {parte.numero: parte.tamano for parte in partes}
    assert await almacen.info(OBJETO) is None, "el objeto no existe hasta que se confirma"

    info = await almacen.confirmar_subida(OBJETO, partes, TIPO)

    assert info.tamano == len(CONTENIDO)
    assert (await almacen.info(OBJETO)).tamano == len(CONTENIDO)
    assert await _leer(almacen, OBJETO) == CONTENIDO
    assert await almacen.partes_recibidas(OBJETO) == {}


async def test_las_partes_pueden_llegar_en_desorden(almacen: Almacen, subir: Subir) -> None:
    partes = dividir_en_partes(len(CONTENIDO), TAMANO_PARTE)
    enlaces = await almacen.enlaces_subida(OBJETO, partes, VIGENCIA)
    for parte in reversed(partes):
        await subir(enlaces[parte.numero], CONTENIDO[parte.desde : parte.desde + parte.tamano])
    await almacen.confirmar_subida(OBJETO, partes, TIPO)
    assert await _leer(almacen, OBJETO) == CONTENIDO


async def test_no_confirma_si_falta_una_parte(almacen: Almacen, subir: Subir) -> None:
    partes = dividir_en_partes(len(CONTENIDO), TAMANO_PARTE)
    enlaces = await almacen.enlaces_subida(OBJETO, partes, VIGENCIA)
    await subir(enlaces[1], CONTENIDO[:TAMANO_PARTE])

    assert await almacen.partes_recibidas(OBJETO) == {1: TAMANO_PARTE}, "para reanudar: se sabe cuál llegó"
    with pytest.raises(SubidaIncompleta):
        await almacen.confirmar_subida(OBJETO, partes, TIPO)
    assert await almacen.info(OBJETO) is None


async def test_no_confirma_si_una_parte_mide_otra_cosa(almacen: Almacen, subir: Subir) -> None:
    contenido = CONTENIDO[: TAMANO_PARTE + 10]
    partes = dividir_en_partes(len(contenido), TAMANO_PARTE)
    enlaces = await almacen.enlaces_subida(OBJETO, partes, VIGENCIA)
    await subir(enlaces[1], contenido[:TAMANO_PARTE])
    await subir(enlaces[2], contenido[TAMANO_PARTE:])
    esperadas = dividir_en_partes(len(contenido) + 5, TAMANO_PARTE)  # se declaró un archivo más largo
    with pytest.raises(SubidaIncompleta):
        await almacen.confirmar_subida(OBJETO, esperadas, TIPO)


async def test_el_enlace_de_lectura_entrega_ese_objeto(almacen: Almacen, subir: Subir, descargar: Descargar) -> None:
    partes = await _subir_todo(almacen, subir)
    await almacen.confirmar_subida(OBJETO, partes, TIPO)
    enlace = await almacen.enlace_lectura(OBJETO, VIGENCIA)
    assert enlace.startswith("http")
    assert await descargar(enlace) == CONTENIDO


async def test_listar_por_prefijo_y_borrar(almacen: Almacen, subir: Subir) -> None:
    objetos = {
        "publicaciones/uno/objetos/aa.html": b"reporte uno",
        "publicaciones/uno/objetos/bb.mp4": b"video uno",
        "publicaciones/uno-bis/objetos/cc.html": b"otra publicacion",
    }
    for objeto, contenido in objetos.items():
        partes = await _subir_todo(almacen, subir, objeto, contenido)
        await almacen.confirmar_subida(objeto, partes, TIPO)

    de_uno = {info.objeto: info.tamano async for info in almacen.listar("publicaciones/uno/")}
    assert de_uno == {"publicaciones/uno/objetos/aa.html": 11, "publicaciones/uno/objetos/bb.mp4": 9}
    assert len([info async for info in almacen.listar("publicaciones/")]) == 3

    await almacen.borrar("publicaciones/uno/objetos/aa.html")
    await almacen.borrar("publicaciones/uno/objetos/aa.html")  # repetir no falla
    assert [info.objeto async for info in almacen.listar("publicaciones/uno/")] == ["publicaciones/uno/objetos/bb.mp4"]


async def test_confirmar_de_nuevo_reemplaza_el_objeto(almacen: Almacen, subir: Subir) -> None:
    partes = await _subir_todo(almacen, subir, contenido=b"primera version")
    await almacen.confirmar_subida(OBJETO, partes, TIPO)
    partes = await _subir_todo(almacen, subir, contenido=b"segunda")
    await almacen.confirmar_subida(OBJETO, partes, TIPO)
    assert await _leer(almacen, OBJETO) == b"segunda"


@pytest.mark.parametrize("objeto", ["../fuera.mp4", "/absoluto.mp4", "a//b.mp4", "a/../b.mp4", "con espacio.mp4", ""])
async def test_rechaza_nombres_de_objeto_peligrosos(almacen: Almacen, objeto: str) -> None:
    with pytest.raises(ValueError):
        await almacen.info(objeto)
    with pytest.raises(ValueError):
        await almacen.enlace_lectura(objeto, VIGENCIA)
