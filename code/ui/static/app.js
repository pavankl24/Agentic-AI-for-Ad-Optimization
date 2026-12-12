const $ = (s, el = document) => el.querySelector(s);
const app = $("#app"), tip = $("#tip");
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const usd = (v, d = 2) => v == null ? "n/a" : (v < 0 ? "-$" : "$") + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: v % 1 ? d : 0, maximumFractionDigits: d });
const int = v => v == null ? "n/a" : Number(v).toLocaleString("en-US");
const words = s => String(s ?? "").replace(/_/g, " ");
const cap = s => (s = words(s)) && s[0].toUpperCase() + s.slice(1);
const day = s => s ? new Date(s + "T00:00").toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" }) : "n/a";
const pct = (a, b) => b ? 100 * a / b : 0;
const sum = (xs, f) => xs.reduce((t, x) => t + (f(x) || 0), 0);
const list = v => Array.isArray(v) ? v.map(x => typeof x === "string" ? x : JSON.stringify(x)).join(", ") : String(v ?? "");
const sign = op => ({ "<=": "≤", ">=": "≥" })[op] || op;
const fact = (k, v) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`;

const OBJECTIVE = {
  cost_per_outcome: { name: "Lowest cost per outcome", col: "Cost per outcome", hint: "lower is better", fmt: v => usd(v) },
  max_confirmed_outcomes: { name: "Most confirmed outcomes", col: "Confirmed outcomes", hint: "higher is better", fmt: int },
  net_value: { name: "Highest net value", col: "Net value", hint: "higher is better", fmt: v => usd(v) },
};
const VERDICT = { PASS: ["✓", "Pass"], WARN: ["!", "Needs review"], FAIL: ["✕", "Fail"] };
const chip = v => VERDICT[v] ? `<span class="chip ${v}"><b aria-hidden="true">${VERDICT[v][0]}</b>${VERDICT[v][1]}</span>` : `<span class="chip none">Not evaluated</span>`;

const state = { split: "scored", q: "", verdict: "", brand: "", objective: "", data: null, allBrands: false, seq: 0 };
const inSplit = () => state.data.cases.filter(c => c.split === state.split);

async function api(path, body) {
  const res = await fetch(path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "The request failed");
  return data;
}

/* ---------- overview ---------- */
function overview() {
  const all = inSplit(), done = all.filter(c => c.allocated != null);
  if (!done.length) {
    app.innerHTML = `<div class="page"><h1>No plans for this set yet</h1><p class="note">Run <code>python code/main.py${state.split === "sample" ? " --split sample" : ""} --offline</code>, then reload. You can still open a case and run it from its page.</p></div>`;
    return;
  }
  const budget = sum(done, c => c.budget), spent = sum(done, c => c.allocated), rest = budget - spent;
  const count = v => all.filter(c => c.verdict === v).length;
  const v = { PASS: count("PASS"), WARN: count("WARN"), FAIL: count("FAIL") }, judged = v.PASS + v.WARN + v.FAIL;
  const brands = Object.values(done.reduce((m, c) => {
    const b = m[c.brand] ??= { name: c.brand, budget: 0, spent: 0, n: 0 };
    b.budget += c.budget; b.spent += c.allocated; b.n++;
    return m;
  }, {})).sort((a, b) => b.budget - a.budget);
  const top = brands[0].budget, shown = state.allBrands ? brands : brands.slice(0, 12);
  const review = all.filter(c => c.verdict === "FAIL" || c.verdict === "WARN").sort((a, b) => a.verdict.localeCompare(b.verdict));
  const objectives = Object.keys(OBJECTIVE).map(k => ({ k, cs: done.filter(c => c.objective === k) })).filter(o => o.cs.length);
  const seg = (cls, n, label) => n > 0 ? `<i class="${cls}" style="flex:${n}"${label ? ` data-tip="${esc(label)}"` : ""}></i>` : "";
  app.innerHTML = `<div class="page">
    <section class="card headline">
      <div class="hero"><b>${usd(Math.round(spent))}</b><span>recommended across ${int(done.length)} requests</span></div>
      <div>
        <div class="bar">${seg("", spent, `Allocated ${usd(spent)}`)}${seg("rest", rest, `Left unallocated ${usd(rest)}`)}</div>
        <div class="key"><span>Allocated ${pct(spent, budget).toFixed(1)}%</span><span class="rest">Left unallocated ${usd(Math.round(rest))}, where caps or evidence did not support more</span></div>
      </div>
    </section>
    <div class="two">
      <section class="card"><header><h2>Budget by brand</h2><div class="key"><span>Allocated</span><span class="rest">Unallocated</span></div></header>
        <div class="brands">${shown.map(b => `<a href="#/cases" data-brand="${esc(b.name)}" data-tip="${esc(`${b.name}: ${b.n} requests\n${usd(b.spent)} allocated\n${usd(b.budget - b.spent)} unallocated`)}">
          <span>${esc(b.name)}</span>
          <span class="bar" style="width:${pct(b.budget, top)}%">${seg("", b.spent)}${seg("rest", b.budget - b.spent)}</span>
          <span class="num">${usd(Math.round(b.spent))}<span class="of"> of ${usd(Math.round(b.budget))}</span></span></a>`).join("")}</div>
        ${brands.length > 12 ? `<p style="margin-top:14px"><button class="btn plain" data-act="brands">${state.allBrands ? "Show fewer" : `Show all ${brands.length} brands`}</button></p>` : ""}
      </section>
      <div class="stack">
        <section class="card"><header><h2>Evaluator verdicts</h2></header>
          ${judged ? `<div class="bar">${seg("", v.PASS, `${v.PASS} pass`)}${seg("rest", v.WARN, `${v.WARN} need review`)}${seg("dark", v.FAIL, `${v.FAIL} fail`)}</div>
          <div class="key"><span>${v.PASS} pass</span><span class="rest">${v.WARN} need review</span><span class="dark">${v.FAIL} fail</span></div>`
          : `<p class="note">No evaluation report found for this set.</p>`}
        </section>
        <section class="card"><header><h2>By objective</h2></header><table><thead><tr><th>Objective</th><th>Requests</th><th>Allocated</th></tr></thead><tbody>
          ${objectives.map(o => `<tr><td>${OBJECTIVE[o.k].name}</td><td class="num">${o.cs.length}</td><td class="num">${usd(Math.round(sum(o.cs, c => c.allocated)))}</td></tr>`).join("")}</tbody></table></section>
        ${review.length ? `<section class="card"><header><h2>Look at these first</h2></header><table><tbody>
          ${review.slice(0, 5).map(c => `<tr><td><a href="#/case/${c.case_id}">${c.case_id}</a><div class="sub">${esc(c.brand)}</div></td><td style="text-align:right">${chip(c.verdict)}</td></tr>`).join("")}</tbody></table>
          <p style="margin-top:8px"><button class="btn plain" data-act="review">See all ${review.length}</button></p></section>` : ""}
      </div>
    </div></div>`;
}

/* ---------- case list ---------- */
function casesShell(id) {
  if (!$(".cases")) {
    const opts = map => Object.entries(map).map(([k, name]) => `<option value="${k}">${name}</option>`).join("");
    app.innerHTML = `<div class="cases"><aside class="list" aria-label="Cases"><div class="filters">
      <input type="search" id="q" placeholder="Search case, brand or request" aria-label="Search cases">
      <select id="verdict" aria-label="Verdict"><option value="">Any verdict</option>${opts(Object.fromEntries(Object.entries(VERDICT).map(([k, x]) => [k, x[1]])))}</select>
      <select id="objective" aria-label="Objective"><option value="">Any objective</option>${opts(Object.fromEntries(Object.entries(OBJECTIVE).map(([k, x]) => [k, x.name])))}</select>
      <select id="brand" aria-label="Brand"></select>
      <p class="note" id="count" aria-live="polite"></p></div><div class="rows"></div></aside><section class="detail"></section></div>`;
  }
  $(".cases").classList.toggle("open", !!id);
  const brands = [...new Set(inSplit().map(c => c.brand))].sort();
  if (!brands.includes(state.brand)) state.brand = "";
  $("#brand").innerHTML = `<option value="">All brands</option>` + brands.map(b => `<option>${esc(b)}</option>`).join("");
  for (const k of ["q", "verdict", "objective", "brand"]) $("#" + k).value = state[k];
  renderList(id);
}

function filtered() {
  const q = state.q.trim().toLowerCase();
  return inSplit().filter(c => (!state.verdict || c.verdict === state.verdict) && (!state.brand || c.brand === state.brand)
    && (!state.objective || c.objective === state.objective) && (!q || `${c.case_id} ${c.brand} ${c.question}`.toLowerCase().includes(q)));
}

function renderList(id = currentId()) {
  const cs = filtered();
  $("#count").textContent = cs.length ? `${int(cs.length)} case${cs.length === 1 ? "" : "s"}` : "No case matches. Clear a filter to see more.";
  $(".rows").innerHTML = cs.map(c => `<a href="#/case/${c.case_id}" ${c.case_id === id ? `aria-current="true"` : ""}>
    <div><h3>${esc(c.brand)}</h3>${chip(c.verdict)}</div>
    <div class="sub"><span>${c.case_id}</span><span class="num">${c.allocated == null ? "no plan" : usd(c.allocated)} of ${usd(c.budget)}</span></div>
    <p>${esc(c.question)}</p></a>`).join("");
  $(".rows [aria-current]")?.scrollIntoView({ block: "nearest" });
}

/* ---------- case detail ---------- */
async function openCase(id) {
  const seq = ++state.seq, el = $(".detail");
  el.innerHTML = `<p class="note pad">Loading ${esc(id)}…</p>`;
  try {
    const d = await api(`/api/case/${encodeURIComponent(id)}`);
    if (seq === state.seq) { renderCase(d); el.scrollTop = 0; }
  } catch (e) {
    if (seq === state.seq) el.innerHTML = `<p class="pad">${esc(e.message)}</p>`;
  }
}

async function runCase(id, mode) {
  if (mode === "llm" && !confirm(`Send ${id} to ${state.data.llm.model}? This uses some of your daily LLM quota. output.csv will not change.`)) return;
  const seq = ++state.seq;
  document.querySelectorAll(".acts button").forEach(b => b.disabled = true);
  $(`.acts [data-run=${mode}]`).textContent = mode === "llm" ? "Asking the LLM…" : "Running…";
  try {
    const d = await api("/api/run", { case_id: id, mode });
    if (seq === state.seq) { renderCase(d, mode); $(".detail").scrollTop = 0; }
  } catch (e) {
    if (seq !== state.seq) return;
    await openCase(id);
    if (currentId() === id) $(".detail .page")?.insertAdjacentHTML("afterbegin", `<div class="banner err" role="alert"><span>The run did not finish. ${esc(e.message)}</span></div>`);
  }
}

const place = (d, sid) => { const s = d.scopes[sid]; return s ? [s.region, s.country].filter(Boolean).join(", ") : sid; };
const audience = (d, sid) => { const s = d.scopes[sid] || {}; return [s.audience, s.age_band && `ages ${s.age_band}`, words(s.channel || s.platform), s.device].filter(Boolean).join(", "); };

function renderCase(d, ran) {
  const r = d.request, row = d.row, llm = state.data.llm, allocs = row?.allocations_json || [];
  const o = OBJECTIVE[r.objective] || { name: cap(r.objective), col: "Primary metric", hint: "", fmt: int };
  const paid = Object.fromEntries(allocs.map(a => [`${a.ad_variant_id}|${a.scope.scope_id}`, a.allocation_usd]));
  const llmFailed = ran === "llm" && d.trace?.rules_source !== "llm";
  $(".detail").innerHTML = `<div class="page">
    <a class="back" href="#/cases">‹ All cases</a>
    ${ran ? `<div class="banner" role="status"><span>${llmFailed ? "The LLM plan could not be used, so this is the rule-based plan." : `Fresh ${ran === "llm" ? "LLM" : "rule-based"} run.`} This is a preview and output.csv is unchanged.</span><button class="btn plain" data-act="saved">Back to saved plan</button></div>` : ""}
    <div class="title"><h1>${esc(d.brand)}</h1>${chip(d.verdict)}<span class="note">${d.case_id}</span>
      <div class="acts"><button class="btn" data-run="offline">Re-run with rules</button>
      <button class="btn blue" data-run="llm" ${llm.enabled ? "" : `disabled title="Add an API key to code/.env to enable this"`}>Run with LLM</button></div></div>
    <p class="ask">${esc(r.question)}</p>
    <dl class="facts">${fact("Objective", esc(o.name))}${fact("Counts as an outcome", esc(cap(r.success_event)))}${fact("Must hold", `${esc(cap(r.secondary_metric))} ${esc(sign(r.secondary_operator))} ${r.secondary_limit_pct}%`)}
      ${fact("Evidence up to", day(r.as_of))}${fact("Decide by", day(r.decision_deadline))}</dl>
    ${row ? decision(d, row, allocs) : `<section class="card"><h2>No saved plan for this case</h2><p class="note">Use Re-run with rules to see one.</p></section>`}
    ${options(d, o, paid)}
    ${creatives(d, row, allocs)}
    ${comparisons(row)}
    ${workings(d, row)}</div>`;
}

function decision(d, row, allocs) {
  const un = row.unallocated_budget_usd, where = a => `${a.ad_variant_id} in ${place(d, a.scope.scope_id)}`;
  return `<section class="card"><header><h2>${allocs.length ? "Recommended split" : "Hold the budget"}</h2><span class="num">Budget ${usd(d.request.budget_usd)}</span></header>
    <div class="bar">${allocs.map(a => `<i style="flex:${a.allocation_usd}" data-tip="${esc(`${where(a)}\n${usd(a.allocation_usd)}`)}"></i>`).join("")}${un > 0 ? `<i class="rest" style="flex:${un}" data-tip="Left unallocated ${usd(un)}"></i>` : ""}</div>
    <div class="key num">${allocs.map(a => `<span><b>${usd(a.allocation_usd)}</b> ${esc(where(a))}</span>`).join("")}${un > 0 ? `<span class="rest"><b>${usd(un)}</b> left unallocated</span>` : ""}</div>
    <p class="why">${esc(row.rationale)}</p></section>`;
}

function options(d, o, paid) {
  const key = c => `${c.ad_id}|${c.scope_id}`, dir = d.request.objective === "cost_per_outcome" ? 1 : -1;
  const cs = [...d.candidates].sort((a, b) => (paid[key(b)] || 0) - (paid[key(a)] || 0) || b.fundable - a.fundable
    || (a.primary_value == null) - (b.primary_value == null) || dir * ((a.primary_value || 0) - (b.primary_value || 0)));
  if (!cs.length) return `<section class="card"><h2>Options considered</h2><p class="note">No delivery evidence exists for this request's placements.</p></section>`;
  const limit = d.request.secondary_limit_pct;
  const maxP = Math.max(...cs.map(c => Math.abs(c.primary_value || 0))) || 1, maxS = Math.max(limit, ...cs.map(c => c.sec_value_pct || 0)) * 1.1 || 1;
  const missing = (st, when) => st === "pending" ? `Pending${when ? ` until ${day(when)}` : ""}` : "No usable report";
  return `<section class="card"><header><h2>Options considered</h2><div class="key"><span>Funded</span><span class="rest">Not funded</span></div></header><div class="scroll"><table>
    <thead><tr><th>Ad and placement</th><th>${o.col}<br>${o.hint}</th><th>${esc(cap(d.request.secondary_metric))}<br>line marks the ${limit}% limit</th><th>Evidence</th><th>Room</th><th>Decision</th></tr></thead><tbody>
    ${cs.map(c => {
      const amt = paid[key(c)], on = amt ? "on" : "";
      return `<tr><td class="place"><h3>${esc(c.ad_id)}</h3>${esc(place(d, c.scope_id))}<div class="sub">${esc(audience(d, c.scope_id))}</div></td>
      <td class="num">${c.primary_value == null ? `<span class="sub">${missing(c.outcome_status, c.outcome_settles_on)}</span>` : `${o.fmt(c.primary_value)}<div class="meter"><i class="${on}" style="width:${pct(Math.abs(c.primary_value), maxP)}%"></i></div>`}</td>
      <td class="num">${c.sec_value_pct == null ? `<span class="sub">${missing(c.sec_status, c.sec_settles_on)}</span>` : `${c.sec_value_pct}% <span class="sub">${c.meets_limit ? "meets" : "misses"} limit</span>
        <div class="meter" data-tip="${esc(`${int(c.sec_num)} of ${int(c.sec_den)} = ${c.sec_value_pct}%\nLimit ${sign(d.request.secondary_operator)} ${limit}%`)}"><i class="${on}" style="width:${pct(c.sec_value_pct, maxS)}%"></i><u style="left:${pct(limit, maxS)}%"></u></div>`}</td>
      <td class="num">${usd(c.spend_usd)} spent<div class="sub">${c.outcomes == null ? "outcomes not settled" : `${int(c.outcomes)} outcomes`}, ${int(c.clicks)} clicks</div></td>
      <td class="num">${c.room_usd == null ? "No cap" : usd(c.room_usd)}</td>
      <td>${amt ? `<b class="num">Fund ${usd(amt)}</b>` : c.block_reasons.length ? `Blocked<div class="sub">${esc([...new Set(c.block_reasons)].map(words).join("; "))}</div>` : `Supported, not chosen`}</td></tr>`;
    }).join("")}</tbody></table></div></section>`;
}

function creatives(d, row, allocs) {
  const recs = row?.creative_recommendations_json || [], funded = new Set(allocs.map(a => a.ad_variant_id));
  const ids = [...new Set([...funded, ...recs.map(x => x.ad_variant_id), ...Object.keys(d.ads).sort()])].filter(Boolean);
  if (!ids.length) return "";
  return `<section class="card"><header><h2>Creative</h2></header><div class="ads">${ids.map(id => {
    const ad = d.ads[id] || {}, src = `/media/${encodeURIComponent(id)}`;
    const media = ad.media === "video" ? `<video src="${src}" controls preload="metadata" aria-label="Video for ${esc(id)}"></video>`
      : ad.media === "image" ? `<img src="${src}" loading="lazy" alt="Creative for ${esc(id)}">` : `<div class="blank">No image or video</div>`;
    return `<article class="ad">${media}
      <h3>${esc(id)}${funded.has(id) ? `<span class="chip PASS"><b aria-hidden="true">✓</b>Funded</span>` : ""}</h3>
      ${ad.copy ? `<p>${esc(ad.copy)}</p>` : ""}${ad.cta ? `<p class="sub">Button: ${esc(ad.cta)}</p>` : ""}
      ${recs.filter(x => x.ad_variant_id === id).map(x => `<div class="idea"><h3>Suggested edit: ${esc(words(x.element))}</h3><p>${esc(x.proposed_change)}</p><p class="sub">${esc(x.reason)}</p>${x.reference ? `<p class="sub">Refers to: ${esc(x.reference)}</p>` : ""}</div>`).join("")}</article>`;
  }).join("")}</div></section>`;
}

function comparisons(row) {
  const cs = row?.comparisons_json || [], yes = b => b ? "Yes" : "No";
  if (!cs.length) return "";
  return `<section class="card"><header><h2>A/B tests</h2></header>${cs.map(c => {
    const done = c.status === "analyzed", arms = c.arm_results || [];
    const facts = [["Changed", c.varied], ["Held fixed", c.held_fixed]].filter(x => x[1]?.length).map(x => fact(x[0], esc(list(x[1]))));
    if (!done) {
      if (c.arms?.length) facts.unshift(fact("Arms", esc(list(c.arms))));
      if (c.estimated_cost_usd != null) facts.push(fact("Estimated cost", usd(c.estimated_cost_usd)));
      if (c.available_for_test_usd != null) facts.push(fact("Left for testing", usd(c.available_for_test_usd)));
      if (c.fits_budget != null) facts.push(fact("Fits the budget", yes(c.fits_budget)));
      if (c.result_date) facts.push(fact("Results by", day(c.result_date)));
      if (c.fits_deadline != null) facts.push(fact("In time for the deadline", yes(c.fits_deadline)));
    }
    return `<div class="comp"><h3>${done ? `Completed test ${esc(c.comparison_id)}` : "Proposed next test"}</h3>
      ${arms.length ? `<div class="scroll"><table><thead><tr><th>Arm</th><th>Ad</th><th>Spend</th><th>Outcomes</th><th>Cost per outcome</th><th>Limit metric</th></tr></thead><tbody>${arms.map(a => `<tr class="num"><td>${esc(a.arm_id)}</td><td>${esc(list(a.ad_ids))}</td><td>${usd(a.spend_usd)}</td><td>${a.qualifying_outcomes == null ? esc(cap(a.outcome_status)) : int(a.qualifying_outcomes)}</td><td>${usd(a.cost_per_outcome)}</td><td>${a.secondary_value_pct == null ? esc(cap(a.secondary_status)) : `${a.secondary_value_pct}%, ${a.meets_limit ? "meets" : "misses"} limit`}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${c.finding ? `<p>${esc(c.finding)}</p>` : ""}${c.decision_rule ? `<p>${esc(c.decision_rule)}</p>` : ""}
      ${facts.length ? `<dl class="facts">${facts.join("")}</dl>` : ""}</div>`;
  }).join("")}</section>`;
}

function workings(d, row) {
  const refs = row?.evidence_refs_json || [], t = d.trace, bad = d.checks.filter(c => c.ok !== true), good = d.checks.filter(c => c.ok === true);
  const mark = c => c.ok === true ? "Pass" : c.ok === false ? "<b>Fail</b>" : "<b>Review</b>";
  return `<section class="card"><header><h2>How it got there</h2></header>
    ${d.checks.length ? `<details ${bad.length ? "open" : ""}><summary>Evaluator checks<span>${good.length} of ${d.checks.length} passed</span></summary><div class="scroll"><table><tbody>${[...bad, ...good].map(c => `<tr><td>${mark(c)}</td><td>${esc(cap(c.name))}${c.detail && c.ok !== true ? `<div class="sub">${esc(c.detail)}</div>` : ""}</td><td class="sub">${esc(cap(c.area))}</td></tr>`).join("")}</tbody></table></div></details>` : ""}
    ${refs.length ? `<details><summary>Evidence cited<span>${refs.length} records</span></summary><div class="scroll"><table><tbody>${refs.map(e => `<tr><td>${esc(e.source_id)}</td><td>${esc(e.detail)}</td></tr>`).join("")}</tbody></table></div></details>` : ""}
    ${t ? `<details><summary>Agent trace<span>${t.rules_source === "llm" ? "planned by the LLM" : "planned by rules"}${t.elapsed_s != null ? `, ${t.elapsed_s}s` : ""}</span></summary><div><pre>${esc(JSON.stringify({ final_rules: t.final_rules, verifier_problems: t.verifier_problems, steps: t.steps }, null, 2))}</pre></div></details>` : ""}
    ${d.brief ? `<details><summary>Campaign brief</summary><div class="brief">${esc(d.brief.replace(/\*\*/g, "").replace(/^#+ /gm, ""))}</div></details>` : ""}</section>`;
}

/* ---------- routing and events ---------- */
const currentId = () => location.hash.match(/^#\/case\/(\w+)/)?.[1];

function route() {
  if (!state.data) return;
  const id = currentId(), known = state.data.cases.find(c => c.case_id === id), cases = location.hash.startsWith("#/case");
  if (known) state.split = known.split;
  document.querySelectorAll("[data-split]").forEach(b => b.setAttribute("aria-pressed", b.dataset.split === state.split));
  document.querySelectorAll("[data-nav]").forEach(a => (a.dataset.nav === "cases") === cases ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  tip.hidden = true;
  state.seq++;
  if (!cases) { overview(); scrollTo(0, 0); return; }
  casesShell(id);
  if (known) openCase(id);
  else $(".detail").innerHTML = `<p class="note pad">${id ? `${esc(id)} is not in the dataset.` : "Pick a case to see its plan."}</p>`;
}

function go(hash) { if ((location.hash || "#/") === hash) route(); else location.hash = hash; }

document.addEventListener("click", e => {
  const t = e.target.closest("[data-split],[data-run],[data-act],[data-brand]");
  if (!t) return;
  if (t.dataset.split) { state.split = t.dataset.split; go(location.hash.startsWith("#/case") ? "#/cases" : "#/"); }
  else if (t.dataset.run) runCase(currentId(), t.dataset.run);
  else if (t.dataset.brand) Object.assign(state, { brand: t.dataset.brand, q: "", verdict: "", objective: "" });
  else if (t.dataset.act === "saved") openCase(currentId());
  else if (t.dataset.act === "brands") { state.allBrands = !state.allBrands; overview(); }
  else if (t.dataset.act === "review") { Object.assign(state, { verdict: inSplit().some(c => c.verdict === "FAIL") ? "FAIL" : "WARN", q: "", brand: "", objective: "" }); go("#/cases"); }
});
document.addEventListener("input", e => {
  if (["q", "verdict", "objective", "brand"].includes(e.target.id)) { state[e.target.id] = e.target.value; renderList(); }
});
document.addEventListener("pointermove", e => {
  const t = e.target.closest?.("[data-tip]");
  tip.hidden = !t;
  if (!t) return;
  tip.textContent = t.dataset.tip;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 10) + "px";
  tip.style.top = Math.min(e.clientY + 16, innerHeight - tip.offsetHeight - 10) + "px";
});
addEventListener("hashchange", route);
api("/api/summary").then(d => { state.data = d; route(); }).catch(e => app.innerHTML = `<p class="pad">Could not load the data. ${esc(e.message)}</p>`);
