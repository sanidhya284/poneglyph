# 0035. Host Poneglyph on the Dox instance, at poneglyph.dox-chat.in

- Status: Proposed
- Date: 2026-11-26
- Prompt: hosting decision before P22

## Context
- **ADR 0008** chose one small EC2 instance with Docker Compose, and left the hostname and region open.
- **The AWS account** already runs one instance, Dox. Facts read on 2026-11-26 from the console, the server and the AWS Price List (numbers only; no account ID or address in the repo):
  - **Billing** (AWS Settings):
    - month-to-date $14.34; month-end forecast $18.62;
    - available credits $180.00 (estimated remaining $165.94); 5 active credits, all expiring 7 Oct 2027.
    - The project has a **$35.00 monthly spend limit on gross charges before credits**: "When you reach your $35.00 spend limit, this project will pause until you reactivate it." Dox and Poneglyph would share that one project.
  - **Free plan:** the console shows no end date. The AWS Free Tier credit started 7 Oct 2026, which fits the free plan's 6-month end on **7 Apr 2027** (ADR 0023). After that the account closes unless it moves to a paid plan.
  - **Dox server:**
    - `chat-prod` in ap-southeast-2: a t3.small (2 vCPU, 2 GiB) with one 20 GiB gp3 volume (3,000 IOPS). `df -h /` shows 19G, 6.5G used and 12G free. One Elastic IP.
    - `chat-web` is Caddy: it holds 80/443 tcp, 443/udp (HTTP/3) and its admin port 2019. The other containers are chat-app ×2, chat-db (postgres 16.4) and chat-redis.
  - **Memory on the Dox server** (`free -m`): 1,905 total, 1,060 used, 845 available; swap 260 of 2,047 used.
    - Dox's containers use about 511 MiB: chat-app 237.6/512, chat-app2 217.2/512, chat-db 29.3/320, chat-web 24.2/64, chat-redis 3.1/96.
    - Their limits add up to 1,504 MiB.
  - **Poneglyph's memory, measured locally:**
    - the api without `--reload` peaks at 143 MB RSS after a `/check` (the dev worker after a live call: 152 MB);
    - Postgres is about 120 MiB.
  - **Prices:**
    - AWS Price List, AmazonEC2 ap-southeast-2 `index.csv` (Version 20261124231417, published 2026-11-24T23:14:17Z):
      - t3.small $0.0264/h (SKU ZJF5Q3KWKS8VD3X2);
      - t3.medium $0.0528/h (SKU 5ZTHF34UHKZZBAYK);
      - gp3 $0.096/GB-month (SKU QR74UAP3E9WUYT9B).
    - AmazonVPC ap-southeast-2 `index.json` (Version 20261125055256): in-use public IPv4 $0.005/h (SKU JZP2PURP9VVQ96GH).
    - Monthly (730 h): t3.small $19.27, t3.medium $38.54, 20 GB gp3 $1.92, IPv4 $3.65. **Dox today is about $24.84/month gross.**

## Decision
- **Run Poneglyph on the Dox instance, as option (b).** It gets its own containers and limits: api 256 MiB, Postgres 256 MiB, Caddy 64 MiB, 576 MiB in all.
- **Hostname:** `poneglyph.dox-chat.in`, a subdomain of a domain I own. This closes ADR 0008's open hostname question; the region stays ap-southeast-2, where Dox runs.
- **TLS and routing:**
  - Dox's Caddy (`chat-web`) terminates TLS for the new hostname and forwards it to Poneglyph's own Caddy over a shared Docker network.
  - The DNS record is a CNAME to `dox-chat.in` (`docs/runbook.md`).
  - The Poneglyph-side layout is in ADR 0036 (P22).
- **Memory overcommit is accepted.**
  - The limits add up to more than the RAM: Dox 1,504 MiB + Poneglyph 576 MiB = 2,080 MiB, against 1,905 MB.
  - Actual container use is about 811 MB (Dox about 511 MiB + Poneglyph about 300 MB).
  - Limits cap each container's worst case; they are not reservations. The 2 GiB of swap absorbs short peaks.
- **Changes on the Dox side** (one network join, one Caddyfile site block) follow the safety steps in `docs/runbook.md`: backup, `caddy validate`, `caddy reload` (never a restart), one-command rollback, checks afterwards, done when Dox is quiet.

### Options (credits about $161.66 on 1 Dec 2026, after November's forecast)

| Option | Gross per month | Under the $35 limit? | Credits run out | 7 Apr 2027 cliff |
|---|---|---|---|---|
| (a) second t3.small + 20 GB + IPv4 | $49.68 | no: the project pauses | ~8 Mar 2027 | not reached |
| **(b) share Dox's t3.small** (disk is enough) | **$24.84 (+$0)** | **yes** | ~mid-Jun 2027 | **binds first; ~$105 used by then** |
| (c) upsize Dox to t3.medium | $44.11 | no | ~20 Mar 2027 | missed by ~2½ weeks |

## Alternatives considered
- **(a) A second t3.small:** isolation between the two products, but it doubles the bill past the spend limit, which pauses **both** projects. Credits would run out before 7 Apr.
- **(c) Upsize Dox to t3.medium:** plenty of memory, but over the spend limit, and credits run out before 7 Apr.
- **A separate Poneglyph hostname or domain:** a new domain costs money and a second certificate setup. A subdomain of `dox-chat.in` reuses the DNS and the Caddy that issues certificates.

## Consequences
- **Good:**
  - Poneglyph adds $0 a month, stays under the spend limit, and leaves about $57 of credit unused at 7 Apr 2027.
  - TLS and certificates are already handled by Dox's Caddy.
- **Bad / accepted cost:**
  - One box for two products: noisy neighbours and a shared failure domain.
  - Memory is overcommitted on paper (above), and swap is already in use.
  - Changes to Dox's Caddy and network can break Dox, hence the runbook's safety steps.
- **The 7 Apr 2027 cliff applies to both projects.** When the free plan ends, Dox and Poneglyph both stop unless the account moves to a paid plan. Decide by early March 2027: upgrade, move both, or let both stop.
- **Revisit if:**
  - available memory on the Dox server (`free -m`) drops below 300 MB, or swap use grows past 1 GiB (check after P23 and monthly);
  - the month-to-date spend nears the $35 limit;
  - Dox's traffic grows.
- **When this ADR is accepted,** ADR 0008's status becomes "Superseded by 0035".

## Evidence
None yet in `eval/reports/`; the figures above are console, server and price-list readings from 2026-11-26.

## In an interview
I priced three options from AWS's own price list against real billing data, and found the deciding constraint wasn't the instance price. It was a $35 spend limit that would pause both of my projects. So I measured actual memory on the running server and put the new app on the existing box with hard per-container limits, accepting an overcommit on paper because real use was well under the RAM.
