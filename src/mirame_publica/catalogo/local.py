"""Catálogo `local`: un archivo JSON por ficha, en una carpeta.

Para desarrollo, pruebas y un servidor propio con un disco. No necesita Azure ni
el emulador. La condición al guardar es un número de versión dentro del archivo.
"""

import asyncio
import contextlib
import json
import os
import threading
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import replace
from pathlib import Path

from mirame_publica.dominio.errores import ConflictoDeVersion, FichaYaExiste
from mirame_publica.dominio.modelos import Ficha, TipoFicha
from mirame_publica.dominio.puertos import Catalogo, validar_clave

try:  # no existe en Windows; ahí solo protege el candado del proceso
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

EXTENSION = ".json"
ARCHIVO_CANDADO = ".candado"
VERSION_INICIAL = 1


class CatalogoLocal(Catalogo):
    def __init__(self, carpeta: Path) -> None:
        self._carpeta = carpeta
        self._candado_proceso = threading.Lock()

    async def preparar(self) -> None:
        await asyncio.to_thread(self._preparar)

    def _preparar(self) -> None:
        for tipo in TipoFicha:
            (self._carpeta / tipo.value).mkdir(parents=True, exist_ok=True)

    async def cerrar(self) -> None:
        return None

    async def leer(self, tipo: TipoFicha, grupo: str, clave: str) -> Ficha | None:
        return await asyncio.to_thread(self._leer, tipo, grupo, clave)

    async def crear(self, ficha: Ficha) -> Ficha:
        return await asyncio.to_thread(self._crear, ficha)

    async def reemplazar(self, ficha: Ficha) -> Ficha:
        return await asyncio.to_thread(self._reemplazar, ficha)

    async def borrar(self, tipo: TipoFicha, grupo: str, clave: str) -> None:
        await asyncio.to_thread(self._borrar, tipo, grupo, clave)

    async def consultar(
        self,
        tipo: TipoFicha,
        *,
        grupo: str | None = None,
        iguales: Mapping[str, str | bool] | None = None,
    ) -> AsyncIterator[Ficha]:
        for ficha in await asyncio.to_thread(self._consultar, tipo, grupo, iguales or {}):
            yield ficha

    # --- Trabajo en disco (se ejecuta fuera del bucle de eventos) ---------------------

    def _ruta(self, tipo: TipoFicha, grupo: str, clave: str) -> Path:
        return self._carpeta / tipo.value / validar_clave(grupo) / f"{validar_clave(clave)}{EXTENSION}"

    @contextlib.contextmanager
    def _candado(self) -> Iterator[None]:
        """Una escritura a la vez, también entre procesos: el servicio y el comando comparten carpeta."""
        self._carpeta.mkdir(parents=True, exist_ok=True)
        with self._candado_proceso, open(self._carpeta / ARCHIVO_CANDADO, "a") as archivo:
            if fcntl is not None:
                fcntl.flock(archivo, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(archivo, fcntl.LOCK_UN)

    @staticmethod
    def _cargar(ruta: Path, tipo: TipoFicha, grupo: str, clave: str) -> Ficha | None:
        try:
            contenido = json.loads(ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        return Ficha(
            tipo=tipo,
            grupo=grupo,
            clave=clave,
            datos=contenido["datos"],
            campos=contenido["campos"],
            version=str(contenido["version"]),
        )

    @staticmethod
    def _escribir(ruta: Path, ficha: Ficha, version: int) -> Ficha:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        contenido = {"version": version, "campos": dict(ficha.campos), "datos": dict(ficha.datos)}
        temporal = ruta.with_name(f"{ruta.name}.tmp")
        temporal.write_text(json.dumps(contenido, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporal, ruta)  # o queda la ficha anterior o la nueva, nunca una a medias
        return replace(ficha, version=str(version))

    def _leer(self, tipo: TipoFicha, grupo: str, clave: str) -> Ficha | None:
        return self._cargar(self._ruta(tipo, grupo, clave), tipo, grupo, clave)

    def _crear(self, ficha: Ficha) -> Ficha:
        ruta = self._ruta(ficha.tipo, ficha.grupo, ficha.clave)
        with self._candado():
            if ruta.exists():
                raise FichaYaExiste(f"{ficha.tipo}/{ficha.grupo}/{ficha.clave}")
            return self._escribir(ruta, ficha, VERSION_INICIAL)

    def _reemplazar(self, ficha: Ficha) -> Ficha:
        ruta = self._ruta(ficha.tipo, ficha.grupo, ficha.clave)
        with self._candado():
            vigente = self._cargar(ruta, ficha.tipo, ficha.grupo, ficha.clave)
            if vigente is None or vigente.version != ficha.version:
                raise ConflictoDeVersion(f"{ficha.tipo}/{ficha.grupo}/{ficha.clave}")
            return self._escribir(ruta, ficha, int(vigente.version or 0) + 1)

    def _borrar(self, tipo: TipoFicha, grupo: str, clave: str) -> None:
        ruta = self._ruta(tipo, grupo, clave)
        with self._candado():
            ruta.unlink(missing_ok=True)
            with contextlib.suppress(OSError):  # la carpeta del grupo, si quedó vacía
                ruta.parent.rmdir()

    def _consultar(self, tipo: TipoFicha, grupo: str | None, iguales: Mapping[str, str | bool]) -> list[Ficha]:
        raiz = self._carpeta / tipo.value
        carpetas = [raiz / validar_clave(grupo)] if grupo is not None else sorted(raiz.glob("*"))
        fichas = []
        for carpeta in carpetas:
            if not carpeta.is_dir():
                continue
            for ruta in sorted(carpeta.glob(f"*{EXTENSION}")):
                ficha = self._cargar(ruta, tipo, carpeta.name, ruta.name.removesuffix(EXTENSION))
                if ficha is not None and all(ficha.campos.get(campo) == valor for campo, valor in iguales.items()):
                    fichas.append(ficha)
        return fichas
