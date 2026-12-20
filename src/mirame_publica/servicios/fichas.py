"""Las fichas con sus tipos: traduce entre los modelos del dominio y el catálogo.

El catálogo guarda fichas genéricas. Aquí se decide, para cada modelo, cuál es su
clave y qué campos se pueden consultar.
"""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from pydantic import BaseModel

from mirame_publica.dominio.errores import ConflictoDeVersion
from mirame_publica.dominio.modelos import (
    Ficha,
    Intentos,
    Publicacion,
    Publicador,
    Subida,
    TipoFicha,
)
from mirame_publica.dominio.puertos import Catalogo

# Los tipos que no se agrupan por nada comparten un solo grupo.
GRUPO_UNICO = "todas"
# Cuántas veces se reintenta una escritura cuando otra petición cambió la misma ficha.
REINTENTOS_POR_CONFLICTO = 5


@dataclass(frozen=True)
class Guardada[T: BaseModel]:
    """Un modelo leído del catálogo, con la versión que hay que presentar para reemplazarlo."""

    valor: T
    version: str | None


class Repositorio[T: BaseModel]:
    def __init__(
        self,
        catalogo: Catalogo,
        tipo: TipoFicha,
        modelo: type[T],
        llave: Callable[[T], tuple[str, str]],
        campos: Callable[[T], dict[str, str | bool]],
    ) -> None:
        self._catalogo = catalogo
        self._tipo = tipo
        self._modelo = modelo
        self._llave = llave
        self._campos = campos

    def _ficha(self, valor: T, version: str | None = None) -> Ficha:
        grupo, clave = self._llave(valor)
        return Ficha(
            tipo=self._tipo,
            grupo=grupo,
            clave=clave,
            datos=valor.model_dump(mode="json"),
            campos=self._campos(valor),
            version=version,
        )

    def _guardada(self, ficha: Ficha) -> Guardada[T]:
        return Guardada(valor=self._modelo.model_validate(ficha.datos), version=ficha.version)

    async def leer(self, grupo: str, clave: str) -> Guardada[T] | None:
        ficha = await self._catalogo.leer(self._tipo, grupo, clave)
        return self._guardada(ficha) if ficha is not None else None

    async def crear(self, valor: T) -> Guardada[T]:
        return self._guardada(await self._catalogo.crear(self._ficha(valor)))

    async def reemplazar(self, anterior: Guardada[T], valor: T) -> Guardada[T]:
        return self._guardada(await self._catalogo.reemplazar(self._ficha(valor, anterior.version)))

    async def borrar(self, grupo: str, clave: str) -> None:
        await self._catalogo.borrar(self._tipo, grupo, clave)

    async def consultar(self, *, grupo: str | None = None, **iguales: str | bool) -> AsyncIterator[Guardada[T]]:
        async for ficha in self._catalogo.consultar(self._tipo, grupo=grupo, iguales=iguales):
            yield self._guardada(ficha)

    async def cambiar(self, grupo: str, clave: str, cambio: Callable[[T], T | None]) -> T | None:
        """Lee, aplica `cambio` y guarda; si otra petición se adelantó, lee de nuevo y repite.

        `cambio` devuelve el modelo nuevo, o `None` para dejarlo como está.
        Devuelve el modelo guardado, o `None` si la ficha no existe.
        """
        for _ in range(REINTENTOS_POR_CONFLICTO):
            guardada = await self.leer(grupo, clave)
            if guardada is None:
                return None
            nuevo = cambio(guardada.valor)
            if nuevo is None:
                return guardada.valor
            try:
                return (await self.reemplazar(guardada, nuevo)).valor
            except ConflictoDeVersion:
                continue
        raise ConflictoDeVersion(f"{self._tipo}/{grupo}/{clave}")


class Fichas:
    """Los cuatro tipos de ficha del servicio."""

    def __init__(self, catalogo: Catalogo) -> None:
        self.publicadores: Repositorio[Publicador] = Repositorio(
            catalogo,
            TipoFicha.PUBLICADORES,
            Publicador,
            llave=lambda publicador: (GRUPO_UNICO, publicador.id),
            campos=lambda publicador: {"revocado": publicador.revocado is not None},
        )
        self.publicaciones: Repositorio[Publicacion] = Repositorio(
            catalogo,
            TipoFicha.PUBLICACIONES,
            Publicacion,
            llave=lambda publicacion: (GRUPO_UNICO, publicacion.id),
            campos=lambda publicacion: {"publicador": publicacion.publicador, "estado": publicacion.estado.value},
        )
        self.intentos: Repositorio[Intentos] = Repositorio(
            catalogo,
            TipoFicha.INTENTOS,
            Intentos,
            llave=lambda intentos: (GRUPO_UNICO, intentos.publicacion),
            campos=lambda intentos: {},
        )
        self.subidas: Repositorio[Subida] = Repositorio(
            catalogo,
            TipoFicha.SUBIDAS,
            Subida,
            llave=lambda subida: (subida.publicacion, subida.id),
            campos=lambda subida: {},
        )
