"""Command line: `poneglyph ingest register` (P06), `... geographies` (P07), `... plfs` (P08),
`poneglyph llm check` (P11).

Run with `uv run poneglyph ...`. Database settings come from DATABASE_URL (.env).
"""

from pathlib import Path
from typing import Annotated

import typer

from poneglyph.config import get_settings
from poneglyph.db.session import make_engine, make_sessionmaker
from poneglyph.ingest.geographies import GeographyLoadError, load_geographies
from poneglyph.ingest.plfs import PlfsIngestError, counts_table, ingest_plfs, registered_sources
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.ingest.provenance import RegisterAction, SourceConflictError, register_manifest
from poneglyph.llm.budget import BudgetExceeded
from poneglyph.llm.factory import LLMConfigError, build_llm
from poneglyph.llm.probe import (
    MAX_TOKENS,
    PROMPT_VERSION,
    SYNTHETIC_INPUTS,
    SYSTEM_PROMPT,
    ProbeClaim,
)
from poneglyph.llm.provider import LLMError
from poneglyph.llm.record_replay import CassetteMissingError, Mode

app = typer.Typer(help="Poneglyph command-line tools.", no_args_is_help=True)
ingest_app = typer.Typer(help="Load data into the database.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
llm_app = typer.Typer(help="LLM provider tools.", no_args_is_help=True)
app.add_typer(llm_app, name="llm")

DEFAULT_MANIFEST = Path("data/raw/manifest.json")


@ingest_app.command("register")
def register(
    manifest: Annotated[Path, typer.Option(help="Path to data/raw/manifest.json.")] = (
        DEFAULT_MANIFEST
    ),
    repo_root: Annotated[
        Path, typer.Option(help="Folder the manifest paths are relative to.")
    ] = Path("."),
) -> None:
    """Register every manifest file in `sources` (SHA-256 recomputed). All or nothing."""
    engine = make_engine(get_settings())
    session_factory = make_sessionmaker(engine)
    try:
        with session_factory.begin() as session:
            outcomes = register_manifest(session, manifest, repo_root)
            for outcome in outcomes:
                typer.echo(
                    f"{outcome.action.value:<8} source {outcome.source_id:>4}  {outcome.path}"
                )
    except SourceConflictError as exc:
        typer.echo(f"refused: {exc}", err=True)
        typer.echo("nothing was registered (rolled back)", err=True)
        raise typer.Exit(code=1) from None
    finally:
        engine.dispose()
    created = sum(1 for o in outcomes if o.action is RegisterAction.CREATED)
    typer.echo(f"{len(outcomes)} file(s): {created} created, {len(outcomes) - created} reused")


@ingest_app.command("geographies")
def geographies(
    repo_root: Annotated[Path, typer.Option(help="Folder data/raw is in.")] = Path("."),
) -> None:
    """Load India and every State/UT in the PLFS API files, with levels and aliases."""
    engine = make_engine(get_settings())
    session_factory = make_sessionmaker(engine)
    try:
        with session_factory.begin() as session:
            result = load_geographies(session, PlfsApiFiles.raw(repo_root))
    except GeographyLoadError as exc:
        typer.echo(f"refused: {exc}", err=True)
        typer.echo("nothing was loaded (rolled back)", err=True)
        raise typer.Exit(code=1) from None
    finally:
        engine.dispose()
    typer.echo(
        f"geographies: {result.geographies_created} created, {result.geographies_existing} "
        f"already present; aliases: {result.aliases_created} created, "
        f"{result.aliases_existing} already present"
    )


@ingest_app.command("plfs")
def plfs(
    repo_root: Annotated[Path, typer.Option(help="Folder data/raw is in.")] = Path("."),
    folder: Annotated[
        Path | None,
        typer.Option(
            help="Folder with the PLFS API files of one release (default data/raw/plfs). "
            "A newer release goes in its own folder, registered in the manifest first."
        ),
    ] = None,
) -> None:
    """Ingest the PLFS LFPR/WPR/UR API files into series + observations (P08, P10)."""
    engine = make_engine(get_settings())
    session_factory = make_sessionmaker(engine)
    files = PlfsApiFiles.in_folder(folder) if folder else PlfsApiFiles.raw(repo_root)
    try:
        with session_factory.begin() as session:
            report = ingest_plfs(session, files, registered_sources(session, files, repo_root))
    except PlfsIngestError as exc:
        typer.echo(f"refused: {exc}", err=True)
        typer.echo("nothing was ingested (rolled back)", err=True)
        raise typer.Exit(code=1) from None
    finally:
        engine.dispose()
    typer.echo(counts_table(report))
    for line in report.problems[:20]:
        typer.echo(f"unparseable: {line}", err=True)


@llm_app.command("check")
def llm_check(
    record: Annotated[
        bool,
        typer.Option(
            "--record",
            help="Make ONE live call (billed on hosted providers) on synthetic input 1 and "
            "save it as a cassette. Without it, that input is replayed from its cassette "
            "(no network).",
        ),
    ] = False,
) -> None:
    """Prove the LLM wiring with synthetic input 1 (poneglyph/llm/probe.py).

    Record and replay use the same single input, so a plain check replays exactly what
    `--record` saved. All three synthetic inputs are covered by the fake-provider tests.
    """
    settings = get_settings()
    mode = Mode.RECORD if record else Mode.REPLAY
    inputs = SYNTHETIC_INPUTS[:1]
    try:
        llm = build_llm(settings, purpose="wiring_check", mode=mode)
        for number, text in enumerate(inputs, start=1):
            result = llm.structured(SYSTEM_PROMPT, text, ProbeClaim, MAX_TOKENS, PROMPT_VERSION)
            typer.echo(f"input {number} ({mode.value}): {result.output.model_dump_json()}")
            typer.echo(
                f"  model {result.model}, tokens in {result.tokens_in}, "
                f"out {result.tokens_out}, cost ${result.cost_usd:.6f}, "
                f"latency {result.latency_ms} ms"
            )
    except (LLMConfigError, LLMError, BudgetExceeded, CassetteMissingError) as exc:
        typer.echo(f"failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    if record and llm.budget is not None:
        typer.echo(f"spent today (UTC): ${llm.budget.spent_today():.6f} of ${llm.budget.daily_usd}")
