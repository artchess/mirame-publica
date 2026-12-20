# Mírame Publica

Servicio para compartir un análisis de [Mírame](https://github.com/artchess/mirame) con un enlace y una contraseña.

Mírame analiza sermones en tu computadora. Este servicio es la parte opcional que vive en la nube: recibe el reporte y el video de un análisis, y los muestra en cualquier navegador a quien tenga el enlace y la contraseña.

![Vista general](docs/img/01-vista-general.svg)

## Cómo funciona

1. **Quien publica** pulsa «Publicar» en Mírame y elige una contraseña. La app sube `reporte.html` y `video.mp4`.
2. **El servicio** guarda los archivos en un almacén y anota la publicación en un catálogo. Devuelve un enlace como `https://<servicio>/p/<id>`.
3. **Quien evalúa** abre el enlace, escribe la contraseña y ve el reporte con su video.

Tres ideas sostienen el diseño:

- **Enlace y contraseña van por separado.** La contraseña nunca forma parte del enlace.
- **Los archivos grandes no pasan por el servicio.** La app sube directo al almacén y el navegador ve el video directo desde el almacén, con enlaces temporales que el servicio firma.
- **El servicio no guarda nada propio.** Por eso puede apagarse cuando no hay tráfico y encenderse con la primera visita.

El diseño completo y sus razones están en [docs/arquitectura.md](docs/arquitectura.md).

## Qué hay en cada carpeta

| Carpeta | Qué contiene |
|---|---|
| [`src/mirame_publica/`](src/mirame_publica/README.md) | El código del servicio, por capas |
| [`src/mirame_publica/api/`](src/mirame_publica/api/README.md) | Las rutas HTTP, con ejemplos |
| [`tests/`](tests/README.md) | Las pruebas |
| [`infra/`](infra/README.md) | El despliegue en Azure (Bicep) y cómo se publica la imagen |
| [`docs/`](docs/README.md) | La arquitectura y sus diagramas |

## Empezar en tu computadora

Hace falta [uv](https://docs.astral.sh/uv/). No hace falta Azure ni Docker.

```bash
cd mirame-publica
cp .env.example .env
uv run mirame-publica generar-clave        # pega el resultado en MIRAME_PUBLICA_CLAVE_SESIONES de .env
uv run --env-file .env mirame-publica publicadores crear "Tu nombre"   # muestra tu clave de publicador
uv run --env-file .env mirame-publica servir
```

El servicio queda en `http://localhost:8000`. Para publicar desde Mírame, abre `mirame app`, entra a **Ajustes → Publicar análisis** y escribe esa dirección y la clave de publicador. Después, en la **Biblioteca**, cada análisis tiene el botón **Publicar**.

Con `MIRAME_PUBLICA_DOCUMENTACION=true`, la API se puede explorar en `http://localhost:8000/docs`.

## Configuración

Todo llega por variables de entorno `MIRAME_PUBLICA_*`. No hay valores escritos en el código fuera de [`config.py`](src/mirame_publica/config.py).

- [`.env.example`](.env.example) las lista todas, con su valor por defecto y tres combinaciones listas: sin Azure, con el emulador y en Azure.
- `mirame-publica configuracion` muestra los valores efectivos, sin secretos.
- Si falta una variable obligatoria, el servicio no arranca y dice cuál.

Las dos estrategias de almacenamiento se eligen por separado:

| Variable | Qué decide | Valores |
|---|---|---|
| `MIRAME_PUBLICA_ALMACEN` | Dónde van los archivos | `azure_blob` o `local` |
| `MIRAME_PUBLICA_CATALOGO` | Dónde van las fichas | `azure_tablas` o `local` |

## El comando `mirame-publica`

| Comando | Qué hace |
|---|---|
| `servir` | Lanza el servicio web |
| `publicadores crear <nombre>` | Da de alta a quien va a publicar y muestra su clave, una sola vez |
| `publicadores listar` | Lista los publicadores |
| `publicadores revocar <id>` | Revoca una clave, con efecto inmediato |
| `limpiar` | Borra lo caducado y los restos de subidas abandonadas |
| `preparar` | Crea las carpetas, el contenedor o las tablas que falten |
| `generar-clave` | Escribe una clave nueva para firmar sesiones |
| `configuracion` | Muestra la configuración efectiva |

## Pruebas

```bash
uv run pytest            # con las estrategias local
uv run ruff check .
```

Para probar también los adaptadores de Azure contra el emulador, ver [tests/README.md](tests/README.md).

## Contenedor

```bash
docker compose up --build      # el servicio en un contenedor, con las estrategias local
```

La imagen parte de `python:3.15-alpine`, pesa unos 41 MB comprimida y corre sin privilegios. Lleva solo el código y sus dependencias: ninguna configuración ni secreto. Se publica en GHCR; el cómo está en [infra/README.md](infra/README.md).

## Desplegar en Azure

Una plantilla Bicep crea todo en un grupo de recursos: Container Apps con escala a cero, la cuenta de almacenamiento, Key Vault y la identidad administrada con que el servicio entra sin llaves. Los pasos están en [infra/README.md](infra/README.md).
