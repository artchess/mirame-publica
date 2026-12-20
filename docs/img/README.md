# `docs/img/`: los diagramas

| Diagrama | Qué muestra |
|---|---|
| [`01-vista-general.svg`](01-vista-general.svg) | Quién habla con quién |
| [`02-componentes.svg`](02-componentes.svg) | Las capas del código |
| [`03-publicar.svg`](03-publicar.svg) | La secuencia para publicar |
| [`04-ver.svg`](04-ver.svg) | La secuencia para ver un análisis publicado |
| [`05-azure.svg`](05-azure.svg) | Los recursos de Azure y cómo se conectan |
| [`06-claves-de-publicador.svg`](06-claves-de-publicador.svg) | El alta y el uso de una clave de publicador |
| [`07-escala-a-cero.svg`](07-escala-a-cero.svg) | El servicio encendido solo mientras hay tráfico |

Los genera [`generar.py`](generar.py), con la biblioteca estándar de Python. Para cambiarlos se edita el script y se corre:

```bash
python3 docs/img/generar.py docs/img
```
