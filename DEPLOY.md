# Deploying

Production only. `.github/workflows/deploy.yml` covers two things that share
one droplet and one hostname: the **connector service** and the **platform**
(CelerisBridge: `platform/server` plus `platform/client`).

A push to `main` deploys **only the parts it touched** - see
[What triggers what](#what-triggers-what).

## Connector service

1. **connector-test**: `pytest connector_service/tests` on Python 3.13.
2. **connector-build**: the root `Dockerfile` image is pushed to
   `ghcr.io/celerisventures/shared-connector-layer:<commit sha>` and `:latest`.
3. **connector-deploy**: CI connects to the droplet over SSH, copies `docker-compose.prod.yml`, pulls the image and
   runs `docker compose up -d`. If `GET /health` doesn't respond within about 30 seconds, the job fails and prints the container logs.

The same image runs as two containers:

| Container | Command | Notes |
|---|---|---|
| `connector-api-1` | gunicorn, 2 workers × 4 threads | `127.0.0.1:5100` only; nginx on 80/443 proxies to it |
| `connector-worker-1` | `python -m connector_service.worker` | no port; polls mail, calendar, drive and health |

MongoDB is Atlas. No database runs on the droplet.

## Platform

1. **platform-test**: `platform/server` under `node --test` against a MongoDB
   service container, and `platform/client` under `vitest`. Each half only runs
   when that half changed.
2. **platform-build**: `platform/server/Dockerfile` (context `platform/server`,
   so the client never enters the image) pushed to
   `ghcr.io/celerisventures/shared-connector-layer-platform:<commit sha>` and `:latest`.
   Skipped for a client-only change.
3. **platform-deploy**: builds the client and rsyncs `dist/` to the droplet,
   and/or copies `platform/docker-compose.prod.yml` and rolls the server
   container, each only if that half changed. Gated on `GET /healthz`.

| Thing | Where it runs | Notes |
|---|---|---|
| `platform-server-1` | container, `127.0.0.1:5300` only | nginx proxies `/api/` to it |
| platform client | static files, no process | nginx serves `$PLATFORM_DEPLOY_PATH/client/app/` at `/app/` |

Both products answer on the same host, so the browser session cookie works:

| URL | Goes to |
|---|---|
| `https://connector.celerisone.com/app/` | the client (SPA, served from disk) |
| `https://connector.celerisone.com/api/` | the platform server on 5300 |
| `https://connector.celerisone.com/v1/`, `/health` | the connector api on 5100 |

The platform server reaches the connector api as `http://connector-api:5100`
over the shared `connector-net` docker network, so that call never leaves the
droplet and needs no product secret in transit over the public internet.

## What triggers what

Two gates, both in `deploy.yml`:

1. **`on.push.paths`** decides whether the workflow runs at all. A commit that
   only touches `*.md`, `docs/`, or `deploy/nginx-connector.conf` starts
   nothing - no runner, no minutes.
2. The **`changes` job** (`dorny/paths-filter`) decides which components run.
   Every run prints a table in its summary saying which three it picked.

| Changed | connector | platform server | platform client |
|---|---|---|---|
| `connector_service/**`, root `Dockerfile`, `docker-compose.prod.yml` | yes | - | - |
| `platform/server/**`, `platform/scripts/**`, `platform/docker-compose.prod.yml` | - | yes | - |
| `platform/client/**` | - | - | yes |
| `.github/workflows/deploy.yml` | yes | yes | yes |
| anything else (docs, nginx conf, `deploy/**`) | - | - | - |

`platform/scripts/**` counts as the server because `npm test` there also runs
`platform/scripts/service-env.test.mjs`.

A **manual run** (Actions -> Deploy -> Run workflow) ignores the file list and
uses its `target` input: `all`, `connector`, or `platform`.

One deploy runs at a time (`concurrency: deploy-production`), and queued runs
are not cancelled.

> A job whose `needs` include a skipped job is itself skipped, **whatever its
> `if` says**, unless the condition contains a status function. That is why
> `platform-deploy` starts with `!cancelled() &&` - without it, a client-only
> change would skip `platform-build` and then silently skip the deploy too.

## One-time setup

### Droplet

Current droplet: Ubuntu 24.04, 1 vCPU, 1 GB RAM. Add swap first so a memory
spike doesn't get a container killed:

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

```bash
# Docker + compose plugin (skip if `docker compose version` already works)
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$DEPLOY_USER"      # the user CI connects as; log in again afterwards

mkdir -p ~/connector                          # as the deploy user
# Copy connector_service/.env.example to ~/connector/connector.env and fill it in:
#   APP_ENV=production, PRODUCTS, TOKEN_ENCRYPTION_KEY, MONGODB_URI,
#   PUBLIC_BASE_URL=https://connector.celerisone.com, provider client IDs/secrets ...
chmod 600 ~/connector/connector.env
```

Keep a copy of `TOKEN_ENCRYPTION_KEY` outside the droplet, for example in a password manager.
If it is lost, every stored credential has to be reconnected.

### Platform folder and the shared network

```bash
# As the deploy user.
mkdir -p ~/platform/client/app              # CI rsyncs the built client into client/app
# Copy platform/server/.env.example to ~/platform/platform.env and fill it in:
#   PORT=5300
#   CLIENT_ORIGIN=https://connector.celerisone.com
#   CLIENT_BASE_URL=https://connector.celerisone.com/app
#   MONGODB_URI=<Atlas URI, database connector_platform>
#   CONNECTOR_SERVICE_URL=http://connector-api:5100
#   CONNECTOR_PRODUCT_SECRET=<the platform product secret>
chmod 600 ~/platform/platform.env
```

`BIND_HOST` is not needed here - compose sets it to `0.0.0.0` inside the
container and publishes the port on loopback only.

The network both compose projects attach to is declared `external`, so compose
will not create it. Make it once (CI also creates it if it is missing):

```bash
docker network create connector-net
```

nginx reads the client straight off disk, so it needs to traverse the deploy
user's home. Ubuntu creates it `750`:

```bash
chmod o+x /home/<deploy-user>               # or every asset under /app/ is a 403
```

Two things in `connector.env` have to know about the platform, or sign-in from
the UI breaks:

- `PRODUCTS` must contain the `platform` entry whose secret is
  `CONNECTOR_PRODUCT_SECRET` above.
- `ALLOWED_RETURN_URLS` must contain `https://connector.celerisone.com/app/connected`
  exactly - scheme, host and path are matched byte for byte.

### Atlas

Network Access: add the droplet's public IP.

### DNS

`connector.celerisone.com` needs an A record pointing at the droplet's public IP.
Check it has propagated before running certbot, which fails if the name does not
resolve to this machine:

```bash
dig +short connector.celerisone.com
```

### nginx and HTTPS

The api container listens on `127.0.0.1:5100` only. nginx is the public entry
point, on 443 once certbot has run:

The droplet has no checkout of this repo - CI only copies `docker-compose.prod.yml` -
so `deploy/nginx-connector.conf` has to be transferred. From a checkout on your own
machine:

```bash
scp deploy/nginx-connector.conf <deploy-user>@<droplet-ip>:/tmp/nginx-connector.conf
```

`scp` cannot write to `/etc/nginx` directly: it connects as the deploy user, not root.
Then on the droplet:

```bash
sudo install -m 644 -o root -g root /tmp/nginx-connector.conf /etc/nginx/sites-available/connector
sudo rm -f /etc/nginx/sites-enabled/default
sudo ln -s /etc/nginx/sites-available/connector /etc/nginx/sites-enabled/connector
sudo nginx -t && sudo systemctl reload nginx
rm /tmp/nginx-connector.conf

sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d connector.celerisone.com    # choose the redirect option
```

certbot adds the `listen 443` block with the certificate paths, turns the port 80
block into an http -> https redirect, and installs a systemd timer that renews the
certificate automatically (`sudo certbot renew --dry-run` checks it).

**The live file now differs from `deploy/nginx-connector.conf` in this repo**, which
is only the pre-certbot version. Copying it up again drops the TLS block, so re-run
the same `certbot --nginx` command afterwards - it is idempotent.

Then set `PUBLIC_BASE_URL=https://connector.celerisone.com` (no port, no trailing
slash) in `connector.env`, and make sure every entry in `ALLOWED_RETURN_URLS` uses
that same scheme and host - they are matched exactly. The service refuses to start
in production if `PUBLIC_BASE_URL` is not `https://`.

### Firewall

ufw already allows 22, 80 and 443. Don't open 5100 or 5300, and never publish a
container port on `0.0.0.0`: Docker-published ports **bypass ufw**.

### GitHub repo settings

Secrets (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `DO_HOST` | droplet IP |
| `DO_SSH_USER` | the user that runs docker |
| `DO_SSH_PORT` | usually `22` |
| `DO_SSH_KEY` | private key whose public half is in that user's `authorized_keys` |
| `DO_DEPLOY_PATH` | `/home/<deploy-user>/connector`: the full path, not `~/connector` |
| `PLATFORM_DEPLOY_PATH` | `/home/<deploy-user>/platform`: likewise absolute |

Optional variables: `HOST_PORT` if 5100 is taken on the droplet, `PLATFORM_PORT`
if 5300 is. Update the matching nginx `proxy_pass` if you change either.

The image is pushed with the workflow's own `GITHUB_TOKEN`. The droplet logs in
with that same short-lived token only for the duration of the pull, so no
registry password is stored on the server.

## Day to day

```bash
cd ~/connector
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f api worker
docker compose -f docker-compose.prod.yml restart     # after editing connector.env
```

The platform is the same shape, one folder over:

```bash
cd ~/platform
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f server
docker compose -f docker-compose.prod.yml restart      # after editing platform.env
ls client/app                                          # the client CI last shipped
curl -fsS http://127.0.0.1:5300/healthz                # {"ok":true,"db":"up"}
```

`/healthz` is 503 whenever Mongo is not connected, which is also what makes the
container report unhealthy - check Atlas Network Access first.

The client is static: a bad deploy there is fixed by re-running the workflow,
there is nothing to restart. nginx needs no reload for it either.

**Rolling back:** re-run an older successful "Deploy" run from the Actions tab,
or use the manual run with `target` set to just the half you want. On the
droplet, set `IMAGE_TAG=<older sha>` in `~/connector/.env` (or `~/platform/.env`)
and run `up -d`.

## Debugging on the droplet

`ssh ocr` (the `~/.ssh/config` alias). `ociaistudio@206.189.136.33` on its own will not
authenticate: ssh matches `Host` blocks against the name you type, not the resolved IP,
so the alias is what supplies the key.

Everything below assumes the deploy folder, which holds `connector.env`,
`docker-compose.prod.yml` and the `.env` CI writes:

```bash
cd ~/connector
```

The compose project is named `connector`, so the containers are `connector-api-1` and
`connector-worker-1`. `docker` works without `sudo`; nginx and certbot need it.

### What is running

```bash
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml images    # repository, tag and size per service
cat .env                                            # the IMAGE_TAG and HOST_PORT CI pinned
```

`ps` reports `(healthy)` only for `api`: the worker publishes no port and has no healthcheck,
so "running" is all you get for it.

### Logs

```bash
docker compose -f docker-compose.prod.yml logs -f --tail=50 api worker
docker compose -f docker-compose.prod.yml logs --since=15m api
docker compose -f docker-compose.prod.yml logs --tail=200 api | grep -iE "error|traceback|exception"
```

Logs are capped at 10 MB x 5 files per container, so there is nothing to prune by hand.
Query strings are deliberately kept out of the access log, so OAuth codes never land here.

### What the container actually reads

`connector.env` is read once at container start, so a hand edit changes nothing until a
restart. To see what the running process actually has:

```bash
docker compose -f docker-compose.prod.yml exec -T api env \
  | grep -E "^(APP_ENV|PUBLIC_BASE_URL|USE_FAKE_ADAPTERS|MONGODB_DB)=" | sort
```

Keep the `grep`. A bare `env` prints every secret in the file.

### Check a config change before restarting

This is the safe way to edit `connector.env`. A setting the loader refuses raises at import,
so gunicorn never boots and both containers crash-loop. `run --rm` builds a throwaway
container against the same env file and leaves the running ones alone:

```bash
docker compose -f docker-compose.prod.yml run --rm --no-deps --entrypoint "" api python -c "
from connector_service.config.settings import load_settings
s = load_settings()
print('app_env         =', s.app_env)
print('public_base_url =', s.public_base_url)
print('return_urls     =', len(s.allowed_return_urls))
print('webhooks        =', len(s.webhooks))
print('fakes           =', s.use_fake_adapters)
"
```

Values printed means a restart is safe. A raise means fix `connector.env` first; the message
names the setting. The production-only rules that bite here: `USE_FAKE_ADAPTERS` must be
false, `PUBLIC_BASE_URL` must be `https://`, and every `WEBHOOK_URL_<ID>` must be `https://`
with a 32+ character secret.

### Atlas

MongoDB is Atlas, never on the droplet, so a failure here is usually Network Access missing
the droplet's IP. Write the probe to a file and run it, rather than fighting nested quoting:

```bash
cat > /tmp/dbcheck.py <<'EOF'
from pymongo import MongoClient
from connector_service.config.settings import load_settings
s = load_settings()
db = MongoClient(s.mongodb_uri, serverSelectionTimeoutMS=8000)[s.mongodb_db]
db.client.admin.command('ping')
print('ping ok, db =', s.mongodb_db)
print('collections:', sorted(db.list_collection_names()))
print('connections:', db.connections.count_documents({}))
print('jobs by status:', list(db.jobs.aggregate([{'$group': {'_id': '$status', 'n': {'$sum': 1}}}])))
print('watches:', db.channel_watches.count_documents({}))
EOF
docker compose -f docker-compose.prod.yml cp /tmp/dbcheck.py api:/tmp/dbcheck.py
docker compose -f docker-compose.prod.yml exec -T api python /tmp/dbcheck.py
```

The adapter uses synchronous `pymongo`; there is no `motor` in the image. `jobs` with status
`dead` are webhook deliveries that failed all 12 attempts. `oauth_states` entries expire on
their own after 10 minutes.

### Health, layer by layer

Run these in order; the first one that fails names the broken layer:

```bash
curl -fsS http://127.0.0.1:5100/health                                 # the container itself
curl -fsS -H "Host: connector.celerisone.com" http://127.0.0.1/health  # through nginx, no DNS
curl -fsS https://connector.celerisone.com/health                      # the whole public path
docker inspect --format '{{.State.Health.Status}} fails={{.State.Health.FailingStreak}}' connector-api-1
```

The platform, same idea:

```bash
curl -fsS http://127.0.0.1:5300/healthz                      # the server container
curl -fsS https://connector.celerisone.com/api/auth/me \
  -H "X-Requested-With: platform"                            # through nginx: 401 means it is wired
curl -fsI https://connector.celerisone.com/app/              # 200 and text/html means the client is served
# Can the server see the api over the shared network?
docker compose -f ~/platform/docker-compose.prod.yml exec -T server \
  node -e "fetch('http://connector-api:5100/health').then(r => console.log(r.status))"
```

A 403 on `/app/` assets is the home directory's permissions, not nginx's config:
`chmod o+x /home/<deploy-user>`. A 404 on an asset with `/app/` itself working
means the rsync landed somewhere other than `client/app/`.

With the platform product secret, `/v1/admin/variables` reports the live settings and
`/v1/admin/integrations` which providers have credentials:

```bash
curl -fsS -H "Authorization: Bearer THE_PLATFORM_SECRET" \
  https://connector.celerisone.com/v1/admin/variables
```

### Resources

1 GB of RAM and 2 GB of swap is tight for two Python containers:

```bash
free -h
swapon --show
docker stats --no-stream
docker inspect --format '{{.Name}} restarts={{.RestartCount}} oom={{.State.OOMKilled}} exit={{.State.ExitCode}}' connector-api-1 connector-worker-1
df -h /
```

`oom=true`, or a climbing `restarts`, means the box ran out of memory. Check swap is still on
before blaming the code.

### Restart, recreate, roll back

```bash
docker compose -f docker-compose.prod.yml restart                       # re-reads connector.env
docker compose -f docker-compose.prod.yml up -d --force-recreate        # rebuild the containers
IMAGE_TAG=OLDER_SHA docker compose -f docker-compose.prod.yml up -d     # roll back one deploy
docker compose -f docker-compose.prod.yml exec api bash                 # shell in the api container
```

`restart` re-reads `connector.env` but does not pull a new image. Rolling back this way leaves
`.env` pointing at the newer tag, so write the tag you want into `.env` if it should persist.

### Crash loop

If `ps` shows `Restarting` repeatedly, the process is dying before it can serve:

```bash
docker compose -f docker-compose.prod.yml logs --tail=50 api
```

A `RuntimeError` from `load_settings` in the first lines is a refused setting: run the config
check above, fix `connector.env`, restart. Anything else, roll back to the previous `IMAGE_TAG`
and read the logs with the service up.

### nginx and TLS (needs sudo)

```bash
sudo nginx -t                                   # is the config valid
sudo systemctl reload nginx                     # apply without dropping connections
sudo tail -50 /var/log/nginx/error.log
sudo certbot certificates                       # what is installed, and when it expires
sudo certbot renew --dry-run                    # prove renewal works
systemctl list-timers certbot.timer --no-pager  # when it next runs
```

A `502` from nginx with a healthy container usually means `HOST_PORT` in `.env` and the
vhost's `proxy_pass` port no longer agree.

## Moving to the subdomain

Changing `PUBLIC_BASE_URL` changes every address a provider was told to call, so
each one has to be updated by hand or sign-in breaks. Redirect URLs are matched
exactly - scheme, host and path.

| Provider | Update |
|---|---|
| Google Cloud | redirect URI `https://connector.celerisone.com/v1/oauth/gmail/callback` |
| Entra (Outlook) | redirect URI `.../v1/oauth/outlook/callback` (Web platform) |
| Entra (Teams) | redirect URI `.../v1/oauth/teams/callback` |
| Slack | redirect URL `.../v1/oauth/slack/callback` **and** Event Subscriptions `https://connector.celerisone.com/v1/webhooks/slack` |
| HubSpot | redirect URL `.../v1/oauth/hubspot/callback` **and** the app's webhook URL `https://connector.celerisone.com/v1/webhooks/hubspot` |
| Salesforce | External Client App callback `.../v1/oauth/salesforce/callback`; also `ENDPOINT` in `connector_service/salesforce_apex/ConnectorWebhook.cls` and Remote Site Settings, in every org |

Two things keep using the old address until they are redone:

- **Teams channel watches.** Graph stores the notification URL when the subscription
  is made and renewal only extends its expiry, so live watches still point at the old
  host. Run `channel.unwatch` then `channel.watch` for each watched channel.
- **Products.** Point VoiceLink's connector base URL at `https://connector.celerisone.com`.
  Their bearer secret now travels encrypted; on the bare IP it did not.

Accounts that are already connected keep working - stored tokens are unaffected and
refreshing does not re-check the redirect URL.

After editing `connector.env`:

```bash
cd ~/connector
docker compose -f docker-compose.prod.yml restart     # api and worker both read it
curl -fsS https://connector.celerisone.com/health
```
