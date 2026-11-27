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

## Automated deploys (P23b, ADR 0038)
Every push to `main` whose CI `check` passes runs the `deploy` job:
0. It checks that the server's installed `deploy.sh` is the same file as `deploy/deploy.sh` at this commit (ADR 0039). If not, it stops before building: `server deploy.sh is out of date`. Run **Reinstall deploy.sh** below, then re-run the job.
1. It builds `ghcr.io/sanidhya284/poneglyph:<sha>` and pushes it.
2. It runs `ssh poneglyph@3.24.141.155 <sha>`, with its token on stdin.
3. The forced command `/opt/poneglyph/deploy.sh` pulls, checks out the commit, migrates, recreates the api, and polls `/health` for 60 s.
4. If the api isn't healthy, it rolls back to the previous commit and image, and the job goes red.

### One-time server setup (each step approved before it runs)
1. **Make the script's folder root-owned,** with the writable state beside it:
   ```bash
   sudo chown root:poneglyph /opt/poneglyph && sudo chmod 750 /opt/poneglyph
   sudo install -d -o poneglyph -g poneglyph -m 750 /opt/poneglyph/state
   ```
2. **Install the script** from the checked-out repo (root-owned, so `poneglyph` can't change it):
   ```bash
   sudo install -o root -g root -m 0755 /opt/poneglyph/repo/deploy/deploy.sh /opt/poneglyph/deploy.sh
   ```
   After setup, use **Reinstall deploy.sh** below whenever `deploy/deploy.sh` changes. The deploy job doesn't update the script that runs it; it only refuses to deploy when they differ.
3. **The deploy key,** made on the laptop and never shown:
   ```bash
   ssh-keygen -t ed25519 -N "" -C poneglyph-deploy -f ~/.ssh/poneglyph-deploy
   gh secret set DEPLOY_SSH_KEY --repo sanidhya284/poneglyph < ~/.ssh/poneglyph-deploy
   ```
   Then on the server, one line in `/home/poneglyph/.ssh/authorized_keys` (owned by `poneglyph`, mode 600):
   ```
   restrict,command="/opt/poneglyph/deploy.sh" <contents of ~/.ssh/poneglyph-deploy.pub>
   ```
4. **The host key** is pinned in `deploy/known_hosts`. If the server's host key ever changes, re-scan it, compare it with your own `known_hosts`, and commit the new line.

### Reinstall deploy.sh (whenever `deploy/deploy.sh` changes; approved before it runs)
From the laptop, with `SHA` = the commit whose `deploy/deploy.sh` should run (the one the job named, or a PR's head commit, to install it before merging). It fetches that commit into the server's checkout as `poneglyph`, writes the file root-owned 0755 beside the old one, swaps it in with one `mv`, and prints the new hash. `pipefail` stops it before the swap if the commit or file can't be read:
```bash
SHA=<40-character sha>
ssh -i ~/.ssh/chat-prod.pem ubuntu@3.24.141.155 "set -euo pipefail; R=/opt/poneglyph/repo; D=/opt/poneglyph/deploy.sh; sudo -u poneglyph git -C \$R fetch -q origin; sudo -u poneglyph git -C \$R cat-file blob $SHA:deploy/deploy.sh | sudo tee \$D.new >/dev/null; sudo test -s \$D.new; sudo chown root:root \$D.new; sudo chmod 0755 \$D.new; sudo mv -f \$D.new \$D; sudo sha256sum \$D"
git show "$SHA:deploy/deploy.sh" | shasum -a 256    # must equal the hash printed above
```

### Warm the page's examples (after the first front-end deploy, and after any prompt, model or data change)
The examples on https://poneglyph.dox-chat.in/ are answered from the cache (ADR 0040). A new prompt version, model or ingest changes the cache key, so re-run this (approved before it runs; it prints the worst-case neurons first, and examples already cached cost nothing):
```bash
ssh -i ~/.ssh/chat-prod.pem ubuntu@3.24.141.155 "sudo -u poneglyph -H bash -c 'cd /opt/poneglyph/repo && PONEGLYPH_IMAGE=\$(cat /opt/poneglyph/state/current-image) docker compose -f docker-compose.prod.yml -f docker-compose.server.yml --env-file .env.prod run --rm --no-deps api poneglyph warm-examples'"
```
Every line must be `PASS`. A `FAIL` means that example's verdict differs from its spec-checked expectation: remove or replace it in `poneglyph/web/examples.py` and `index.html`, deploy, and warm again. Run it twice: the second run must show every example `cached=True` and PASS.

### Watching and checking a deploy
- **The job log** shows `deploy.sh`'s lines: `deploying <sha>`, `pulled`, `migrations at head`, then `DEPLOYED <sha>`, or `ROLLING BACK` / `ROLLED BACK`.
- **On the server:** `sudo tail -20 /opt/poneglyph/state/deploy.log`, and `sudo cat /opt/poneglyph/state/current-sha`.

### Rolling back by hand
Redeploy an earlier commit with **Actions → CI → Run workflow**, `drill_ref` = that commit's SHA. It builds that commit's image again and runs the same health-gated script.

### The rollback drill (done once; repeat after changing `deploy.sh`)
1. On a branch that is **never merged** (`p23b-drill-broken-health`), cut from the current `main` (so its `deploy/deploy.sh` matches the server's and the drift check passes), make `/health` return 500. Push it.
2. **Actions → CI → Run workflow** on `main`, with `drill_ref` = that branch's commit SHA.
3. **Expect:** the deploy job fails, the log shows `ROLLING BACK` then `ROLLED BACK`, and `https://poneglyph.dox-chat.in/health` returns 200 on the previous SHA (`state/current-sha` unchanged).
4. Delete the drill branch.

