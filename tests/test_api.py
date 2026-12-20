"""El servicio de punta a punta, por HTTP, con las estrategias `local`."""

from pathlib import Path

import httpx
import pytest

from mirame_publica.principal import crear_app
from mirame_publica.seguridad.sesiones import NOMBRE_COOKIE

from .conftest import CONTRASENA, URL_PRUEBA, Entorno, ajustes_locales, archivos_de_prueba, declarar

pytestmark = pytest.mark.anyio

API = "/api/v1/publicaciones"


async def _objetos(entorno: Entorno) -> set[str]:
    return {info.objeto async for info in entorno.servicios.almacen.listar("publicaciones/")}


# --- Publicar ---------------------------------------------------------------------------


async def test_publicar_y_ver(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    cuerpo = {"titulo": "Sermón del domingo", "contrasena": CONTRASENA, "archivos": declarar(archivos)}

    creada = (await entorno.cliente.post(API, json=cuerpo, headers=entorno.cabeceras)).json()

    publicacion, plan = creada["publicacion"], creada["plan"]
    assert publicacion["estado"] == "pendiente"
    assert publicacion["enlace"] == f"{URL_PRUEBA}/p/{publicacion['id']}"
    assert CONTRASENA not in publicacion["enlace"]
    assert [archivo["nombre"] for archivo in plan["archivos"]] == ["reporte.html", "video.mp4"]
    assert [len(archivo["partes"]) for archivo in plan["archivos"]] == [1, 3]

    # Pendiente: todavía no se puede entrar, ni con la contraseña correcta.
    assert (await entorno.entrar(publicacion["id"])).status_code == 401

    assert await entorno.subir(plan, archivos) == 4
    activa = await entorno.confirmar(publicacion["id"], plan["subida"])
    assert activa["estado"] == "activa"
    assert {archivo["nombre"]: archivo["tamano"] for archivo in activa["archivos"]} == {
        nombre: len(contenido) for nombre, contenido in archivos.items()
    }

    # Quien evalúa: enlace sin barra, página de contraseña, entrar, reporte y video.
    ruta = f"/p/{publicacion['id']}"
    sin_barra = await entorno.cliente.get(ruta)
    assert sin_barra.status_code == 307 and sin_barra.headers["location"] == f"{ruta}/"

    pagina = await entorno.cliente.get(f"{ruta}/")
    assert pagina.status_code == 200 and 'type="password"' in pagina.text
    assert pagina.headers["cache-control"] == "no-store"
    assert pagina.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in pagina.headers["x-robots-tag"]
    assert (await entorno.cliente.get(f"{ruta}/video.mp4")).status_code == 401

    entrada = await entorno.entrar(publicacion["id"])
    assert entrada.status_code == 303 and entrada.headers["location"] == f"{ruta}/"
    cookie = entrada.headers["set-cookie"]
    assert f"Path={ruta}/" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie

    reporte = await entorno.cliente.get(f"{ruta}/")
    assert reporte.status_code == 200 and reporte.content == archivos["reporte.html"]
    assert reporte.headers["content-type"].startswith("text/html")
    assert reporte.headers["cache-control"] == "no-store"

    video = await entorno.cliente.get(f"{ruta}/video.mp4")
    assert video.status_code == 307 and video.headers["cache-control"] == "no-store"
    # El enlace temporal abre el video sin la cookie, y atiende saltos de reproducción.
    otro = entorno.otro_cliente()
    descarga = await otro.get(video.headers["location"])
    assert descarga.status_code == 200 and descarga.content == archivos["video.mp4"]
    assert descarga.headers["content-type"] == "video/mp4"
    salto = await otro.get(video.headers["location"], headers={"Range": "bytes=100-199"})
    assert salto.status_code == 206 and salto.content == archivos["video.mp4"][100:200]


async def test_la_api_exige_clave_de_publicador(entorno: Entorno) -> None:
    for cabeceras in ({}, {"Authorization": "Bearer mp_noexiste_secreto"}, {"Authorization": "Bearer basura"}):
        respuesta = await entorno.cliente.get(API, headers=cabeceras)
        assert respuesta.status_code == 401
        assert respuesta.json()["error"]["codigo"] == "no_autorizado"
        assert respuesta.headers["www-authenticate"] == "Bearer"

    identificador, _ = entorno.clave.removeprefix("mp_").split("_", 1)
    respuesta = await entorno.cliente.get(API, headers={"Authorization": f"Bearer mp_{identificador}_otro-secreto"})
    assert respuesta.status_code == 401


async def test_una_clave_revocada_deja_de_servir_de_inmediato(entorno: Entorno) -> None:
    assert (await entorno.cliente.get(API, headers=entorno.cabeceras)).status_code == 200
    identificador = entorno.clave.split("_")[1]
    await entorno.servicios.publicadores.revocar(identificador)
    assert (await entorno.cliente.get(API, headers=entorno.cabeceras)).status_code == 401


async def test_cada_publicador_solo_ve_lo_suyo(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    _, otra_clave = await entorno.servicios.publicadores.crear("Beto")
    ajeno = {"Authorization": f"Bearer {otra_clave}"}

    assert (await entorno.cliente.get(API, headers=ajeno)).json() == {"publicaciones": []}
    for metodo, cuerpo in (("GET", None), ("PATCH", {"titulo": "Mío"}), ("DELETE", None)):
        respuesta = await entorno.cliente.request(metodo, f"{API}/{publicacion['id']}", json=cuerpo, headers=ajeno)
        assert respuesta.status_code == 404, metodo
    propias = (await entorno.cliente.get(API, headers=entorno.cabeceras)).json()["publicaciones"]
    assert [propia["id"] for propia in propias] == [publicacion["id"]]


@pytest.mark.parametrize(
    ("cambio", "estado", "fragmento"),
    [
        ({"contrasena": "corta"}, 422, "al menos 8"),
        ({"archivos": [{"nombre": "reporte.html", "tamano": 10, "sha256": "0" * 64}]}, 422, "video.mp4"),
        ({"archivos": "+notas.txt"}, 422, "notas.txt"),
        ({"archivos": "sha-invalida"}, 422, "SHA-256"),
        ({"caducidad_dias": 366}, 422, "365"),
        ({"sesion_horas": 25}, 422, "24"),
        ({"titulo": "   "}, 422, "título"),
        ({"sobra": 1}, 422, "no son válidos"),
        ({"archivos": "enorme"}, 403, "tope"),
    ],
)
async def test_rechaza_lo_que_no_cumple_las_reglas(entorno: Entorno, cambio: dict, estado: int, fragmento: str) -> None:
    archivos = declarar(archivos_de_prueba())
    if cambio.get("archivos") == "+notas.txt":
        cambio = {"archivos": [*archivos, {"nombre": "notas.txt", "tamano": 1, "sha256": "0" * 64}]}
    elif cambio.get("archivos") == "sha-invalida":
        cambio = {"archivos": [{**archivos[0], "sha256": "zz"}, archivos[1]]}
    elif cambio.get("archivos") == "enorme":
        cambio = {"archivos": [archivos[0], {**archivos[1], "tamano": 601 * 1024 * 1024}]}
    cuerpo = {"titulo": "Sermón", "contrasena": CONTRASENA, "archivos": archivos, **cambio}

    respuesta = await entorno.cliente.post(API, json=cuerpo, headers=entorno.cabeceras)

    assert respuesta.status_code == estado, respuesta.text
    assert fragmento in respuesta.text
    assert (await entorno.cliente.get(API, headers=entorno.cabeceras)).json() == {"publicaciones": []}


async def test_tope_de_publicaciones_por_publicador(entorno: Entorno) -> None:
    _, clave = await entorno.servicios.publicadores.crear("Con tope", max_publicaciones=1)
    cabeceras = {"Authorization": f"Bearer {clave}"}
    cuerpo = {"titulo": "Uno", "contrasena": CONTRASENA, "archivos": declarar(archivos_de_prueba())}
    assert (await entorno.cliente.post(API, json=cuerpo, headers=cabeceras)).status_code == 201
    segunda = await entorno.cliente.post(API, json=cuerpo, headers=cabeceras)
    assert segunda.status_code == 403 and segunda.json()["error"]["codigo"] == "limite_excedido"


async def test_no_confirma_una_subida_incompleta(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    cuerpo = {"titulo": "Sermón", "contrasena": CONTRASENA, "archivos": declarar(archivos)}
    creada = (await entorno.cliente.post(API, json=cuerpo, headers=entorno.cabeceras)).json()
    identificador, subida = creada["publicacion"]["id"], creada["plan"]["subida"]

    # Se corta después de la primera parte del video.
    primera = creada["plan"]["archivos"][1]["partes"][0]
    await entorno.cliente.put(primera["url"], content=archivos["video.mp4"][: primera["tamano"]])
    confirmar = await entorno.cliente.post(
        f"{API}/{identificador}/subidas/{subida}/confirmar", headers=entorno.cabeceras
    )
    assert confirmar.status_code == 409 and confirmar.json()["error"]["codigo"] == "subida_incompleta"

    # Reanudar: el plan dice qué llegó y solo se envía lo que falta.
    plan = (await entorno.cliente.get(f"{API}/{identificador}/subidas/{subida}", headers=entorno.cabeceras)).json()
    assert [parte["recibida"] for parte in plan["archivos"][1]["partes"]] == [True, False, False]
    assert plan["archivos"][1]["partes"][0]["url"] is None
    assert await entorno.subir(plan, archivos) == 3
    assert (await entorno.confirmar(identificador, subida))["estado"] == "activa"


async def test_una_parte_con_otro_tamano_se_rechaza(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    cuerpo = {"titulo": "Sermón", "contrasena": CONTRASENA, "archivos": declarar(archivos)}
    creada = (await entorno.cliente.post(API, json=cuerpo, headers=entorno.cabeceras)).json()
    parte = creada["plan"]["archivos"][1]["partes"][0]
    assert (await entorno.cliente.put(parte["url"], content=b"de menos")).status_code == 400
    de_mas = archivos["video.mp4"][: parte["tamano"]] + b"x"
    assert (await entorno.cliente.put(parte["url"], content=de_mas)).status_code == 400
    assert (await entorno.cliente.put(parte["url"] + "x", content=b"firma rota")).status_code == 400


async def test_el_servicio_dice_sus_limites(entorno: Entorno) -> None:
    assert (await entorno.cliente.get("/api/v1/limites")).status_code == 401
    limites = (await entorno.cliente.get("/api/v1/limites", headers=entorno.cabeceras)).json()
    assert limites == {
        "contrasena_minima": 8,
        "caducidad_dias": 90,
        "caducidad_dias_maximo": 365,
        "sesion_horas": 8,
        "sesion_horas_maximo": 24,
        "max_mb_por_publicacion": 600,
        "max_publicaciones": 50,
        "archivos_obligatorios": ["reporte.html", "video.mp4"],
        "archivos_permitidos": ["reporte.html", "video.mp4"],
    }
    # Un publicador con topes propios ve los suyos.
    _, clave = await entorno.servicios.publicadores.crear("Con topes", max_publicaciones=3, max_mb_por_publicacion=100)
    propios = (await entorno.cliente.get("/api/v1/limites", headers={"Authorization": f"Bearer {clave}"})).json()
    assert (propios["max_publicaciones"], propios["max_mb_por_publicacion"]) == (3, 100)


async def test_la_sesion_puede_durar_hasta_el_tope_configurado(tmp_path: Path, reloj) -> None:
    app = crear_app(ajustes_locales(tmp_path, sesion_horas_maximo=168), reloj)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=URL_PRUEBA) as cliente,
    ):
        entorno = Entorno(cliente, app.state.servicios, reloj, (await app.state.servicios.publicadores.crear("Ana"))[1])
        assert (await cliente.get("/api/v1/limites", headers=entorno.cabeceras)).json()["sesion_horas_maximo"] == 168
        publicacion = await entorno.publicar(archivos_de_prueba(), sesion_horas=168)
        assert publicacion["sesion_horas"] == 168
        pasada = await cliente.patch(
            f"{API}/{publicacion['id']}", json={"sesion_horas": 169}, headers=entorno.cabeceras
        )
        assert pasada.status_code == 422 and "entre 1 y 168 horas" in pasada.json()["error"]["mensaje"]

        assert "Max-Age=604800" in (await entorno.entrar(publicacion["id"])).headers["set-cookie"]
        reloj.avanzar(hours=167)
        assert (await cliente.get(f"/p/{publicacion['id']}/")).content.startswith(b"<!doctype html>")
        reloj.avanzar(hours=2)
        assert 'type="password"' in (await cliente.get(f"/p/{publicacion['id']}/")).text


# --- Actualizar -------------------------------------------------------------------------


async def test_actualizar_solo_sube_lo_que_cambio(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    publicacion = await entorno.publicar(archivos)
    antes = await _objetos(entorno)
    await entorno.entrar(publicacion["id"])

    nuevos = {**archivos, "reporte.html": b"<!doctype html><title>Reporte corregido</title>"}
    respuesta = await entorno.cliente.post(
        f"{API}/{publicacion['id']}/subidas", json={"archivos": declarar(nuevos)}, headers=entorno.cabeceras
    )
    plan = respuesta.json()
    assert respuesta.status_code == 201
    assert [archivo["nombre"] for archivo in plan["archivos"]] == ["reporte.html"]
    assert plan["conservados"] == ["video.mp4"]

    # Mientras se sube, quien evalúa sigue viendo el reporte anterior completo.
    assert await entorno.subir(plan, nuevos) == 1
    assert (await entorno.cliente.get(f"/p/{publicacion['id']}/")).content == archivos["reporte.html"]

    actualizada = await entorno.confirmar(publicacion["id"], plan["subida"])

    assert actualizada["enlace"] == publicacion["enlace"], "el enlace no cambia"
    assert (await entorno.cliente.get(f"/p/{publicacion['id']}/")).content == nuevos["reporte.html"], "ni la sesión"
    despues = await _objetos(entorno)
    assert len(despues) == 2 and len(despues & antes) == 1, "el reporte viejo se borró y el video se conservó"


async def test_actualizar_sin_cambios_no_sube_nada(entorno: Entorno) -> None:
    archivos = archivos_de_prueba()
    publicacion = await entorno.publicar(archivos)
    plan = (
        await entorno.cliente.post(
            f"{API}/{publicacion['id']}/subidas", json={"archivos": declarar(archivos)}, headers=entorno.cabeceras
        )
    ).json()
    assert plan["archivos"] == [] and plan["conservados"] == ["reporte.html", "video.mp4"]
    assert (await entorno.confirmar(publicacion["id"], plan["subida"]))["estado"] == "activa"
    assert len(await _objetos(entorno)) == 2


async def test_cambiar_titulo_caducidad_y_sesion(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba(), caducidad_dias=10, sesion_horas=2)
    assert publicacion["sesion_horas"] == 2
    respuesta = await entorno.cliente.patch(
        f"{API}/{publicacion['id']}",
        json={"titulo": "Otro título", "caducidad_dias": 30, "sesion_horas": 4},
        headers=entorno.cabeceras,
    )
    cambiada = respuesta.json()
    assert respuesta.status_code == 200
    assert (cambiada["titulo"], cambiada["sesion_horas"]) == ("Otro título", 4)
    assert cambiada["caduca"] > publicacion["caduca"]


# --- Acceso -----------------------------------------------------------------------------


async def test_un_enlace_que_no_existe_responde_igual_que_uno_real(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    real = await entorno.cliente.get(f"/p/{publicacion['id']}/")
    falso = await entorno.cliente.get("/p/no-existe-este-enlace/")
    assert falso.status_code == real.status_code == 200
    assert falso.text.replace("no-existe-este-enlace", publicacion["id"]) == real.text

    fallo_real = await entorno.entrar(publicacion["id"], "equivocada")
    fallo_falso = await entorno.entrar("no-existe-este-enlace", "equivocada")
    assert fallo_falso.status_code == fallo_real.status_code == 401
    assert fallo_falso.text.replace("no-existe-este-enlace", publicacion["id"]) == fallo_real.text
    assert "set-cookie" not in fallo_real.headers


async def test_la_contrasena_no_se_acepta_en_la_direccion(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    ruta = f"/p/{publicacion['id']}"
    con_parametro = await entorno.cliente.get(f"{ruta}/", params={"contrasena": CONTRASENA})
    assert 'type="password"' in con_parametro.text
    por_direccion = await entorno.cliente.post(f"{ruta}/entrar", params={"contrasena": CONTRASENA})
    assert por_direccion.status_code == 401


async def test_bloqueo_por_intentos_fallidos(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    for _ in range(5):
        assert (await entorno.entrar(publicacion["id"], "equivocada")).status_code == 401

    # Bloqueada: ni la contraseña correcta entra, y la respuesta no dice por qué.
    assert (await entorno.entrar(publicacion["id"])).status_code == 401
    entorno.reloj.avanzar(minutes=14)
    assert (await entorno.entrar(publicacion["id"])).status_code == 401
    entorno.reloj.avanzar(minutes=2)
    assert (await entorno.entrar(publicacion["id"])).status_code == 303


async def test_entrar_bien_reinicia_la_cuenta_de_fallos(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    for _ in range(4):
        await entorno.entrar(publicacion["id"], "equivocada")
    assert (await entorno.entrar(publicacion["id"])).status_code == 303
    for _ in range(4):
        await entorno.entrar(publicacion["id"], "equivocada")
    assert (await entorno.entrar(publicacion["id"])).status_code == 303


async def test_la_sesion_vence_y_vale_solo_para_su_publicacion(entorno: Entorno) -> None:
    primera = await entorno.publicar(archivos_de_prueba(), sesion_horas=2)
    segunda = await entorno.publicar(archivos_de_prueba(semilla=2))
    entrada = await entorno.entrar(primera["id"])
    ficha = entrada.cookies[NOMBRE_COOKIE]

    # La sesión de una publicación no abre otra, aunque se presente a mano.
    otro = entorno.otro_cliente()
    ajena = await otro.get(f"/p/{segunda['id']}/", headers={"Cookie": f"{NOMBRE_COOKIE}={ficha}"})
    assert 'type="password"' in ajena.text

    entorno.reloj.avanzar(hours=1, minutes=59)
    assert (await entorno.cliente.get(f"/p/{primera['id']}/")).content.startswith(b"<!doctype html><title>Reporte")
    entorno.reloj.avanzar(minutes=2)
    assert 'type="password"' in (await entorno.cliente.get(f"/p/{primera['id']}/")).text
    assert (await entorno.cliente.get(f"/p/{primera['id']}/video.mp4")).status_code == 401


async def test_cambiar_la_contrasena_cierra_las_sesiones(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    await entorno.entrar(publicacion["id"])
    for _ in range(5):  # y además queda bloqueada con la contraseña vieja
        await entorno.entrar(publicacion["id"], "equivocada", entorno.otro_cliente())

    cambio = await entorno.cliente.patch(
        f"{API}/{publicacion['id']}", json={"contrasena": "otra-contraseña"}, headers=entorno.cabeceras
    )
    assert cambio.status_code == 200

    assert 'type="password"' in (await entorno.cliente.get(f"/p/{publicacion['id']}/")).text
    assert (await entorno.entrar(publicacion["id"])).status_code == 401
    assert (await entorno.entrar(publicacion["id"], "otra-contraseña")).status_code == 303


async def test_salir_cierra_la_sesion(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    await entorno.entrar(publicacion["id"])
    assert (await entorno.cliente.post(f"/p/{publicacion['id']}/salir")).status_code == 303
    assert 'type="password"' in (await entorno.cliente.get(f"/p/{publicacion['id']}/")).text


async def test_una_publicacion_caducada_responde_como_si_no_existiera(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba(), caducidad_dias=1)
    await entorno.entrar(publicacion["id"])
    entorno.reloj.avanzar(days=1, minutes=1)

    assert 'type="password"' in (await entorno.cliente.get(f"/p/{publicacion['id']}/")).text
    assert (await entorno.entrar(publicacion["id"])).status_code == 401
    vista = (await entorno.cliente.get(f"{API}/{publicacion['id']}", headers=entorno.cabeceras)).json()
    assert vista["caducada"] is True

    # Quien publica puede extender la caducidad mientras no se haya limpiado.
    await entorno.cliente.patch(f"{API}/{publicacion['id']}", json={"caducidad_dias": 5}, headers=entorno.cabeceras)
    assert (await entorno.entrar(publicacion["id"])).status_code == 303


async def test_la_sesion_no_dura_mas_que_la_publicacion(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba(), caducidad_dias=1, sesion_horas=24)
    entorno.reloj.avanzar(hours=23)
    entrada = await entorno.entrar(publicacion["id"])
    assert "Max-Age=3600" in entrada.headers["set-cookie"]


async def test_archivos_y_acciones_que_no_existen(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    await entorno.entrar(publicacion["id"])
    ruta = f"/p/{publicacion['id']}"

    otro = await entorno.cliente.get(f"{ruta}/resumen.json")
    assert otro.status_code == 404 and isinstance(otro.json()["error"], str)
    principal = await entorno.cliente.get(f"{ruta}/reporte.html")
    assert principal.status_code == 307 and principal.headers["location"] == f"{ruta}/"
    # El botón «Capturar» del reporte: recibe un mensaje que el reporte sabe mostrar.
    capturar = await entorno.cliente.post(f"{ruta}/capturar?t=12.5&modo=momento")
    assert capturar.status_code == 404 and "no está disponible" in capturar.json()["error"]


# --- Despublicar ------------------------------------------------------------------------


async def test_despublicar_borra_todo_y_corta_el_acceso(entorno: Entorno) -> None:
    publicacion = await entorno.publicar(archivos_de_prueba())
    otra = await entorno.publicar(archivos_de_prueba(semilla=3))
    await entorno.entrar(publicacion["id"])
    enlace_video = (await entorno.cliente.get(f"/p/{publicacion['id']}/video.mp4")).headers["location"]

    respuesta = await entorno.cliente.delete(f"{API}/{publicacion['id']}", headers=entorno.cabeceras)

    assert respuesta.status_code == 204
    assert 'type="password"' in (await entorno.cliente.get(f"/p/{publicacion['id']}/")).text
    assert (await entorno.entrar(publicacion["id"])).status_code == 401
    assert (await entorno.cliente.get(enlace_video)).status_code == 403, "el enlace del video deja de servir"
    assert (await entorno.cliente.get(f"{API}/{publicacion['id']}", headers=entorno.cabeceras)).status_code == 404
    assert all(f"/{otra['id']}/" in objeto for objeto in await _objetos(entorno)), "solo queda lo de la otra"
    assert len(await _objetos(entorno)) == 2


# --- Otras ------------------------------------------------------------------------------


async def test_salud_y_documentacion_apagada(entorno: Entorno) -> None:
    salud = await entorno.cliente.get("/salud")
    assert salud.status_code == 200 and salud.json()["estado"] == "ok"
    assert (await entorno.cliente.get("/docs")).status_code == 404
    assert (await entorno.cliente.get("/openapi.json")).status_code == 404


async def test_documentacion_encendida_y_cookie_segura_con_https(tmp_path: Path) -> None:
    ajustes = ajustes_locales(tmp_path, documentacion=True, url_publica="https://publica.ejemplo")
    app = crear_app(ajustes)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://publica.ejemplo") as cliente,
    ):
        esquema = (await cliente.get("/openapi.json")).json()
        assert "/api/v1/publicaciones" in esquema["paths"]
        assert not any(ruta.startswith("/p/") for ruta in esquema["paths"])
        entorno = Entorno(cliente, app.state.servicios, None, (await app.state.servicios.publicadores.crear("Ana"))[1])
        publicacion = await entorno.publicar(archivos_de_prueba())
        assert publicacion["enlace"].startswith("https://publica.ejemplo/p/")
        assert "Secure" in (await entorno.entrar(publicacion["id"])).headers["set-cookie"]
