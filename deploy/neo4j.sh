#!/usr/bin/env bash
# Install Neo4j Community on the workbench host, load the served corpus into it, and point the app at it.
# Run as root after deploy/install.sh:   bash deploy/neo4j.sh
# Neo4j listens on loopback only (Bolt 7687, HTTP 7474); nothing new is exposed. Re-running is safe: it keeps the
# password and reloads the graph. The app falls back to its in-memory edge list whenever Neo4j is unavailable.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive HOME=/root
APP_DIR="${APP_DIR:-/opt/inteldoc}"
APP_USER="${APP_USER:-inteldoc}"
ENV_FILE=/etc/inteldoc.env

if ! command -v neo4j >/dev/null; then
  apt-get update -q
  apt-get install -y -q curl gnupg >/dev/null
  curl -fsSL https://debian.neo4j.com/neotechnology.gpg.key | gpg --dearmor -o /usr/share/keyrings/neo4j.gpg
  echo 'deb [signed-by=/usr/share/keyrings/neo4j.gpg] https://debian.neo4j.com stable 5' > /etc/apt/sources.list.d/neo4j.list
  apt-get update -q
  apt-get install -y -q neo4j >/dev/null
fi

touch "$ENV_FILE"; chmod 600 "$ENV_FILE"
if ! grep -q '^INTELDOC_NEO4J_PASSWORD=' "$ENV_FILE"; then
  PASSWORD="$(openssl rand -hex 16)"
  systemctl stop neo4j 2>/dev/null || true
  neo4j-admin dbms set-initial-password "$PASSWORD" >/dev/null
  { echo 'INTELDOC_NEO4J_URI=bolt://127.0.0.1:7687'; echo 'INTELDOC_NEO4J_USER=neo4j'; echo "INTELDOC_NEO4J_PASSWORD=$PASSWORD"; } >> "$ENV_FILE"
fi

CONF=/etc/neo4j/neo4j.conf
set_conf() { if grep -q "^#\?$1=" "$CONF"; then sed -i "s|^#\?$1=.*|$1=$2|" "$CONF"; else echo "$1=$2" >> "$CONF"; fi; }
set_conf server.default_listen_address 127.0.0.1
set_conf server.memory.heap.initial_size 512m
set_conf server.memory.heap.max_size 1g
set_conf server.memory.pagecache.size 256m
systemctl enable neo4j >/dev/null 2>&1
systemctl restart neo4j
for i in $(seq 1 60); do curl -sf http://127.0.0.1:7474/ >/dev/null && break; sleep 2; done
curl -sf http://127.0.0.1:7474/ >/dev/null || { echo "Neo4j did not start; see journalctl -u neo4j" >&2; exit 1; }

sudo -u "$APP_USER" "$APP_DIR/.venv/bin/python" -m pip install -q -r "$APP_DIR/requirements.lock"
set -a; . "$ENV_FILE"; set +a
(cd "$APP_DIR" && sudo -u "$APP_USER" --preserve-env=INTELDOC_NEO4J_URI,INTELDOC_NEO4J_USER,INTELDOC_NEO4J_PASSWORD .venv/bin/python -m scripts.demo neo4j)
systemctl restart inteldoc
sleep 4
echo "Neo4j $(neo4j --version 2>/dev/null | tail -1) is the graph store. Loopback only; the app reads it over Bolt."
