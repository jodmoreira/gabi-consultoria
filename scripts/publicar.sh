#!/usr/bin/env bash
# Publica a versão local no servidor. Uso: scripts/publicar.sh ubuntu@IP-DO-SERVIDOR
# Copia o código (sem .env, .git e .venv), reconstrói a imagem e reinicia o app.
set -euo pipefail

HOST="${1:?Uso: scripts/publicar.sh ubuntu@IP-DO-SERVIDOR}"
DIR=/opt/anagabriela
cd "$(dirname "$0")/.."

rsync -az --delete \
  --exclude .git --exclude .venv --exclude .env --exclude instance \
  --exclude __pycache__ --exclude .pytest_cache --exclude infra \
  ./ "$HOST:$DIR/"

ssh "$HOST" bash -s <<EOF
set -euo pipefail
cd $DIR/deploy/lightsail
if [ ! -f .env ]; then
  echo "Falta $DIR/deploy/lightsail/.env (copie de env.producao.exemplo e preencha)."
  exit 1
fi
chmod 600 .env
sudo install -m 644 cron /etc/cron.d/anagabriela
docker compose up -d --build
docker compose exec -T app flask --app wsgi db upgrade
docker image prune -f > /dev/null
docker compose ps
EOF
