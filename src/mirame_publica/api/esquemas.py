"""Lo que entra y sale por la API de publicador, en JSON."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from mirame_publica.dominio.modelos import ArchivoDeclarado, PlanSubida, Publicacion, Reloj
from mirame_publica.dominio.reglas import Reglas

# Cotas de forma, para rechazar pronto entradas absurdas. Las reglas de negocio están en la configuración.
LARGO_MAXIMO_TITULO = 200
LARGO_MAXIMO_CONTRASENA = 1024
LARGO_MAXIMO_NOMBRE = 100
MAXIMO_ARCHIVOS = 50

Titulo = Annotated[str, Field(min_length=1, max_length=LARGO_MAXIMO_TITULO)]
Contrasena = Annotated[str, Field(max_length=LARGO_MAXIMO_CONTRASENA)]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ArchivoEntrada(Entrada):
    nombre: Annotated[str, Field(min_length=1, max_length=LARGO_MAXIMO_NOMBRE)]
    tamano: Annotated[int, Field(gt=0, description="Tamaño en bytes")]
    sha256: Annotated[str, Field(description="Huella SHA-256 del archivo, en hexadecimal")]

    def declarado(self) -> ArchivoDeclarado:
        return ArchivoDeclarado(nombre=self.nombre, tamano=self.tamano, sha256=self.sha256.lower())


Archivos = Annotated[list[ArchivoEntrada], Field(min_length=1, max_length=MAXIMO_ARCHIVOS)]


class CrearPublicacion(Entrada):
    titulo: Titulo
    contrasena: Contrasena
    archivos: Archivos
    caducidad_dias: Annotated[int | None, Field(description="Hasta cuándo funciona el enlace")] = None
    sesion_horas: Annotated[
        int | None, Field(description="Cuánto dura el acceso después de escribir la contraseña")
    ] = None


class ModificarPublicacion(Entrada):
    titulo: Titulo | None = None
    contrasena: Contrasena | None = None
    caducidad_dias: int | None = None
    sesion_horas: int | None = None


class IniciarSubida(Entrada):
    archivos: Archivos


class ArchivoSalida(BaseModel):
    nombre: str
    tamano: int
    sha256: str


class PublicacionSalida(BaseModel):
    id: str
    titulo: str
    estado: str
    enlace: str
    creada: datetime
    actualizada: datetime
    caduca: datetime
    caducada: bool
    sesion_horas: int
    archivos: list[ArchivoSalida]

    @classmethod
    def desde(cls, publicacion: Publicacion, reglas: Reglas, reloj: Reloj) -> PublicacionSalida:
        return cls(
            id=publicacion.id,
            titulo=publicacion.titulo,
            estado=publicacion.estado.value,
            enlace=reglas.enlace(publicacion.id),
            creada=publicacion.creada,
            actualizada=publicacion.actualizada,
            caduca=publicacion.caduca,
            caducada=publicacion.caducada(reloj()),
            sesion_horas=publicacion.sesion_horas,
            archivos=[
                ArchivoSalida(nombre=archivo.nombre, tamano=archivo.tamano, sha256=archivo.sha256)
                for archivo in publicacion.archivos.values()
            ],
        )


class ParteSalida(BaseModel):
    numero: int
    desde: int
    tamano: int
    recibida: bool
    metodo: str | None = None
    url: str | None = None
    cabeceras: dict[str, str] = {}


class ArchivoPlanSalida(BaseModel):
    nombre: str
    tamano: int
    sha256: str
    partes: list[ParteSalida]


class PlanSalida(BaseModel):
    """Instrucciones para subir: por cada parte, enviar esos bytes con ese método a esa dirección."""

    subida: str
    vence: datetime
    archivos: list[ArchivoPlanSalida]
    conservados: list[str]

    @classmethod
    def desde(cls, plan: PlanSubida) -> PlanSalida:
        return cls(
            subida=plan.subida,
            vence=plan.vence,
            conservados=list(plan.conservados),
            archivos=[
                ArchivoPlanSalida(
                    nombre=archivo.nombre,
                    tamano=archivo.tamano,
                    sha256=archivo.sha256,
                    partes=[
                        ParteSalida(
                            numero=parte.rango.numero,
                            desde=parte.rango.desde,
                            tamano=parte.rango.tamano,
                            recibida=parte.recibida,
                            metodo=parte.instruccion.metodo if parte.instruccion else None,
                            url=parte.instruccion.url if parte.instruccion else None,
                            cabeceras=dict(parte.instruccion.cabeceras) if parte.instruccion else {},
                        )
                        for parte in archivo.partes
                    ],
                )
                for archivo in plan.archivos
            ],
        )


class PublicacionCreada(BaseModel):
    publicacion: PublicacionSalida
    plan: PlanSalida


class ListaPublicaciones(BaseModel):
    publicaciones: list[PublicacionSalida]


class LimitesSalida(BaseModel):
    """Lo que el servicio acepta de este publicador. La app lo usa para avisar antes de enviar."""

    contrasena_minima: int
    caducidad_dias: int
    caducidad_dias_maximo: int
    sesion_horas: int
    sesion_horas_maximo: int
    max_mb_por_publicacion: int
    max_publicaciones: int
    archivos_obligatorios: list[str]
    archivos_permitidos: list[str]
