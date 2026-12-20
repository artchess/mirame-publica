# `seguridad/`: huellas, claves y sesiones

| Módulo | Qué hace |
|---|---|
| [`huellas.py`](huellas.py) | Lo que se guarda en lugar de una contraseña o de una clave, y la clave de publicador |
| [`firmas.py`](firmas.py) | Fichas firmadas (JWT): datos pequeños que el servicio entrega y después reconoce como suyos |
| [`sesiones.py`](sesiones.py) | La sesión de quien evalúa: una ficha firmada que viaja en una cookie |

## Qué se guarda de cada secreto

| Secreto | Qué se guarda | Por qué así |
|---|---|---|
| Contraseña de una publicación | Huella Argon2id | La elige una persona: la huella es lenta a propósito, para que probar muchas cueste |
| Clave de publicador | Huella SHA-256 del secreto | El secreto es aleatorio y largo: no se puede adivinar probando |
| Clave de sesiones | Nada: llega por variable de entorno | En la nube sale de Key Vault; en local, de `.env` |

El servicio nunca guarda una contraseña ni una clave. Quien leyera el catálogo completo no podría entrar ni publicar con lo que encuentre.

## La clave de publicador

Tiene la forma `mp_<id>_<secreto>`. El identificador no es secreto: dice qué ficha buscar. El secreto se compara contra la huella guardada.

## La sesión

El servicio no guarda sesiones. Al entrar entrega una ficha firmada con la publicación, la versión de sus sesiones y el vencimiento. Cualquier réplica la valida con la clave del servicio, sin consultar nada, y por eso el servicio puede apagarse cuando no hay tráfico.

Cambiar la contraseña sube la versión de la publicación: las fichas anteriores dejan de valer.

Las fichas firmadas llevan un «uso». Una ficha firmada para subir una parte no vale como sesión, ni al revés.
