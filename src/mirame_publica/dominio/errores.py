"""Errores del dominio. La capa `api/` los traduce a respuestas HTTP."""


class ErrorDominio(Exception):
    """Un error con un código estable para el cliente y un mensaje para la persona."""

    codigo = "error"

    def __init__(self, mensaje: str) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje


class NoAutorizado(ErrorDominio):
    """La clave de publicador falta, no existe o está revocada."""

    codigo = "no_autorizado"


class NoEncontrado(ErrorDominio):
    """Lo pedido no existe, o no es de quien lo pide."""

    codigo = "no_encontrado"


class DatosInvalidos(ErrorDominio):
    """Lo que mandó el cliente no cumple las reglas."""

    codigo = "datos_invalidos"


class LimiteExcedido(ErrorDominio):
    """Se pasó un tope: tamaño, número de publicaciones."""

    codigo = "limite_excedido"


class SubidaIncompleta(ErrorDominio):
    """Faltan partes de un archivo, o no tienen el tamaño esperado."""

    codigo = "subida_incompleta"


class Conflicto(ErrorDominio):
    """Otra operación cambió lo mismo al mismo tiempo."""

    codigo = "conflicto"


class AccesoDenegado(ErrorDominio):
    """No se pudo entrar a una publicación. Nunca dice el motivo."""

    codigo = "acceso_denegado"


# --- Errores de los puertos: los lanzan los adaptadores y los atienden los servicios ----


class FichaYaExiste(Exception):
    """Se quiso crear una ficha con una clave que ya está en uso."""


class ConflictoDeVersion(Exception):
    """La ficha cambió, o desapareció, desde que se leyó."""


class ObjetoNoEncontrado(Exception):
    """El archivo pedido no está en el almacén."""


class ParteRechazada(Exception):
    """Una parte de una subida no se aceptó: enlace vencido o tamaño distinto del esperado."""
