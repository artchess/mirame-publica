"""Huellas, claves de publicador, fichas firmadas y sesiones."""

from datetime import timedelta

from mirame_publica.dominio.modelos import dividir_en_partes, nombre_objeto, publicacion_de_objeto
from mirame_publica.seguridad.firmas import Firmante
from mirame_publica.seguridad.huellas import ClavePublicador, HuellasContrasena, misma_huella
from mirame_publica.seguridad.sesiones import Sesion, Sesiones

from .conftest import CLAVE_SESIONES_PRUEBA, RelojFalso

HUELLAS = HuellasContrasena(memoria_kib=8, iteraciones=1, paralelismo=1)


def test_la_huella_de_la_contrasena_no_es_la_contrasena() -> None:
    huella = HUELLAS.calcular("mi contraseña")
    assert huella.startswith("$argon2id$") and "mi contraseña" not in huella
    assert HUELLAS.calcular("mi contraseña") != huella, "cada huella lleva su propia sal"
    assert HUELLAS.verificar(huella, "mi contraseña")
    assert not HUELLAS.verificar(huella, "otra")
    assert not HUELLAS.verificar("esto no es una huella", "mi contraseña")
    HUELLAS.simular("cualquiera")  # no falla


def test_clave_de_publicador() -> None:
    clave = ClavePublicador.nueva(id_bytes=6, secreto_bytes=32)
    texto = str(clave)
    assert texto.startswith("mp_") and len(clave.id) == 12
    assert ClavePublicador.leer(texto) == clave, "aunque el secreto lleve guiones bajos"
    assert clave.secreto not in clave.huella()
    assert misma_huella(clave.huella(), ClavePublicador.leer(texto).huella())
    for basura in ("", "mp_", "mp_solo-id", "mp__secreto", "xx_id_secreto", "mp_id_"):
        assert ClavePublicador.leer(basura) is None, basura


def test_ficha_firmada_un_uso_y_un_vencimiento(reloj: RelojFalso) -> None:
    firmante = Firmante(CLAVE_SESIONES_PRUEBA, reloj)
    ficha = firmante.firmar("subida", {"objeto": "a/b"}, reloj() + timedelta(minutes=5))

    assert firmante.verificar("subida", ficha)["objeto"] == "a/b"
    assert firmante.verificar("lectura", ficha) is None, "no sirve para otro uso"
    assert Firmante("otra-clave-distinta-de-la-del-servicio-123", reloj).verificar("subida", ficha) is None
    assert firmante.verificar("subida", ficha[:-2] + "xx") is None
    assert firmante.verificar("subida", "no-es-una-ficha") is None
    reloj.avanzar(minutes=5)
    assert firmante.verificar("subida", ficha) is None, "venció"


def test_sesion(reloj: RelojFalso) -> None:
    sesiones = Sesiones(Firmante(CLAVE_SESIONES_PRUEBA, reloj))
    sesion = Sesion(publicacion="abc", version=3, vence=reloj() + timedelta(hours=8))
    assert sesiones.leer(sesiones.emitir(sesion)) == sesion
    assert sesiones.leer(None) is None and sesiones.leer("") is None and sesiones.leer("basura") is None
    # Una ficha firmada para otra cosa no vale como sesión.
    otra = Firmante(CLAVE_SESIONES_PRUEBA, reloj).firmar(
        "almacen-local-lectura", {"pub": "abc", "ver": 3}, sesion.vence
    )
    assert sesiones.leer(otra) is None


def test_dividir_en_partes() -> None:
    partes = dividir_en_partes(25, 10)
    assert [(parte.numero, parte.desde, parte.tamano) for parte in partes] == [(1, 0, 10), (2, 10, 10), (3, 20, 5)]
    assert [parte.tamano for parte in dividir_en_partes(20, 10)] == [10, 10]
    assert [parte.tamano for parte in dividir_en_partes(3, 10)] == [3]


def test_los_objetos_se_nombran_por_su_huella() -> None:
    objeto = nombre_objeto("pub-1", "ab" * 32, "Video.MP4")
    assert objeto == f"publicaciones/pub-1/objetos/{'ab' * 32}.mp4"
    assert publicacion_de_objeto(objeto) == "pub-1"
    assert publicacion_de_objeto("otra-cosa/pub-1/x") is None
