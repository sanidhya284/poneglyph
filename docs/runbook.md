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

### Changing Dox's Caddy safely (ADR 0035)
Do this when Dox is quiet (check `sudo docker stats --no-stream` and Dox's own traffic first), with a second terminal open on the server.
1. **Find where the Caddyfile comes from:** `sudo docker inspect chat-web-1 --format '{{json .Mounts}}'`.
   - If it's mounted from the host, edit that host file (the steps below).
   - If it's baked into the `dox-web` image, make the change in the Dox repo and deploy through Dox's pipeline, with the same validate, reload and check steps.
2. **Back it up:**
   ```bash
   sudo cp <host-caddyfile> <host-caddyfile>.bak-$(date +%F-%H%M)
   ```
3. **Add the site block, with no `log` directive** (access logging off for this host):
   ```caddyfile
   poneglyph.dox-chat.in {
   	reverse_proxy poneglyph-caddy:80
   }
   ```
   `chat-web` must be on the `edge` network to reach `poneglyph-caddy` (set up in P22/P23). Connect it live with `sudo docker network connect edge chat-web-1` (no restart), and make it permanent in Dox's compose file.
4. **Validate inside the running container** before applying:
   ```bash
   sudo docker exec chat-web-1 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
   ```
5. **Apply with a reload, never a container restart:**
   ```bash
   sudo docker exec chat-web-1 caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
   ```
6. **Roll back in one command** if anything looks wrong:
   ```bash
   sudo cp <host-caddyfile>.bak-<stamp> <host-caddyfile> && sudo docker exec chat-web-1 caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
   ```
7. **Check afterwards:**
   - `curl -s -o /dev/null -w "%{http_code}\n" https://dox-chat.in/` → 200, then log in to Dox in a browser as usual.
   - `curl -s https://poneglyph.dox-chat.in/health` → `{"status":"ok",...}`.
   - **Dox's access logging is off for the Poneglyph host:** after a few requests, `sudo docker logs chat-web-1 --since 10m 2>&1 | grep -c poneglyph.dox-chat.in` → 0.

### Starting the production stack on the Dox server (ADR 0036)
1. **The shared network,** with the subnet the config expects:
   ```bash
   sudo docker network create --subnet 10.89.0.0/24 edge
   ```
2. **Join Dox's Caddy to it at its fixed address,** live, with no restart:
   ```bash
   sudo docker network connect --ip 10.89.0.10 edge chat-web-1
   ```
   Make it permanent in Dox's compose file (an external `edge` network with `ipv4_address: 10.89.0.10` for chat-web), so a Dox redeploy keeps it.
3. **Secrets:** `.env.prod` from `.env.prod.example`, with `PONEGLYPH_ENV=prod`, the Cloudflare token, a new database password, and `chmod 600`. Never committed.
4. **No published port on the server:** an override file removes Caddy's local-only `127.0.0.1:8080` mapping (`ports: !reset []`, Compose 2.24+). Traffic arrives only from Dox's Caddy over `edge`.
5. **Start, migrate, load data:**
   - `make prod-up`;
   - copy `data/raw/` to the server (`scp`), then `make prod-ingest`.
6. **Then the Dox Caddy steps above** (site block, validate, reload, checks).
