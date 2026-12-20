"""Genera los diagramas SVG de docs/arquitectura.md de mirame-publica.

Uso: python diagramas.py <carpeta de salida>
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

SALIDA = Path(sys.argv[1])
FUENTE = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
TINTA, TENUE, LINEA = "#1f2937", "#566070", "#64748b"
COLORES = {
    "azul": ("#eff6ff", "#2563eb"),
    "verde": ("#ecfdf5", "#059669"),
    "ambar": ("#fffbeb", "#d97706"),
    "violeta": ("#f5f3ff", "#7c3aed"),
    "gris": ("#f8fafc", "#64748b"),
    "cielo": ("#f0f9ff", "#0284c7"),
    "blanco": ("#ffffff", "#94a3b8"),
}


def ancho(texto: str, tam: float, negrita: bool = False, mono: bool = False) -> float:
    """Ancho aproximado de un texto, sin métricas de fuente."""
    if mono:
        return len(texto) * tam * 0.61
    total = 0.0
    for c in texto:
        if c in "iljI.,:;'|!·()[]/ ":
            total += 0.31
        elif c in "mwMW":
            total += 0.86
        elif c in "→←—":
            total += 0.95
        elif c.isupper():
            total += 0.68
        elif c.isdigit():
            total += 0.58
        else:
            total += 0.54
    return total * tam * (1.06 if negrita else 1.0)


class Svg:
    def __init__(self, w: int, h: int, titulo: str, sub: str = ""):
        self.w, self.h = w, h
        self.cuerpo: list[str] = []
        self.marcas: set[str] = set()
        self.texto(30, 36, titulo, tam=20, negrita=True)
        if sub:
            self.texto(30, 58, sub, tam=13, color=TENUE)

    # ---- primitivas
    def texto(self, x, y, t, tam=12.5, color=TINTA, ancla="start", negrita=False, mono=False, cursiva=False):
        estilo = f'font-size="{tam}" fill="{color}" text-anchor="{ancla}"'
        if negrita:
            estilo += ' font-weight="600"'
        if cursiva:
            estilo += ' font-style="italic"'
        if mono:
            estilo += f' font-family="{MONO}"'
        self.cuerpo.append(f'<text x="{x}" y="{y}" {estilo}>{html.escape(t)}</text>')

    def rect(self, x, y, w, h, relleno, trazo, punteada=False, radio=10, grosor=1.5):
        extra = ' stroke-dasharray="7 5"' if punteada else ""
        self.cuerpo.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radio}" fill="{relleno}" '
            f'stroke="{trazo}" stroke-width="{grosor}"{extra}/>'
        )

    def caja(
        self,
        x,
        y,
        w,
        h,
        color,
        titulo="",
        lineas=(),
        punteada=False,
        tam_titulo=15,
        tam=12.5,
        paso=18,
        mono_titulo=False,
        insignia=None,
    ):
        relleno, trazo = COLORES[color]
        self.rect(x, y, w, h, relleno, trazo, punteada)
        tx = x + 16
        ty = y + 26
        if insignia is not None:
            self.insignia(x + 24, y + 22, insignia, trazo)
            tx = x + 44
        if titulo:
            self.texto(tx, ty, titulo, tam=tam_titulo, negrita=True, mono=mono_titulo)
        ly = ty + 22
        for linea in lineas:
            if isinstance(linea, tuple):
                t, estilo = linea
            else:
                t, estilo = linea, ""
            self.texto(
                x + 16,
                ly,
                t,
                tam=tam if estilo != "mono" else tam - 0.5,
                color=TINTA if estilo in ("fuerte", "mono") else TENUE,
                mono=estilo == "mono",
                negrita=estilo == "fuerte",
            )
            ly += paso

    def marco(self, x, y, w, h, color, etiqueta, abajo=False):
        _, trazo = COLORES[color]
        self.rect(x, y, w, h, "none", trazo, punteada=True, radio=14, grosor=1.5)
        ey = y + h - 12 if abajo else y + 22
        self.texto(x + 16, ey, etiqueta, tam=12.5, color=trazo, negrita=True)

    def etiqueta(self, cx, y, t, tam=12, color=TINTA, negrita=False, fondo="#ffffff", mono=False):
        a = ancho(t, tam, negrita, mono) + 14
        self.cuerpo.append(
            f'<rect x="{cx - a / 2:.1f}" y="{y - tam + 1:.1f}" width="{a:.1f}" height="{tam + 7}" rx="4" '
            f'fill="{fondo}" fill-opacity="0.94"/>'
        )
        self.texto(cx, y + 2, t, tam=tam, color=color, ancla="middle", negrita=negrita, mono=mono)

    def _marca(self, color: str) -> str:
        self.marcas.add(color)
        return "m" + color.lstrip("#")

    def flecha(self, puntos, color=LINEA, punteada=False, doble=False, grosor=1.8):
        m = self._marca(color)
        d = "M " + " L ".join(f"{x},{y}" for x, y in puntos)
        extra = ' stroke-dasharray="6 5"' if punteada else ""
        inicio = f' marker-start="url(#{m})"' if doble else ""
        self.cuerpo.append(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{grosor}" stroke-linejoin="round"'
            f'{extra}{inicio} marker-end="url(#{m})"/>'
        )

    def linea(self, x1, y1, x2, y2, color=LINEA, punteada=True, grosor=1.2):
        extra = ' stroke-dasharray="4 5"' if punteada else ""
        self.cuerpo.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{grosor}"{extra}/>'
        )

    def insignia(self, cx, cy, n, color=TINTA):
        self.cuerpo.append(f'<circle cx="{cx}" cy="{cy}" r="11" fill="{color}"/>')
        self.texto(cx, cy + 4.5, str(n), tam=12.5, color="#ffffff", ancla="middle", negrita=True)

    def guardar(self, nombre: str):
        marcas = "".join(
            f'<marker id="m{c.lstrip("#")}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7.5" '
            f'markerHeight="7.5" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="{c}"/></marker>'
            for c in sorted(self.marcas)
        )
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
            f'height="{self.h}" font-family="{FUENTE}">\n<defs>{marcas}</defs>\n'
            f'<rect x="0.75" y="0.75" width="{self.w - 1.5}" height="{self.h - 1.5}" rx="12" fill="#ffffff" '
            f'stroke="#e5e7eb" stroke-width="1.5"/>\n' + "\n".join(self.cuerpo) + "\n</svg>\n"
        )
        (SALIDA / nombre).write_text(svg, encoding="utf-8")


# ----------------------------------------------------------------------------- 1. Vista general
def contexto():
    s = Svg(1340, 720, "Vista general", "Quién habla con quién. Los archivos grandes nunca pasan por el servicio.")
    azul, verde, ambar, violeta, gris = (COLORES[c][1] for c in ("azul", "verde", "ambar", "violeta", "gris"))

    s.marco(400, 84, 910, 612, "cielo", "Nube (Azure)", abajo=True)

    s.caja(
        30,
        150,
        250,
        120,
        "azul",
        "Quien publica",
        ["App Mírame de escritorio", ("mirame publicar", "mono"), ("mirame actualizar · despublicar", "mono")],
    )
    s.caja(
        30,
        340,
        250,
        120,
        "violeta",
        "Quien evalúa",
        ["Cualquier navegador", "No instala nada", "Solo necesita enlace y contraseña"],
    )
    s.caja(
        30,
        560,
        250,
        110,
        "gris",
        "Quien administra",
        ["Comando de administración", ("mirame-publica publicadores", "mono"), ("mirame-publica limpiar", "mono")],
    )

    s.caja(
        470,
        170,
        310,
        300,
        "verde",
        "Servicio de publicaciones",
        [
            "FastAPI en Azure Container Apps",
            "",
            ("API de publicador", "fuerte"),
            ("/api/v1/publicaciones", "mono"),
            ("Páginas de visitante", "fuerte"),
            ("/p/<id>/", "mono"),
            "",
            "No guarda estado ni archivos",
            "No transmite el video",
            "Sin tráfico escala a 0 réplicas",
        ],
        paso=20,
    )
    s.caja(
        960,
        170,
        280,
        140,
        "ambar",
        "Almacén de archivos",
        [
            "Azure Blob Storage, privado",
            "reporte.html y video.mp4",
            "",
            "Intercambiable: azure_blob | local",
        ],
        paso=20,
    )
    s.caja(
        960,
        330,
        280,
        140,
        "ambar",
        "Catálogo",
        [
            "Azure Table Storage, misma cuenta",
            "Fichas de publicadores,",
            "publicaciones, intentos y subidas",
            "Intercambiable: azure_tablas | local",
        ],
        paso=20,
    )

    # 1 · crear y confirmar
    s.flecha([(280, 210), (470, 210)], azul)
    s.insignia(300, 210, 1, azul)
    s.etiqueta(392, 196, "crea y confirma")
    s.etiqueta(392, 228, "con clave de publicador", tam=11.5, color=TENUE)
    # 2 · subida directa
    s.flecha([(155, 150), (155, 128), (1040, 128), (1040, 170)], azul)
    s.insignia(190, 128, 2, azul)
    s.etiqueta(640, 128, "sube los archivos directo al almacén, en partes, con enlaces temporales de subida")
    # 3 · contraseña
    s.flecha([(280, 400), (470, 400)], violeta)
    s.insignia(300, 400, 3, violeta)
    s.etiqueta(392, 386, "contraseña → reporte")
    s.etiqueta(392, 418, "sesión de unas horas", tam=11.5, color=TENUE)
    # 5 · administración (antes que la 4, para que la 4 quede encima en el cruce)
    s.flecha([(280, 615), (1150, 615), (1150, 470)], gris)
    s.insignia(300, 615, 5, gris)
    s.etiqueta(700, 615, "da de alta y revoca publicadores, y limpia lo caducado")
    # 4 · video directo
    s.flecha([(155, 460), (155, 512), (1275, 512), (1275, 240), (1240, 240)], violeta)
    s.insignia(190, 512, 4, violeta)
    s.etiqueta(640, 512, "pide el video directo al almacén, con un enlace temporal que vence con la sesión")
    # servicio ↔ almacén y catálogo
    s.flecha([(780, 240), (960, 240)], verde, doble=True)
    s.etiqueta(870, 224, "confirma subidas", tam=11.5)
    s.etiqueta(870, 258, "firma enlaces", tam=11.5)
    s.flecha([(780, 400), (960, 400)], verde, doble=True)
    s.etiqueta(870, 384, "lee y escribe", tam=11.5)
    s.etiqueta(870, 418, "fichas", tam=11.5)
    s.guardar("01-vista-general.svg")


# ----------------------------------------------------------------------------- 2. Componentes
def componentes():
    s = Svg(
        1300,
        800,
        "Cómo está hecho por dentro",
        "Capas del paquete mirame_publica. Cada capa solo conoce a la de abajo; archivos y fichas entran por dos interfaces.",
    )

    def banda(y, h, color, etiqueta, cajas, color_caja="blanco"):
        relleno, trazo = COLORES[color]
        s.rect(30, y, 960, h, relleno, trazo, radio=12)
        s.texto(46, y + 23, etiqueta, tam=13, color=trazo, negrita=True)
        return cajas

    def fila(y, h, cajas):
        n = len(cajas)
        hueco = 12
        w = (960 - 32 - hueco * (n - 1)) / n
        for i, (titulo, lineas, punteada) in enumerate(cajas):
            s.caja(
                46 + i * (w + hueco),
                y,
                w,
                h,
                "blanco",
                titulo,
                lineas,
                punteada=punteada,
                tam_titulo=13,
                tam=12,
                paso=17,
                mono_titulo=True,
            )

    banda(76, 128, "azul", "api/  ·  entrada HTTP (FastAPI)", None)
    fila(
        110,
        82,
        [
            ("publicador.py", ["/api/v1/publicaciones", "Exige clave de publicador"], False),
            ("visitante.py", ["/p/<id>/  contraseña y sesión", "Reporte y enlace al video"], False),
            ("almacen_local.py", ["Subida y lectura firmadas", "Solo con el almacén local"], False),
            ("salud.py", ["/salud", "Sondas de Container Apps"], False),
        ],
    )
    banda(228, 128, "verde", "servicios/  ·  casos de uso (la lógica)", None)
    fila(
        262,
        82,
        [
            ("publicaciones.py", ["Crear, nueva versión,", "confirmar, despublicar"], False),
            ("acceso.py", ["Contraseña, sesión,", "límite de intentos"], False),
            ("publicadores.py", ["Alta, baja y verificación", "de claves de publicador"], False),
            ("limpieza.py", ["Publicaciones caducadas", "y subidas abandonadas"], False),
        ],
    )
    banda(380, 128, "violeta", "dominio/  ·  modelos e interfaces (sin dependencias externas)", None)
    fila(
        414,
        82,
        [
            ("modelos.py", ["Publicacion, Publicador,", "Manifiesto, PlanDeSubida"], False),
            ("puertos.py", ["Almacen y Catalogo: las dos", "interfaces de almacenamiento"], False),
            ("errores.py", ["NoExiste, SinPermiso,", "LimiteSuperado, Caducada"], False),
        ],
    )
    banda(532, 236, "ambar", "adaptadores  ·  lo que toca el mundo exterior", None)
    fila(
        566,
        82,
        [
            ("almacen/azure_blob.py", ["Archivos en Azure Blob Storage", "Enlaces SAS y subida en bloques"], False),
            ("almacen/local.py", ["Archivos en una carpeta", "Enlaces firmados por el servicio"], False),
            ("almacen/s3.py  (futuro)", ["Punto de extensión", "S3, R2, MinIO"], True),
        ],
    )
    fila(
        668,
        82,
        [
            ("catalogo/azure_tablas.py", ["Fichas en Azure Table Storage", "Una tabla por tipo de ficha"], False),
            ("catalogo/local.py", ["Fichas como archivos JSON", "Desarrollo y servidor propio"], False),
            ("seguridad/", ["huellas.py: Argon2id y SHA-256", "sesiones.py: token firmado"], False),
        ],
    )

    for y1, y2, t in ((204, 228, "usa"), (356, 380, "usa")):
        s.flecha([(510, y1), (510, y2)], LINEA)
        s.texto(524, (y1 + y2) / 2 + 4, t, tam=11.5, color=TENUE)
    s.flecha([(510, 532), (510, 508)], LINEA, punteada=True)
    s.texto(524, 524, "implementan las interfaces", tam=11.5, color=TENUE)

    s.caja(
        1010,
        76,
        260,
        280,
        "gris",
        "config.py",
        [
            ("Ajustes", "fuerte"),
            "Único lugar que lee",
            "variables de entorno",
            "",
            ("MIRAME_PUBLICA_ALMACEN", "mono"),
            ("MIRAME_PUBLICA_CATALOGO", "mono"),
            "y todas las demás",
            "",
            "Valida al arrancar",
            "Secretos sin valor",
            "por defecto",
        ],
        tam_titulo=13,
        mono_titulo=True,
        paso=19,
    )
    s.caja(
        1010,
        380,
        260,
        128,
        "gris",
        "principal.py",
        [
            "Arma la aplicación:",
            "lee Ajustes, elige almacén",
            "y catálogo, y los inyecta",
        ],
        tam_titulo=13,
        mono_titulo=True,
        paso=19,
    )
    s.caja(
        1010,
        532,
        260,
        236,
        "gris",
        "cli.py",
        [
            ("Administración", "fuerte"),
            "",
            ("publicadores crear", "mono"),
            ("publicadores listar", "mono"),
            ("publicadores revocar", "mono"),
            ("limpiar", "mono"),
            "",
            "Usa los mismos servicios,",
            "almacén y catálogo",
        ],
        tam_titulo=13,
        mono_titulo=True,
        paso=19,
    )
    s.guardar("02-componentes.svg")


# ----------------------------------------------------------------------------- secuencias
def secuencia(nombre, titulo, sub, participantes, mensajes, paso=66):
    xs = [190, 650, 1110]
    alto = 170 + len(mensajes) * paso + 20
    s = Svg(1300, alto, titulo, sub)
    for x, (t, st, color) in zip(xs, participantes, strict=False):
        relleno, trazo = COLORES[color]
        s.rect(x - 150, 80, 300, 54, relleno, trazo)
        s.texto(x, 103, t, tam=14, ancla="middle", negrita=True)
        s.texto(x, 122, st, tam=11.5, color=TENUE, ancla="middle")
        s.linea(x, 134, x, alto - 24, color=trazo)
    y = 184
    for n, (de, a, texto, detalle, retorno) in enumerate(mensajes, start=1):
        color = COLORES[participantes[de][2]][1]
        if de == a:
            x = xs[de]
            lado = 1 if de < 2 else -1
            s.flecha([(x, y - 12), (x + 46 * lado, y - 12), (x + 46 * lado, y + 12), (x, y + 12)], color)
            s.insignia(x + 22 * lado, y - 12, n, color)
            ancla = "start" if lado > 0 else "end"
            s.texto(x + 60 * lado, y - 2, texto, tam=12.5, ancla=ancla)
            if detalle:
                s.texto(x + 60 * lado, y + 15, detalle, tam=11.5, color=TENUE, ancla=ancla)
        else:
            x1, x2 = xs[de], xs[a]
            s.flecha([(x1, y), (x2, y)], color, punteada=retorno)
            s.insignia(x1 + (22 if x2 > x1 else -22), y, n, color)
            cx = (x1 + x2) / 2
            s.etiqueta(cx, y - 13, texto, tam=12.5)
            if detalle:
                s.etiqueta(cx, y + 15, detalle, tam=11.5, color=TENUE)
        y += paso
    s.guardar(nombre)


def publicar():
    p = [
        ("App Mírame", "escritorio de quien publica", "azul"),
        ("Servicio de publicaciones", "FastAPI en Container Apps", "verde"),
        ("Azure Storage", "tablas (fichas) y blobs (archivos)", "ambar"),
    ]
    m = [
        (0, 1, "POST /api/v1/publicaciones", "clave de publicador · título · contraseña · lista de archivos", False),
        (1, 2, "lee al publicador en la tabla", "valida la clave y los límites", False),
        (1, 2, "guarda la publicación en la tabla", "estado «pendiente» · huella de la contraseña", False),
        (1, 0, "201 · id y plan de subida", "una dirección temporal por cada parte de cada archivo", True),
        (
            0,
            2,
            "PUT de cada parte, directo a los blobs",
            "sin pasar por el servicio · se puede reanudar si se corta",
            False,
        ),
        (0, 1, "POST …/subidas/<subida>/confirmar", "lista de partes subidas", False),
        (
            1,
            2,
            "une las partes de cada archivo en los blobs",
            "comprueba tamaños y que estén los archivos obligatorios",
            False,
        ),
        (
            1,
            2,
            "activa los archivos nuevos en la tabla",
            "un solo cambio: nadie ve un reporte a medias · borra lo anterior",
            False,
        ),
        (1, 0, "200 · enlace https://<servicio>/p/<id>/", "", True),
        (
            0,
            0,
            "anota publicacion.json en la carpeta del análisis",
            "enlace, id y huellas de los archivos subidos",
            False,
        ),
    ]
    secuencia(
        "03-publicar.svg",
        "Publicar un análisis",
        "Actualizar sigue el mismo camino, pero solo sube los archivos que cambiaron.",
        p,
        m,
    )


def ver():
    p = [
        ("Navegador", "quien evalúa", "violeta"),
        ("Servicio de publicaciones", "FastAPI en Container Apps", "verde"),
        ("Azure Storage", "tablas (fichas) y blobs (archivos)", "ambar"),
    ]
    m = [
        (0, 1, "GET /p/<id>/", "sin sesión", False),
        (1, 0, "página que pide la contraseña", "la misma respuesta exista o no el enlace", True),
        (0, 1, "POST /p/<id>/entrar", "contraseña", False),
        (
            1,
            2,
            "lee la publicación y sus intentos en las tablas",
            "compara con la huella guardada · anota el intento si falla",
            False,
        ),
        (1, 0, "303 y cookie de sesión firmada", "vale solo para esta publicación y dura unas horas", True),
        (0, 1, "GET /p/<id>/", "con la sesión", False),
        (1, 2, "lee reporte.html", "del contenedor de blobs", False),
        (1, 0, "200 · reporte.html", "lo entrega el servicio: pesa menos de 1 MB", True),
        (0, 1, "GET /p/<id>/video.mp4", "lo pide el propio reporte", False),
        (1, 0, "307 · enlace temporal del video", "solo para quien tiene sesión · vence con ella", True),
        (0, 2, "GET del video por rangos, directo a los blobs", "el servicio no transmite el video", False),
    ]
    secuencia(
        "04-ver.svg",
        "Ver un análisis publicado",
        "El enlace nunca lleva la contraseña. El video se pide con un enlace temporal que solo recibe quien tiene sesión.",
        p,
        m,
    )


# ----------------------------------------------------------------------------- 5. Azure
def azure():
    s = Svg(
        1300, 700, "Despliegue en Azure", "Todo se crea desde infra/ (Bicep). Nombres, región y tamaños son parámetros."
    )
    verde, ambar, gris, azul = (COLORES[c][1] for c in ("verde", "ambar", "gris", "azul"))
    s.marco(300, 84, 970, 590, "cielo", "Grupo de recursos", abajo=True)
    s.marco(330, 150, 450, 370, "verde", "Entorno de Container Apps (plan de consumo)")

    s.caja(
        30,
        250,
        220,
        150,
        "azul",
        "Internet",
        [
            "App Mírame (publica)",
            "Navegadores (evalúan)",
            "",
            "Solo HTTPS",
        ],
    )
    s.caja(
        350,
        190,
        410,
        196,
        "verde",
        "Container App: mirame-publica",
        [
            "Entrada HTTPS pública",
            "Escala según el tráfico: de 0 a N réplicas",
            "Sin visitas: 0 réplicas, sin cobro de cómputo",
            "Identidad administrada",
            "Clave de sesiones: llega de Key Vault",
            ("Variables MIRAME_PUBLICA_*", "mono"),
        ],
        paso=20,
    )
    s.caja(
        350,
        406,
        410,
        96,
        "verde",
        "Trabajo programado: limpiar (opcional)",
        [
            "La misma imagen con otro comando",
            "Borra caducadas y subidas abandonadas",
        ],
        punteada=True,
        paso=20,
    )
    s.caja(
        930,
        150,
        310,
        236,
        "ambar",
        "Cuenta de almacenamiento",
        [
            ("Contenedor de blobs privado", "fuerte"),
            "Archivos: reporte y video",
            ("Tablas", "fuerte"),
            "Fichas: publicadores, publicaciones…",
            "",
            "Sin acceso anónimo ni claves de cuenta",
            "TLS 1.2 como mínimo, redundancia local",
            "Ciclo de vida: borra restos de subidas",
        ],
        paso=20,
    )
    s.caja(
        30,
        450,
        220,
        120,
        "gris",
        "Registro de imágenes",
        [
            "GHCR (GitHub)",
            "Imagen pública, sin secretos",
            "ni configuración dentro",
        ],
        paso=20,
    )
    s.caja(
        930,
        416,
        310,
        104,
        "gris",
        "Azure Container Registry",
        [
            "Mejora propuesta, fuera de alcance",
            "La imagen quedaría dentro de Azure",
        ],
        punteada=True,
        paso=20,
    )
    s.caja(330, 550, 450, 84, "gris", "Log Analytics", ["Registros y métricas del entorno"], paso=20)
    s.caja(
        930,
        540,
        310,
        104,
        "violeta",
        "Key Vault",
        [
            "La clave que firma las sesiones",
            "Se lee al crear el contenedor",
        ],
        paso=20,
    )
    s.flecha([(930, 592), (880, 592), (880, 345), (760, 345)], COLORES["violeta"][1])
    s.etiqueta(880, 400, "secreto", tam=11.5)

    s.flecha([(250, 300), (350, 300)], azul)
    s.etiqueta(300, 286, "HTTPS", tam=11.5)
    s.flecha([(140, 250), (140, 118), (1085, 118), (1085, 150)], azul)
    s.etiqueta(640, 118, "subidas y video: directo a los blobs, con enlaces temporales")
    s.flecha([(760, 270), (930, 270)], verde, doble=True)
    s.etiqueta(845, 254, "identidad administrada", tam=11.5)
    s.etiqueta(845, 288, "roles de datos", tam=11.5, color=TENUE)
    s.etiqueta(845, 305, "de Blob y de Table", tam=11.5, color=TENUE)
    s.flecha([(250, 510), (316, 510), (316, 350), (350, 350)], gris)
    s.etiqueta(283, 496, "imagen", tam=11.5)
    s.flecha([(555, 520), (555, 550)], gris)
    s.texto(568, 540, "registros", tam=11.5, color=TENUE)
    s.guardar("05-azure.svg")


# ----------------------------------------------------------------------------- 6. Claves
def claves():
    s = Svg(
        1300,
        590,
        "Clave de publicador: de dónde sale y cómo se comprueba",
        "Cada publicador es una fila en una tabla de la cuenta de storage. El servicio nunca guarda la clave, solo su huella.",
    )
    gris, verde = COLORES["gris"][1], COLORES["verde"][1]
    s.texto(40, 100, "ALTA  ·  una vez por cada persona que va a publicar", tam=12.5, color=TENUE, negrita=True)
    s.caja(
        40,
        114,
        380,
        160,
        "gris",
        "El administrador da de alta",
        [
            "Corre el comando de administración:",
            "",
            ('mirame-publica publicadores crear "Ana"', "mono"),
            "",
            "Lo corre quien tiene acceso a la cuenta de storage.",
        ],
        insignia=1,
        paso=19,
    )
    s.caja(
        460,
        114,
        380,
        160,
        "verde",
        "Se genera la clave",
        [
            "Larga y al azar. Se muestra una sola vez:",
            "",
            ("mp_k3f9a2_Xr7Lq0…9Qw", "mono"),
            "",
            "k3f9a2 = id del publicador (no es secreto)",
            "Xr7Lq0…9Qw = el secreto",
        ],
        insignia=2,
        paso=19,
    )
    s.caja(
        880,
        114,
        380,
        160,
        "ambar",
        "Se guarda solo la huella",
        [
            ("tabla publicadores, fila k3f9a2", "mono"),
            "",
            "nombre: Ana",
            "huella: SHA-256 del secreto",
            "creado, límites, revocado: no",
            "",
        ],
        insignia=3,
        paso=19,
    )
    s.flecha([(420, 194), (460, 194)], LINEA)
    s.flecha([(840, 194), (880, 194)], LINEA)

    s.flecha([(650, 274), (650, 318), (230, 318), (230, 384)], gris)
    s.etiqueta(440, 318, "el administrador entrega la clave a Ana por un canal privado")

    s.texto(
        1260,
        370,
        "USO  ·  en cada petición de publicar, actualizar o despublicar",
        tam=12.5,
        color=TENUE,
        negrita=True,
        ancla="end",
    )
    s.caja(
        40,
        384,
        380,
        170,
        "azul",
        "Ana la guarda en Mírame",
        [
            "Una sola vez, en Ajustes:",
            "",
            "dirección del servicio",
            "clave de publicador",
            "",
            ("~/Mirame/configuracion.json", "mono"),
        ],
        insignia=4,
        paso=19,
    )
    s.caja(
        460,
        384,
        380,
        170,
        "azul",
        "La app la envía en cada petición",
        [
            "Siempre por HTTPS, en una cabecera:",
            "",
            ("Authorization: Bearer mp_k3f9a2_Xr7…", "mono"),
            "",
            "Nunca viaja en la dirección del enlace.",
        ],
        insignia=5,
        paso=19,
    )
    s.caja(
        880,
        384,
        380,
        170,
        "verde",
        "El servicio la comprueba",
        [
            "Lee la fila k3f9a2 de la tabla.",
            "Calcula la huella del secreto recibido",
            "y la compara con la guardada.",
            "",
            ("Coincide y no está revocada: sigue.", "fuerte"),
            ("Si no: 401, sin dar detalles.", "fuerte"),
        ],
        insignia=6,
        paso=19,
    )
    s.flecha([(420, 469), (460, 469)], LINEA)
    s.flecha([(840, 469), (880, 469)], LINEA)
    _ = verde
    s.guardar("06-claves-de-publicador.svg")


# ----------------------------------------------------------------------------- 7. Escala a cero
def escala():
    s = Svg(
        1300,
        470,
        "El servicio solo está encendido mientras hay tráfico",
        "Escalamiento por peticiones HTTP en Container Apps, con mínimo de 0 réplicas. El video no depende de que el servicio siga encendido.",
    )
    verde, ambar, violeta = (COLORES[c][1] for c in ("verde", "ambar", "violeta"))
    x0, x1, x2, x3, x4 = 150, 380, 640, 900, 1250
    y_cero, y_uno = 330, 215

    s.texto(136, y_uno + 4, "1 réplica", tam=12, color=TENUE, ancla="end")
    s.texto(136, y_cero + 4, "0 réplicas", tam=12, color=TENUE, ancla="end")
    s.linea(x0, y_uno, x4, y_uno, color="#cbd5e1")
    s.linea(x0, y_cero, x4, y_cero, color="#cbd5e1", punteada=False)

    relleno = COLORES["verde"][0]
    s.cuerpo.append(f'<rect x="{x1}" y="{y_uno}" width="{x3 - x1}" height="{y_cero - y_uno}" fill="{relleno}"/>')
    s.cuerpo.append(
        f'<path d="M {x0},{y_cero} L {x1},{y_cero} L {x1},{y_uno} L {x3},{y_uno} L {x3},{y_cero} L {x4},{y_cero}" '
        f'fill="none" stroke="{verde}" stroke-width="3" stroke-linejoin="round"/>'
    )
    s.linea(x2, y_uno, x2, y_cero, color=verde)

    def tramo(cx, titulo, lineas, y=110):
        s.texto(cx, y, titulo, tam=13, ancla="middle", negrita=True)
        for i, linea in enumerate(lineas):
            s.texto(cx, y + 19 + i * 17, linea, tam=12, color=TENUE, ancla="middle")

    tramo((x0 + x1) / 2, "Nadie visita", ["Apagado", "Sin cobro de cómputo"])
    tramo((x1 + x2) / 2, "Llega una visita", ["Arranca en unos segundos", "Contraseña, reporte, enlace del video"])
    tramo((x2 + x3) / 2, "Deja de haber peticiones", ["Espera de enfriamiento", "(parámetro del despliegue)"])
    tramo((x3 + x4) / 2, "Vuelve a 0 réplicas", ["Apagado otra vez", "Sin cobro de cómputo"])

    s.insignia(x1, y_cero, 1, violeta)
    s.texto(x1 + 18, y_cero + 22, "primera petición", tam=11.5, color=TENUE)
    s.insignia(x3, y_cero, 2, verde)
    s.texto(x3 - 18, y_cero + 22, "se apaga solo", tam=11.5, color=TENUE, ancla="end")

    s.rect(470, 378, x4 - 470, 34, COLORES["ambar"][0], ambar, radio=8)
    s.texto(
        (470 + x4) / 2,
        400,
        "El visitante sigue viendo el video: lo sirve Azure Blob Storage, no el servicio",
        tam=12.5,
        ancla="middle",
    )
    s.texto(x0, 444, "tiempo →", tam=11.5, color=TENUE)
    s.guardar("07-escala-a-cero.svg")


if __name__ == "__main__":
    SALIDA.mkdir(parents=True, exist_ok=True)
    for f in (contexto, componentes, publicar, ver, azure, claves, escala):
        f()
    print("ok", sorted(p.name for p in SALIDA.glob("*.svg")))
