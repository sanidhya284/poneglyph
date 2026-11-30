# Before making the repository public

The secret and privacy scan of 2026-11-30 (every commit on every branch; details in
`docs/devlog.md`). The repository is **private**. Nothing below is done without your explicit OK,
and history is rewritten only with it.

## Scan results
- **Clean:**
  - No `.env`, `.env.prod`, key, `.pem` or local settings file was ever committed.
  - Only `data/raw/manifest.json` is tracked under `data/raw/`.
  - The Cloudflare token and account id and the production database password appear in no
    commit.
  - No GitHub, Anthropic, OpenAI, AWS or Slack credentials appear, beyond the deliberately fake
    test values (a fake GitHub token in `tests/test_deploy_script.py` and a fake
    Anthropic-format key in `tests/llm_helpers.py`).
  - No cassette holds an email or phone number.
  - The screenshots show only the prototypes and Dox's public sign-in page.
  - Your email appears in no file.
- **Fixed in the current tree (this branch):**
  - `.env.example` held your real **local dev** database password (since `31db5ad`,
    2026-11-21); it now holds a placeholder. The dev database listens only on `127.0.0.1:5433`.
  - Two docs showed a local home path; it's removed.
- **Known and public anyway:** the server's IP is in CI, the runbook, the devlog and
  `deploy/known_hosts` (`poneglyph.dox-chat.in` resolves to it).

## Your decisions, before going public
1. **Commit emails: done on 2026-11-30** (your OK). Every author and committer email on `main`
   and `gemini-provider` is now your GitHub noreply address (`git filter-repo --mailmap`); both
   branches were force-pushed; the file trees are byte-identical. A backup bundle of the old
   history is outside the repo, in `../poneglyph-history-backup/` (it still contains the Gmail
   address: keep it private, or delete it once you're sure). This checkout's `user.email` is the
   noreply address; your global git email is unchanged.
   - **Still exposed: GitHub's 34 pull-request refs** (`refs/pull/N/head`, read-only) still reach
     the old commits (146 Gmail entries). Before going public, either ask GitHub Support to purge
     them (their sensitive-data removal process), or recreate the repository from the rewritten
     branches (that loses the PRs and their discussion).
2. **The old dev password in history:** either change your local dev password (simplest; it was
   only ever local), or also strip it from history in the same rewrite.
3. **NFHS notes** (ADR 0047: NFHS isn't used in v1): `docs/datasets/nfhs.md` quotes the
   NFHS-6 PDF, and `docs/datasets/nfhs-permission-request.md` lists contact emails copied from
   it. Keep, trim or remove.
4. **The `gemini-provider` branch** on GitHub: keep or delete before going public.

## After it's public
- Set `SHOW_GITHUB_LINK: "true"` in `docker-compose.prod.yml` (the page then links the repo
  and the decision records) and deploy.
- Add branch protection on `main` requiring the `check` job (refused while private on the free
  plan; devlog P20).
