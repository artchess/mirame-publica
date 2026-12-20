"""Catálogo `azure_tablas`: una tabla por tipo de ficha, en Azure Table Storage.

Cada ficha es una fila: `PartitionKey` es el grupo y `RowKey` la clave. Los datos
van como JSON en una columna, y los campos para consultar, cada uno en la suya.
La condición al guardar es la etiqueta de versión (ETag) que Azure da a cada fila.
"""

import contextlib
import json
import re
from collections.abc import AsyncIterator, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from azure.data.tables import UpdateMode
from azure.data.tables.aio import TableClient, TableServiceClient

from mirame_publica.dominio.errores import ConflictoDeVersion, FichaYaExiste
from mirame_publica.dominio.modelos import Ficha, TipoFicha
from mirame_publica.dominio.puertos import Catalogo, validar_clave

if TYPE_CHECKING:
    from azure.core.credentials_async import AsyncTokenCredential

COLUMNA_GRUPO = "PartitionKey"
COLUMNA_CLAVE = "RowKey"
COLUMNA_DATOS = "datos"
COLUMNAS_RESERVADAS = frozenset({COLUMNA_GRUPO, COLUMNA_CLAVE, COLUMNA_DATOS, "Timestamp", "etag"})
PATRON_CAMPO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validar_campo(campo: str) -> str:
    if campo in COLUMNAS_RESERVADAS or not PATRON_CAMPO.fullmatch(campo):
        raise ValueError(f"nombre de campo no válido: {campo!r}")
    return campo


class CatalogoAzureTablas(Catalogo):
    def __init__(
        self,
        servicio: TableServiceClient,
        prefijo: str,
        *,
        credencial: AsyncTokenCredential | None = None,
    ) -> None:
        self._servicio = servicio
        self._prefijo = prefijo
        self._credencial = credencial
        self._tablas: dict[TipoFicha, TableClient] = {}

    def nombre_tabla(self, tipo: TipoFicha) -> str:
        return f"{self._prefijo}{tipo.value}"

    def _tabla(self, tipo: TipoFicha) -> TableClient:
        if tipo not in self._tablas:
            self._tablas[tipo] = self._servicio.get_table_client(self.nombre_tabla(tipo))
        return self._tablas[tipo]

    async def preparar(self) -> None:
        for tipo in TipoFicha:
            await self._servicio.create_table_if_not_exists(self.nombre_tabla(tipo))

    async def cerrar(self) -> None:
        for tabla in self._tablas.values():
            await tabla.close()
        await self._servicio.close()
        if self._credencial is not None:
            await self._credencial.close()

    # --- Conversión entre ficha y fila ------------------------------------------------

    @staticmethod
    def _fila(ficha: Ficha) -> dict[str, Any]:
        fila: dict[str, Any] = {_validar_campo(campo): valor for campo, valor in ficha.campos.items()}
        fila[COLUMNA_GRUPO] = validar_clave(ficha.grupo)
        fila[COLUMNA_CLAVE] = validar_clave(ficha.clave)
        fila[COLUMNA_DATOS] = json.dumps(dict(ficha.datos), ensure_ascii=False, separators=(",", ":"))
        return fila

    @staticmethod
    def _ficha(tipo: TipoFicha, fila: Mapping[str, Any]) -> Ficha:
        campos = {campo: valor for campo, valor in fila.items() if campo not in COLUMNAS_RESERVADAS}
        return Ficha(
            tipo=tipo,
            grupo=fila[COLUMNA_GRUPO],
            clave=fila[COLUMNA_CLAVE],
            datos=json.loads(fila[COLUMNA_DATOS]),
            campos=campos,
            version=fila.metadata["etag"],  # type: ignore[attr-defined]  # TableEntity
        )

    # --- Operaciones ------------------------------------------------------------------

    async def leer(self, tipo: TipoFicha, grupo: str, clave: str) -> Ficha | None:
        try:
            fila = await self._tabla(tipo).get_entity(validar_clave(grupo), validar_clave(clave))
        except ResourceNotFoundError:
            return None
        return self._ficha(tipo, fila)

    async def crear(self, ficha: Ficha) -> Ficha:
        try:
            resultado = await self._tabla(ficha.tipo).create_entity(self._fila(ficha))
        except ResourceExistsError as error:
            raise FichaYaExiste(f"{ficha.tipo}/{ficha.grupo}/{ficha.clave}") from error
        return replace(ficha, version=resultado["etag"])

    async def reemplazar(self, ficha: Ficha) -> Ficha:
        if ficha.version is None:
            raise ConflictoDeVersion("la ficha no se leyó del catálogo")
        try:
            resultado = await self._tabla(ficha.tipo).update_entity(
                self._fila(ficha),
                mode=UpdateMode.REPLACE,
                etag=ficha.version,
                match_condition=MatchConditions.IfNotModified,
            )
        except (ResourceModifiedError, ResourceNotFoundError) as error:
            raise ConflictoDeVersion(f"{ficha.tipo}/{ficha.grupo}/{ficha.clave}") from error
        return replace(ficha, version=resultado["etag"])

    async def borrar(self, tipo: TipoFicha, grupo: str, clave: str) -> None:
        with contextlib.suppress(ResourceNotFoundError):
            await self._tabla(tipo).delete_entity(validar_clave(grupo), validar_clave(clave))

    async def consultar(
        self,
        tipo: TipoFicha,
        *,
        grupo: str | None = None,
        iguales: Mapping[str, str | bool] | None = None,
    ) -> AsyncIterator[Ficha]:
        condiciones: list[str] = []
        parametros: dict[str, Any] = {}
        if grupo is not None:
            condiciones.append(f"{COLUMNA_GRUPO} eq @grupo")
            parametros["grupo"] = validar_clave(grupo)
        for numero, (campo, valor) in enumerate((iguales or {}).items()):
            condiciones.append(f"{_validar_campo(campo)} eq @valor{numero}")
            parametros[f"valor{numero}"] = valor
        tabla = self._tabla(tipo)
        if condiciones:
            filas = tabla.query_entities(" and ".join(condiciones), parameters=parametros)
        else:
            filas = tabla.list_entities()
        async for fila in filas:
            yield self._ficha(tipo, fila)
