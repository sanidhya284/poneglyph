# ruff: noqa: E501  (long lines are HTML fragments, kept whole so they read as HTML)
"""Builds the three design-direction prototypes (a, b, c) from shared fragments.

Run: uv run python docs/design/prototypes/build.py. Text that must not change between
directions (notices, attribution, trust points, scope, stack) lives here once; each direction
only arranges it. Dynamic content (notices, examples, the result, the eval summary) is filled
in by render.js from sample.json.
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent

DIAGRAM = """<figure class="diagram">
<svg viewBox="0 0 300 372" role="img" aria-labelledby="dg-t dg-d" focusable="false">
<title id="dg-t">The checking pipeline</title>
<desc id="dg-d">Your claim; 1 extract, a language model reads it into fixed fields; 2 match, to stored PLFS 2025 series; 3 decide, plain Python compares the numbers and picks the verdict; 4 explain, a language model writes the explanation and every number is checked against the evidence; 5 cite, the table, page and source. Language-model steps have dashed borders; the deciding step has an accent border.</desc>
<g><rect class="d-box" x="1" y="1" width="298" height="48"/><text class="d-title" x="12" y="21">your claim</text><text class="d-sub" x="12" y="38">one sentence, up to 500 characters</text></g>
<line class="d-line" x1="150" y1="49" x2="150" y2="65"/>
<g><rect class="d-box d-llm" x="1" y="65" width="298" height="48"/><text class="d-title" x="12" y="85">1 extract  (language model)</text><text class="d-sub" x="12" y="102">reads it into fixed, validated fields</text></g>
<line class="d-line" x1="150" y1="113" x2="150" y2="129"/>
<g><rect class="d-box" x="1" y="129" width="298" height="48"/><text class="d-title" x="12" y="149">2 match</text><text class="d-sub" x="12" y="166">fields to stored PLFS 2025 series</text></g>
<line class="d-line" x1="150" y1="177" x2="150" y2="193"/>
<g><rect class="d-box d-core" x="1" y="193" width="298" height="48"/><text class="d-title" x="12" y="213">3 decide  (plain Python)</text><text class="d-sub" x="12" y="230">compares the numbers, picks the verdict</text></g>
<line class="d-line" x1="150" y1="241" x2="150" y2="257"/>
<g><rect class="d-box d-llm" x="1" y="257" width="298" height="48"/><text class="d-title" x="12" y="277">4 explain  (language model)</text><text class="d-sub" x="12" y="294">every number checked against the rows</text></g>
<line class="d-line" x1="150" y1="305" x2="150" y2="321"/>
<g><rect class="d-box" x="1" y="321" width="298" height="48"/><text class="d-title" x="12" y="341">5 cite</text><text class="d-sub" x="12" y="358">table, page and the official source</text></g>
</svg>
</figure>"""

TRUST = """<ol class="trust">
<li><strong>The language model never decides the verdict.</strong> It only turns the sentence into fixed fields and writes the explanation. The verdict comes from plain, fully unit-tested Python comparing the claimed number with the official one.</li>
<li><strong>Every number in an explanation must appear in the evidence.</strong> If the model writes a number that isn't in the cited rows, its text is discarded and a fixed template is used instead.</li>
<li><strong>"Not verifiable" never means "false".</strong> It means the stored official sources can't settle the claim, and Poneglyph says so instead of guessing.</li>
</ol>"""

SCOPE = """<p>PLFS 2025 unemployment rate, labour force participation rate and worker population ratio, by state/UT, sex, rural/urban, age group and activity measure (usual status or current weekly status).</p>
<p class="dim">Anything else (GDP, prices, health and so on) comes back as "not verifiable": there is no stored source to check it against yet.</p>"""

STACK = "Python 3.12 · FastAPI · PostgreSQL 16 + pgvector · SQLAlchemy 2 + Alembic · Pydantic v2 · Cloudflare Workers AI (Llama 3.3 70B) · Docker Compose + Caddy · GitHub Actions · plain HTML, CSS and JavaScript, no framework, no tracking"

CREDIT = """Data: Periodic Labour Force Survey (PLFS) 2025, National Statistics Office, Ministry of Statistics and Programme Implementation (MoSPI), Government of India. Used under <a href="https://www.mospi.gov.in/CopyrightPolicy" rel="noopener noreferrer">MoSPI's reuse terms</a> with attribution. Figures are re-presented by Poneglyph and are not official MoSPI statistics."""

VERDICT_KEY = """<dl class="key">
<dt><span class="verdict v-supported">Supported</span></dt><dd>the official figure matches</dd>
<dt><span class="verdict v-contradicted">Contradicted</span></dt><dd>the official figure is different</dd>
<dt><span class="verdict v-misleading">Misleading without context</span></dt><dd>the number is real but describes a different group</dd>
<dt><span class="verdict v-neutral">Not verifiable</span></dt><dd>the stored sources can't settle it (never the same as "false")</dd>
</dl>"""

FORM = """<form class="check-form">
<label class="label" for="claim">A claim about India's jobs numbers</label>
<textarea id="claim" class="input" rows="4" maxlength="500" aria-describedby="counter notice-personal"></textarea>
<div class="form-row"><p id="counter" class="dim num" aria-live="polite"><span data-fill="counter"></span> characters</p><button type="button" class="cmd cmd-primary">Check</button></div>
<p id="notice-personal" class="notice" data-fill="notice-personal"></p>
</form>"""

EXAMPLES = """<div class="examples"><p class="label">Or run an example (one click):</p><ul class="example-list" data-fill="examples"></ul></div>"""

FOOTER = f"""<footer class="footer"><div class="wrap">
<p>Built by Sanidhya<span> · <a data-fill="contact" href="#" hidden rel="noopener noreferrer">Contact (LinkedIn)</a></span></p>
<p class="credit dim">{CREDIT}</p>
</div></footer>"""


def page(direction: str, title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Poneglyph: check claims about India's jobs numbers against official statistics</title>
<meta name="description" content="Prototype, direction {direction}: {title}.">
<meta name="color-scheme" content="dark light">
<link rel="stylesheet" href="tokens.css">
<link rel="stylesheet" href="{direction}.css">
<script src="render.js" defer></script>
</head>
<body>
<a class="skip" href="#try">Skip to the claim checker</a>
{body}
{FOOTER}
</body>
</html>
"""


# --- (a) institutional / statistics bulletin: sober, numbered sections, table-forward -------
A = f"""<header class="masthead"><div class="wrap">
<p class="series">Poneglyph · Claim check against official statistics · Source: PLFS 2025 (MoSPI)</p>
<h1>Checking claims about India's jobs numbers against the Periodic Labour Force Survey 2025</h1>
<p class="lede">Paste a sentence about unemployment, labour force participation or employment. Poneglyph finds the matching official figure, decides whether the claim holds, and cites the table and page.</p>
<p class="notice notice-strong" data-fill="notice-independence"></p>
</div></header>
<main class="wrap">
<section id="try" class="sec" aria-labelledby="s1"><h2 id="s1"><span class="secno">1</span> Check a claim</h2>
{FORM}
{EXAMPLES}
<div class="scope"><h3>Coverage</h3>{SCOPE}</div>
</section>
<section class="sec" aria-labelledby="s2"><h2 id="s2"><span class="secno">2</span> Finding</h2>
<table class="finding">
<tr><th scope="row">Claim</th><td data-fill="claim-text"></td></tr>
<tr><th scope="row">Verdict</th><td data-fill="verdict"></td></tr>
<tr><th scope="row">Explanation</th><td data-fill="explanation"></td></tr>
<tr><th scope="row">Basis</th><td data-fill="definition"></td></tr>
</table>
<p class="dim" data-fill="unit-note" hidden></p>
<h3>Official figures cited</h3>
<div data-fill="citations" data-format="table"></div>
<details class="understood"><summary>How the claim was read</summary><div data-fill="understood"></div></details>
</section>
<section class="sec" aria-labelledby="s3"><h2 id="s3"><span class="secno">3</span> Method</h2>
<div class="method">{DIAGRAM}{TRUST}</div>
<h3>Verdicts</h3>{VERDICT_KEY}
</section>
<section class="sec" aria-labelledby="s4"><h2 id="s4"><span class="secno">4</span> Evaluation</h2><div data-fill="results"></div></section>
<section class="sec" aria-labelledby="s5"><h2 id="s5"><span class="secno">5</span> Built with</h2><p class="dim">{STACK}</p></section>
</main>"""

# --- (b) analyst console: dense, data-first, panels like Dox's window ------------------------
B = f"""<header class="bar"><span class="brand">poneglyph</span><span class="dim">claim check · PLFS 2025 · MoSPI</span></header>
<div class="intro"><h1>Check a claim about India's jobs numbers against PLFS 2025.</h1>
<p class="notice notice-strong" data-fill="notice-independence"></p></div>
<main class="console">
<section id="try" class="panel input-panel" aria-labelledby="p-in"><h2 id="p-in" class="panel-bar">input</h2><div class="panel-body">
{FORM}
{EXAMPLES}
<div class="scope"><h3 class="label">coverage</h3>{SCOPE}</div>
</div></section>
<section class="panel result-panel" aria-labelledby="p-out"><h2 id="p-out" class="panel-bar">result <span class="dim" data-fill="cached"></span></h2><div class="panel-body">
<dl class="kv">
<dt>claim</dt><dd data-fill="claim-text"></dd>
<dt>verdict</dt><dd data-fill="verdict"></dd>
<dt>rule</dt><dd data-fill="rule"></dd>
<dt>basis</dt><dd data-fill="definition"></dd>
<dt>explanation</dt><dd data-fill="explanation"></dd>
</dl>
<p class="dim" data-fill="unit-note" hidden></p>
<h3 class="label">evidence</h3>
<div data-fill="citations" data-format="table"></div>
<h3 class="label">read as</h3>
<div data-fill="understood"></div>
</div></section>
</main>
<div class="lower">
<section class="panel" aria-labelledby="p-how"><h2 id="p-how" class="panel-bar">how it works</h2><div class="panel-body method">{DIAGRAM}{TRUST}</div></section>
<section class="panel" aria-labelledby="p-eval"><h2 id="p-eval" class="panel-bar">evaluation</h2><div class="panel-body"><div data-fill="results"></div>
<h3 class="label">verdicts</h3>{VERDICT_KEY}
<h3 class="label">built with</h3><p class="dim">{STACK}</p></div></section>
</div>"""

# --- (c) clean fact-check card: calm single column, verdict first ----------------------------
C = f"""<header class="hero"><div class="wrap">
<p class="brand">Poneglyph</p>
<h1>Is that number right? Check claims about India's jobs numbers against the official statistics.</h1>
<p class="lede dim">Unemployment, labour force participation and employment, from the Periodic Labour Force Survey 2025.</p>
<p class="notice notice-strong" data-fill="notice-independence"></p>
</div></header>
<main class="wrap">
<section id="try" class="block" aria-labelledby="c-try"><h2 id="c-try" class="sr">Check a claim</h2>
{FORM}
{EXAMPLES}
</section>
<article class="card" aria-labelledby="c-v">
<p id="c-v" class="card-verdict" data-fill="verdict"></p>
<blockquote class="card-claim" data-fill="claim-text"></blockquote>
<p class="card-expl" data-fill="explanation"></p>
<p class="dim" data-fill="unit-note" hidden></p>
<h3 class="label">Evidence</h3>
<div data-fill="citations" data-format="list"></div>
<details class="understood"><summary>How the claim was read</summary><div data-fill="understood"></div></details>
</article>
<section class="block" aria-labelledby="c-scope"><h2 id="c-scope">What it can check today</h2>{SCOPE}</section>
<section class="block" aria-labelledby="c-how"><h2 id="c-how">How it works</h2>{DIAGRAM}{TRUST}<h3 class="label">Verdicts</h3>{VERDICT_KEY}</section>
<section class="block" aria-labelledby="c-res"><h2 id="c-res">Results</h2><div data-fill="results"></div></section>
<section class="block" aria-labelledby="c-built"><h2 id="c-built">Built with</h2><p class="dim">{STACK}</p></section>
</main>"""

for name, title, body in (
    ("a", "institutional report", A),
    ("b", "analyst console", B),
    ("c", "clean fact-check card", C),
):
    (HERE / f"{name}.html").write_text(page(name, title, body), encoding="utf-8")
print("written: a.html b.html c.html")
