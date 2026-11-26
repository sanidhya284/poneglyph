# 0037. Automated deploy: GHCR images by git SHA, a forced-command deploy key, health-gated rollback

- Status: Accepted
- Date: 2026-11-26
- Prompt: P23b

## Context
- **Where it runs:** P23a deployed Poneglyph to the Dox server by hand (ADR 0035, 0036). Every later change should reach `poneglyph.dox-chat.in` without anyone logging in, and a broken change must not stay live.
- **The server is shared** with Dox and has 2 GiB, so it builds nothing (ADR 0036).
- **Secrets so far:** the deploy needs a registry credential and an SSH key, and neither should be able to do more than deploy.

## Decision
- **Trigger:** every push to `main` whose CI `check` job passes deploys that exact commit (`deploy` job, `needs: check`, in `.github/workflows/ci.yml`).
  - A `workflow_dispatch` input `drill_ref` deploys a named commit, only for the rollback drill, and only from main's workflow.
  - One deploy at a time, and a running deploy is never cancelled.
- **The image:** built in Actions from the `prod` stage and pushed to `ghcr.io/sanidhya284/poneglyph:<40-char git SHA>`. The tag is the commit, so a rollback is "the previous SHA".
- **The SSH key:** a new ed25519 key used for nothing else. Its private half is only the `DEPLOY_SSH_KEY` secret. Its public half is the only line in `poneglyph`'s `authorized_keys`:
  ```
  restrict,command="/opt/poneglyph/deploy.sh" ssh-ed25519 AAAA... poneglyph-deploy
  ```
  - `restrict` turns off the terminal (pty) and port, agent and X11 forwarding.
  - `command=` means sshd runs only `deploy.sh`, whatever the client asks for. The request arrives as `SSH_ORIGINAL_COMMAND`.
  - The server has `PermitUserEnvironment no`, so the client can't set variables either.
- **The host key is pinned** in `deploy/known_hosts`, checked against the operator's own `known_hosts` on 2026-11-26, and the job uses `StrictHostKeyChecking=yes`.
- **Registry access without a stored credential:** the job sends its own short-lived `GITHUB_TOKEN` on stdin. `deploy.sh` logs in with a throwaway `DOCKER_CONFIG`, pulls, logs out and deletes it. Nothing registry-related stays on the server, and the token expires when the job ends.
- **`deploy.sh`** is installed root-owned (0755) at `/opt/poneglyph/deploy.sh`. `/opt/poneglyph` becomes `root:poneglyph` 750, so the `poneglyph` user can't replace or rename the script. Its writable state is `repo/` and `state/`. The script:
  1. accepts exactly one 40-character lowercase hex SHA, and refuses anything else (exit 2, before any call);
  2. pulls the image;
  3. `git fetch`es, then checks out that commit (so the compose files match the image);
  4. runs `migrate` with the new image;
  5. recreates only the api (`up -d --no-deps api` with `PONEGLYPH_IMAGE`);
  6. polls `/health` inside the container for 60 s.
  - **On failure:** it checks out the previous commit, recreates the api on the previous image, and exits 1, so the workflow fails.
  - **On success:** it records the SHA and image in `state/` and keeps the 3 newest tags, never removing the current or the previous one.
- **Rollback across migrations is safe** because migrations are additive only (CLAUDE.md rule 7).
- **Out of scope for the automated deploy:** Caddy and Postgres containers. A Caddyfile change still needs the manual recreate in the runbook.
- **Docker-group membership is root-equivalent, and accepted here.** The `poneglyph` user is in the `docker` group, and anyone who can talk to the Docker socket can start a privileged container and become root on the host. It's accepted because nothing can reach that power through this path except `deploy.sh`:
  - **Forced command:** the deploy key can only run `deploy.sh`, so it can't get a shell, a pty, forwarding or environment variables.
  - **Validated input:** the only input is one validated SHA, never placed in a shell string, path or SQL.
  - **Root-owned script:** `deploy.sh` and the folder it lives in are root-owned, so the `poneglyph` user can't change what the forced command runs.
  - **No password:** the account is locked and has no other key, so there's no interactive login.

  Leaking `DEPLOY_SSH_KEY` would let someone redeploy any image already pushed to the registry, which only the repo's own CI can do. It would not give them a shell.

## Alternatives considered
- **Building on the server** (`git pull && docker build`): it uses the shared box's CPU and memory and needs build tools there (ADR 0036 rejected it).
- **A long-lived registry token on the server** (a personal access token in `~/.docker/config.json`): a stored secret that outlives the job. The job's own token over stdin expires with the job.
- **Deploying as `ubuntu`** (with sudo) or an unrestricted key: a leaked key would be a root shell.
- **A rootless Docker or socket proxy** for the deploy user: more moving parts on a box shared with Dox. Revisit if the server ever hosts untrusted workloads.
- **Polling the container's own healthcheck** (`docker inspect`): it takes up to interval × retries (60 s+) to say "unhealthy". Probing `/health` directly answers within the 60 s window.
- **Tags `main`/`latest`** instead of SHAs: a rollback target would be ambiguous.

## Consequences
- **Good:**
  - A merge to main is live within minutes.
  - A broken `/health` rolls itself back and turns the workflow red. The drill proves it (devlog P23b).
  - No secret stays on the server beyond the read-only repo deploy key (P23a).
- **Bad / accepted cost:**
  - The `docker` group is root-equivalent, accepted under the conditions above.
  - Migrations run before the switch, so a migration must suit both the old and the new code (already the rule).
  - Docs-only pushes to main also redeploy (the same image contents, a brief api restart).
  - Each deploy restarts the api: a few seconds of 502 from Poneglyph's Caddy (one process, ADR 0034).
- **Revisit if:** more than one api process is needed, deploys become frequent enough that restarts matter, or the server hosts something untrusted.

## Evidence
None yet in `eval/reports/`. The rollback drill and the first deploy are in the devlog's P23b entry.

## In an interview
Deploys go by git SHA: CI builds the image once and pushes it to GHCR, then SSHes in with a key whose only power is running a root-owned script with one validated SHA. The script pulls with the job's short-lived token, migrates, swaps the api, and rolls back to the previous SHA if /health doesn't answer within 60 seconds. I drilled that with a deliberately broken commit. The deploy user is in the docker group, which is root-equivalent; I accepted that because the forced command is the only way in.
