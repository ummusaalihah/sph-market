#!/bin/sh

set -e

echo "Applying database migrations..."
alembic upgrade head

# echo "Provisioning role permissions..."
# python -m scripts.provision_permissions

echo "Starting FastAPI..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"