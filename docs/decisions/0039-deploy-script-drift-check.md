# 0039. The deploy job refuses to run when the server's deploy.sh differs from the repo's

- Status: Accepted
- Date: 2026-11-27
- Prompt: hardening (after P23b)

## Context
ADR 0038 installs `deploy/deploy.sh` root-owned at `/opt/poneglyph/deploy.sh`, so the deploy key
(user `poneglyph`) can't change the script it is forced to run. The cost is that nothing updates
it: a change to `deploy/deploy.sh` merges, CI goes green, and the server keeps running the old
script with no sign of it. The runbook's "reinstall it whenever it changes" relies on memory.

## Decision
`deploy.sh` logs `deploy.sh sha256 <hex>` (the hash of the installed file) as its first line on
every run, and also accepts the forced command `sha256`, which prints only that line and exits 0.
Before building, the deploy job sends `sha256`, compares the hash with `deploy/deploy.sh` at the
commit it deploys, and fails with "server deploy.sh is out of date: run the 'Reinstall deploy.sh'
command in docs/runbook.md" on a mismatch. Reinstalling stays a manual, approved step.

## Alternatives considered
- **The job installs the script itself:** the deploy key would need write access to the file it
  is forced to run, so a stolen key could replace it with anything. That undoes ADR 0038.
- **Compare after the deploy, from the startup line only:** the old script would already have
  deployed. Checking first leaves the server untouched on a mismatch.
- **A reminder in the PR template or runbook:** it's the same reliance on memory as now.

## Consequences
- Good: a merged change to `deploy.sh` can't silently run on the old script; the job names the fix.
- Good: the forced command still accepts only one SHA or the single word `sha256`; neither runs a shell.
- Bad / accepted cost: every change to `deploy.sh` needs a reinstall over the admin key before
  (or right after) it merges. The first deploy after such a merge is red until it's done.
- Bad / accepted cost: one extra SSH connection per deploy.
- Revisit if: the server moves to a setup where a separate, root-run updater can verify a signed
  script, so reinstalling no longer needs a person.

## Evidence
None yet. The first deploy after this change, with the reinstalled script, is in docs/devlog.md.

## In an interview
The deploy key can't rewrite the script it's forced to run; that's the point. So the script
reports its own hash and the pipeline refuses to deploy when it doesn't match the repo. A
security choice that made updates manual now at least fails loudly instead of silently.
