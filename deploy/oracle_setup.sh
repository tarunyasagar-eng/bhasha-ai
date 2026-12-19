#!/usr/bin/env bash
# Set up (or update) BHASHA AI on an Oracle Cloud "Always Free" Ampere VM running Ubuntu.
#
#   ssh -i <key> ubuntu@<ip> 'bash -s' < deploy/oracle_setup.sh          # HOST defaults to <ip>.sslip.io
#   ssh -i <key> ubuntu@<ip> 'HOST=my.domain bash -s' < deploy/oracle_setup.sh
#
# Idempotent: rerun it to deploy the latest code from GitHub. It installs Docker and Caddy, opens ports 80/443 in the
# VM firewall, builds the image on the server from the public repo, runs it with automatic restarts and a persistent
# data folder, and serves it over HTTPS (Caddy gets a Let's Encrypt certificate for HOST).
# Secrets (team code, HF token) live in /opt/bhasha/secrets.env, written by deploy/oracle_secrets.py, never in git.
set -euo pipefail

REPO="${REPO:-https://github.com/tarunyasagar-eng/bhasha-ai.git}"
MODEL_REPO="${MODEL_REPO:-Tarunya7777/voxnova-models}"
TESTSET_REPO="${TESTSET_REPO:-Tarunya7777/voxnova-testset}"
PUBLIC_IP="${PUBLIC_IP:-$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')}"
HOST="${HOST:-${PUBLIC_IP//./-}.sslip.io}"
APP=/opt/bhasha

echo "== 1/6 packages"
if ! command -v docker >/dev/null || ! command -v caddy >/dev/null; then
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io git curl gnupg debian-keyring \
       debian-archive-keyring apt-transport-https netfilter-persistent iptables-persistent
  if ! command -v caddy >/dev/null; then   # official Caddy apt repository
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
    sudo apt-get update -qq && sudo apt-get install -y -qq caddy
  fi
  sudo systemctl enable --now docker
fi

echo "== 2/6 firewall (Oracle's Ubuntu images block everything but SSH by default)"
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 5 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
done
sudo netfilter-persistent save >/dev/null

echo "== 3/6 code"
sudo mkdir -p "$APP/data" && sudo chown ubuntu "$APP"
[ -d "$APP/src" ] && sudo chown -R ubuntu "$APP/src"
sudo chown -R 1000:1000 "$APP/data"   # the app runs as uid 1000 (on Oracle images ubuntu is 1001)
if [ -d "$APP/src/.git" ]; then git -C "$APP/src" pull -q --ff-only; else git clone -q "$REPO" "$APP/src"; fi
touch "$APP/secrets.env" && chmod 600 "$APP/secrets.env"
echo "   commit $(git -C "$APP/src" rev-parse --short HEAD)"

echo "== 4/6 image (built on the server: about 10 minutes the first time, downloads the models)"
sudo docker build -q --build-arg MODEL_REPO="$MODEL_REPO" -t bhasha-ai:latest "$APP/src"

echo "== 5/6 app container"
sudo docker rm -f bhasha >/dev/null 2>&1 || true
sudo docker run -d --name bhasha --restart unless-stopped -p 127.0.0.1:7860:7860 \
  -v "$APP/data:/data" -e DB_PATH=/data/bhasha_history.db -e COLLECT_DIR=/data/collected \
  -e TESTSET_REPO="$TESTSET_REPO" -e WHISPER_THREADS=4 -e NLU_THREADS=4 -e WARMUP=1 \
  --env-file "$APP/secrets.env" bhasha-ai:latest >/dev/null
sudo docker image prune -f >/dev/null

echo "== 6/6 HTTPS for $HOST"
sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
$HOST {
    encode gzip
    reverse_proxy 127.0.0.1:7860
}
EOF
sudo systemctl reload caddy || sudo systemctl restart caddy

for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:7860/api/health >/dev/null 2>&1; then break; fi; sleep 3
done
echo
curl -fsS http://127.0.0.1:7860/api/health && echo
echo "App:            https://$HOST"
echo "Phone recorder: https://$HOST/collect"
