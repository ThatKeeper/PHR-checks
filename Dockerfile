# PHR Consultas - imagen de la aplicación.
# Dos etapas: 1) se compilan las dependencias en un entorno aislado (con caché de pip, así actualizar es rápido);
#             2) la imagen final solo copia ese entorno + el código: más pequeña y sin herramientas de compilación.

# ---------------------------------------------------------------- 1. dependencias
FROM python:3.12.8-slim AS deps
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_COMPILE=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt requirements-dev.txt ./
ARG INSTALL_DEV=false
# La caché de pip sobrevive entre construcciones: tras un parche que no cambia requirements, esta capa ni se repite.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt \
    && if [ "$INSTALL_DEV" = "true" ]; then pip install -r requirements-dev.txt; fi

# ---------------------------------------------------------------- 2. imagen final
FROM python:3.12.8-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH

WORKDIR /srv
RUN useradd --system --create-home --uid 10001 phr && mkdir -p /srv/storage && chown phr:phr /srv/storage

COPY --from=deps /opt/venv /opt/venv
COPY --chown=phr:phr . .
# Bytecode precompilado: el primer arranque y la primera petición son más rápidos.
RUN chmod +x scripts/entrypoint.sh && python -m compileall -q -j 0 app scripts migrations >/dev/null

USER phr
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"
ENTRYPOINT ["./scripts/entrypoint.sh"]
