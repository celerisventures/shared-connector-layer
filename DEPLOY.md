# Deploying the connector service

Production only. Each push to `main` goes through `.github/workflows/deploy.yml`:

1. **test**: `pytest connector_service/tests` on Python 3.13.
2. **build**: the `Dockerfile` image is pushed to
   `ghcr.io/celerisventures/shared-connector-layer:<commit sha>` and `:latest`.
3. **deploy**: CI connects to the droplet over SSH, copies `docker-compose.prod.yml`, pulls the image and
   runs `docker compose up -d`. If `GET /health` doesn't respond within about 30 seconds, the job fails and prints the container logs.

The same image runs as two containers:

| Container | Command | Notes |
|---|---|---|
| `connector-api-1` | gunicorn, 2 workers × 4 threads | `127.0.0.1:5100` only; nginx on 80/443 proxies to it |
| `connector-worker-1` | `python -m connector_service.worker` | no port; polls mail, calendar, drive and health |

MongoDB is Atlas. No database runs on the droplet.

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

ufw already allows 22, 80 and 443. Don't open 5100, and never publish a container
port on `0.0.0.0`: Docker-published ports **bypass ufw**.

### GitHub repo settings

Secrets (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `DO_HOST` | droplet IP |
| `DO_SSH_USER` | the user that runs docker |
| `DO_SSH_PORT` | usually `22` |
| `DO_SSH_KEY` | private key whose public half is in that user's `authorized_keys` |
| `DO_DEPLOY_PATH` | `/home/<deploy-user>/connector`: the full path, not `~/connector` |

Optional variable: `HOST_PORT` if 5100 is taken on the droplet (update the nginx `proxy_pass` to match).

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

**Rolling back:** re-run an older successful "Deploy" run from the Actions tab.
Or, on the droplet, set `IMAGE_TAG=<older sha>` in `~/connector/.env` and run `up -d`.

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
