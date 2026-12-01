FROM python:3.12.8-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv
RUN useradd --system --create-home --uid 10001 phr

COPY requirements.txt requirements-dev.txt ./
ARG INSTALL_DEV=false
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ "$INSTALL_DEV" = "true" ]; then pip install --no-cache-dir -r requirements-dev.txt; fi

COPY --chown=phr:phr . .
RUN mkdir -p /srv/storage && chown phr:phr /srv/storage && chmod +x scripts/entrypoint.sh

USER phr
EXPOSE 8000
ENTRYPOINT ["./scripts/entrypoint.sh"]
