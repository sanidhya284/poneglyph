# 0015. Synchronous SQLAlchemy and plain `def` endpoints

- Status: Accepted
- Date: 2026-11-21
- Prompt: P02

## Context
P02 adds the first database access (`GET /health` runs `SELECT 1`). SQLAlchemy 2 and psycopg 3 support both synchronous and asyncio APIs, and FastAPI accepts both `def` and `async def` endpoints. Traffic is expected to be small (a public demo with rate limits). I'm new to Python, and async code adds rules that are easy to get wrong (an `async def` endpoint that calls blocking code stalls the whole event loop).

## Decision
Use the synchronous SQLAlchemy `Engine`/`Session` with psycopg 3, and write endpoints as plain `def`. FastAPI runs those in a worker thread pool, so blocking calls don't block the event loop.

## Alternatives considered
- **Async SQLAlchemy (`AsyncEngine`) with psycopg 3 async or asyncpg**: scales to more concurrent I/O-bound requests per process, but every DB call becomes `await`, sessions must not be shared across tasks, lazy loading raises errors, and tests need an async runner. More to learn and get wrong for a benefit we don't need at this traffic level.
- **Mixed (async endpoints, sync DB via `run_in_threadpool`)**: two models in one codebase; harder to read than either pure option.

## Consequences
- Good: plain, explicit code; ordinary pytest tests; same SQLAlchemy style as the docs' main examples.
- Bad / accepted cost: each in-flight request holds one worker thread for its whole duration, including time spent waiting on the database and, from later steps, on hosted LLM calls (which can take seconds).
- Revisit if: concurrent in-flight requests could exhaust the thread pool. FastAPI runs `def` endpoints via Starlette's `run_in_threadpool`, which uses `anyio.to_thread.run_sync`; AnyIO's default worker thread limiter is 40 (AnyIO docs, "Working with threads": https://anyio.readthedocs.io/en/stable/threads.html). Once sync endpoints make hosted LLM calls, slow LLM responses could pin all 40 threads and queue every other request, including `/health`. First options then: raise the limiter, cap concurrent LLM calls, or move the LLM call path to async.

## Evidence
None yet.

## In an interview
Sync SQLAlchemy keeps the code simple and correct while I'm learning Python, and FastAPI's thread pool means blocking calls don't stall the server. The cost is one thread per in-flight request, and the default pool is 40 threads, so the trigger to revisit is slow hosted LLM calls holding threads, not the database.
