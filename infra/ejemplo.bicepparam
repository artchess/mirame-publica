// Parámetros de un despliegue. Copia este archivo (por ejemplo a `despliegue.bicepparam`,
// que no se sube al repositorio) y ajusta los valores. Solo `imagen` es obligatorio:
// los demás tienen valor por defecto en `principal.bicep`.
using 'principal.bicep'

// La imagen pública del servicio y su etiqueta.
param imagen = 'ghcr.io/<cuenta>/mirame-publica:<versión>'

// Quién administra: su «object id» de Entra ID. Se obtiene con:
//   az ad signed-in-user show --query id -o tsv
param idAdministrador = '<object id>'

// --- Opcionales: quita el comentario para cambiarlos ---

// param ubicacion = 'mexicocentral'          // por defecto, la región del grupo de recursos
// param nombreBase = 'mirame-publica'        // de aquí salen los nombres de los recursos
// param urlPublica = 'https://…'             // si usas un dominio propio
// param replicasMinimas = 0                  // 0: se apaga sin tráfico. 1: siempre encendido
// param replicasMaximas = 2
// param cpu = '0.5'
// param memoria = '1Gi'
// param enfriamientoSegundos = 300
// param cronLimpieza = '0 9 * * *'           // hora UTC. '' no crea el trabajo de limpieza
// param ajustes = {                          // cualquier variable ajustable del servicio
//   MIRAME_PUBLICA_SESION_HORAS_MAXIMO: '168' // sesiones de hasta 7 días, el tope con Azure
//   MIRAME_PUBLICA_CADUCIDAD_DIAS: '30'
// }
