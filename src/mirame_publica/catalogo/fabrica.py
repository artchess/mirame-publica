"""Elige el catálogo según `MIRAME_PUBLICA_CATALOGO`. Solo importa la implementación elegida."""

from pathlib import Path

from mirame_publica.config import Ajustes
from mirame_publica.dominio.puertos import Catalogo


def crear_catalogo(ajustes: Ajustes) -> Catalogo:
    match ajustes.catalogo:
        case "local":
            from mirame_publica.catalogo.local import CatalogoLocal

            return CatalogoLocal(carpeta=Path(ajustes.catalogo_local_carpeta or ""))
        case "azure_tablas":
            return _crear_azure_tablas(ajustes)


def _crear_azure_tablas(ajustes: Ajustes) -> Catalogo:
    from mirame_publica.azure_comun import cadena_conexion, crear_credencial, falta_extra

    try:
        from azure.data.tables.aio import TableServiceClient

        from mirame_publica.catalogo.azure_tablas import CatalogoAzureTablas
    except ImportError as error:
        raise falta_extra(error) from error

    prefijo = ajustes.catalogo_azure_prefijo or ""
    if ajustes.azure_credencial == "cadena":
        servicio = TableServiceClient.from_connection_string(cadena_conexion(ajustes))
        return CatalogoAzureTablas(servicio, prefijo)

    credencial = crear_credencial(ajustes)
    servicio = TableServiceClient(endpoint=ajustes.catalogo_azure_url or "", credential=credencial)
    return CatalogoAzureTablas(servicio, prefijo, credencial=credencial)
