# `api/`: las rutas HTTP

Esta capa traduce HTTP a llamadas de servicio. No tiene lógica: valida la entrada, llama a [`servicios/`](../servicios/README.md) y da forma a la respuesta.

Hay tres grupos de rutas, para tres públicos distintos:

| Grupo | Para quién | Cómo se identifica | Archivo |
|---|---|---|---|
| `/api/v1/publicaciones` | La app Mírame, cuando publica | Clave de publicador | [`publicador.py`](publicador.py) |
| `/p/<id>/` | Quien evalúa, desde su navegador | Contraseña y después una cookie de sesión | [`visitante.py`](visitante.py) |
| `/salud` | Las sondas de Container Apps | Nada | [`salud.py`](salud.py) |

Un cuarto grupo, `/almacen-local`, existe solo con `MIRAME_PUBLICA_ALMACEN=local` ([`almacen_local.py`](almacen_local.py)). Atiende los enlaces temporales de ese almacén. Con Azure esos enlaces apuntan a Azure Blob Storage y estas rutas no se registran.

Los demás archivos: [`esquemas.py`](esquemas.py) define el JSON que entra y sale, [`dependencias.py`](dependencias.py) entrega los servicios y el publicador de la petición, y [`errores.py`](errores.py) convierte los errores del dominio en respuestas.

Con `MIRAME_PUBLICA_DOCUMENTACION=true`, FastAPI publica la referencia interactiva en `/docs`.

## Para quien publica

Todas las rutas exigen la cabecera `Authorization: Bearer <clave de publicador>`. Cada publicador solo ve y toca sus publicaciones: pedir la de otro responde igual que si no existiera.

| Método y ruta | Qué hace | Responde |
|---|---|---|
| `POST /api/v1/publicaciones` | Crea la publicación y da el plan de su primera subida | `201` |
| `GET /api/v1/publicaciones` | Lista las publicaciones del publicador | `200` |
| `GET /api/v1/publicaciones/{id}` | Estado, enlace y archivos vigentes | `200` |
| `PATCH /api/v1/publicaciones/{id}` | Cambia título, contraseña, caducidad o duración de la sesión | `200` |
| `DELETE /api/v1/publicaciones/{id}` | Despublica y borra los archivos | `204` |
| `POST /api/v1/publicaciones/{id}/subidas` | Empieza una actualización: da el plan de lo que cambió | `201` |
| `GET /api/v1/publicaciones/{id}/subidas/{subida}` | Para reanudar: qué partes llegaron, con enlaces nuevos | `200` |
| `POST /api/v1/publicaciones/{id}/subidas/{subida}/confirmar` | Une las partes y activa los archivos nuevos | `200` |
| `GET /api/v1/limites` | Qué acepta el servicio de este publicador: contraseña mínima, tiempos y tamaños | `200` |

### Publicar, paso a paso

Los ejemplos usan `curl`. `$SERVICIO` es la dirección del servicio y `$CLAVE` la clave de publicador.

**1. Crear la publicación.** Se declara cada archivo con su tamaño y su huella SHA-256.

```bash
curl -X POST "$SERVICIO/api/v1/publicaciones" \
  -H "Authorization: Bearer $CLAVE" -H "Content-Type: application/json" \
  -d '{
    "titulo": "Sermón del domingo",
    "contrasena": "una-contraseña-larga",
    "caducidad_dias": 30,
    "sesion_horas": 8,
    "archivos": [
      {"nombre": "reporte.html", "tamano": 632929, "sha256": "9f2c…"},
      {"nombre": "video.mp4", "tamano": 162084487, "sha256": "41ab…"}
    ]
  }'
```

`caducidad_dias` y `sesion_horas` son opcionales: sin ellos valen los del servicio.

La respuesta trae la publicación, todavía `pendiente`, y el **plan de subida**:

```json
{
  "publicacion": {
    "id": "9kKWzoTxyx2N8XlNxOfNxg",
    "titulo": "Sermón del domingo",
    "estado": "pendiente",
    "enlace": "https://<servicio>/p/9kKWzoTxyx2N8XlNxOfNxg",
    "creada": "2026-11-28T05:43:19Z",
    "actualizada": "2026-11-28T05:43:19Z",
    "caduca": "2026-12-28T05:43:19Z",
    "caducada": false,
    "sesion_horas": 8,
    "archivos": []
  },
  "plan": {
    "subida": "Yw3n…",
    "vence": "2026-11-28T06:43:19Z",
    "conservados": [],
    "archivos": [
      {
        "nombre": "video.mp4",
        "tamano": 162084487,
        "sha256": "41ab…",
        "partes": [
          {"numero": 1, "desde": 0, "tamano": 8388608, "recibida": false,
           "metodo": "PUT", "url": "https://<almacén>/…", "cabeceras": {}}
        ]
      }
    ]
  }
}
```

**2. Subir las partes.** Para cada parte con `"recibida": false`, se envían esos bytes del archivo (`tamano` bytes a partir de `desde`) con ese `metodo` a esa `url`, con esas `cabeceras`. Sin la clave de publicador: la dirección ya lleva su propio permiso.

```bash
dd if=video.mp4 bs=8388608 skip=0 count=1 | curl -X PUT --data-binary @- "<url de la parte 1>"
```

El cliente no necesita saber qué almacén hay detrás: con Azure la dirección es de Blob Storage; con el almacén `local`, del propio servicio. El almacén responde `201` o `204`.

**3. Confirmar.** El servicio une las partes, comprueba los tamaños y activa la publicación.

```bash
curl -X POST "$SERVICIO/api/v1/publicaciones/$ID/subidas/$SUBIDA/confirmar" -H "Authorization: Bearer $CLAVE"
```

Responde la publicación con `"estado": "activa"`. Desde ese momento el enlace funciona.

**Si la subida se corta**, `GET …/subidas/{subida}` devuelve el plan con las partes que ya llegaron marcadas y enlaces nuevos para las demás.

### Actualizar

`POST …/{id}/subidas` recibe la lista completa de archivos, igual que al crear. El plan solo pide subir los que cambiaron; los demás aparecen en `conservados`. Si cambió el reporte y no el video, se suben unos cientos de KB en lugar de cientos de MB. El enlace y la contraseña no cambian, y quien evalúa ve el reporte anterior completo hasta que se confirma el nuevo.

### Cambiar la contraseña o el tiempo de acceso

```bash
curl -X PATCH "$SERVICIO/api/v1/publicaciones/$ID" \
  -H "Authorization: Bearer $CLAVE" -H "Content-Type: application/json" \
  -d '{"contrasena": "otra-contraseña", "caducidad_dias": 60}'
```

Todos los campos son opcionales: `titulo`, `contrasena`, `caducidad_dias` (desde hoy) y `sesion_horas`. Cambiar la contraseña cierra las sesiones abiertas.

### Conocer los límites antes de enviar

```bash
curl "$SERVICIO/api/v1/limites" -H "Authorization: Bearer $CLAVE"
```

```json
{
  "contrasena_minima": 8,
  "caducidad_dias": 90, "caducidad_dias_maximo": 365,
  "sesion_horas": 8, "sesion_horas_maximo": 24,
  "max_mb_por_publicacion": 600, "max_publicaciones": 50,
  "archivos_obligatorios": ["reporte.html", "video.mp4"],
  "archivos_permitidos": ["reporte.html", "video.mp4"]
}
```

Los valores sin `_maximo` son los que se aplican cuando no se elige. Mírame los usa para mostrarlos en el diálogo de publicar y avisar ahí mismo si algo se pasa, en lugar de fallar después.

### Errores

Los errores de esta API tienen siempre la misma forma:

```json
{"error": {"codigo": "datos_invalidos", "mensaje": "La contraseña debe tener al menos 8 caracteres."}}
```

| Estado | `codigo` | Cuándo |
|---|---|---|
| `401` | `no_autorizado` | La clave falta, no existe o fue revocada |
| `403` | `limite_excedido` | Se pasó el tope de tamaño o de publicaciones |
| `404` | `no_encontrado` | No existe, o es de otro publicador |
| `409` | `subida_incompleta` | Faltan partes, o no miden lo declarado |
| `409` | `conflicto` | Otra operación cambió lo mismo a la vez |
| `422` | `datos_invalidos` | Lo enviado no cumple las reglas |

## Para quien evalúa

| Método y ruta | Qué hace |
|---|---|
| `GET /p/{id}` | Redirige a `/p/{id}/` |
| `GET /p/{id}/` | Sin sesión, la página que pide la contraseña. Con sesión, el reporte |
| `POST /p/{id}/entrar` | Comprueba la contraseña del formulario (campo `contrasena`) y abre la sesión |
| `POST /p/{id}/salir` | Cierra la sesión |
| `GET /p/{id}/video.mp4` | Con sesión, redirige (`307`) a un enlace temporal del almacén |

El recorrido completo, con `curl`:

```bash
# Sin sesión: la página de la contraseña.
curl "$SERVICIO/p/$ID/"

# Entrar. La cookie de sesión queda en cookies.txt.
curl -c cookies.txt --data-urlencode "contrasena=una-contraseña-larga" "$SERVICIO/p/$ID/entrar"

# Con sesión: el reporte, y el video siguiendo la redirección al almacén.
curl -b cookies.txt "$SERVICIO/p/$ID/"
curl -b cookies.txt -L -o video.mp4 "$SERVICIO/p/$ID/video.mp4"
```

Decisiones que conviene conocer:

- **La barra final importa.** El reporte pide su video con la dirección relativa `video.mp4`. Servido en `/p/{id}/`, esa dirección cae en `/p/{id}/video.mp4` sin modificar el reporte.
- **El servicio nunca dice por qué no dejó entrar.** Un enlace que no existe, una publicación caducada, una contraseña equivocada y un bloqueo por intentos responden lo mismo, con la misma página.
- **La contraseña solo llega por el formulario.** No se acepta en la dirección.
- **Intentos limitados.** Tras varias contraseñas fallidas, la publicación se bloquea unos minutos. La cuenta vive en el catálogo, así que no se reinicia cuando el servicio se apaga.
- **La cookie vale solo para esa publicación**: `HttpOnly`, `Secure` (con HTTPS), y con la ruta `/p/{id}/`.
- **El enlace temporal del video** vale solo para ese archivo y vence, como mucho, cuando vence la sesión.
- **Nada se guarda en caché ni se indexa.** Las respuestas llevan `Cache-Control: no-store`, `Referrer-Policy: no-referrer` y `X-Robots-Tag: noindex`.
- **Los botones del reporte que solo sirven en la app** (como «Capturar») reciben `404` con `{"error": "…"}`, que el reporte muestra tal cual.

## Otras

| Método y ruta | Qué hace |
|---|---|
| `GET /salud` | `{"estado": "ok", "version": "…"}`. No consulta el almacén: es barata a propósito |
| `GET /docs` | La referencia interactiva de la API. Apagada por defecto |
