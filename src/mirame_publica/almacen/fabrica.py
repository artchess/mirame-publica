"""Elige el almacén según `MIRAME_PUBLICA_ALMACEN`. Solo importa la implementación elegida."""

from pathlib import Path

from mirame_publica.config import Ajustes
from mirame_publica.dominio.modelos import Reloj, ahora_utc
from mirame_publica.dominio.puertos import Almacen
from mirame_publica.seguridad.firmas import Firmante


def crear_almacen(ajustes: Ajustes, firmante: Firmante, reloj: Reloj = ahora_utc) -> Almacen:
    match ajustes.almacen:
        case "local":
            from mirame_publica.almacen.local import AlmacenLocal

            return AlmacenLocal(
                carpeta=Path(ajustes.almacen_local_carpeta or ""),
                url_base=ajustes.url_publica,
                firmante=firmante,
                reloj=reloj,
            )
        case "azure_blob":
            return _crear_azure_blob(ajustes, reloj)


def _crear_azure_blob(ajustes: Ajustes, reloj: Reloj) -> Almacen:
    from mirame_publica.azure_comun import cadena_conexion, crear_credencial, falta_extra

    try:
        from azure.storage.blob.aio import BlobServiceClient

        from mirame_publica.almacen.azure_blob import AlmacenAzureBlob
    except ImportError as error:
        raise falta_extra(error) from error

    contenedor = ajustes.almacen_azure_contenedor or ""
    if ajustes.azure_credencial == "cadena":
        servicio = BlobServiceClient.from_connection_string(cadena_conexion(ajustes))
        return AlmacenAzureBlob(servicio, contenedor, llave_cuenta=servicio.credential.account_key, reloj=reloj)

    credencial = crear_credencial(ajustes)
    servicio = BlobServiceClient(account_url=ajustes.almacen_azure_url or "", credential=credencial)
    return AlmacenAzureBlob(servicio, contenedor, credencial=credencial, reloj=reloj)
