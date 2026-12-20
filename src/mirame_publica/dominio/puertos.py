"""Las dos interfaces de almacenamiento. Ninguna menciona a un proveedor.

- `Almacen` guarda archivos.
- `Catalogo` guarda fichas.

Los servicios trabajan solo contra estas interfaces. Cada implementación vive en
`almacen/` o `catalogo/` y pasa las mismas pruebas de contrato (`tests/contrato/`).
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta

from mirame_publica.dominio.modelos import (
    PATRON_CLAVE_FICHA,
    PATRON_OBJETO,
    Ficha,
    InfoObjeto,
    InstruccionSubida,
    RangoParte,
    TipoFicha,
)


@dataclass(frozen=True)
class Lectura:
    """El contenido de un objeto, para entregarlo en trozos."""

    tamano: int
    trozos: AsyncIterator[bytes]


def validar_objeto(objeto: str) -> str:
    """Rechaza nombres de objeto que un almacén podría interpretar como otra ruta."""
    if not PATRON_OBJETO.fullmatch(objeto):
        raise ValueError(f"nombre de objeto no válido: {objeto!r}")
    return objeto


def validar_clave(valor: str) -> str:
    """Rechaza claves de ficha que un catálogo no admite."""
    if not PATRON_CLAVE_FICHA.fullmatch(valor):
        raise ValueError(f"clave de ficha no válida: {valor!r}")
    return valor


class Almacen(ABC):
    """Dónde viven los archivos."""

    @abstractmethod
    async def preparar(self) -> None:
        """Crea lo que haga falta para empezar a guardar (carpeta, contenedor). Se puede repetir."""

    @abstractmethod
    async def cerrar(self) -> None:
        """Libera conexiones."""

    # --- Objetos ---

    @abstractmethod
    async def info(self, objeto: str) -> InfoObjeto | None:
        """Tamaño del objeto, o `None` si no existe."""

    @abstractmethod
    def listar(self, prefijo: str) -> AsyncIterator[InfoObjeto]:
        """Los objetos cuyo nombre empieza con `prefijo`."""

    @abstractmethod
    async def borrar(self, objeto: str) -> None:
        """Borra el objeto. No falla si no existe."""

    @abstractmethod
    async def leer(self, objeto: str) -> Lectura:
        """Abre el objeto para leerlo. Lanza `ObjetoNoEncontrado` si no existe."""

    # --- Subidas en partes ---

    @abstractmethod
    async def enlaces_subida(
        self, objeto: str, partes: Sequence[RangoParte], vigencia: timedelta
    ) -> dict[int, InstruccionSubida]:
        """Para cada parte, cómo enviarla directo al almacén. La clave es el número de parte."""

    @abstractmethod
    async def partes_recibidas(self, objeto: str) -> dict[int, int]:
        """Las partes que ya llegaron y aún no se confirman: número de parte y tamaño."""

    @abstractmethod
    async def confirmar_subida(self, objeto: str, partes: Sequence[RangoParte], tipo_contenido: str) -> InfoObjeto:
        """Une las partes en el objeto final. Lanza `SubidaIncompleta` si falta alguna o no mide lo esperado."""

    @abstractmethod
    async def descartar_subida(self, objeto: str) -> None:
        """Olvida las partes recibidas que no se confirmaron. No falla si no hay ninguna."""

    # --- Enlaces ---

    @abstractmethod
    async def enlace_lectura(self, objeto: str, vigencia: timedelta) -> str:
        """Un enlace temporal que deja leer ese objeto, y solo ese, sin más credenciales."""


class Catalogo(ABC):
    """Dónde viven las fichas."""

    @abstractmethod
    async def preparar(self) -> None:
        """Crea lo que haga falta para empezar a guardar (carpetas, tablas). Se puede repetir."""

    @abstractmethod
    async def cerrar(self) -> None:
        """Libera conexiones."""

    @abstractmethod
    async def leer(self, tipo: TipoFicha, grupo: str, clave: str) -> Ficha | None:
        """La ficha con esa clave, o `None`."""

    @abstractmethod
    async def crear(self, ficha: Ficha) -> Ficha:
        """Guarda una ficha nueva. Lanza `FichaYaExiste` si la clave está en uso."""

    @abstractmethod
    async def reemplazar(self, ficha: Ficha) -> Ficha:
        """Guarda sobre la ficha leída. Lanza `ConflictoDeVersion` si `ficha.version` ya no es la vigente."""

    @abstractmethod
    async def borrar(self, tipo: TipoFicha, grupo: str, clave: str) -> None:
        """Borra la ficha. No falla si no existe."""

    @abstractmethod
    def consultar(
        self,
        tipo: TipoFicha,
        *,
        grupo: str | None = None,
        iguales: Mapping[str, str | bool] | None = None,
    ) -> AsyncIterator[Ficha]:
        """Las fichas de un tipo; opcionalmente de un grupo y con ciertos campos iguales a un valor."""
