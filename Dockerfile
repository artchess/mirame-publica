# syntax=docker/dockerfile:1
#
# Imagen de Mírame Publica. Lleva solo el código y sus dependencias: ninguna
# configuración ni secreto. Todo lo demás llega por variables MIRAME_PUBLICA_*.
#
# La misma imagen sirve para el servicio web (`servir`, por defecto), el comando de
# administración (`publicadores …`) y el trabajo de limpieza (`limpiar`).

# Lo que puede cambiar al construir, sin tocar este archivo:
ARG IMAGEN_BASE=python:3.15-alpine
ARG IMAGEN_UV=ghcr.io/astral-sh/uv:0.13.9

FROM ${IMAGEN_UV} AS uv

# --- Etapa 1: instala las dependencias a partir de uv.lock --------------------------
FROM ${IMAGEN_BASE} AS construccion
# Extras de Python que se instalan. Vacío deja la imagen solo con las estrategias `local`.
ARG EXTRAS=azure
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_DEV=1
WORKDIR /app
# Primero solo las dependencias: esta capa se reutiliza mientras no cambie uv.lock.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project ${EXTRAS:+--extra ${EXTRAS}}
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable ${EXTRAS:+--extra ${EXTRAS}}

# --- Etapa 2: la imagen final, sin compiladores ni uv -------------------------------
FROM ${IMAGEN_BASE}
ARG USUARIO=mirame
ARG ID_USUARIO=10001
# Carpeta de datos para las estrategias `local`. Con Azure no se usa: el servicio no escribe en disco.
ARG CARPETA_DATOS=/datos
# - Toma los arreglos de seguridad del sistema publicados después de la imagen base.
# - Quita pip: el servicio no instala nada al correr, y pip trae copias propias de
#   bibliotecas que los escáneres marcan como vulnerables.
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/python3*/site-packages/pip* \
              /usr/local/lib/python3*/ensurepip \
              /usr/local/bin/pip* \
    && addgroup -S -g ${ID_USUARIO} ${USUARIO} \
    && adduser -S -u ${ID_USUARIO} -G ${USUARIO} -H ${USUARIO} \
    && mkdir -p ${CARPETA_DATOS} \
    && chown ${USUARIO}:${USUARIO} ${CARPETA_DATOS}
COPY --from=construccion /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MIRAME_PUBLICA_ANFITRION=0.0.0.0
WORKDIR /app
USER ${USUARIO}
ENTRYPOINT ["mirame-publica"]
CMD ["servir"]
