#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -e .env ]; then
    umask 077
    command -v openssl >/dev/null || { echo "Install OpenSSL or fill .env from .env.example"; exit 1; }
    {
        printf 'ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 24)"
        printf 'SECRET_KEY=%s\n' "$(openssl rand -hex 32)"
        printf 'DB_PASSWORD=%s\n' "$(openssl rand -hex 24)"
        printf 'SEED_DEMO=true\nCOOKIE_SECURE=false\n'
    } > .env
    echo "Created .env. Sign in as admin@tracevault.local with ADMIN_PASSWORD from this file."
fi
exec docker compose up --build "$@"
