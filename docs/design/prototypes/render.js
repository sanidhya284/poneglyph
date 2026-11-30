// Prototype renderer shared by the three directions. Fills [data-fill] slots from sample.json
// (real pipeline output, real notices, real eval summary). textContent only, never innerHTML.
"use strict";

const VERDICTS = {
  SUPPORTED: ["Supported", "v-supported"],
  CONTRADICTED: ["Contradicted", "v-contradicted"],
  MISLEADING_WITHOUT_CONTEXT: ["Misleading without context", "v-misleading"],
  NOT_VERIFIABLE: ["Not verifiable", "v-neutral"],
  NEEDS_CLARIFICATION: ["Needs clarification", "v-neutral"],
  OUT_OF_SCOPE: ["Out of scope", "v-neutral"],
};
const UNDERSTOOD = [
  ["indicator", "Statistic"], ["geography", "Place"], ["period", "Period"], ["sex", "Sex"],
  ["sector", "Rural/urban"], ["activity_measure", "Activity measure"], ["age_group", "Age group"],
  ["group", "Group"], ["value", "Number"], ["unit", "Unit"], ["comparison", "Comparison"],
];

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (cls) node.className = cls;
  return node;
}
const slots = (name) => document.querySelectorAll(`[data-fill="${name}"]`);
const fill = (name, text) => slots(name).forEach((n) => { n.textContent = text; });

function verdictLabel(code) {
  const [label, cls] = VERDICTS[code] || [code, "v-neutral"];
  return el("span", label, `verdict ${cls}`);
}

function sourceLink(c) {
  const a = el("a", `${c.publisher}: ${c.title} (${c.release_label})`);
  a.href = c.url;
  a.rel = "noopener noreferrer";
  return a;
}

function citations(node, list) {
  if (node.dataset.format === "table") {
    const table = el("table", null, "cite-table");
    const head = el("tr");
    ["Value", "Definition", "Place", "Period", "Table", "Page"].forEach((h) => head.append(el("th", h)));
    const thead = el("thead"); thead.append(head);
    const body = el("tbody");
    for (const c of list) {
      const tr = el("tr");
      [c.value, c.definition, c.place, c.period, c.report_table, c.report_page].forEach((v, i) =>
        tr.append(el("td", v, i === 0 || i === 5 ? "num" : null)));
      body.append(tr);
    }
    table.append(thead, body);
    const sources = el("p", null, "dim cite-source");
    sources.append("Source: ", sourceLink(list[0]));
    node.replaceChildren(table, sources);
    return;
  }
  const ol = el("ol", null, "cite-list");
  for (const c of list) {
    const li = el("li", null, "cite");
    li.append(el("span", c.value, "cite-value num"));
    li.append(el("span", c.definition, "cite-def"));
    li.append(el("span", `${c.place} · ${c.period} · ${c.report_table} · page ${c.report_page}`, "cite-where dim"));
    const src = el("span", null, "cite-where dim"); src.append("Source: ", sourceLink(c));
    li.append(src);
    ol.append(li);
  }
  node.replaceChildren(ol);
}

function understood(node, fields) {
  const dl = el("dl", null, "understood-list");
  for (const [key, label] of UNDERSTOOD) {
    const v = fields[key];
    if (v === null || v === undefined || v === "") continue;
    dl.append(el("dt", label), el("dd", v));
  }
  node.replaceChildren(dl);
}

function pct(a) { return `${(Number(a) * 100).toFixed(1)}%`; }

function results(node, summary) {
  const out = [];
  const test = summary.test, dev = summary.dev;
  if (test && test.status === "ready") {
    out.push(el("h3", "Held-out test set"));
  } else {
    const p = el("p", null, "results-pending");
    p.append(el("strong", "Held-out test set: not run yet. "));
    p.append("Its claims will be written and locked before it runs, so nothing can be tuned to them.");
    out.push(p);
  }
  if (dev && dev.status === "ready") {
    const box = el("div", null, "results-dev");
    box.append(el("h3", `Development set, ${dev.n} claims, used for tuning (failures found here were fixed), not an independent result`));
    const dl = el("dl", null, "metrics");
    const add = (k, v) => { dl.append(el("dt", k), el("dd", v, "num")); };
    add("Verdict accuracy", `${pct(dev.verdict_accuracy.accuracy)} (${dev.verdict_accuracy.correct} of ${dev.verdict_accuracy.n})`);
    add("Correct citations", `${pct(dev.citation_accuracy.accuracy)} (${dev.citation_accuracy.correct} of ${dev.citation_accuracy.n})`);
    add("Not-verifiable claims caught", pct(dev.not_verifiable_recall));
    box.append(dl, el("p", `Run on ${dev.date}, ${dev.n} claims (${dev.report_file}).`, "dim"));
    out.push(box);
  }
  node.replaceChildren(...out);
}

async function main() {
  const data = await (await fetch("sample.json")).json();
  const cfg = data.site_config;
  fill("notice-independence", cfg.notices.independence);
  fill("notice-personal", cfg.notices.personal_information);
  slots("examples").forEach((ul) => {
    ul.replaceChildren(...cfg.examples.map((text) => {
      const li = el("li"); const b = el("button", null, "example cmd"); b.type = "button";
      b.append(el("span", "example", "tag"), " ", text); li.append(b); return li;
    }));
  });
  const box = document.getElementById("claim");
  if (box) { box.value = data.check.claim; }
  fill("counter", `${data.check.claim.length} / ${cfg.max_claim_chars}`);
  const r = data.check.response;
  fill("claim-text", data.check.claim);
  slots("verdict").forEach((n) => n.replaceChildren(verdictLabel(r.verdict)));
  fill("explanation", r.explanation);
  fill("definition", r.matched_definition || "");
  fill("rule", r.rule ? r.rule.replace(/_/g, " ") : "—");
  slots("unit-note").forEach((n) => { n.hidden = !r.unit_note; n.textContent = r.unit_note || ""; });
  slots("citations").forEach((n) => citations(n, r.citations));
  slots("understood").forEach((n) => understood(n, r.understood_as));
  fill("cached", r.cached ? "answered from the cache" : "");
  slots("results").forEach((n) => results(n, data.eval_summary));
  slots("contact").forEach((a) => { if (cfg.links.contact) { a.href = cfg.links.contact; a.hidden = false; } });
}

document.addEventListener("DOMContentLoaded", main);
