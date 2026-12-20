"""Contrato del catálogo: lo que cualquier implementación de `Catalogo` debe cumplir."""

from dataclasses import replace

import pytest

from mirame_publica.dominio.errores import ConflictoDeVersion, FichaYaExiste
from mirame_publica.dominio.modelos import Ficha, TipoFicha
from mirame_publica.dominio.puertos import Catalogo

pytestmark = pytest.mark.anyio

TIPO = TipoFicha.PUBLICACIONES


def ficha(clave: str = "abc-123_X", grupo: str = "todas", tipo: TipoFicha = TIPO, **campos: str | bool) -> Ficha:
    datos = {"id": clave, "titulo": "Sermón «El Señor es mi pastor»", "archivos": {"video.mp4": {"tamano": 284}}}
    return Ficha(tipo=tipo, grupo=grupo, clave=clave, datos=datos, campos=campos or {"estado": "activa"})


async def _todas(catalogo: Catalogo, tipo: TipoFicha = TIPO, **filtros) -> set[str]:
    return {encontrada.clave async for encontrada in catalogo.consultar(tipo, **filtros)}


async def test_leer_una_ficha_que_no_existe(catalogo: Catalogo) -> None:
    assert await catalogo.leer(TIPO, "todas", "no-existe") is None


async def test_crear_y_leer(catalogo: Catalogo) -> None:
    creada = await catalogo.crear(ficha(publicador="p1", activa=True))
    assert creada.version is not None

    leida = await catalogo.leer(TIPO, "todas", "abc-123_X")

    assert leida is not None
    assert dict(leida.datos) == dict(ficha().datos), "los datos anidados y los acentos vuelven iguales"
    assert dict(leida.campos) == {"publicador": "p1", "activa": True}
    assert leida.version == creada.version


async def test_no_crea_dos_veces_la_misma_clave(catalogo: Catalogo) -> None:
    await catalogo.crear(ficha())
    with pytest.raises(FichaYaExiste):
        await catalogo.crear(ficha())


async def test_reemplazar_exige_la_version_vigente(catalogo: Catalogo) -> None:
    primera = await catalogo.crear(ficha(estado="pendiente"))
    segunda = await catalogo.reemplazar(replace(primera, campos={"estado": "activa"}))
    assert segunda.version != primera.version
    assert (await catalogo.leer(TIPO, "todas", primera.clave)).campos["estado"] == "activa"

    # Quien leyó la primera versión llega tarde: su cambio no pisa al otro.
    with pytest.raises(ConflictoDeVersion):
        await catalogo.reemplazar(replace(primera, campos={"estado": "retirada"}))
    assert (await catalogo.leer(TIPO, "todas", primera.clave)).campos["estado"] == "activa"


async def test_no_reemplaza_una_ficha_borrada_ni_una_sin_leer(catalogo: Catalogo) -> None:
    creada = await catalogo.crear(ficha())
    await catalogo.borrar(TIPO, "todas", creada.clave)
    with pytest.raises(ConflictoDeVersion):
        await catalogo.reemplazar(creada)
    with pytest.raises(ConflictoDeVersion):
        await catalogo.reemplazar(ficha("nunca-creada"))


async def test_borrar_no_falla_si_no_existe(catalogo: Catalogo) -> None:
    await catalogo.crear(ficha())
    await catalogo.borrar(TIPO, "todas", "abc-123_X")
    await catalogo.borrar(TIPO, "todas", "abc-123_X")
    assert await catalogo.leer(TIPO, "todas", "abc-123_X") is None


async def test_consultar_por_tipo_grupo_y_campos(catalogo: Catalogo) -> None:
    await catalogo.crear(ficha("a", publicador="p1", estado="activa", revocado=False))
    await catalogo.crear(ficha("b", publicador="p1", estado="retirada", revocado=True))
    await catalogo.crear(ficha("c", publicador="p2", estado="activa", revocado=False))
    await catalogo.crear(ficha("d", grupo="otro-grupo", publicador="p1", estado="activa", revocado=False))
    await catalogo.crear(ficha("e", tipo=TipoFicha.SUBIDAS, publicador="p1"))

    assert await _todas(catalogo) == {"a", "b", "c", "d"}
    assert await _todas(catalogo, grupo="todas") == {"a", "b", "c"}
    assert await _todas(catalogo, grupo="grupo-vacio") == set()
    assert await _todas(catalogo, iguales={"publicador": "p1"}) == {"a", "b", "d"}
    assert await _todas(catalogo, iguales={"publicador": "p1", "estado": "activa"}) == {"a", "d"}
    assert await _todas(catalogo, grupo="todas", iguales={"revocado": True}) == {"b"}
    assert await _todas(catalogo, TipoFicha.SUBIDAS) == {"e"}
    assert await _todas(catalogo, TipoFicha.INTENTOS) == set()


async def test_la_misma_clave_en_dos_grupos_son_dos_fichas(catalogo: Catalogo) -> None:
    await catalogo.crear(ficha("subida-1", grupo="publicacion-a"))
    await catalogo.crear(ficha("subida-1", grupo="publicacion-b"))
    await catalogo.borrar(TIPO, "publicacion-a", "subida-1")
    assert await catalogo.leer(TIPO, "publicacion-a", "subida-1") is None
    assert await catalogo.leer(TIPO, "publicacion-b", "subida-1") is not None


@pytest.mark.parametrize("clave", ["../fuera", "con/barra", "con espacio", "", "punto.json", "x" * 200])
async def test_rechaza_claves_peligrosas(catalogo: Catalogo, clave: str) -> None:
    with pytest.raises(ValueError):
        await catalogo.leer(TIPO, "todas", clave)
    with pytest.raises(ValueError):
        await catalogo.leer(TIPO, clave, "todas")
    with pytest.raises(ValueError):
        await catalogo.crear(ficha(clave))
