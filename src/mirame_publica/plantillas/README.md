# `plantillas/`: la página de la contraseña

[`entrar.html`](entrar.html) es la única página que el servicio dibuja. El reporte lo sube quien publica y se entrega tal cual.

- Es la misma para un enlace real y para uno que no existe: no delata qué enlaces hay.
- No carga nada de fuera ni ejecuta programas. La respuesta lleva una política de contenido que lo impide.
- Se adapta a pantallas pequeñas y al modo oscuro.
- La dibuja [`api/visitante.py`](../api/visitante.py) con Jinja2, que escapa los valores.
