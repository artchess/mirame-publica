"""Lo que comparten los dos adaptadores de Azure: con qué credencial entran.

- `identidad`: identidad administrada, sin llaves. En Azure se indica cuál con su
  identificador de cliente. Sin identificador se usa la sesión de quien ejecuta
  (`az login`), que es como entra quien administra desde su computadora.
- `cadena`: cadena de conexión. Solo para el emulador Azurite.
"""

from typing import TYPE_CHECKING

from mirame_publica.config import Ajustes, ConfiguracionInvalida

if TYPE_CHECKING:
    from azure.core.credentials_async import AsyncTokenCredential

EXTRA_AZURE = "mirame-publica[azure]"


def falta_extra(error: ImportError) -> ConfiguracionInvalida:
    return ConfiguracionInvalida(
        f"Las estrategias de Azure necesitan el extra `{EXTRA_AZURE}` (falta el módulo «{error.name}»)."
    )


def crear_credencial(ajustes: Ajustes) -> AsyncTokenCredential:
    """La credencial de identidad. Cada adaptador crea la suya y la cierra al terminar."""
    try:
        from azure.identity.aio import DefaultAzureCredential, ManagedIdentityCredential
    except ImportError as error:
        raise falta_extra(error) from error
    if ajustes.azure_id_cliente:
        return ManagedIdentityCredential(client_id=ajustes.azure_id_cliente)
    return DefaultAzureCredential()


def cadena_conexion(ajustes: Ajustes) -> str:
    if ajustes.azure_cadena_conexion is None:  # ya lo comprueba `Ajustes`; aquí por el tipo
        raise ConfiguracionInvalida("Falta la cadena de conexión de Azure.")
    return ajustes.azure_cadena_conexion.get_secret_value()
