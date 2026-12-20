"""Almacén `azure_blob`: los archivos en un contenedor privado de Azure Blob Storage.

- Las subidas van directo de la app a Azure, en bloques, con un enlace SAS de escritura.
- El video va directo de Azure al navegador, con un enlace SAS de solo lectura.
- El servicio entra con identidad administrada y firma los enlaces con una clave de
  delegación que le pide a Azure. No hay llave de la cuenta en ningún lado.
  (Con cadena de conexión, para el emulador, se firma con la llave del emulador.)
"""

import base64
import contextlib
from collections.abc import AsyncIterator, Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.storage.blob import BlobBlock, BlobSasPermissions, ContentSettings, UserDelegationKey, generate_blob_sas
from azure.storage.blob.aio import BlobServiceClient

from mirame_publica.dominio.errores import ObjetoNoEncontrado, SubidaIncompleta
from mirame_publica.dominio.modelos import InfoObjeto, InstruccionSubida, RangoParte, Reloj, ahora_utc
from mirame_publica.dominio.puertos import Almacen, Lectura, validar_objeto

if TYPE_CHECKING:
    from azure.core.credentials_async import AsyncTokenCredential

METODO_SUBIDA = "PUT"
# Todos los bloques de un blob deben tener identificadores del mismo largo.
DIGITOS_BLOQUE = 6
# Azure recomienda esta holgura por si los relojes no coinciden.
HOLGURA_RELOJ = timedelta(minutes=15)
# Una clave de delegación no puede durar más de 7 días. Se pide por un poco menos: si el reloj
# del contenedor va adelantado respecto al de Azure, pedir los 7 días justos sería pedir de más.
VIDA_MAXIMA_CLAVE_DELEGADA = timedelta(days=7) - HOLGURA_RELOJ
# La clave se pide por el doble de lo necesario, para reutilizarla en las peticiones siguientes.
FACTOR_VIDA_CLAVE = 2


def _id_bloque(numero: int) -> str:
    return f"{numero:0{DIGITOS_BLOQUE}d}"


def _numero_bloque(identificador: str) -> int | None:
    return int(identificador) if len(identificador) == DIGITOS_BLOQUE and identificador.isdigit() else None


class AlmacenAzureBlob(Almacen):
    def __init__(
        self,
        servicio: BlobServiceClient,
        contenedor: str,
        *,
        credencial: AsyncTokenCredential | None = None,
        llave_cuenta: str | None = None,
        reloj: Reloj = ahora_utc,
    ) -> None:
        """Con `credencial` firma los enlaces con clave de delegación; con `llave_cuenta`, con esa llave."""
        self._servicio = servicio
        self._contenedor = servicio.get_container_client(contenedor)
        self._nombre_contenedor = contenedor
        self._credencial = credencial
        self._llave_cuenta = llave_cuenta
        self._reloj = reloj
        self._clave_delegada: UserDelegationKey | None = None
        self._clave_delegada_vence: datetime | None = None

    async def preparar(self) -> None:
        with contextlib.suppress(ResourceExistsError):
            await self._contenedor.create_container()

    async def cerrar(self) -> None:
        await self._servicio.close()
        if self._credencial is not None:
            await self._credencial.close()

    # --- Objetos ----------------------------------------------------------------------

    def _blob(self, objeto: str) -> Any:
        return self._contenedor.get_blob_client(validar_objeto(objeto))

    async def info(self, objeto: str) -> InfoObjeto | None:
        try:
            propiedades = await self._blob(objeto).get_blob_properties()
        except ResourceNotFoundError:
            return None
        return InfoObjeto(objeto=objeto, tamano=propiedades.size)

    async def listar(self, prefijo: str) -> AsyncIterator[InfoObjeto]:
        async for blob in self._contenedor.list_blobs(name_starts_with=prefijo):
            yield InfoObjeto(objeto=blob.name, tamano=blob.size)

    async def borrar(self, objeto: str) -> None:
        with contextlib.suppress(ResourceNotFoundError):
            await self._blob(objeto).delete_blob(delete_snapshots="include")

    async def leer(self, objeto: str) -> Lectura:
        try:
            descarga = await self._blob(objeto).download_blob()
        except ResourceNotFoundError as error:
            raise ObjetoNoEncontrado(objeto) from error
        return Lectura(tamano=descarga.size, trozos=descarga.chunks())

    # --- Subidas en partes ------------------------------------------------------------

    async def enlaces_subida(
        self, objeto: str, partes: Sequence[RangoParte], vigencia: timedelta
    ) -> dict[int, InstruccionSubida]:
        blob = self._blob(objeto)
        firma = await self._firmar(objeto, BlobSasPermissions(write=True), vigencia)
        enlaces = {}
        for parte in partes:
            id_bloque = base64.b64encode(_id_bloque(parte.numero).encode()).decode()
            enlaces[parte.numero] = InstruccionSubida(
                metodo=METODO_SUBIDA,
                url=f"{blob.url}?comp=block&blockid={quote(id_bloque, safe='')}&{firma}",
                cabeceras={},
            )
        return enlaces

    async def partes_recibidas(self, objeto: str) -> dict[int, int]:
        try:
            _, sin_confirmar = await self._blob(objeto).get_block_list("uncommitted")
        except ResourceNotFoundError:
            return {}
        recibidas = {}
        for bloque in sin_confirmar:
            numero = _numero_bloque(bloque.id)
            if numero is not None:
                recibidas[numero] = bloque.size
        return recibidas

    async def confirmar_subida(self, objeto: str, partes: Sequence[RangoParte], tipo_contenido: str) -> InfoObjeto:
        recibidas = await self.partes_recibidas(objeto)
        faltan = [parte.numero for parte in partes if recibidas.get(parte.numero) != parte.tamano]
        if faltan:
            raise SubidaIncompleta(f"Faltan partes o no miden lo esperado: {faltan}.")
        bloques = [BlobBlock(block_id=_id_bloque(parte.numero)) for parte in sorted(partes, key=lambda p: p.numero)]
        await self._blob(objeto).commit_block_list(
            bloques, content_settings=ContentSettings(content_type=tipo_contenido)
        )
        info = await self.info(objeto)
        if info is None:  # no debería pasar: se acaba de confirmar
            raise SubidaIncompleta("El almacén no encontró el archivo después de confirmarlo.")
        return info

    async def descartar_subida(self, objeto: str) -> None:
        # Azure borra solo los bloques sin confirmar, más o menos a la semana.
        validar_objeto(objeto)

    # --- Enlaces ----------------------------------------------------------------------

    async def enlace_lectura(self, objeto: str, vigencia: timedelta) -> str:
        firma = await self._firmar(objeto, BlobSasPermissions(read=True), vigencia)
        return f"{self._blob(objeto).url}?{firma}"

    async def _firmar(self, objeto: str, permiso: BlobSasPermissions, vigencia: timedelta) -> str:
        ahora = self._reloj()
        vence = ahora + vigencia
        if self._llave_cuenta is None:
            # Un enlace firmado con clave de delegación no puede vencer después que la clave.
            vence = min(vence, ahora + VIDA_MAXIMA_CLAVE_DELEGADA)
        comunes: dict[str, Any] = {
            "account_name": self._servicio.account_name,
            "container_name": self._nombre_contenedor,
            "blob_name": objeto,
            "permission": permiso,
            "start": ahora - HOLGURA_RELOJ,
            "expiry": vence,
        }
        if self._llave_cuenta is not None:
            return generate_blob_sas(account_key=self._llave_cuenta, **comunes)
        return generate_blob_sas(user_delegation_key=await self._clave_para(vence), **comunes)

    async def _clave_para(self, vence: datetime) -> UserDelegationKey:
        """Una clave de delegación que dure al menos hasta `vence`. Se guarda en memoria y se reutiliza."""
        vigente_hasta = self._clave_delegada_vence
        if self._clave_delegada is not None and vigente_hasta is not None and vence <= vigente_hasta:
            return self._clave_delegada
        ahora = self._reloj()
        tope = ahora + VIDA_MAXIMA_CLAVE_DELEGADA
        vence_clave = min(max(ahora + (vence - ahora) * FACTOR_VIDA_CLAVE, vence), tope)
        self._clave_delegada = await self._servicio.get_user_delegation_key(
            key_start_time=ahora - HOLGURA_RELOJ, key_expiry_time=vence_clave
        )
        self._clave_delegada_vence = vence_clave
        return self._clave_delegada
