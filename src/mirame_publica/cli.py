"""El comando `mirame-publica`: lanza el servicio y lo administra.

Usa los mismos servicios que la API. Se corre en el contenedor (`servir`) o desde
la computadora de quien administra, con las mismas variables de entorno.
"""

import argparse
import asyncio
import logging
import secrets
import sys
from collections.abc import Awaitable, Callable, Sequence

from mirame_publica import __version__
from mirame_publica.config import ConfiguracionInvalida, cargar_ajustes
from mirame_publica.dominio.errores import ErrorDominio
from mirame_publica.principal import Servicios, crear_app, crear_servicios

FORMATO_REGISTRO = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Bytes aleatorios de una clave de sesiones nueva: más que el mínimo que exige la configuración.
BYTES_CLAVE_SESIONES = 48
FORMATO_FECHA = "%Y-%m-%d %H:%M"


def _analizador() -> argparse.ArgumentParser:
    analizador = argparse.ArgumentParser(
        prog="mirame-publica",
        description="Servicio de publicaciones de Mírame. La configuración llega por variables MIRAME_PUBLICA_*.",
    )
    analizador.add_argument("--version", action="version", version=f"mirame-publica {__version__}")
    comandos = analizador.add_subparsers(dest="comando", required=True, metavar="comando")

    comandos.add_parser("servir", help="Lanza el servicio web")
    comandos.add_parser("preparar", help="Crea las carpetas, el contenedor o las tablas que falten")
    comandos.add_parser("limpiar", help="Borra lo caducado y los restos de subidas abandonadas")
    comandos.add_parser("generar-clave", help="Escribe una clave nueva para MIRAME_PUBLICA_CLAVE_SESIONES")
    comandos.add_parser("configuracion", help="Muestra la configuración efectiva, sin secretos")

    publicadores = comandos.add_parser("publicadores", help="Da de alta, lista y revoca publicadores")
    acciones = publicadores.add_subparsers(dest="accion", required=True, metavar="acción")
    crear = acciones.add_parser("crear", help="Da de alta a un publicador y muestra su clave una sola vez")
    crear.add_argument("nombre", help="Nombre de la persona, para reconocerla en la lista")
    crear.add_argument("--max-publicaciones", type=int, help="Tope propio de publicaciones")
    crear.add_argument("--max-mb", type=int, help="Tope propio de tamaño por publicación, en MB")
    acciones.add_parser("listar", help="Lista los publicadores")
    revocar = acciones.add_parser("revocar", help="Revoca la clave de un publicador, con efecto inmediato")
    revocar.add_argument("id", help="Identificador del publicador")
    return analizador


async def _con_servicios(accion: Callable[[Servicios], Awaitable[None]]) -> None:
    servicios = crear_servicios(cargar_ajustes())
    try:
        await accion(servicios)
    finally:
        await servicios.cerrar()


def _servir() -> None:
    import uvicorn

    ajustes = cargar_ajustes()
    logging.basicConfig(level=ajustes.nivel_registro, format=FORMATO_REGISTRO)
    uvicorn.run(
        crear_app(ajustes),
        host=ajustes.anfitrion,
        port=ajustes.puerto,
        log_config=None,  # usa el registro configurado arriba
        access_log=ajustes.registro_accesos,
    )


async def _preparar(servicios: Servicios) -> None:
    await servicios.almacen.preparar()
    await servicios.catalogo.preparar()
    print("Listo: el almacén y el catálogo están preparados.")


async def _limpiar(servicios: Servicios) -> None:
    resumen = await servicios.limpieza.limpiar()
    print(
        f"Limpieza terminada: {resumen.publicaciones_borradas} publicaciones, "
        f"{resumen.subidas_borradas} subidas y {resumen.objetos_borrados} archivos sueltos borrados."
    )


def _publicadores(argumentos: argparse.Namespace) -> Callable[[Servicios], Awaitable[None]]:
    async def crear(servicios: Servicios) -> None:
        publicador, clave = await servicios.publicadores.crear(
            argumentos.nombre,
            max_publicaciones=argumentos.max_publicaciones,
            max_mb_por_publicacion=argumentos.max_mb,
        )
        print(f"Publicador creado: {publicador.nombre} ({publicador.id})")
        print()
        print(f"  Servicio: {servicios.reglas.url_publica}")
        print(f"  Clave:    {clave}")
        print()
        print("Entrégale la clave por un medio privado. No se puede volver a ver: solo se guarda su huella.")

    async def listar(servicios: Servicios) -> None:
        publicadores = await servicios.publicadores.listar()
        if not publicadores:
            print("No hay publicadores. Crea uno con: mirame-publica publicadores crear <nombre>")
            return
        for publicador in publicadores:
            estado = f"revocado el {publicador.revocado:{FORMATO_FECHA}}" if publicador.revocado else "activo"
            print(f"{publicador.id}  {publicador.nombre}  (alta {publicador.creado:{FORMATO_FECHA}}, {estado})")

    async def revocar(servicios: Servicios) -> None:
        publicador = await servicios.publicadores.revocar(argumentos.id)
        print(f"Clave revocada: {publicador.nombre} ({publicador.id}). Sus publicaciones siguen en línea.")

    return {"crear": crear, "listar": listar, "revocar": revocar}[argumentos.accion]


def principal(argv: Sequence[str] | None = None) -> int:
    argumentos = _analizador().parse_args(argv)
    try:
        match argumentos.comando:
            case "generar-clave":
                print(secrets.token_urlsafe(BYTES_CLAVE_SESIONES))
            case "servir":
                _servir()
            case "configuracion":
                for nombre, valor in cargar_ajustes().describir().items():
                    print(f"{nombre}={valor}")
            case "preparar":
                asyncio.run(_con_servicios(_preparar))
            case "limpiar":
                asyncio.run(_con_servicios(_limpiar))
            case "publicadores":
                asyncio.run(_con_servicios(_publicadores(argumentos)))
    except (ConfiguracionInvalida, ErrorDominio) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
