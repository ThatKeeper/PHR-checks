# Imagen de respaldo: MISMA versión de PostgreSQL que el servidor (pg_dump/pg_restore compatibles) + openssl para cifrar.
FROM postgres:16.6-alpine
RUN apk add --no-cache openssl
# Los scripts se montan en /scripts desde el repositorio (así se actualizan sin reconstruir la imagen).
