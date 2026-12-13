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
| `connector-api-1` | gunicorn, 2 workers × 4 threads | `127.0.0.1:5100` only; nginx on port 80 proxies to it |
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
#   PUBLIC_BASE_URL=http://<droplet-ip>, provider client IDs/secrets ...
chmod 600 ~/connector/connector.env
```

Keep a copy of `TOKEN_ENCRYPTION_KEY` outside the droplet, for example in a password manager.
If it is lost, every stored credential has to be reconnected.

### Atlas

Network Access: add the droplet's public IP.

### nginx

The api container listens on `127.0.0.1:5100` only. nginx on port 80 is the
public entry point:

```bash
sudo cp deploy/nginx-connector.conf /etc/nginx/sites-available/connector   # copy the file up first
sudo rm -f /etc/nginx/sites-enabled/default
sudo ln -s /etc/nginx/sites-available/connector /etc/nginx/sites-enabled/connector
sudo nginx -t && sudo systemctl reload nginx
```

Then set `PUBLIC_BASE_URL=http://<droplet-ip>` (no port) in `connector.env`.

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

## Limitation: plain HTTP on an IP address

The service is reached at `http://<droplet-ip>`, which has two consequences:

- **Connecting accounts (OAuth) won't work for most providers.** Google, Microsoft,
  Slack, HubSpot and Salesforce accept `http://` redirect URLs only for `localhost`.
  Google also rejects bare IP addresses in redirect URLs. Slack event subscriptions
  need HTTPS as well. API calls, the worker, and accounts that are already connected are unaffected.
- **Product secrets travel unencrypted.** A product that calls from another machine
  sends its bearer secret in cleartext. HTTPS (certbot on the same nginx, once there is a hostname) fixes this.

If OAuth is needed later without buying a domain, a free hostname that resolves
to the IP (`<ip-with-dashes>.sslip.io`) can get a Let's Encrypt certificate
behind nginx or Caddy. Then set `PUBLIC_BASE_URL` to that `https://` address.
