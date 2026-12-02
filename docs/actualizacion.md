# Actualización y reversión

## Actualizar

```bash
cd /opt/phr-contable
docker compose -f compose.yaml -f compose.prod.yaml --profile tools run --rm backup   # 1. copia ANTES de tocar nada
docker compose -f compose.yaml -f compose.prod.yaml --profile tools run --rm verify   # 2. confirma que se puede restaurar
git fetch --tags && git checkout <versión-nueva>                                      # 3. código nuevo
python3 scripts/preflight.py                                                          # 4. revisa .env (puede haber variables nuevas)
docker compose -f compose.yaml -f compose.prod.yaml up -d --build                     # 5. reconstruye y arranca
docker compose ps && curl -fsS https://TU_DOMINIO/api/v1/health                       # 6. comprueba
```

El contenedor `app` ejecuta `alembic upgrade head` al arrancar: las migraciones se aplican solas. Revisa *Configuración → Estado del sistema*: «Migraciones al día».

Las dependencias están fijadas en `requirements.txt`. Actualízalas de forma deliberada (una por una, con las pruebas) y nunca con versiones flotantes.

## Revertir

La reversión depende de si la versión nueva cambió el esquema de la base de datos.

**A. La versión nueva NO traía migraciones** (lo habitual): basta volver al código anterior.

```bash
git checkout <versión-anterior>
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

**B. La versión nueva SÍ traía migraciones** (se ve en `migrations/versions/`): el código antiguo puede no entender la base nueva. Camino seguro: restaurar la copia del paso 1 (ver `docs/recuperacion.md`), que devuelve la base **y** los documentos al estado previo, y después volver al código anterior. Se pierde lo registrado desde la copia.

Alternativa solo si las migraciones son reversibles y no hay datos nuevos que perder: `docker compose exec app alembic downgrade -1`. No lo hagas sin la copia del paso 1.

## Dejar constancia

Anota fecha, versión anterior y nueva, y resultado de `verify`. Si algo falla, esa nota ahorra horas.
