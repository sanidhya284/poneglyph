// Poneglyph's public page (ADR 0040). No dependencies, no build step, no tracking.
// Everything the API returns is inserted with textContent, never as HTML.
"use strict";

const VERDICTS = {
  SUPPORTED: { label: "Supported", cls: "badge-supported" },
  CONTRADICTED: { label: "Contradicted", cls: "badge-contradicted" },
  MISLEADING_WITHOUT_CONTEXT: { label: "Misleading without context", cls: "badge-misleading" },
  NOT_VERIFIABLE: { label: "Not verifiable", cls: "badge-not-verifiable" },
  NEEDS_CLARIFICATION: { label: "Needs clarification", cls: "badge-clarify" },
  OUT_OF_SCOPE: { label: "Out of scope", cls: "badge-out-of-scope" },
};

const UNDERSTOOD_LABELS = [
  ["indicator", "Statistic"],
  ["geography", "Place"],
  ["period", "Period"],
  ["sex", "Sex"],
  ["sector", "Rural/urban"],
  ["activity_measure", "Activity measure"],
  ["age_group", "Age group"],
  ["group", "Group"],
  ["value", "Number"],
  ["unit", "Unit"],
  ["approximate", "Approximate"],
  ["comparison", "Comparison"],
];

const $ = (id) => document.getElementById(id);

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (cls) node.className = cls;
  return node;
}

function seconds(value) {
  const n = Number.parseInt(value || "", 10);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function errorMessage(status, body, retryAfter) {
  const code = body && body.error;
  const wait = seconds(retryAfter);
  switch (code) {
    case "rate_limited":
      return `You're checking claims quickly. Please wait ${wait ? `${wait} s` : "a moment"} and try again.`;
    case "daily_ip_limit":
      return "You've reached today's limit of new checks from this connection. It resets at midnight UTC. The examples still work, because they're cached.";
    case "daily_limit_reached":
      return "The site has used today's budget for the language model. New claims can be checked again tomorrow (UTC); the examples still work.";
    case "llm_unavailable":
      return "The language model isn't answering right now. Please try again in a few minutes.";
    case "claim_too_long":
      return `That claim is too long. Please keep it under ${body.max_chars || 500} characters.`;
    case "request_too_large":
      return "That request was too large. Please shorten the claim.";
    default:
      if (status === 422) return "Please type a claim first.";
      return `Something went wrong (HTTP ${status}). Please try again.`;
  }
}

function setStatus(text, kind) {
  const status = $("status");
  status.className = `status${kind ? ` ${kind}` : ""}`;
  status.textContent = text;
}

function renderCitation(c) {
  const li = el("li", null, "citation");
  li.append(el("p", `${c.value}`, "citation-value"));
  li.append(el("p", c.definition, "citation-definition"));
  const where = [c.place, c.period, c.report_table, c.report_page ? `page ${c.report_page}` : null]
    .filter(Boolean)
    .join(" · ");
  li.append(el("p", where, "citation-where"));
  const source = el("p", null, "citation-where");
  const link = el("a", `${c.publisher}: ${c.title}${c.release_label ? ` (${c.release_label})` : ""}`);
  link.href = c.url;
  link.rel = "noopener noreferrer";
  source.append("Source: ", link);
  li.append(source);
  return li;
}

function renderResult(claim, data) {
  const verdict = VERDICTS[data.verdict] || { label: data.verdict, cls: "badge-out-of-scope" };
  $("result-claim").textContent = claim;
  const badge = $("result-verdict");
  badge.textContent = verdict.label;
  badge.className = `badge badge-lg ${verdict.cls}`;
  $("result-explanation").textContent = data.explanation || "";

  const note = $("result-unit-note");
  note.textContent = data.unit_note || "";
  note.hidden = !data.unit_note;

  const list = $("citation-list");
  list.replaceChildren(...(data.citations || []).map(renderCitation));
  $("result-citations").hidden = !(data.citations && data.citations.length);

  const understood = $("understood-list");
  understood.replaceChildren();
  const fields = data.understood_as || {};
  for (const [key, label] of UNDERSTOOD_LABELS) {
    let value = fields[key];
    if (value === null || value === undefined || value === "") continue;
    if (typeof value === "boolean") value = value ? "yes" : "no";
    understood.append(el("dt", label), el("dd", value));
  }
  if (!understood.childElementCount) understood.append(el("dt", "Fields"), el("dd", "none read"));

  $("result-cached").hidden = !data.cached;
  const card = $("result");
  card.hidden = false;
  card.focus({ preventScroll: true });
  card.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

let busy = false;

async function check(claim) {
  claim = claim.trim();
  if (!claim) {
    setStatus("Please type a claim first.", "error");
    $("claim").focus();
    return;
  }
  if (busy) return;
  busy = true;
  $("result").hidden = true; // never show an old result under a new claim's status
  const button = $("check-button");
  button.disabled = true;
  button.textContent = "Checking…";
  setStatus("Checking against the PLFS 2025 tables…", "loading");
  try {
    const response = await fetch("/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ claim }),
    });
    let body = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    if (!response.ok || !body || !body.verdict) {
      setStatus(errorMessage(response.status, body, response.headers.get("Retry-After")), "error");
      return;
    }
    setStatus("");
    renderResult(claim, body);
  } catch {
    setStatus("Couldn't reach the server. Check your connection and try again.", "error");
  } finally {
    busy = false;
    button.disabled = false;
    button.textContent = "Check";
  }
}

function updateCounter() {
  const box = $("claim");
  const used = box.value.length;
  $("claim-used").textContent = String(used);
  $("claim-count").classList.toggle("near-limit", used > box.maxLength - 50);
}

function percent(accuracy) {
  const n = Number(accuracy);
  return Number.isFinite(n) ? `${(n * 100).toFixed(1)}%` : String(accuracy);
}

function metric(value, label) {
  const li = el("li", null, "metric");
  li.append(el("span", value, "metric-value"), el("span", label, "metric-label"));
  return li;
}

function resultsBlock(summary, title, cls, links) {
  const block = el("div", null, `results-block ${cls}`);
  block.append(el("h3", title));
  const list = el("ul", null, "metrics");
  const va = summary.verdict_accuracy;
  list.append(metric(percent(va.accuracy), `verdict accuracy (${va.correct} of ${va.n} claims)`));
  const ca = summary.citation_accuracy;
  if (ca && ca.n) list.append(metric(percent(ca.accuracy), `correct citations (${ca.correct} of ${ca.n})`));
  if (summary.not_verifiable_recall !== null && summary.not_verifiable_recall !== undefined) {
    list.append(metric(percent(summary.not_verifiable_recall), "of not-verifiable claims caught"));
  }
  const source = el("p", null, "results-source");
  source.append(`Run on ${summary.date}, ${summary.n} claims (`);
  if (links.github && summary.report_file) {
    const a = el("a", summary.report_file);
    a.href = `${links.github}/blob/main/${summary.report_file}`;
    a.rel = "noopener noreferrer";
    source.append(a);
  } else {
    source.append(summary.report_file || "report");
  }
  source.append(").");
  block.append(list, source);
  return block;
}

async function loadEvalSummary(links) {
  let splits;
  try {
    const response = await fetch("/api/eval-summary");
    if (!response.ok) return;
    splits = await response.json();
  } catch {
    return;
  }
  const test = splits && splits.test;
  const dev = splits && splits.dev;
  const testReady = test && test.status === "ready";
  const devReady = dev && dev.status === "ready";
  if (!testReady && !devReady) return; // the "Evaluation in progress" text stays
  const blocks = [];
  // The held-out test set always comes first: it is the independent result.
  if (testReady) {
    blocks.push(resultsBlock(test, "Held-out test set", "results-test", links));
  } else {
    const pending = el("p", null, "pending");
    pending.append(el("strong", "Held-out test set: not run yet."));
    pending.append(" Its claims will be written and locked before it runs, so nothing can be tuned to them.");
    blocks.push(pending);
  }
  if (devReady) {
    const title =
      `Development set, ${dev.n} claims, used for tuning (failures found here were fixed), ` +
      "not an independent result";
    blocks.push(resultsBlock(dev, title, "results-dev", links));
  }
  $("eval-summary").replaceChildren(...blocks);
}

function addLink(list, href, text) {
  const li = el("li");
  const a = el("a", text);
  a.href = href;
  a.rel = "noopener noreferrer";
  li.append(a);
  list.append(li);
}

async function loadSiteConfig() {
  let config;
  try {
    const response = await fetch("/api/site-config");
    if (!response.ok) return { links: {} };
    config = await response.json();
  } catch {
    return { links: {} };
  }
  const links = config.links || {};
  if (config.max_claim_chars) {
    $("claim").maxLength = config.max_claim_chars;
    $("claim-max").textContent = String(config.max_claim_chars);
  }
  const list = $("built-links");
  if (links.github) addLink(list, links.github, "Source code on GitHub");
  if (links.decisions) addLink(list, links.decisions, "Decision records (why each design choice was made)");
  if (links.writeup) addLink(list, links.writeup, "Write-up");
  list.hidden = list.childElementCount === 0;
  if (links.contact) {
    $("contact-link").href = links.contact;
    $("contact").hidden = false;
  }
  return config;
}

document.addEventListener("DOMContentLoaded", async () => {
  const box = $("claim");
  box.addEventListener("input", updateCounter);
  updateCounter();
  $("check-form").addEventListener("submit", (event) => {
    event.preventDefault();
    check(box.value);
  });
  box.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      check(box.value);
    }
  });
  for (const button of document.querySelectorAll(".example")) {
    button.addEventListener("click", () => {
      const tag = button.querySelector(".tag");
      const text = button.textContent.replace(tag ? tag.textContent : "", "").trim();
      box.value = text;
      updateCounter();
      check(text);
    });
  }
  const config = await loadSiteConfig();
  await loadEvalSummary(config.links || {});
});
