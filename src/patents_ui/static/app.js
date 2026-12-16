/**
 * Copyright 2026 Google LLC
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

// Page logic: language switch, sample questions, ask -> answer + cost card, session totals.
(() => {
  const $ = id => document.getElementById(id);
  const state = { lang: localStorage.getItem("lang") === "zh" ? "zh" : "en", busy: false, items: [], limits: null, facts: null };

  const esc = s => s.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Small, safe markdown: escape first, then **bold**, `code`, "- " lists, "> " quotes, paragraphs.
  function md(text) {
    const inline = s => esc(s)
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/(^|[^*\w])\*(?!\s)([^*]+?)\*(?![*\w])/g, "$1<i>$2</i>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
    const out = [];
    let list = null, quote = null;
    const flush = () => {
      if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
      if (quote) { out.push(`<blockquote>${quote.join("<br>")}</blockquote>`); quote = null; }
    };
    for (const raw of text.split("\n")) {
      const line = raw.trimEnd();
      const li = line.match(/^\s*[-*]\s+(.*)$/);
      const bq = line.match(/^\s*>\s?(.*)$/);
      if (li) { if (quote) flush(); (list = list || []).push(`<li>${inline(li[1])}</li>`); }
      else if (bq) { if (list) flush(); (quote = quote || []).push(inline(bq[1])); }
      else if (!line.trim()) { flush(); }
      else { flush(); out.push(`<p>${inline(line)}</p>`); }
    }
    flush();
    return out.join("");
  }

  const row = (label, value, sub) => `<div class="card-row${sub ? " sub" : ""}"><span>${esc(label)}</span><span class="mono">${esc(value)}</span></div>`;

  // Decimal sizes (1 GB = 10^9 bytes), as on the card.
  function size(bytes) {
    const units = ["bytes", "KB", "MB", "GB", "TB"];
    let v = Number(bytes) || 0, i = 0;
    while (v >= 1000 && i < units.length - 1) { v /= 1000; i += 1; }
    if (i > 0 && Number(v.toFixed(1)) >= 1000 && i < units.length - 1) { v /= 1000; i += 1; }  // 999,999 B -> 1.0 MB
    return i === 0 ? `${v} bytes` : `${v.toFixed(1)} ${units[i]}`;
  }

  // Plain decimal dollars for the panel (no "4e-7"): 2 decimals from $0.995 up, else two significant digits.
  function usd(x) {
    const v = Number(x) || 0;
    if (v <= 0) return "0.00";
    if (v >= 0.995) return v.toFixed(2);
    return v.toFixed(Math.max(2, 1 - Math.floor(Math.log10(v)))).replace(/0+$/, "").replace(/\.$/, "");
  }

  function factsHtml(t) {
    try { return factsBody(t); } catch (e) { return `<div class="facts-note">${esc(t.factsMissing)}</div>`; }  // never break the chat
  }

  function factsBody(t) {
    const f = state.facts;
    if (!f) return `<div class="facts-note">${esc(t.factsMissing)}</div>`;
    const has = v => v !== null && v !== undefined;
    const na = (v, fn) => (has(v) ? fn(v) : t.na);
    const box = (name, sizeText, lines) => `<div class="fact"><div class="fact-name">${esc(name)}</div>
      <div class="fact-size mono">${esc(sizeText)}</div>${lines.map(l => `<div class="fact-line">${esc(l)}</div>`).join("")}</div>`;
    const p = f.public_table, o = f.lightweight_table, g = f.full_text_files, r = f.per_request;
    const src = (f.prices.sources || []).filter(u => /^https:\/\/cloud\.google\.com\//.test(u))
      .map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.replace("https://", ""))}</a>`).join(" · ");
    return [
      box(t.fPublic, na(p.logical_bytes, size), [na(p.rows, t.fRows), t.fPublicNote,
        has(p.lookup_bytes) ? t.fPublicLookup(size(p.lookup_bytes), usd(p.lookup_usd), size(p.lookup_with_abstract_bytes), usd(p.lookup_with_abstract_usd)) : t.na]),
      box(t.fOurs, na(o.logical_bytes, size), [na(o.rows, t.fRows), na(o.physical_bytes, x => t.fCompressed(size(x))),
        na(o.storage_usd_per_month, x => t.fStorage(usd(x))), t.fLookup(size(r.lookup_min_bytes), usd(r.lookup_min_usd))]),
      box(t.fFiles, na(g.gzip_bytes, size), [na(g.objects, t.fFileCount), na(g.storage_usd_per_month, x => t.fStorage(usd(x))),
        t.fFileRead(usd(r.file_read_usd))]),
      `<div class="facts-note">${esc(t.fNote(f.prices.as_of))}${src ? ` ${esc(t.fSources)} ${src}` : ""}</div>`,
    ].join("");
  }

  function cardHtml(item, t) {
    const c = item.card;
    const rows = [];
    rows.push(row(t.bq, !c.bigquery ? t.none : c.bigquery.cache_hit ? `0 bytes · $0.00 · ${t.cached}`
      : `${c.bigquery.size} · $${c.bigquery.usd} · ${c.bigquery.cache_skipped ? t.skipped : t.nowCached}`));
    if (c.public_table) {
      rows.push(row(t.pub, `${c.public_table.size} · $${c.public_table.usd}` + (c.public_table.times_more ? ` · ${t.times(c.public_table.times_more)}` : "")));
    }
    rows.push(row(t.gcs, c.storage ? `${t.files(c.storage.files)} · ${c.storage.size} · $${c.storage.usd}` : t.none));
    if (c.answer) rows.push(row(t.ans, `${c.answer.size} (${c.answer.gzip} gzip) · ${t.toChina(c.answer.china_usd, c.answer.china_usd_per_gib)}`));
    rows.push(row(t.gem, `${c.gemini.input_tokens} + ${c.gemini.output_tokens} ${t.tokens} · $${c.gemini.usd}`));
    const tm = c.time || { total: c.time_s };
    rows.push(row(t.timeServer, `${tm.total} s`));
    if (tm.agent !== undefined) rows.push(row(t.tAgent, `${tm.agent} s`, true));
    if (tm.tools !== undefined) {
      const parts = [["bigquery", t.tBq], ["storage", t.tGcs], ["api_network", t.tApi]]
        .filter(([k]) => tm[k] !== undefined).map(([k, label]) => `${label} ${tm[k]} s`);
      rows.push(row(t.tTools, `${tm.tools} s` + (parts.length ? ` (${parts.join(" · ")}${tm.parallel ? `; ${t.tParallel}` : ""})` : ""), true));
    }
    if (item.network_ms !== undefined) rows.push(row(t.tNetwork, `${(item.network_ms / 1000).toFixed(1)} s`));
    const tools = item.tool_calls.length
      ? item.tool_calls.map(x => esc(`${x.name}(${JSON.stringify(x.args)})`) + (x.error ? ` - ${esc(x.error)}` : "")).join("<br>")
      : esc(t.noTools);
    return `<div class="card"><div class="card-title">${esc(t.costTitle)}</div>${rows.join("")}
      <details><summary>${esc(t.tools)}</summary><div class="tools mono">${tools}</div></details></div>`;
  }

  // The panel is rebuilt only when its data or the language changes (rebuilding it every second made the page flicker).
  function renderFacts() { $("factsBody").innerHTML = factsHtml(window.I18N[state.lang]); }

  function render() {
    const t = window.I18N[state.lang];
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    document.title = t.title;
    $("lang").value = state.lang;
    document.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = t[el.dataset.i18n]; });
    document.querySelectorAll("[data-i18n-ph]").forEach(el => { el.placeholder = t[el.dataset.i18nPh]; });
    $("samples").innerHTML = t.samplesList.map((s, i) => `<button type="button" data-i="${i}">${esc(s)}</button>`).join("");
    $("samples").querySelectorAll("button").forEach(b => {
      b.disabled = state.busy;
      b.onclick = () => ask(t.samplesList[Number(b.dataset.i)]);
    });
    $("limitsLive").textContent = state.limits ? t.limitsLive(state.limits) : "";
    $("welcome").hidden = state.items.length > 0;
    document.querySelectorAll(".chat .q, .chat .a").forEach(el => el.remove());
    // nosemgrep: typescript.react.security.audit.react-unsanitized-method.react-unsanitized-method -- itemHtml() escapes every value with esc()/md() before it is inserted
    for (const item of state.items) $("chat").insertAdjacentHTML("beforeend", itemHtml(item, t));
    const done = state.items.filter(x => x.card);
    const data = done.reduce((s, x) => s + x.card.data_usd, 0);
    const gem = done.reduce((s, x) => s + x.card.gemini_usd, 0);
    $("totals").textContent = done.length ? t.totals(done.length, data.toFixed(5), gem.toFixed(4)) : "";
    $("send").disabled = state.busy;
    $("chat").scrollTop = $("chat").scrollHeight;
  }

  function itemHtml(item, t) {
    let body;
    if (item.pending) body = `<div class="working">${esc(t.working(item.seconds || 0))}</div>`;
    else if (item.error) body = `<div class="error">${esc(t.errors[item.error] || t.errors.failed)}</div>`;
    else {
      const warn = item.checks && item.checks.pass === false ? `<div class="warn">${esc(t.checkWarn)}</div>` : "";
      body = `<div class="answer">${md(item.answer || "")}</div>${warn}${cardHtml(item, t)}`;
    }
    return `<div class="q">${esc(item.question)}</div><div class="a"><div class="avatar">AI</div><div class="a-body">${body}</div></div>`;
  }

  async function ask(question) {
    question = (question || "").trim();
    if (!question || state.busy) return;
    const item = { question, pending: true, seconds: 0 };
    state.items.push(item);
    state.busy = true;
    $("q").value = "";
    render();
    const started = Date.now();
    const useCache = $("useCache").checked;
    // While waiting, only the "Working… N s" text changes; a full render every second made the page flicker.
    const timer = setInterval(() => {
      item.seconds = Math.round((Date.now() - started) / 1000);
      const el = document.querySelector(".chat .working");
      if (el) el.textContent = window.I18N[state.lang].working(item.seconds); else render();
    }, 1000);
    try {
      const sent = performance.now();
      const res = await fetch("api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, use_cache: useCache }) });
      const body = await res.json().catch(() => ({}));
      const roundTrip = performance.now() - sent;
      if (res.ok) {
        Object.assign(item, body);
        // measured here: round trip minus the server's own handling time = network + Cloud Run front end
        if (typeof body.server_ms === "number") item.network_ms = Math.max(roundTrip - body.server_ms, 0);
      }
      else item.error = body.error || "failed";
    } catch (e) {
      item.error = "network";
    } finally {
      clearInterval(timer);
      item.pending = false;
      state.busy = false;
      render();
    }
  }

  $("lang").addEventListener("change", e => { state.lang = e.target.value; localStorage.setItem("lang", state.lang); render(); renderFacts(); });
  $("ask").addEventListener("submit", e => { e.preventDefault(); ask($("q").value); });
  render();
  renderFacts();
  fetch("api/config").then(r => (r.ok ? r.json() : null)).then(b => { if (b) { state.limits = b.limits; render(); } }).catch(() => {});
  fetch("api/facts").then(r => (r.ok ? r.json() : null)).then(b => { if (b) { state.facts = b; renderFacts(); } }).catch(() => {});
})();
