"""La limpieza: lo caducado, lo que quedó a medias y los archivos que nadie reclama."""

import pytest

from mirame_publica.dominio.modelos import EstadoPublicacion, dividir_en_partes
from mirame_publica.servicios.fichas import GRUPO_UNICO, Fichas

from .conftest import CONTRASENA, Entorno, archivos_de_prueba, declarar

pytestmark = pytest.mark.anyio

API = "/api/v1/publicaciones"


async def _objetos(entorno: Entorno) -> set[str]:
    return {info.objeto async for info in entorno.servicios.almacen.listar("publicaciones/")}


async def test_no_toca_lo_vigente(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    resumen = await entorno.servicios.limpieza.limpiar()
    assert (resumen.publicaciones_borradas, resumen.subidas_borradas, resumen.objetos_borrados) == (0, 0, 0)
    assert (await entorno.entrar(publicacion["id"])).status_code == 303
    assert len(await _objetos(entorno)) == 2


async def test_borra_las_caducadas_con_sus_archivos(entorno: Entorno) -> None:
    caduca_pronto = await entorno.publicar(archivos_de_prueba(), caducidad_dias=1)
    vigente = await entorno.publicar(archivos_de_prueba(semilla=2), caducidad_dias=30)
    entorno.reloj.avanzar(days=2)

    resumen = await entorno.servicios.limpieza.limpiar()

    assert resumen.publicaciones_borradas == 1
    quedan = (await entorno.cliente.get(API, headers=entorno.cabeceras)).json()["publicaciones"]
    assert [publicacion["id"] for publicacion in quedan] == [vigente["id"]]
    assert all(f"/{vigente['id']}/" in objeto for objeto in await _objetos(entorno))
    assert caduca_pronto["id"] not in str(await _objetos(entorno))


async def test_borra_las_que_nunca_terminaron_de_subir(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    cuerpo = {"titulo": "A medias", "contrasena": CONTRASENA, "archivos": declarar(archivos)}
    creada = (await entorno.cliente.post(API, json=cuerpo, headers=entorno.cabeceras)).json()
    parte = creada["plan"]["archivos"][1]["partes"][0]
    await entorno.cliente.put(parte["url"], content=archivos["video.mp4"][: parte["tamano"]])

    entorno.reloj.avanzar(hours=23)
    assert (await entorno.servicios.limpieza.limpiar()).publicaciones_borradas == 0, "todavía puede reanudar"
    entorno.reloj.avanzar(hours=2)
    resumen = await entorno.servicios.limpieza.limpiar()

    assert resumen.publicaciones_borradas == 1
    assert (await entorno.cliente.get(API, headers=entorno.cabeceras)).json() == {"publicaciones": []}
    objeto = entorno.servicios.almacen
    assert not any((objeto._partes).iterdir()), "las partes sueltas también se fueron"


async def test_borra_una_actualizacion_abandonada_sin_tocar_lo_publicado(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    publicacion = await entorno.publicar(archivos, caducidad_dias=30)
    nuevos = {**archivos, "reporte.html": b"<!doctype html><title>Nunca confirmado</title>"}
    plan = (
        await entorno.cliente.post(
            f"{API}/{publicacion['id']}/subidas", json={"archivos": declarar(nuevos)}, headers=entorno.cabeceras
        )
    ).json()
    await entorno.subir(plan, nuevos)
    entorno.reloj.avanzar(hours=25)

    resumen = await entorno.servicios.limpieza.limpiar()

    assert (resumen.publicaciones_borradas, resumen.subidas_borradas) == (0, 1)
    reanudar = await entorno.cliente.get(
        f"{API}/{publicacion['id']}/subidas/{plan['subida']}", headers=entorno.cabeceras
    )
    assert reanudar.status_code == 404
    await entorno.entrar(publicacion["id"])
    assert (await entorno.cliente.get(f"/p/{publicacion['id']}/")).content == archivos["reporte.html"]


async def test_termina_un_despublicar_que_se_corto_y_borra_archivos_sueltos(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    otra = await entorno.publicar(archivos_de_prueba(semilla=2))
    fichas = Fichas(entorno.servicios.catalogo)

    # Despublicar se cortó justo después de marcar la ficha como retirada.
    await fichas.publicaciones.cambiar(
        GRUPO_UNICO, publicacion["id"], lambda actual: actual.model_copy(update={"estado": EstadoPublicacion.RETIRADA})
    )
    # Y quedó un archivo de una publicación cuya ficha ya no existe.
    almacen = entorno.servicios.almacen
    suelto = "publicaciones/ya-no-existe/objetos/abcd.mp4"
    partes = dividir_en_partes(4, 1024)
    enlaces = await almacen.enlaces_subida(suelto, partes, entorno.servicios.reglas.vigencia_enlace_subida)
    await entorno.cliente.put(enlaces[1].url, content=b"1234")
    await almacen.confirmar_subida(suelto, partes, "video/mp4")
    assert len(await _objetos(entorno)) == 5

    resumen = await entorno.servicios.limpieza.limpiar()

    assert (resumen.publicaciones_borradas, resumen.objetos_borrados) == (1, 1)
    assert await fichas.publicaciones.leer(GRUPO_UNICO, publicacion["id"]) is None
    assert all(f"/{otra['id']}/" in objeto for objeto in await _objetos(entorno))
    assert (await entorno.servicios.limpieza.limpiar()).objetos_borrados == 0, "repetir no borra nada más"
