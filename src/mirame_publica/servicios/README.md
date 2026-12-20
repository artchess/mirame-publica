# `servicios/`: los casos de uso

Aquí está la lógica del servicio. No sabe de HTTP ni de Azure: recibe las interfaces `Almacen` y `Catalogo`, las reglas y un reloj. Por eso se prueba completa con las implementaciones `local`.

| Módulo | Para quién | Qué hace |
|---|---|---|
| [`publicadores.py`](publicadores.py) | Quien administra | Da de alta, lista y revoca publicadores. Comprueba la clave en cada petición |
| [`publicaciones.py`](publicaciones.py) | Quien publica | Crea, planea la subida, confirma, cambia y retira publicaciones |
| [`acceso.py`](acceso.py) | Quien evalúa | Comprueba la contraseña, cuenta los intentos fallidos, abre la sesión y da el enlace temporal del video |
| [`limpieza.py`](limpieza.py) | Quien administra | Borra lo caducado, lo que quedó a medias y los archivos que nadie reclama |
| [`fichas.py`](fichas.py) | Los demás módulos | Traduce entre los modelos del dominio y las fichas del catálogo |

## Tres mecanismos que conviene conocer

**Guardar sin pisarse.** Dos peticiones pueden cambiar la misma ficha a la vez, por ejemplo al contar intentos fallidos. `Repositorio.cambiar` lee, aplica el cambio y guarda con la condición de que nadie haya cambiado la ficha; si alguien se adelantó, lee de nuevo y repite.

**Actualizar sin que nadie vea un reporte a medias.** Los archivos se nombran por su huella. Lo nuevo se sube con otro nombre y la ficha de la publicación se cambia en una sola escritura, al confirmar. Un archivo cuya huella no cambió no se vuelve a subir.

**Borrar en orden.** Fichas y archivos viven en lugares distintos. Al despublicar, primero se marca la ficha como retirada (el enlace deja de funcionar), después se borran los archivos y al final las fichas. Si el proceso se corta, `limpiar` termina el trabajo.
