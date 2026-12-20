"""Los modelos del dominio: las fichas que se guardan y los planes de subida."""

import mimetypes
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any

from pydantic import BaseModel, ConfigDict

Reloj = Callable[[], datetime]

PATRON_SHA256 = re.compile(r"^[0-9a-f]{64}$")
# Lo que admite una clave de ficha en cualquier catálogo: sin barras ni puntos.
PATRON_CLAVE_FICHA = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
# Lo que admite el nombre de un objeto en cualquier almacén.
PATRON_OBJETO = re.compile(r"^[A-Za-z0-9_-]+(?:[./][A-Za-z0-9_-]+)*$")

PREFIJO_PUBLICACIONES = "publicaciones"
TIPO_CONTENIDO_GENERICO = "application/octet-stream"


def ahora_utc() -> datetime:
    return datetime.now(UTC)


# --- Fichas ---------------------------------------------------------------------------


class TipoFicha(StrEnum):
    PUBLICADORES = "publicadores"
    PUBLICACIONES = "publicaciones"
    INTENTOS = "intentos"
    SUBIDAS = "subidas"


@dataclass(frozen=True)
class Ficha:
    """Una ficha tal como la ve el catálogo: una clave, unos campos para consultar y los datos.

    `version` la pone el catálogo. Sirve para guardar con la condición de que nadie
    haya cambiado la ficha desde que se leyó.
    """

    tipo: TipoFicha
    grupo: str
    clave: str
    datos: Mapping[str, Any]
    campos: Mapping[str, str | bool]
    version: str | None = None


class Modelo(BaseModel):
    model_config = ConfigDict(frozen=True)


class Publicador(Modelo):
    id: str
    nombre: str
    huella_clave: str
    creado: datetime
    revocado: datetime | None = None
    # Límites propios; sin valor, valen los del servicio.
    max_publicaciones: int | None = None
    max_mb_por_publicacion: int | None = None


class EstadoPublicacion(StrEnum):
    PENDIENTE = "pendiente"  # creada, sin archivos confirmados
    ACTIVA = "activa"
    RETIRADA = "retirada"  # despublicada; falta terminar de borrar


class Archivo(Modelo):
    """Un archivo vigente de una publicación y el objeto del almacén que lo contiene."""

    nombre: str
    sha256: str
    tamano: int
    objeto: str


class Publicacion(Modelo):
    id: str
    publicador: str
    titulo: str
    huella_contrasena: str
    estado: EstadoPublicacion
    creada: datetime
    actualizada: datetime
    caduca: datetime
    sesion_horas: int
    # Sube al cambiar la contraseña: las sesiones abiertas dejan de valer.
    version_sesiones: int = 0
    archivos: dict[str, Archivo] = {}

    def caducada(self, ahora: datetime) -> bool:
        return ahora >= self.caduca

    def visible(self, ahora: datetime) -> bool:
        return self.estado is EstadoPublicacion.ACTIVA and not self.caducada(ahora)


class Intentos(Modelo):
    publicacion: str
    fallidos: int = 0
    bloqueada_hasta: datetime | None = None

    def bloqueada(self, ahora: datetime) -> bool:
        return self.bloqueada_hasta is not None and ahora < self.bloqueada_hasta


class ArchivoEnSubida(Modelo):
    nombre: str
    sha256: str
    tamano: int
    objeto: str
    subir: bool  # False: no cambió y se conserva el objeto que ya está


class Subida(Modelo):
    id: str
    publicacion: str
    creada: datetime
    archivos: tuple[ArchivoEnSubida, ...]


# --- Archivos y subidas ---------------------------------------------------------------


@dataclass(frozen=True)
class ArchivoDeclarado:
    """Lo que el cliente dice que va a subir."""

    nombre: str
    tamano: int
    sha256: str


@dataclass(frozen=True)
class InfoObjeto:
    objeto: str
    tamano: int


@dataclass(frozen=True)
class RangoParte:
    """Una parte de un archivo: su número (desde 1), dónde empieza y cuánto mide."""

    numero: int
    desde: int
    tamano: int


@dataclass(frozen=True)
class InstruccionSubida:
    """Cómo enviar una parte: el cliente la sigue sin saber qué almacén hay detrás."""

    metodo: str
    url: str
    cabeceras: Mapping[str, str]


@dataclass(frozen=True)
class PartePlan:
    rango: RangoParte
    recibida: bool
    instruccion: InstruccionSubida | None  # sin instrucción si ya se recibió


@dataclass(frozen=True)
class ArchivoPlan:
    nombre: str
    tamano: int
    sha256: str
    partes: tuple[PartePlan, ...]


@dataclass(frozen=True)
class PlanSubida:
    subida: str
    vence: datetime
    archivos: tuple[ArchivoPlan, ...]
    conservados: tuple[str, ...]


# --- Funciones puras ------------------------------------------------------------------


def dividir_en_partes(tamano: int, tamano_parte: int) -> tuple[RangoParte, ...]:
    """Corta un archivo de `tamano` bytes en partes de `tamano_parte`; la última puede ser menor."""
    if tamano <= 0 or tamano_parte <= 0:
        raise ValueError("el tamaño del archivo y el de la parte deben ser positivos")
    partes = []
    desde = 0
    while desde < tamano:
        largo = min(tamano_parte, tamano - desde)
        partes.append(RangoParte(numero=len(partes) + 1, desde=desde, tamano=largo))
        desde += largo
    return tuple(partes)


def prefijo_objetos(publicacion_id: str) -> str:
    """Prefijo de todos los objetos de una publicación."""
    return f"{PREFIJO_PUBLICACIONES}/{publicacion_id}/"


def nombre_objeto(publicacion_id: str, sha256: str, nombre_archivo: str) -> str:
    """Los archivos se nombran por su huella: cambiar el contenido cambia el nombre."""
    extension = PurePosixPath(nombre_archivo).suffix.lower()
    return f"{prefijo_objetos(publicacion_id)}objetos/{sha256}{extension}"


def publicacion_de_objeto(objeto: str) -> str | None:
    """El identificador de la publicación a la que pertenece un objeto."""
    partes = objeto.split("/")
    if len(partes) >= 3 and partes[0] == PREFIJO_PUBLICACIONES:
        return partes[1]
    return None


def tipo_contenido(nombre: str) -> str:
    tipo, _ = mimetypes.guess_type(nombre)
    return tipo or TIPO_CONTENIDO_GENERICO
