#!/bin/bash
# Apply the connector's bridge settings. The provisioning secret comes from the
# environment and is written only into the volume, never into git.
set -euo pipefail

if [[ -z "${MAUTRIX_PROVISIONING_SECRET:-}" || ${#MAUTRIX_PROVISIONING_SECRET} -lt 16 ]]; then
  echo "MAUTRIX_PROVISIONING_SECRET must be set and at least 16 characters" >&2
  exit 1
fi

export MATRIX_SERVER_NAME="${MATRIX_SERVER_NAME:-connector.local}"

if [[ ! -f /data/config.yaml ]]; then
  /usr/bin/mautrix-whatsapp -c /data/config.yaml -e
fi

yq -i '.homeserver.address = "http://synapse:8008"' /data/config.yaml
yq -i '.homeserver.domain = strenv(MATRIX_SERVER_NAME)' /data/config.yaml
yq -i '.appservice.address = "http://mautrix-whatsapp:29318"' /data/config.yaml
yq -i '.appservice.hostname = "0.0.0.0"' /data/config.yaml
yq -i '.appservice.port = 29318' /data/config.yaml
yq -i '.appservice.bot.username = "connectorbot"' /data/config.yaml
yq -i '.appservice.bot.displayname = "Connector"' /data/config.yaml
yq -i '.network.history_sync.request_full_sync = false' /data/config.yaml
yq -i '.network.history_sync.max_initial_conversations = 0' /data/config.yaml
yq -i '.backfill.enabled = false' /data/config.yaml
yq -i '.encryption.allow = false' /data/config.yaml
yq -i '.encryption.default = false' /data/config.yaml
yq -i '.encryption.require = false' /data/config.yaml
yq -i '.provisioning.shared_secret = strenv(MAUTRIX_PROVISIONING_SECRET)' /data/config.yaml
yq -i '.database.type = "sqlite3-fk-wal"' /data/config.yaml
yq -i '.database.uri = "file:/data/mautrix-whatsapp.db?_txlock=immediate"' /data/config.yaml
yq -i '.bridge.permissions."*" = "user"' /data/config.yaml
yq -i '.bridge.permissions.[strenv(MATRIX_SERVER_NAME)] = "user"' /data/config.yaml

if [[ ! -f /data/registration.yaml ]]; then
  /usr/bin/mautrix-whatsapp -g -c /data/config.yaml -r /data/registration.yaml
fi

exec /usr/bin/mautrix-whatsapp -c /data/config.yaml
