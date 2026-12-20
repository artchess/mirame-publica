"""Almacén `local`: los archivos en una carpeta.

Para desarrollo, pruebas y un servidor propio con un disco. No necesita Azure ni
el emulador. Como no hay otro lugar a donde subir, los enlaces temporales apuntan
a rutas del propio servicio (`api/almacen_local.py`), firmadas con su clave.
"""

import asyncio
import contextlib
import hashlib
import os
import shutil
from collections.abc import AsyncIterator, Sequence
from datetime import timedelta
from pathlib import Path

from mirame_publica.dominio.errores import ObjetoNoEncontrado, ParteRechazada, SubidaIncompleta
from mirame_publica.dominio.modelos import InfoObjeto, InstruccionSubida, RangoParte, Reloj, ahora_utc
from mirame_publica.dominio.puertos import Almacen, Lectura, validar_objeto
from mirame_publica.seguridad.firmas import Firmante

# Rutas del servicio que atienden los enlaces de este almacén.
RUTA_PARTES = "/almacen-local/partes"
RUTA_OBJETOS = "/almacen-local/objetos"

USO_SUBIDA = "almacen-local-subida"
USO_LECTURA = "almacen-local-lectura"
METODO_SUBIDA = "PUT"

CARPETA_OBJETOS = "objetos"
CARPETA_PARTES = "partes"
TAMANO_TROZO = 1024 * 1024


class AlmacenLocal(Almacen):
    def __init__(self, carpeta: Path, url_base: str, firmante: Firmante, reloj: Reloj = ahora_utc) -> None:
        self._objetos = carpeta / CARPETA_OBJETOS
        self._partes = carpeta / CARPETA_PARTES
        self._url_base = url_base
        self._firmante = firmante
        self._reloj = reloj

    async def preparar(self) -> None:
        await asyncio.to_thread(self._preparar)

    def _preparar(self) -> None:
        self._objetos.mkdir(parents=True, exist_ok=True)
        self._partes.mkdir(parents=True, exist_ok=True)

    async def cerrar(self) -> None:
        return None

    # --- Rutas en disco ---------------------------------------------------------------

    def _ruta_objeto(self, objeto: str) -> Path:
        return self._objetos / validar_objeto(objeto)

    def _carpeta_partes(self, objeto: str) -> Path:
        # El nombre del objeto lleva barras; su huella sirve de nombre de carpeta.
        return self._partes / hashlib.sha256(validar_objeto(objeto).encode()).hexdigest()

    # --- Objetos ----------------------------------------------------------------------

    async def info(self, objeto: str) -> InfoObjeto | None:
        ruta = self._ruta_objeto(objeto)
        try:
            estado = await asyncio.to_thread(ruta.stat)
        except FileNotFoundError:
            return None
        return InfoObjeto(objeto=objeto, tamano=estado.st_size)

    async def listar(self, prefijo: str) -> AsyncIterator[InfoObjeto]:
        for info in await asyncio.to_thread(self._listar, prefijo):
            yield info

    def _listar(self, prefijo: str) -> list[InfoObjeto]:
        if not self._objetos.is_dir():
            return []
        encontrados = []
        for ruta in sorted(self._objetos.rglob("*")):
            if ruta.is_file():
                objeto = ruta.relative_to(self._objetos).as_posix()
                if objeto.startswith(prefijo):
                    encontrados.append(InfoObjeto(objeto=objeto, tamano=ruta.stat().st_size))
        return encontrados

    async def borrar(self, objeto: str) -> None:
        await asyncio.to_thread(self._borrar, objeto)

    def _borrar(self, objeto: str) -> None:
        ruta = self._ruta_objeto(objeto)
        ruta.unlink(missing_ok=True)
        # Quita las carpetas que quedaron vacías, sin salir de la carpeta de objetos.
        carpeta = ruta.parent
        while carpeta != self._objetos:
            try:
                carpeta.rmdir()
            except OSError:
                break
            carpeta = carpeta.parent

    async def leer(self, objeto: str) -> Lectura:
        info = await self.info(objeto)
        if info is None:
            raise ObjetoNoEncontrado(objeto)
        return Lectura(tamano=info.tamano, trozos=self._trozos(self._ruta_objeto(objeto)))

    @staticmethod
    async def _trozos(ruta: Path) -> AsyncIterator[bytes]:
        archivo = await asyncio.to_thread(open, ruta, "rb")
        try:
            while trozo := await asyncio.to_thread(archivo.read, TAMANO_TROZO):
                yield trozo
        finally:
            await asyncio.to_thread(archivo.close)

    # --- Subidas en partes ------------------------------------------------------------

    async def enlaces_subida(
        self, objeto: str, partes: Sequence[RangoParte], vigencia: timedelta
    ) -> dict[int, InstruccionSubida]:
        validar_objeto(objeto)
        vence = self._reloj() + vigencia
        enlaces = {}
        for parte in partes:
            ficha = self._firmante.firmar(USO_SUBIDA, {"o": objeto, "n": parte.numero, "t": parte.tamano}, vence)
            enlaces[parte.numero] = InstruccionSubida(
                metodo=METODO_SUBIDA, url=f"{self._url_base}{RUTA_PARTES}/{ficha}", cabeceras={}
            )
        return enlaces

    async def recibir_parte(self, ficha: str, trozos: AsyncIterator[bytes]) -> None:
        """Guarda una parte que llegó por la ruta del servicio. La ficha dice de qué objeto es y cuánto mide."""
        carga = self._firmante.verificar(USO_SUBIDA, ficha)
        if carga is None:
            raise ParteRechazada("El enlace de subida no es válido o ya venció.")
        objeto, numero, esperado = str(carga["o"]), int(carga["n"]), int(carga["t"])
        carpeta = self._carpeta_partes(objeto)
        await asyncio.to_thread(carpeta.mkdir, parents=True, exist_ok=True)
        destino = carpeta / str(numero)
        temporal = carpeta / f"{numero}.tmp-{os.urandom(4).hex()}"
        recibido = 0
        try:
            archivo = await asyncio.to_thread(open, temporal, "wb")
            try:
                async for trozo in trozos:
                    recibido += len(trozo)
                    if recibido > esperado:
                        raise ParteRechazada(f"La parte {numero} mide más de los {esperado} bytes esperados.")
                    await asyncio.to_thread(archivo.write, trozo)
            finally:
                await asyncio.to_thread(archivo.close)
            if recibido != esperado:
                raise ParteRechazada(f"La parte {numero} mide {recibido} bytes y se esperaban {esperado}.")
            await asyncio.to_thread(os.replace, temporal, destino)
        finally:
            with contextlib.suppress(FileNotFoundError):
                await asyncio.to_thread(temporal.unlink)

    async def partes_recibidas(self, objeto: str) -> dict[int, int]:
        return await asyncio.to_thread(self._partes_recibidas, objeto)

    def _partes_recibidas(self, objeto: str) -> dict[int, int]:
        carpeta = self._carpeta_partes(objeto)
        if not carpeta.is_dir():
            return {}
        return {int(ruta.name): ruta.stat().st_size for ruta in carpeta.iterdir() if ruta.name.isdigit()}

    async def confirmar_subida(self, objeto: str, partes: Sequence[RangoParte], tipo_contenido: str) -> InfoObjeto:
        # El tipo de contenido no se guarda: al leer se deduce de la extensión del objeto.
        return await asyncio.to_thread(self._confirmar, objeto, partes)

    def _confirmar(self, objeto: str, partes: Sequence[RangoParte]) -> InfoObjeto:
        recibidas = self._partes_recibidas(objeto)
        faltan = [parte.numero for parte in partes if recibidas.get(parte.numero) != parte.tamano]
        if faltan:
            raise SubidaIncompleta(f"Faltan partes o no miden lo esperado: {faltan}.")
        carpeta = self._carpeta_partes(objeto)
        destino = self._ruta_objeto(objeto)
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_name(f"{destino.name}.tmp-{os.urandom(4).hex()}")
        try:
            with open(temporal, "wb") as salida:
                for parte in sorted(partes, key=lambda p: p.numero):
                    with open(carpeta / str(parte.numero), "rb") as entrada:
                        shutil.copyfileobj(entrada, salida, TAMANO_TROZO)
            os.replace(temporal, destino)
        finally:
            temporal.unlink(missing_ok=True)
        shutil.rmtree(carpeta, ignore_errors=True)
        return InfoObjeto(objeto=objeto, tamano=destino.stat().st_size)

    async def descartar_subida(self, objeto: str) -> None:
        await asyncio.to_thread(shutil.rmtree, self._carpeta_partes(objeto), True)

    # --- Enlaces ----------------------------------------------------------------------

    async def enlace_lectura(self, objeto: str, vigencia: timedelta) -> str:
        validar_objeto(objeto)
        ficha = self._firmante.firmar(USO_LECTURA, {"o": objeto}, self._reloj() + vigencia)
        return f"{self._url_base}{RUTA_OBJETOS}/{ficha}"

    def ruta_de_lectura(self, ficha: str) -> tuple[str, Path] | None:
        """Para la ruta del servicio: el objeto y el archivo en disco que abre un enlace de lectura."""
        carga = self._firmante.verificar(USO_LECTURA, ficha)
        if carga is None:
            return None
        objeto = str(carga["o"])
        ruta = self._ruta_objeto(objeto)
        return (objeto, ruta) if ruta.is_file() else None
