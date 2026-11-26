# Runbook

Operations notes. Deploy, backup and restore steps arrive with P23, P29 and P30; until then this
file holds the requirements those steps must meet.

## Notes for the production deploy (P23)

### Caddy in front of the API (ADR 0034)
- **Access logging must be off,** or configured to drop the remote IP and `X-Forwarded-For`. Poneglyph keeps no client addresses (ADR 0009), and the API already runs uvicorn with `--no-access-log`.
- **Cap request bodies** with `request_body { max_size … }` at `4 × MAX_CLAIM_CHARS + 1024` bytes (3,024 for the default 500). The API rejects a too-large `Content-Length` itself, but bodies sent chunked (no `Content-Length`) are only capped here.
- **`TRUSTED_PROXIES`** names exactly the two Caddys: Dox's at `10.89.0.10` on `edge`, and Poneglyph's at `10.89.1.10` (set in `docker-compose.prod.yml`, ADR 0036). Only then is `X-Forwarded-For` read for the per-client limits.
- **The API container needs the LLM settings** (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_MODE`, `CF_*`) in its environment at run time, never in the image. The dev compose file does this with `env_file: .env` (fixed after P21, when `/check` in the dev container failed with `LLMConfigError`). Production must do the same from the server's own env file.

### DNS for poneglyph.dox-chat.in (ADR 0035)
- **Record to add at BigRock** (DNS management for `dox-chat.in`):

  | Type | Name (Host) | Value | TTL |
  |---|---|---|---|
  | CNAME | `poneglyph` | `dox-chat.in` | 3600 (or BigRock's default) |

  A CNAME follows Dox's address if the Elastic IP ever changes. Add it **before** the Caddy site block, because Dox's Caddy needs the name to resolve in order to get the certificate.
- **Verify** (from any machine; allow for the TTL):
  ```bash
  dig +short poneglyph.dox-chat.in CNAME    # expect: dox-chat.in.
  dig +short poneglyph.dox-chat.in          # expect: dox-chat.in. then the same address as the next line
  dig +short dox-chat.in
  ```

### Dox's side: the `edge` network and the site block (ADR 0035; Dox ADR-0014)
**Facts (2026-11-26, read-only):**
- Dox's Caddyfile is bind-mounted from `/opt/chat/caddy/Caddyfile` (Caddy v2.8.4), and Dox's own deploy pipeline overwrites it from the Dox repo on every deploy.
- Dox's `deploy.sh` reloads a changed Caddyfile in place, but recreates `chat-web` only when the UI changes.
- The server's Docker networks are `bridge 172.17.0.0/16` and `chat_default 172.18.0.0/16`, so nothing clashes with `10.89.x`.

**The normal path is a PR in the Dox repo** (sanidhya284/Dox#19, Dox ADR-0014 and Dox runbook 9c):
1. **Dox's compose defines `edge`** (`name: edge`, `10.89.0.0/24`), with `web` at `10.89.0.10`.
2. **Dox's Caddyfile gets the site block,** with no `log`:
   ```caddyfile
   {$PONEGLYPH_HOST:poneglyph.localhost} {
   	import tls_{$ACME_MODE:default}
   	reverse_proxy 10.89.0.20:80
   }
   ```
   `PONEGLYPH_HOST` is `poneglyph.dox-chat.in` in production.
3. **Merge only after the CNAME resolves** (above). Dox's pipeline deploys it and reloads the Caddyfile in place.
4. **One approved operator step** recreates `web`, so compose creates `edge` and attaches Caddy. That's Dox's documented ~1 s blip:
   ```bash
   cd /opt/chat && sudo -u deploy docker compose -f compose.yml -f compose.phase4.yml up -d --no-deps web
   ```
   Back up `caddy/Caddyfile` and `compose.yml` first (Dox runbook 9c.2).
5. **Check:**
   - `curl -s -o /dev/null -w "%{http_code}\n" https://dox-chat.in/` → 200, then log in to Dox in a browser.
   - Dox's `postdeploy_check.py` passes.
   - After Poneglyph is up, `curl -s https://poneglyph.dox-chat.in/health` → `{"status":"ok",...}`.
   - `sudo docker logs chat-web-1 --since 10m 2>&1 | grep -c poneglyph.dox-chat.in` → 0.
6. **Roll back at once** if Dox is affected (Dox runbook 9c.3): restore the backups, reload or recreate `web`, then revert the Dox PR.

### Emergency path only: changing Dox's Caddy by hand
Use this only if the Dox pipeline can't be used. **The next Dox deploy overwrites the hand-edited Caddyfile.** Do it when Dox is quiet, with a second terminal open.
1. **Back up:**
   ```bash
   sudo cp /opt/chat/caddy/Caddyfile /opt/chat/caddy/Caddyfile.bak-$(date +%F-%H%M)
   ```
2. **Join the network live** (no restart):
   ```bash
   sudo docker network connect --ip 10.89.0.10 edge chat-web-1
   ```
   A network created by hand (`docker network create --subnet 10.89.0.0/24 edge`) isn't labelled by compose. Remove it before Dox's compose next creates it (Dox runbook 9c.4).
3. **Append the site block** from step 2 above, with the literal host `poneglyph.dox-chat.in`.
4. **Validate, then reload** (never restart):
   ```bash
   sudo docker exec chat-web-1 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
   sudo docker exec chat-web-1 caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
   ```
5. **Roll back in one command:**
   ```bash
   sudo cp /opt/chat/caddy/Caddyfile.bak-<stamp> /opt/chat/caddy/Caddyfile && sudo docker exec chat-web-1 caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
   ```
6. **Then the checks** in step 5 above.

### Starting the production stack on the Dox server (ADR 0036)
The server has no `make` and builds nothing. Poneglyph runs as the system user `poneglyph` (a locked password, in the `docker` group), owns `/opt/poneglyph`, and runs every command through:
```bash
C="docker compose -f docker-compose.prod.yml -f docker-compose.server.yml --env-file .env.prod"
```
from `/opt/poneglyph/repo`. `docker-compose.server.yml` removes Caddy's local-only port and sets `pull_policy: never`.
`/opt/poneglyph` is mode 750, so `ubuntu` can't enter it. Run commands as the owner:
```bash
sudo -u poneglyph -H bash -c 'cd /opt/poneglyph/repo && <command>'
```
1. **The repo:** a read-only deploy key made on the server (`~poneglyph/.ssh/poneglyph_repo`), added with `gh repo deploy-key add`. GitHub's host key is checked against `gh api meta` before the clone into `/opt/poneglyph/repo`.
2. **Secrets:** `.env.prod` built on the laptop (`PONEGLYPH_ENV=prod`, the Cloudflare token, a new database password), copied over with `scp`, `chmod 600`, owned by `poneglyph`. Never printed or committed.
3. **The image:** built on the laptop (amd64), then
   ```bash
   docker save poneglyph:prod | gzip | ssh … 'gunzip | sudo docker load'
   ```
4. **Database first:** `$C up -d --wait db api`, then `$C run --rm migrate`.
5. **Data:** `scp` `data/raw/` to `/opt/poneglyph/repo/data/raw/`, then `$C run --rm ingest`.
6. **After Dox's `edge` exists:** `$C up -d --wait caddy`. Caddy joins `edge` as `external`.

**Done 2026-11-26 (P23a)**, every step above, each approved before it ran. The image was `sha256:5d0ec23e…` (built from commit `37fb4c3`). The devlog's P23a entry has the output.

### Changing Poneglyph's Caddy config
Poneglyph's Caddy has `admin off`, so it can't be reloaded. Pull the change, then recreate only it, a ~1 s blip for `poneglyph.dox-chat.in` alone (Dox is untouched):
```bash
sudo -u poneglyph -H bash -c 'cd /opt/poneglyph/repo && git pull --ff-only && docker compose -f docker-compose.prod.yml -f docker-compose.server.yml --env-file .env.prod up -d --wait --force-recreate caddy'
```

### No client addresses in either Caddy's logs (ADR 0034; found in P23a)
- **The access logs are off:** Poneglyph's Caddy has no `log` in its site, and Dox's site block for this host has none.
- **The error logs need a filter too.** Caddy's error log (`http.log.error`) records the whole request (`remote_ip`, `client_ip`, `X-Forwarded-For`) whenever an upstream fails, so leaving out `log` doesn't cover it. Both Caddyfiles set a global `log default` filter that deletes those fields (`deploy/Caddyfile` here; Dox ADR-0014 amendment there).
- **Check after any Caddy change:**
  ```bash
  sudo docker logs chat-web-1 --since 1h 2>&1 | grep http.log.error | grep -cE 'remote_ip|client_ip'                # 0
  sudo docker logs poneglyph-prod-caddy-1 --since 1h 2>&1 | grep http.log.error | grep -cE 'remote_ip|client_ip'   # 0
  ```

### Routine checks
- **DNS:** your Mac's own resolver fails for this domain, so ask a public one: `dig +short @8.8.8.8 poneglyph.dox-chat.in` → `dox-chat.in.` then `3.24.141.155`.
- **Health:** `curl -s https://poneglyph.dox-chat.in/health` → `{"status":"ok","db":"ok",...}`, and `https://dox-chat.in/` → 200.
- **Memory, against ADR 0035's triggers** (revisit if available < 300 MB or swap > 1 GiB):
  ```bash
  ssh -i ~/.ssh/chat-prod.pem ubuntu@3.24.141.155 'free -m; sudo docker stats --no-stream --format "{{.Name}}\t{{.MemUsage}}"'
  ```

