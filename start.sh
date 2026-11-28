#!/usr/bin/env bash
set -eu

# RunSite/Docker: usa a porta que a plataforma fornece.
PORT_TO_USE="${PORT:-8080}"
WORKERS_TO_USE="${WEB_CONCURRENCY:-1}"
TIMEOUT_TO_USE="${GUNICORN_TIMEOUT:-180}"

# Diretórios de runtime. Em hospedagens com container, /tmp evita erro de permissão.
# Para dados permanentes, configure DATABASE_PATH/APP_RUNTIME_DIR apontando para um volume persistente do RunSite.
# Railway: fail closed before creating a fresh ephemeral database or using default secrets.
if [ -n "${RAILWAY_ENVIRONMENT_ID:-}" ]; then
  VOLUME_DIR="${RAILWAY_VOLUME_MOUNT_PATH:-}"
  if [ -z "$VOLUME_DIR" ] || [ ! -d "$VOLUME_DIR" ] || [ ! -w "$VOLUME_DIR" ]; then
    echo '[start] Railway: volume persistente gravável obrigatório.' >&2
    exit 1
  fi
  SECRET_KEY="${SECRET_KEY:-}"
  ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
  if [ "${#SECRET_KEY}" -lt 32 ] || [ "$SECRET_KEY" = "mude-esta-chave-antes-de-colocar-online" ] || [ "${#ADMIN_PASSWORD}" -lt 12 ] || [ "$ADMIN_PASSWORD" = "MudeEssaSenha123!" ]; then
    echo '[start] Railway: configure segredos exclusivos antes de publicar.' >&2
    exit 1
  fi
  export APP_RUNTIME_DIR="$VOLUME_DIR"
  export STORAGE_DIR="$VOLUME_DIR/storage"
  export EXPORT_DIR="$STORAGE_DIR/exports"
  export DATABASE_PATH="$STORAGE_DIR/renda_digital_ia.db"
fi

export APP_RUNTIME_DIR="${APP_RUNTIME_DIR:-/tmp/renda_digital_ia}"
export STORAGE_DIR="${STORAGE_DIR:-$APP_RUNTIME_DIR/storage}"
export EXPORT_DIR="${EXPORT_DIR:-$STORAGE_DIR/exports}"
mkdir -p "$STORAGE_DIR" "$EXPORT_DIR"

printf '[start] APP_RUNTIME_DIR=%s\n' "$APP_RUNTIME_DIR"
printf '[start] STORAGE_DIR=%s\n' "$STORAGE_DIR"
printf '[start] PORT=%s\n' "$PORT_TO_USE"
printf '[start] WEB_CONCURRENCY=%s\n' "$WORKERS_TO_USE"
printf '[start] iniciando gunicorn direto para evitar timeout/rollback no RunSite...\n'

exec gunicorn app:app \
  --bind "0.0.0.0:${PORT_TO_USE}" \
  --workers "${WORKERS_TO_USE}" \
  --timeout "${TIMEOUT_TO_USE}" \
  --access-logfile - \
  --error-logfile - \
  --log-level info
