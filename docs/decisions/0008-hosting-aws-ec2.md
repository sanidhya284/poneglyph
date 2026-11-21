# 0008. Host on a single AWS EC2 instance with Docker Compose, same pattern as Dox

- Status: Accepted (hostname and region still open)
- Date: 2026-11-21
- Prompt: pre-build design (implemented P22-P23, P29-P30)

## Context
I already run Dox on AWS EC2 with GitHub Actions deploying over SSH, a health check and rollback. The workload is small: one API, one database, low traffic.

## Decision
One small EC2 instance (t3.small class) with an Elastic IP, running Docker Compose (api, worker, db, caddy). Deploys go from GitHub Actions over SSH with a health check and automatic rollback. Nightly pg_dump to S3. Secrets live in env only. AWS budget alert plus an LLM spending cap.

## Alternatives considered
- **Managed PaaS (Render, Railway, Vercel)**: less to operate, but a second platform to learn and less control. I decided against them.
- **RDS for Postgres**: managed backups, but costs more and pgvector support depends on the engine version.
- **ECS/Kubernetes**: unnecessary at one instance.

## Consequences
- Good: reuses a deploy pipeline I already understand and can explain end to end.
- Bad: one box means a single point of failure. I own patching, backups and disk.
- Revisit if: memory on a 2 GB instance is insufficient (measure after P23).

## Open
Hostname (subdomain of dox-chat.in or a separate domain); AWS region; AWS plan/credits check.

## In an interview
Single-box Compose fits the traffic, and I reused a deploy-with-rollback pipeline I'd already tested. The risks that come with one box are handled with nightly backups that I've restore-tested and a rehearsed rollback.
