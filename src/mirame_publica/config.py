"""Configuración del servicio.

Este módulo es el único que lee variables de entorno. Todas llevan el prefijo
`MIRAME_PUBLICA_`. Hay dos tipos:

- Obligatorias: secretos y datos propios de cada despliegue. No tienen valor por
  defecto; si faltan, el servicio no arranca y dice cuál falta.
- Ajustables: tienen un valor por defecto, declarado aquí y en ningún otro lugar.

El servicio no lee archivos `.env`: quien lo lanza llena el entorno
(`uv run --env-file`, Docker Compose, Container Apps).
"""

import re
from datetime import timedelta
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BeforeValidator,
    Field,
    HttpUrl,
    PositiveInt,
    SecretStr,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from mirame_publica.dominio.reglas import Reglas

PREFIJO_ENTORNO = "MIRAME_PUBLICA_"

# Una clave HS256 más corta que su huella (32 bytes) debilita la firma (RFC 7518, sección 3.2).
LARGO_MINIMO_CLAVE_SESIONES = 32
# Azure no firma enlaces con identidad administrada por más de 7 días.
HORAS_MAXIMAS_ENLACE_AZURE = 7 * 24
# Los nombres de tabla de Azure solo admiten letras y números, y empiezan con letra.
PATRON_PREFIJO_TABLAS = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,30}$")
PATRON_NOMBRE_ARCHIVO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")

BYTES_POR_MB = 1024 * 1024


def _lista(valor: Any) -> Any:
    """Convierte `a, b,c` en `("a", "b", "c")`."""
    if isinstance(valor, str):
        return tuple(parte.strip() for parte in valor.split(",") if parte.strip())
    return valor


Lista = Annotated[tuple[str, ...], NoDecode, BeforeValidator(_lista)]


class ConfiguracionInvalida(Exception):
    """La configuración del entorno falta o no es válida."""


def variable(campo: str) -> str:
    """Nombre de la variable de entorno de un campo de `Ajustes`."""
    return f"{PREFIJO_ENTORNO}{campo.upper()}"


class Ajustes(BaseSettings):
    """Toda la configuración del servicio, leída del entorno."""

    model_config = SettingsConfigDict(env_prefix=PREFIJO_ENTORNO, extra="ignore", frozen=True)

    # --- Obligatorias: datos del despliegue y secretos --------------------------------
    url_publica: str = Field(description="Dirección pública del servicio, para armar los enlaces")
    clave_sesiones: SecretStr = Field(description="Clave con que se firman las sesiones")
    almacen: Literal["azure_blob", "local"] = Field(description="Estrategia para los archivos")
    catalogo: Literal["azure_tablas", "local"] = Field(description="Estrategia para las fichas")

    # --- Obligatorias según la estrategia elegida ------------------------------------
    almacen_azure_url: str | None = Field(default=None, description="Dirección del servicio de blobs de la cuenta")
    almacen_azure_contenedor: str | None = Field(default=None, description="Contenedor de blobs")
    almacen_local_carpeta: str | None = Field(default=None, description="Carpeta donde se guardan los archivos")
    catalogo_azure_url: str | None = Field(default=None, description="Dirección del servicio de tablas de la cuenta")
    catalogo_azure_prefijo: str | None = Field(default=None, description="Prefijo del nombre de las tablas")
    catalogo_local_carpeta: str | None = Field(default=None, description="Carpeta donde se guardan las fichas")

    # --- Credencial de Azure ----------------------------------------------------------
    azure_credencial: Literal["identidad", "cadena"] = Field(
        default="identidad", description="Cómo entra a Azure Storage: identidad administrada o cadena de conexión"
    )
    azure_cadena_conexion: SecretStr | None = Field(
        default=None, description="Cadena de conexión; solo para el emulador Azurite"
    )
    azure_id_cliente: str | None = Field(
        default=None, description="Identificador de la identidad administrada del servicio"
    )

    # --- Servidor ---------------------------------------------------------------------
    anfitrion: str = Field(default="127.0.0.1", description="Dirección en que escucha")
    puerto: PositiveInt = Field(default=8000, description="Puerto en que escucha")
    nivel_registro: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", description="Detalle de los registros"
    )
    registro_accesos: bool = Field(default=True, description="Anota cada petición en el registro")
    documentacion: bool = Field(default=False, description="Enciende /docs")

    # --- Acceso de quien evalúa -------------------------------------------------------
    sesion_horas: PositiveInt = Field(default=8, description="Duración de la sesión si quien publica no elige una")
    sesion_horas_maximo: PositiveInt = Field(default=24, description="Tope de la duración de la sesión")
    intentos_maximos: PositiveInt = Field(default=5, description="Contraseñas fallidas antes del bloqueo")
    bloqueo_minutos: PositiveInt = Field(default=15, description="Duración del bloqueo")
    contrasena_minima: PositiveInt = Field(default=8, description="Longitud mínima de la contraseña")
    id_bytes: PositiveInt = Field(default=16, description="Largo del identificador aleatorio del enlace")
    argon2_memoria_kib: PositiveInt | None = Field(
        default=None, description="Memoria de la huella de la contraseña; vacío = lo recomendado por la biblioteca"
    )
    argon2_iteraciones: PositiveInt | None = Field(
        default=None, description="Iteraciones de la huella; vacío = lo recomendado por la biblioteca"
    )
    argon2_paralelismo: PositiveInt | None = Field(
        default=None, description="Hilos de la huella; vacío = lo recomendado por la biblioteca"
    )

    # --- Publicadores -----------------------------------------------------------------
    publicador_id_bytes: PositiveInt = Field(default=6, description="Largo del identificador de un publicador")
    publicador_secreto_bytes: PositiveInt = Field(
        default=32, description="Largo del secreto de una clave de publicador"
    )

    # --- Subidas y enlaces temporales -------------------------------------------------
    parte_mb: PositiveInt = Field(default=8, description="Tamaño de cada parte de una subida")
    enlace_subida_minutos: PositiveInt = Field(default=60, description="Vigencia de los enlaces de subida")
    enlace_lectura_minutos: PositiveInt | None = Field(
        default=None, description="Vigencia máxima del enlace del video; vacío = lo que dure la sesión"
    )

    # --- Qué se publica y límites -----------------------------------------------------
    archivos_obligatorios: Lista = Field(
        default=("reporte.html", "video.mp4"), description="Sin ellos la publicación no se activa"
    )
    archivos_permitidos: Lista = Field(
        default=("reporte.html", "video.mp4"), description="Cualquier otro nombre se rechaza"
    )
    archivo_principal: str = Field(default="reporte.html", description="El archivo que se muestra al abrir el enlace")
    max_mb_por_publicacion: PositiveInt = Field(default=600, description="Tope de tamaño por publicación")
    max_publicaciones: PositiveInt = Field(default=50, description="Tope de publicaciones por publicador")
    caducidad_dias: PositiveInt = Field(default=90, description="Caducidad del enlace si quien publica no elige una")
    caducidad_dias_maximo: PositiveInt = Field(default=365, description="Tope de la caducidad")
    subida_abandonada_horas: PositiveInt = Field(
        default=24, description="Cuándo una subida a medias se considera abandonada"
    )

    # --- Validación -------------------------------------------------------------------

    @field_validator("url_publica", "almacen_azure_url", "catalogo_azure_url")
    @classmethod
    def _url_valida(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        TypeAdapter(HttpUrl).validate_python(valor)
        return valor.rstrip("/")

    @field_validator("clave_sesiones")
    @classmethod
    def _clave_larga(cls, valor: SecretStr) -> SecretStr:
        if len(valor.get_secret_value().encode()) < LARGO_MINIMO_CLAVE_SESIONES:
            raise ValueError(
                f"debe tener al menos {LARGO_MINIMO_CLAVE_SESIONES} bytes; genera una con `mirame-publica generar-clave`"
            )
        return valor

    @field_validator("archivos_obligatorios", "archivos_permitidos")
    @classmethod
    def _nombres_validos(cls, valor: tuple[str, ...]) -> tuple[str, ...]:
        for nombre in valor:
            if not PATRON_NOMBRE_ARCHIVO.fullmatch(nombre):
                raise ValueError(f"«{nombre}» no es un nombre de archivo válido")
        if not valor:
            raise ValueError("no puede quedar vacía")
        return valor

    @model_validator(mode="after")
    def _coherencia(self) -> Self:
        faltan: list[str] = []
        usa_identidad = self.azure_credencial == "identidad"

        if self.almacen == "azure_blob":
            if not self.almacen_azure_contenedor:
                faltan.append("almacen_azure_contenedor")
            if usa_identidad and not self.almacen_azure_url:
                faltan.append("almacen_azure_url")
        elif not self.almacen_local_carpeta:
            faltan.append("almacen_local_carpeta")

        if self.catalogo == "azure_tablas":
            if not self.catalogo_azure_prefijo:
                faltan.append("catalogo_azure_prefijo")
            if usa_identidad and not self.catalogo_azure_url:
                faltan.append("catalogo_azure_url")
        elif not self.catalogo_local_carpeta:
            faltan.append("catalogo_local_carpeta")

        if self.usa_azure and not usa_identidad and self.azure_cadena_conexion is None:
            faltan.append("azure_cadena_conexion")

        if faltan:
            nombres = ", ".join(variable(campo) for campo in faltan)
            raise ValueError(f"faltan variables para la estrategia elegida: {nombres}")

        errores: list[str] = []
        if self.catalogo_azure_prefijo and not PATRON_PREFIJO_TABLAS.fullmatch(self.catalogo_azure_prefijo):
            errores.append(f"{variable('catalogo_azure_prefijo')} solo admite letras y números, y empieza con letra")
        if self.sesion_horas > self.sesion_horas_maximo:
            errores.append(f"{variable('sesion_horas')} no puede pasar de {variable('sesion_horas_maximo')}")
        if self.caducidad_dias > self.caducidad_dias_maximo:
            errores.append(f"{variable('caducidad_dias')} no puede pasar de {variable('caducidad_dias_maximo')}")
        if not set(self.archivos_obligatorios) <= set(self.archivos_permitidos):
            errores.append(
                f"todo lo de {variable('archivos_obligatorios')} debe estar en {variable('archivos_permitidos')}"
            )
        if self.archivo_principal not in self.archivos_obligatorios:
            errores.append(f"{variable('archivo_principal')} debe estar en {variable('archivos_obligatorios')}")
        if self.almacen == "azure_blob" and usa_identidad:
            if self.sesion_horas_maximo > HORAS_MAXIMAS_ENLACE_AZURE:
                errores.append(
                    f"{variable('sesion_horas_maximo')} no puede pasar de {HORAS_MAXIMAS_ENLACE_AZURE} con azure_blob: "
                    "Azure no firma enlaces por más tiempo con identidad administrada"
                )
            if self.enlace_subida_minutos > HORAS_MAXIMAS_ENLACE_AZURE * 60:
                errores.append(
                    f"{variable('enlace_subida_minutos')} no puede pasar de {HORAS_MAXIMAS_ENLACE_AZURE * 60} con azure_blob"
                )
        if errores:
            raise ValueError("; ".join(errores))
        return self

    # --- Derivados --------------------------------------------------------------------

    @property
    def usa_azure(self) -> bool:
        return self.almacen == "azure_blob" or self.catalogo == "azure_tablas"

    @property
    def conexion_segura(self) -> bool:
        """Las cookies solo viajan por HTTPS cuando la dirección pública es HTTPS."""
        return self.url_publica.startswith("https://")

    def reglas(self) -> Reglas:
        """Las reglas de negocio, en las unidades que usan los servicios."""
        return Reglas(
            url_publica=self.url_publica,
            archivo_principal=self.archivo_principal,
            archivos_obligatorios=frozenset(self.archivos_obligatorios),
            archivos_permitidos=frozenset(self.archivos_permitidos),
            max_bytes_por_publicacion=self.max_mb_por_publicacion * BYTES_POR_MB,
            max_publicaciones=self.max_publicaciones,
            contrasena_minima=self.contrasena_minima,
            caducidad=timedelta(days=self.caducidad_dias),
            caducidad_maxima=timedelta(days=self.caducidad_dias_maximo),
            sesion=timedelta(hours=self.sesion_horas),
            sesion_maxima=timedelta(hours=self.sesion_horas_maximo),
            intentos_maximos=self.intentos_maximos,
            bloqueo=timedelta(minutes=self.bloqueo_minutos),
            tamano_parte=self.parte_mb * BYTES_POR_MB,
            vigencia_enlace_subida=timedelta(minutes=self.enlace_subida_minutos),
            vigencia_enlace_lectura=(
                timedelta(minutes=self.enlace_lectura_minutos) if self.enlace_lectura_minutos else None
            ),
            subida_abandonada=timedelta(hours=self.subida_abandonada_horas),
            id_bytes=self.id_bytes,
            publicador_id_bytes=self.publicador_id_bytes,
            publicador_secreto_bytes=self.publicador_secreto_bytes,
        )

    def describir(self) -> dict[str, str]:
        """Los valores efectivos, con los secretos ocultos, para escribirlos en el registro."""
        descripcion: dict[str, str] = {}
        for campo in type(self).model_fields:
            valor = getattr(self, campo)
            if isinstance(valor, SecretStr):
                texto = "(secreto)"
            elif valor is None:
                texto = "(sin valor)"
            elif isinstance(valor, tuple):
                texto = ",".join(valor)
            else:
                texto = str(valor)
            descripcion[variable(campo)] = texto
        return descripcion


def _mensaje(detalle: Any) -> str:
    """El error de validación, dicho en español."""
    contexto = detalle.get("ctx", {})
    match detalle["type"]:
        case "missing":
            return "falta; es obligatoria"
        case "literal_error":
            return f"debe ser {contexto.get('expected', 'uno de los valores admitidos')}".replace(" or ", " o ")
        case "int_parsing" | "int_type":
            return "debe ser un número entero"
        case "greater_than":
            return f"debe ser mayor que {contexto.get('gt')}"
        case "bool_parsing" | "bool_type":
            return "debe ser true o false"
        case "url_parsing" | "url_scheme":
            return "debe ser una dirección http o https completa"
        case _:
            return detalle["msg"].removeprefix("Value error, ")


def cargar_ajustes() -> Ajustes:
    """Lee la configuración del entorno. Si falta algo, dice qué variable es."""
    try:
        return Ajustes()  # type: ignore[call-arg]  # los valores llegan del entorno
    except ValidationError as error:
        lineas = []
        for detalle in error.errors():
            mensaje = _mensaje(detalle)
            if detalle["loc"]:
                campo = str(detalle["loc"][0])
                lineas.append(f"- {variable(campo)}: {mensaje}")
            else:
                lineas.append(f"- {mensaje}")
        raise ConfiguracionInvalida("Configuración no válida:\n" + "\n".join(lineas)) from None
