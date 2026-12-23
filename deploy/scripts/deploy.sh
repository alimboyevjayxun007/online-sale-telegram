#!/usr/bin/env bash
# Update the running server to the latest commit of the checked-out branch (or BRANCH=...). Run as the `premium` user:  sudo -u premium /opt/premium/app/deploy/scripts/deploy.sh
set -euo pipefail
export HOME=/opt/premium PATH="/opt/premium/.local/bin:$PATH"
cd /opt/premium/app
BRANCH="${BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
git fetch origin "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH"
git checkout -q -B "$BRANCH" "origin/$BRANCH"
git reset --hard "origin/$BRANCH"

echo "→ backend"
cd backend
uv sync --frozen --no-dev
set -a; source /etc/premium/backend.env; set +a
uv run alembic upgrade head
uv run python -m app.cli db seed-owner
uv run python -m app.cli bot set-webhook          # webhook + commands + menu button + descriptions
cd ..

echo "→ webapp"
cd webapp
set -a; source /etc/premium/webapp.env; set +a
pnpm install --frozen-lockfile
pnpm build
mkdir -p .next/standalone/.next
cp -r public .next/standalone/
cp -r .next/static .next/standalone/.next/
cd ..

echo "→ restart"
sudo -n /usr/bin/systemctl restart premium-api premium-worker premium-web   # allowed by /etc/sudoers.d/premium
sleep 3
curl -fsS "${PUBLIC_BASE_URL:-http://127.0.0.1:8000}/api/health" && echo
echo "deployed $(git rev-parse --short HEAD)"
