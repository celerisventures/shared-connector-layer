# WhatsApp bridge setup on the droplet

This sets up the WhatsApp bridge (Synapse and mautrix-whatsapp) next to the connector service on the production droplet. You need SSH access to the droplet and permission to run Docker. These commands have not yet been run on the droplet.

## Before you start

- **Code on `main`.** All of `latest-code` must be merged into `main`, not only the compose files. **This also deploys the Jira connector to production.**
- **RAM.** The droplet has 1 GB, which is not enough for Synapse as well. Resize it to at least 2 GB (check with `free -h`).
- **Repo access.** The droplet has no checkout of this repo. If the repo is private, you need a read-only deploy key or token.
- **Firewall.** Do not open ports 8008 or 29318. Both are bound to `127.0.0.1` on purpose.

## 1. Deploy

Merge `latest-code` into `main`. CI deploys and creates the Docker network `connector-bridge`. On the droplet:

```bash
docker network ls | grep connector-bridge
```

If it is missing, check the Deploy run's log and re-run it. Do not create the network by hand: a later deploy may refuse it.

## 2. Get the bridge folder

Use `git clone` on the droplet. Files copied from Windows have CRLF line endings, and the scripts then fail.

```bash
git clone --branch main https://github.com/celerisventures/shared-connector-layer.git ~/connector-repo
cd ~/connector-repo/connector_service/bridge
```

## 3. Create `bridge/.env`

Never commit this file.

```bash
SECRET=$(openssl rand -base64 36 | tr -d '\n')
printf 'MAUTRIX_PROVISIONING_SECRET=%s\nMATRIX_SERVER_NAME=connector.local\n' "$SECRET" > .env
chmod 600 .env
echo "$SECRET"    # needed again in step 7
```

## 4. Start the bridge

```bash
docker compose --profile whatsapp up -d
sleep 30
# Synapse loads the bridge's registration file only after a restart
docker compose --profile whatsapp restart synapse
sleep 15
docker compose --profile whatsapp restart mautrix-whatsapp
docker compose --profile whatsapp ps    # both should be running
```

## 5. Check both services

```bash
curl -s http://127.0.0.1:8008/health    # expect: OK
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:29318/_matrix/provision/v3/logins    # expect: 401
```

The 401 is correct, because no secret was sent. If either check fails:

```bash
docker compose --profile whatsapp logs --tail=50 synapse mautrix-whatsapp
```

## 6. Create the sync user and get its token

The user must be `listener`. Do not use `connectorbot`, which is the bridge's own bot.

```bash
PW=$(openssl rand -base64 24 | tr -d '\n')
docker compose --profile whatsapp exec synapse \
  register_new_matrix_user -c /data/homeserver.yaml -u listener -p "$PW" --no-admin http://localhost:8008

curl -s -X POST http://127.0.0.1:8008/_matrix/client/v3/login \
  -H 'Content-Type: application/json' \
  -d "{\"type\":\"m.login.password\",\"identifier\":{\"type\":\"m.id.user\",\"user\":\"listener\"},\"password\":\"$PW\"}"
```

Copy the `access_token` from the reply.

## 7. Add the settings to `connector.env`

The file is in the deploy folder, usually `~/connector`. Add or update these lines and leave the others alone:

```
MATRIX_HOMESERVER_URL=http://synapse:8008
MATRIX_SERVER_NAME=connector.local
MATRIX_BOT_LOCALPART=listener
MATRIX_BOT_ACCESS_TOKEN=<access_token from step 6>
MAUTRIX_PROVISIONING_URL=http://mautrix-whatsapp:29318
MAUTRIX_PROVISIONING_SECRET=<secret from step 3>
```

Use these service names, not the `127.0.0.1` addresses from a local `.env`.

## 8. Restart the service

```bash
cd ~/connector
docker compose -f docker-compose.prod.yml up -d --force-recreate api worker
docker compose -f docker-compose.prod.yml logs --tail=50 api worker
```

Look for Matrix or WhatsApp errors.

## 9. Pair a test number

This is the real proof that the bridge works. `GET /v1/connectors` lists `whatsapp` even when the bridge is down.

You need a product's bearer secret and a return URL that is listed in `ALLOWED_RETURN_URLS`. Write the phone number as 10 to 15 digits with the country code, with no `+` or spaces.

```bash
curl -s -X POST https://connector.celerisone.com/v1/connections/session \
  -H "Authorization: Bearer <product secret>" -H "Content-Type: application/json" \
  -d '{"connector":"whatsapp","phone":"<number>","returnUrl":"<allowed return URL>","reference":"test"}'
```

The reply has a `pairingCode`. On the phone, open WhatsApp → Linked devices → Link with phone number, and enter the code. Then run:

```bash
curl -s https://connector.celerisone.com/v1/connections -H "Authorization: Bearer <product secret>"
```

The status should change from `needs_attention` to `connected`.

## Rules

- Use a test number first. WhatsApp can ban numbers used through bridges.
- Do not turn on history sync.
- Back up the Docker volumes `connector-whatsapp_synapse-data` and `connector-whatsapp_bridge-data`. Losing them means every number has to pair again.
- Never give `MATRIX_BOT_ACCESS_TOKEN` or `MAUTRIX_PROVISIONING_SECRET` to a product.

## Rollback

In the bridge folder:

```bash
docker compose --profile whatsapp down
```

This stops the bridge and keeps its data. Other connectors are not affected. Adding `--volumes` would delete the data.
