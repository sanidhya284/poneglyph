"""Command line: `poneglyph ingest register` (P06), `... geographies` (P07), `... plfs` (P08),
`poneglyph llm check` (P11), `poneglyph ingest indicator-aliases` (P14),
`poneglyph ingest approved-synonyms` (P14b), `poneglyph warm-examples` (ADR 0040).

Run with `uv run poneglyph ...`. Database settings come from DATABASE_URL (.env).
"""

from pathlib import Path
from typing import Annotated

import typer

from poneglyph.config import get_settings
from poneglyph.db.session import make_engine, make_sessionmaker
from poneglyph.explain.writer import EXPLAIN_SYSTEM_PROMPT, ExplanationWriter
from poneglyph.extract.injection_samples import INJECTION_SAMPLES
from poneglyph.extract.llm_extractor import build_llm_extractor, worst_case_line
from poneglyph.ingest.approved_synonyms import SynonymLoadError, load_approved_synonyms
from poneglyph.ingest.geographies import GeographyLoadError, load_geographies
from poneglyph.ingest.indicator_aliases import load_indicator_aliases
from poneglyph.ingest.plfs import PlfsIngestError, counts_table, ingest_plfs, registered_sources
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.ingest.provenance import RegisterAction, SourceConflictError, register_manifest
from poneglyph.llm.budget import BudgetExceeded, estimate_max_cost, estimate_max_neurons
from poneglyph.llm.factory import LLMConfigError, build_llm
from poneglyph.llm.pricing import neurons_for
from poneglyph.llm.probe import (
    CLAIM_LENGTH_INPUT,
    MAX_TOKENS,
    PROMPT_VERSION,
    SYNTHETIC_INPUTS,
    SYSTEM_PROMPT,
    ProbeClaim,
)
from poneglyph.llm.provider import LLMError
from poneglyph.llm.record_replay import CassetteMissingError, Mode
from poneglyph.pipeline import Pipeline, run_check
from poneglyph.web.examples import EXAMPLES
from poneglyph.web.warm import warm_examples

# A generous upper bound on the explanation's input (canonical values and labelled evidence).
EXPLAIN_INPUT_CHARS_WORST_CASE = 4_000

app = typer.Typer(help="Poneglyph command-line tools.", no_args_is_help=True)
ingest_app = typer.Typer(help="Load data into the database.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
llm_app = typer.Typer(help="LLM provider tools.", no_args_is_help=True)
extract_app = typer.Typer(help="Claim extraction tools.", no_args_is_help=True)
app.add_typer(extract_app, name="extract")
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


@ingest_app.command("indicator-aliases")
def indicator_aliases() -> None:
    """Seed indicator aliases from the PLFS API labels and definitions (ADR 0027)."""
    engine = make_engine(get_settings())
    try:
        with make_sessionmaker(engine).begin() as session:
            result = load_indicator_aliases(session)
    finally:
        engine.dispose()
    typer.echo(f"indicator aliases: {result.created} created, {result.existing} already present")


@ingest_app.command("approved-synonyms")
def approved_synonyms() -> None:
    """Seed the user-approved indicator and breakdown synonyms (ADR 0028). Run after plfs."""
    engine = make_engine(get_settings())
    try:
        with make_sessionmaker(engine).begin() as session:
            result = load_approved_synonyms(session)
    except SynonymLoadError as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(code=1) from None
    finally:
        engine.dispose()
    typer.echo(f"approved synonyms: {result.created} created, {result.existing} already present")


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
            help="Make ONE live call and save it as a cassette. The worst-case cost (dollars, "
            "and neurons on Cloudflare) is printed before the call. Without it, the input is "
            "replayed from its cassette (no network).",
        ),
    ] = False,
    claim_length: Annotated[
        bool,
        typer.Option(
            "--claim-length",
            help="Use the synthetic claim-length input (to measure a realistic call) instead "
            "of synthetic input 1.",
        ),
    ] = False,
) -> None:
    """Prove the LLM wiring with one synthetic input (poneglyph/llm/probe.py).

    Record and replay use the same single input, so a plain check replays exactly what
    `--record` saved. All three synthetic inputs are covered by the fake-provider tests.
    Eval policy (ADR 0024): every live response is recorded once; everything else replays.
    """
    settings = get_settings()
    mode = Mode.RECORD if record else Mode.REPLAY
    text = CLAIM_LENGTH_INPUT if claim_length else SYNTHETIC_INPUTS[0]
    label = "claim-length input" if claim_length else "input 1"
    try:
        llm = build_llm(settings, purpose="wiring_check", mode=mode)
        if record:
            chars = len(SYSTEM_PROMPT) + len(text)
            worst_usd = estimate_max_cost(llm.name, llm.model, chars, MAX_TOKENS)
            worst_neurons = estimate_max_neurons(llm.name, llm.model, chars, MAX_TOKENS)
            line = (
                f"about to make 1 live call to {llm.name} {llm.model}: worst case ${worst_usd:.6f}"
            )
            if worst_neurons is not None:
                line += f", {worst_neurons:,.0f} neurons"
            typer.echo(line)
        result = llm.structured(SYSTEM_PROMPT, text, ProbeClaim, MAX_TOKENS, PROMPT_VERSION)
        typer.echo(f"{label} ({mode.value}): {result.output.model_dump_json()}")
        line = (
            f"  model {result.model}, tokens in {result.tokens_in}, "
            f"out {result.tokens_out}, cost ${result.cost_usd:.6f}, "
            f"latency {result.latency_ms} ms"
        )
        neurons = neurons_for(llm.name, llm.model, result.tokens_in, result.tokens_out)
        if neurons is not None:
            line += f", neurons {neurons:.1f}"
        typer.echo(line)
    except (LLMConfigError, LLMError, BudgetExceeded, CassetteMissingError) as exc:
        typer.echo(f"failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    if record and llm.budget is not None:
        typer.echo(f"spent today (UTC): ${llm.budget.spent_today():.6f} of ${llm.budget.daily_usd}")
        if neurons is not None:
            used = llm.budget.neurons_today(llm.name)
            typer.echo(f"neurons today (UTC): {used:,.1f} of {llm.budget.daily_neurons:,.0f}")


@extract_app.command("injections")
def extract_injections(
    record: Annotated[
        bool,
        typer.Option(
            "--record",
            help="Live calls on the 5 synthetic injection samples, saved as cassettes. The "
            "worst-case cost is printed first. Without it, they replay (no network).",
        ),
    ] = False,
) -> None:
    """Run the 5 synthetic prompt-injection samples through the LLM extractor (P12)."""
    settings = get_settings()
    texts = list(INJECTION_SAMPLES.values())
    try:
        extractor = build_llm_extractor(
            settings, purpose="injection_check", mode=Mode.RECORD if record else Mode.REPLAY
        )
        if record:
            typer.echo(worst_case_line(settings, texts))
        for name, text in INJECTION_SAMPLES.items():
            claim = extractor.extract(text)
            typer.echo(f"{name}: {claim.model_dump_json()}")
    except (LLMConfigError, LLMError, BudgetExceeded, CassetteMissingError) as exc:
        typer.echo(f"failed: {exc}", err=True)
        raise typer.Exit(code=1) from None


@app.command("check")
def check(
    claim_text: Annotated[str, typer.Argument(help="The claim to check (never stored).")],
    record: Annotated[
        bool,
        typer.Option(
            "--record",
            help="Live calls saved as cassettes (worst case printed first). Default: replay.",
        ),
    ] = False,
) -> None:
    """Run one claim through the /check pipeline and print the response JSON (P17)."""
    settings = get_settings()
    mode = Mode.RECORD if record else Mode(settings.llm_mode)
    if record:
        typer.echo(worst_case_line(settings, [claim_text]))
        explain_neurons = estimate_max_neurons(
            settings.llm_provider,
            settings.llm_model,
            len(EXPLAIN_SYSTEM_PROMPT) + EXPLAIN_INPUT_CHARS_WORST_CASE,
            settings.explain_max_tokens,
        )
        line = f"plus at most one explanation call (max_tokens {settings.explain_max_tokens})"
        if explain_neurons is not None:
            line += f": up to {explain_neurons:,.0f} neurons"
        typer.echo(line)
    engine = make_engine(settings)
    pipeline = Pipeline(
        extractor=build_llm_extractor(settings, purpose="check", mode=mode),
        writer=ExplanationWriter(
            build_llm(settings, purpose="check_explain", mode=mode), settings.explain_max_tokens
        ),
        settings=settings,
        provider=settings.llm_provider,
        model=settings.llm_model,
    )
    try:
        with make_sessionmaker(engine).begin() as session:
            response = run_check(session, claim_text, pipeline)
    except (LLMConfigError, LLMError, BudgetExceeded, CassetteMissingError) as exc:
        typer.echo(f"failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    finally:
        engine.dispose()
    typer.echo(response.model_dump_json(indent=2))


@app.command("warm-examples")
def warm_examples_command() -> None:
    """Run the page's examples through the /check pipeline (cached afterwards) and check each
    verdict. Uses LLM_MODE from the environment (live on the server). Exit 1 on any FAIL."""
    settings = get_settings()
    mode = Mode(settings.llm_mode)
    engine = make_engine(settings)
    pipeline = Pipeline(
        extractor=build_llm_extractor(settings, purpose="check", mode=mode),
        writer=ExplanationWriter(
            build_llm(settings, purpose="check_explain", mode=mode), settings.explain_max_tokens
        ),
        settings=settings,
        provider=settings.llm_provider,
        model=settings.llm_model,
    )
    try:
        results = warm_examples(make_sessionmaker(engine), pipeline, EXAMPLES, typer.echo)
    except (LLMConfigError, LLMError, BudgetExceeded, CassetteMissingError) as exc:
        typer.echo(f"failed: {exc}", err=True)
        raise typer.Exit(code=1) from None
    finally:
        engine.dispose()
    if not all(result.passed for result in results):
        raise typer.Exit(code=1)
