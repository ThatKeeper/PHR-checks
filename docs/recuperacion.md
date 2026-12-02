# Copias de seguridad y recuperación

## Qué se respalda

Cada copia es **un solo archivo** `backups/phr-AAAAMMDDTHHMMSSZ.tar.enc` que contiene: el volcado de PostgreSQL (`pg_dump`, formato custom), todos los documentos (`storage/clients/…`), los conteos de tablas y un manifiesto, con sumas SHA-256. Todo va **cifrado con AES-256** (PBKDF2, 600 000 iteraciones) con `BACKUP_PASSPHRASE`. Junto al archivo queda un `.sha256` para detectar daños en tránsito.

El respaldo toma primero la base y luego los documentos: si entra un documento entre ambos pasos, queda un archivo sin fila en la base (inofensivo). Se hace con la aplicación en marcha; para una copia perfectamente coherente, detén `app` unos segundos.

**Una copia solo en el mismo servidor no es una copia.** Cópiala fuera (otro disco/equipo/nube). Y **guarda la frase fuera del servidor**: si se pierde, las copias son irrecuperables; si se filtra junto con una copia, queda legible.

## Comandos

(Usa `-f compose.yaml -f compose.prod.yaml` en producción; se omite abajo por brevedad.)

| Acción | Comando |
|---|---|
| Hacer una copia | `docker compose --profile tools run --rm backup` |
| **Probar** una restauración (sin tocar nada real) | `docker compose --profile tools run --rm verify [archivo]` |
| Restaurar de verdad | ver abajo |

Retención: se borran las copias con más de `BACKUP_KEEP_DAYS` (14) días, pero **siempre se conservan al menos `BACKUP_KEEP_MIN` (3)**. Si una copia falla, no se borra nada y *Configuración → Estado del sistema* lo muestra como «Falló».

## Probar la restauración (hazlo al menos una vez al mes y tras cada actualización)

`verify` descifra la copia, comprueba las sumas internas, la restaura en una base temporal `phr_verify_*`, compara conteos con los de la copia, confirma que existe `alembic_version` y que **cada documento de la base existe en los archivos y coincide con su SHA-256**; después borra todo lo temporal. Éxito = termina con `VERIFICACIÓN CORRECTA`.

Si los conteos difieren y la aplicación estaba en uso durante la copia, es un aviso esperable (se registraron datos entre el volcado y el conteo).

## Restaurar (desastre)

**Esto reemplaza la base y los documentos actuales.**

```bash
docker compose stop app caddy                                   # 1. nadie debe escribir
docker compose --profile tools run --rm restore /backups/phr-20261201T030000Z.tar.enc
#   - verifica el .sha256 y el contenido, pide escribir RESTAURAR,
#   - hace una copia de seguridad PREVIA de lo que hay ahora (--skip-safety-backup si la base está inservible),
#   - reemplaza la base en UNA transacción (si falla, la base actual queda intacta),
#   - reemplaza `clients/` de los documentos y comprueba la integridad.
docker compose up -d                                            # 2. arranca (o -f ... -f compose.prod.yaml)
```

El script se niega a continuar si detecta conexiones activas a la base (usa `--force` solo si sabes por qué). Termina con `RESTAURACIÓN COMPLETA Y VERIFICADA` o, si algún documento falta o no coincide, con código 3 y la lista de archivos afectados.

### Escenarios

- **Se borró un cliente/registro por error**: restaura en un servidor de pruebas (o usa `verify`, que deja la copia legible) y recupera los datos; no restaures encima de producción por un solo registro.
- **Servidor perdido**: instala en uno nuevo (`docs/instalacion.md`) con el **mismo `.env`** (en particular la misma `BACKUP_PASSPHRASE`), copia el archivo `.tar.enc` a `./backups` y ejecuta `restore`.
- **Disco de documentos corrupto**: `restore` repone `clients/` y la base juntas, para que coincidan.
- **Copia alterada o dañada**: la verificación SHA-256 falla y no se toca nada.
- **Cambiar la frase de cifrado**: crea una copia con la frase nueva y conserva la antigua hasta que no queden copias viejas que necesites.

## Limitaciones conocidas

- El cifrado es AES-CBC (`openssl enc`): protege la confidencialidad; la integridad la dan las sumas SHA-256 (un atacante con acceso de escritura a las copias podría reemplazarlas por otras suyas bien formadas, pero no leerlas). Protege el acceso al directorio de copias.
- No hay envío automático fuera del servidor ni restauración «a un punto en el tiempo» (solo a la hora de cada copia).
- Las pruebas automáticas de estos scripts usan un PostgreSQL simulado: validan empaquetado, cifrado, sumas, retención y lógica de restauración. La restauración **real** contra PostgreSQL se valida ejecutando `verify` en tu servidor (paso obligatorio de la instalación).
