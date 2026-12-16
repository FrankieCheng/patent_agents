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

// Data API explorer: one patent number, one of the nine cases, the answer shown as tables plus the raw JSON.
// Calls go to this page's server (api/v1/...), which forwards them to the private patents API.
(function () {
  "use strict";

  const T = {
    en: {
      title: "Patent data API explorer",
      subtitle: "Nine patent data query cases on Google's public patent data · every answer shows its source, as-of date and cost",
      toChat: "← Agent demo", language: "Language", number: "Patent number", samples: "Samples", cases: "Case", go: "Run",
      welcome: "Type a patent number in any common form (CN110997668B, US 2017/0307297 A1, ZL201880047910.X, 15/984,855), pick a case and press Run. The answer shows where each value comes from, how fresh the data is and what the call cost.",
      note: "Values filled from another publication or a family member are labelled with their source. Legal events and examination history come from USPTO data for US patents.",
      resolved: "Answered for", match: "match", others: "other publications", asOf: "Data as of", build: "build",
      usage: "This call", queries: q => `${q} BigQuery quer${q === 1 ? "y" : "ies"}`, files: n => `${n} text file${n === 1 ? "" : "s"}`,
      processed: "read", cost: "est. cost", time: "time", raw: "Raw JSON", more: "Load more", shown: (a, b) => `${a} of ${b}`,
      working: "Working…", download: "Download XML", attribution: "Attribution",
      api: "API call", endpoint: "Endpoint", params: "Parameters", thisCall: "This call", value: "value", allowed: "allowed",
      def: "default", desc: "description", curl: "Try it (curl, demo endpoint on this site)", copy: "Copy", copied: "Copied",
      response: "Response (raw)", switchBadge: "switch", notRun: "Press Run to call the API.",
      demoNote: "Demo calls go through this page's server. In production, deploy behind your own domain with an API key.",
      added: (name, what) => `Added by switch "${name}": ${what}`, jump: "↓ Jump to the content added by the switch",
      removed: (name, what) => `Removed by switch "${name}": ${what}`,
      overview: "All endpoints", errorsTitle: "Error answers", tryIt: "Try",
      excludeWhat: "the patent's own family members are left out of the results",
      errors: { invalid_number: "Cannot read this number.", invalid_option: "Option not accepted.", not_in_dataset: "Not in the dataset.",
        cap: "The demo reached today's call limit.", failed: "The service did not answer. Try again.", network: "Could not reach the service." },
      candidates: "Did you mean",
      status: { extension: "Extension option", not_found: "not found", disabled: "switched off", unavailable: "unavailable now" },
      notUs: "Provided for US patents (USPTO data). Other patent offices can be added as an extension (e.g. EPO bulk data).",
      none: "None in this group.", links: (a, b, c) => `${a} of ${b} citation links · ${c} citing publications`,
      opt: { include_bookkeeping: "show bookkeeping events", context: "owner context", group: "group", method: "method",
        exclude_family: "leave out own family", part: "part", include_text: "include letter text" },
    },
    zh: {
      title: "专利数据 API 演示",
      subtitle: "基于 Google 公开专利数据的 9 个数据需求 · 每个结果都标明来源、数据日期和费用",
      toChat: "← 智能体演示", language: "语言", number: "专利号", samples: "示例", cases: "需求", go: "查询",
      welcome: "输入任意常见格式的专利号（CN110997668B、US 2017/0307297 A1、ZL201880047910.X、15/984,855），选择需求后点击查询。结果会标明每个值的来源、数据日期和本次调用费用。",
      note: "从同一申请的其他公开或同族专利补充的值都会标注来源。法律事件和审查记录来自美国专利的 USPTO 数据。",
      resolved: "查询对象", match: "匹配方式", others: "其他公开", asOf: "数据日期", build: "版本",
      usage: "本次调用", queries: q => `BigQuery 查询 ${q} 次`, files: n => `全文文件 ${n} 个`,
      processed: "读取", cost: "估计费用", time: "耗时", raw: "原始 JSON", more: "加载更多", shown: (a, b) => `${a} / ${b}`,
      working: "查询中…", download: "下载 XML", attribution: "数据来源声明",
      api: "API 调用", endpoint: "接口", params: "参数", thisCall: "本次调用", value: "取值", allowed: "可选值",
      def: "默认", desc: "说明", curl: "直接调用（curl，本页演示接口）", copy: "复制", copied: "已复制",
      response: "返回（原始数据）", switchBadge: "开关", notRun: "点击查询后显示本次调用。",
      demoNote: "演示调用经本页服务器转发。生产环境请部署在自有域名并配置 API 密钥。",
      added: (name, what) => `开关「${name}」新增：${what}`, jump: "↓ 跳到开关新增的内容",
      removed: (name, what) => `开关「${name}」移除：${what}`,
      overview: "全部接口", errorsTitle: "错误返回", tryIt: "试用",
      excludeWhat: "结果中不含本专利的同族成员",
      errors: { invalid_number: "无法识别该专利号。", invalid_option: "参数不被接受。", not_in_dataset: "数据集中没有该专利。",
        cap: "演示今日调用次数已达上限。", failed: "服务未响应，请重试。", network: "无法连接服务。" },
      candidates: "您是否要找",
      status: { extension: "可扩展", not_found: "未找到", disabled: "未开启", unavailable: "暂不可用" },
      notUs: "已提供美国专利数据（USPTO）。其他专利局的数据可作为扩展接入（如 EPO 批量数据）。",
      none: "该组没有结果。", links: (a, b, c) => `${a} / ${b} 条引用关系 · 施引公开 ${c} 件`,
      opt: { include_bookkeeping: "显示记账类事件", context: "权利人背景", group: "分组", method: "方法",
        exclude_family: "排除本同族", part: "部分", include_text: "包含审查意见全文" },
    },
  };

  const CASES = [
    { id: "timeline", n: 1, en: "Timeline and legal", zh: "专利时间线与法律信息", opts: [["include_bookkeeping", "check", false]] },
    { id: "holder", n: 2, en: "Holder", zh: "专利持有人", opts: [["context", "check", false]] },
    { id: "family", n: 3, en: "Family", zh: "同族检索", opts: [] },
    { id: "citations", n: 4, en: "Citations", zh: "引用情况检索", opts: [] },
    { id: "cited-by", n: 5, en: "Cited by", zh: "被引用情况", opts: [["group", ["all", "direct", "filing", "family"], "all"]] },
    { id: "similar", n: 6, en: "Similar", zh: "相似专利", opts: [["method", ["google", "vector"], "google"], ["exclude_family", "check", false]] },
    { id: "text", n: 7, en: "Description and claims", zh: "专利原文与权利要求", opts: [["part", ["claims", "description", "both"], "claims"]] },
    { id: "xml", n: 8, en: "XML", zh: "XML 格式专利获取", opts: [] },
    { id: "examination", n: 9, en: "Examination", zh: "审查意见与答复", opts: [["include_text", "check", false]] },
  ];
  const SAMPLES = ["US-10519146-B2", "CN110997668B", "EP 3630761", "ZL201880047910.X", "15/984,855", "JP2017005259A"];

  const LABELS = {
    application: ["Application", "申请"], application_events: ["Application events", "申请事件"], derived: ["From publication dates", "由公开日期得出"],
    us_events: ["US prosecution events", "美国审查事件"], legal_events: ["Legal events", "法律事件"], status_at_snapshot: ["Status (Mar 2025 snapshot)", "状态（2025年3月快照）"],
    priority_applications: ["Priority applications", "优先权申请"], applications_claiming_priority: ["Applications claiming priority", "要求本申请优先权的申请"],
    inventors: ["Inventors", "发明人"], assignee_as_last_published: ["Assignee as last published", "最近公开的权利人"], original: ["Original language", "原文"],
    english: ["English", "英文"], assignee_context: ["Owner context", "权利人背景"], family_owners: ["Owners of family members", "同族专利权利人"],
    by_country: ["By country", "按国家"], us_ownership_changes: ["US recorded ownership changes", "美国权利转移记录"], ownership_changes: ["Ownership changes", "权利转移"],
    members: ["Family members", "同族成员"], countries: ["Countries", "国家"], patent_citations: ["Patent citations", "专利引用"],
    non_patent_citations: ["Non-patent citations", "非专利引用"], doi_matching: ["DOI matching", "DOI 匹配"], direct: ["Cites this publication", "直接引用"],
    filing: ["Cites another publication of the same filing", "引用同一申请的其他公开"], family: ["Cites a family member", "引用同族成员"], summary: ["Summary", "汇总"],
    description: ["Description", "说明书"], claims: ["Claims", "权利要求"], events: ["Events", "事件"], office_actions: ["Office actions", "审查意见通知书"],
    examiner_citations: ["References cited by the examiner", "审查员引用文献"], responses: ["Applicant responses (dates)", "申请人答复（日期）"],
  };
  Object.assign(LABELS, {
    family: ["Cites a family member (citations from inside the family removed)", "引用同族成员（已去除同族内部引用）"],
    names: ["Names", "名称"], source: ["Source", "来源"], from_publication: ["From publication", "来源公开"], items: ["Results", "结果"],
    application_number: ["Application number", "申请号"], filing_date: ["Filing date", "申请日"], category: ["Category", "类别"],
    date: ["Date", "日期"], note: ["Note", "说明"], bookkeeping_hidden: ["Bookkeeping events hidden", "已隐藏的记账类事件"],
    method: ["Method", "方法"], total: ["Total", "总数"], family_id: ["Family ID", "同族 ID"], family_type: ["Family type", "同族类型"],
    family_source: ["Family source", "同族来源"], exclude_family: ["Own family left out", "排除本同族"], uspto_serial: ["USPTO serial", "美国申请序列号"],
    text_included: ["Letter text included", "含通知书全文"], chars: ["Characters", "字符数"], language: ["Language", "语言"], status: ["Status", "状态"],
    summary: ["Citation links per group", "各组引用关系数"], summary_citing_publications: ["Citing publications per group", "各组施引公开数"],
    label: ["Label", "标签"], publications: ["Publications", "公开"], kind: ["Kind", "文献类型"],
  });
  const COLS = {  // table column headers (a column "description" is an event text, not the patent description)
    application_number: ["application number", "申请号"], assignee_english: ["assignee (English)", "权利人（英文）"],
    assignee_original: ["assignee (original)", "权利人（原文）"], category: ["category", "类别"], category_label: ["category meaning", "类别说明"],
    cited_document: ["cited document", "引用文献"], cited_member: ["cited publication", "被引公开"], cited_publication: ["cited publication", "被引公开"],
    code: ["code", "代码"], country: ["country", "国家"], date: ["date", "日期"], description: ["description", "描述"], doc_code: ["document code", "文件代码"],
    doi: ["DOI", "DOI"], doi_source: ["DOI source", "DOI 来源"], event: ["event", "事件"], examiner_cited: ["cited by examiner", "审查员引用"],
    filing_date: ["filing date", "申请日"], from_publication: ["from publication", "来源公开"], kind: ["kind", "文献类型"], label: ["label", "标签"],
    legal_type: ["legal type", "法律类型"], link: ["link", "关系"], match_score: ["match score", "匹配分数"], name: ["name", "名称"],
    office_action_date: ["office action date", "审查意见日期"], office_action_id: ["office action ID", "审查意见 ID"], paragraph: ["paragraph", "条款"],
    passage: ["passage", "引用段落"], publication_number: ["publication number", "公开号"], publications: ["publications", "公开"],
    rejections: ["rejections", "驳回依据"], same_family: ["same family", "同族"], score: ["score", "分数"], source: ["source", "来源"],
    text: ["text", "全文"], type: ["type", "相关性类型"], type_label: ["type meaning", "类型说明"],
    publication_date: ["publication date", "公开日"], assignors: ["assignors", "转让人"], assignees: ["assignees", "受让人"],
    conveyance: ["conveyance", "转移类型"], recorded_date: ["recorded date", "登记日"], execution_date: ["execution date", "签署日"],
  };
  const VALUES = {
    this_publication: ["this publication", "本公开"], same_application: ["same filing", "同一申请"], family_member: ["family member", "同族成员"],
    google_family_id: ["Google family ID", "Google 同族 ID"], derived_from_publication_dates: ["from publication dates", "由公开日期得出"],
    google_patents_research: ["Google Patents Research data", "Google Patents 研究数据"],
    "google_patents_research embedding_v1": ["Google patent embedding (embedding_v1)", "Google 专利向量（embedding_v1）"],
    priority: ["priority", "优先权"], us_continuity: ["US continuity", "美国延续申请"], filed: ["filed", "申请"], published: ["published", "公开"],
    granted: ["granted", "授权"], legal: ["legal", "法律"], response: ["response", "答复"], bookkeeping: ["bookkeeping", "记账"], other: ["other", "其他"],
    simple: ["simple", "简单同族"], none: ["none", "无"],
    // legal types (event_codes), sources, match kinds: plain words instead of codes (validation, 4 Dec)
    abandonment: ["abandonment", "放弃"], maintenance_fee: ["maintenance fee", "年费"], reexamination: ["reexamination", "再审查"],
    entity_status: ["entity status (fee size)", "申请人类型（费用等级）"], terminal_disclaimer: ["terminal disclaimer", "期限放弃声明"],
    term_adjustment: ["patent term adjustment", "专利期限调整"], certificate_of_correction: ["certificate of correction", "更正证书"],
    term_extension: ["patent term extension", "专利期限延长"], withdrawal: ["withdrawal", "撤回"], expiry: ["expiry", "届满"],
    reissue: ["reissue", "再颁"], grant: ["grant", "授权"],
    google: ["Google patent data", "Google 专利数据"], uspto_peds: ["USPTO events (PEDS)", "USPTO 审查事件（PEDS）"],
    office_actions: ["USPTO office actions", "USPTO 审查意见"], uspto_office_actions: ["USPTO office actions", "USPTO 审查意见"],
    examiner_citations: ["USPTO examiner citations", "USPTO 审查员引用"], uspto_office_actions_citations: ["USPTO examiner citations", "USPTO 审查员引用"],
    uspto_assignment: ["USPTO assignments", "USPTO 权利转移"], uspto_oce_assignment: ["USPTO assignments", "USPTO 权利转移"],
    openalex: ["OpenAlex", "OpenAlex"],
    exact: ["exact number", "完整号码"], number_without_kind: ["number without kind code", "不带类型代码的号码"],
    application_number: ["application number", "申请号"], uspto_serial: ["US serial number", "美国申请序列号"],
  };
  const NOTES_ZH = {
    "DOIs as written in the citation text": "DOI 取自引用原文",
    "dates of applicant replies, from USPTO events": "申请人答复日期，取自 USPTO 事件",
    "USPTO recorded transfers, data to about 2016.": "USPTO 权利转移登记，数据至约 2016 年。",
  };
  const val = v => (typeof v === "string" && VALUES[v] ? VALUES[v][state.lang === "zh" ? 1 : 0] : v);
  const colLabel = c => (COLS[c] ? COLS[c][state.lang === "zh" ? 1 : 0] : c.replace(/_/g, " "));
  const noteText = n => (state.lang === "zh" && NOTES_ZH[n] ? NOTES_ZH[n] : n);
  const isStatus = v => v && typeof v === "object" && !Array.isArray(v) && v.status && Object.keys(v).every(k => ["status", "note", "method"].includes(k));
  const LONG = new Set(["text"]);

  const state = { lang: localStorage.getItem("lang") || "en", case: "timeline", last: null, req: 0, ref: null, vals: {} };  // vals: options the user set, kept across language and case changes
  const $ = id => document.getElementById(id);
  const t = () => T[state.lang];
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined && text !== null) e.textContent = String(text); return e; };
  const label = k => (LABELS[k] ? LABELS[k][state.lang === "zh" ? 1 : 0] : k.replace(/_/g, " "));

  function applyText() {
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    document.querySelectorAll("[data-x]").forEach(e => { e.textContent = t()[e.dataset.x]; });
    $("lang").value = state.lang;
    renderCases();
    if (state.last) render(state.last); else renderApi(null);
  }

  function renderCases() {
    const box = $("cases"); box.replaceChildren();
    CASES.forEach(c => {
      const b = el("button", "case" + (c.id === state.case ? " on" : ""), `${c.n}. ${c[state.lang] || c.en}`);
      b.type = "button";
      b.addEventListener("click", () => { state.case = c.id; renderCases(); renderApi(null); });
      box.appendChild(b);
    });
    const opts = $("options"); opts.replaceChildren();
    CASES.find(c => c.id === state.case).opts.forEach(([name, kind, def]) => {
      const row = el("label", "opt");
      const text = el("span", null, t().opt[name] || name);
      if (kind === "check") {
        const i = el("input"); i.type = "checkbox"; i.id = "o_" + name; i.checked = state.vals[name] !== undefined ? state.vals[name] : def;
        row.append(i, text);
      } else {
        const s = el("select"); s.id = "o_" + name;
        const cur = state.vals[name] !== undefined ? state.vals[name] : def;
        kind.forEach(v => { const o = el("option", null, v); o.value = v; if (v === cur) o.selected = true; s.appendChild(o); });
        row.append(text, s);
      }
      row.addEventListener("change", () => {
        const e = $("o_" + name); state.vals[name] = kind === "check" ? e.checked : e.value;
        renderApi(null);
      });
      opts.appendChild(row);
    });
  }

  function params() {
    const p = new URLSearchParams();
    CASES.find(c => c.id === state.case).opts.forEach(([name, kind]) => {
      const e = $("o_" + name); if (!e) return;
      p.set(name, kind === "check" ? String(e.checked) : e.value);
    });
    return p;
  }

  // kase / opts: the case and options of the query being paged (not whatever is selected now)
  function url(num, extra, kase, opts) {
    const p = new URLSearchParams(opts || params()); if (extra) Object.entries(extra).forEach(([k, v]) => p.set(k, v));
    const q = p.toString();
    return `api/v1/patents/${encodeURIComponent(num)}/${kase || state.case}${q ? "?" + q : ""}`;
  }

  async function run(ev) {
    if (ev) ev.preventDefault();
    const num = $("num").value.trim(); if (!num) return;
    const out = $("out"); out.replaceChildren(el("div", "working", t().working));
    const started = performance.now();
    const kase = state.case, opts = params().toString(), req = ++state.req;  // a newer query wins over a slower older one
    try {
      const res = await fetch(url(num, null, kase, opts));
      const ms = Math.round(performance.now() - started);
      if (req !== state.req) return;
      if (kase === "xml" && res.ok) {
        const h = k => res.headers.get(k);
        state.last = { xml: await res.text(), ms, num, kase, opts, status: res.status, headers: { build: h("x-build-id"), asOf: h("x-data-as-of"), attribution: h("x-attribution"),
          queries: Number(h("x-bigquery-queries") || 0), bytes: Number(h("x-bigquery-bytes-processed") || 0), cost: Number(h("x-cost-usd-estimate") || 0),
          files: Number(h("x-text-files-read") || 0) } };
      } else {
        const body = await res.json().catch(() => ({ error: "failed" }));
        state.last = res.ok ? { body, ms, num, kase, opts, status: res.status } : { error: body, ms, num, kase, opts, status: res.status };
      }
    } catch (e) { if (req !== state.req) return; state.last = { error: { error: "network" } }; }
    render(state.last);
  }

  function render(r) {
    const out = $("out"); out.replaceChildren();
    if (r.error) {
      const box = el("div", "error", t().errors[r.error.error] || r.error.error);
      if (r.error.hint) box.appendChild(el("div", "muted", r.error.hint));
      if (r.error.candidates && r.error.candidates.length) {
        const c = el("div", "chips"); c.appendChild(el("span", "muted", t().candidates + ": "));
        r.error.candidates.forEach(n => { const b = el("button", "chip mono", n); b.type = "button"; b.addEventListener("click", () => { $("num").value = n; run(); }); c.appendChild(b); });
        box.appendChild(c);
      }
      out.appendChild(box); renderApi(r); return;
    }
    if (r.xml) {
      const head = el("div", "xhead");
      head.append(el("div", null, `${t().build} ${r.headers.build || ""} · ${t().asOf} ${r.headers.asOf || ""} · ${r.xml.length.toLocaleString()} chars`));
      head.append(el("div", "usage", `${t().usage}: ${t().queries(r.headers.queries)}, ${t().processed} ${(r.headers.bytes / 1e6).toFixed(1)} MB, ${t().cost} $${r.headers.cost.toFixed(5)} · ${t().files(r.headers.files)} · ${t().time} ${r.ms} ms`));
      const a = el("a", "navlink", t().download);
      a.href = URL.createObjectURL(new Blob([r.xml], { type: "application/xml" })); a.download = r.num.replace(/[^A-Za-z0-9-]/g, "_") + ".xml";
      head.appendChild(a); out.appendChild(head);
      out.appendChild(el("pre", "xml mono", r.xml.slice(0, 20000) + (r.xml.length > 20000 ? "\n…" : "")));
      if (r.headers.attribution) out.appendChild(el("p", "attr", r.headers.attribution));
      renderApi(r);
      return;
    }
    const b = r.body;
    out.appendChild(header(b, r.ms));
    if (b.warnings && b.warnings.length) b.warnings.forEach(w => out.appendChild(el("div", "warn", w)));
    const data = el("div", "xdata"); renderObj(b.data || {}, data, 0); out.appendChild(data);
    applySwitches(data, r.kase, r.opts);
    const firstAdded = data.querySelector(".switch-tag, section.added, tr.added, td.added");
    if (firstAdded) {
      const j = el("button", "jump", t().jump); j.type = "button";
      j.addEventListener("click", () => firstAdded.scrollIntoView({ behavior: "smooth", block: "start" }));
      out.querySelector(".xhead").appendChild(j);
    }
    out.appendChild(el("p", "attr", `${t().attribution}: ${b.attribution}`));
    renderApi(r);
  }

  function header(b, ms) {
    const h = el("div", "xhead");
    const rs = b.resolved || {};
    const line1 = el("div");
    line1.append(el("span", null, t().resolved + " "), el("strong", "mono", rs.publication_number || "—"), el("span", "muted", ` (${t().match}: ${val(rs.match)})`));
    h.appendChild(line1);
    if (rs.other_matches && rs.other_matches.length) h.appendChild(el("div", "muted", `${t().others}: ${rs.other_matches.join(", ")}`));
    const asof = Object.entries(b.as_of || {}).map(([k, v]) => `${val(k)} ${v}`).join(" · ");
    h.appendChild(el("div", "muted", `${t().asOf}: ${asof} · ${t().build} ${b.build_id}`));
    const u = (b.usage || {}).bigquery || {};
    const mb = ((u.bytes_processed || 0) / 1e6).toFixed(1);
    h.appendChild(el("div", "usage", `${t().usage}: ${t().queries(u.queries || 0)}, ${t().processed} ${mb} MB, ${t().cost} $${(u.cost_usd_estimate || 0).toFixed(5)} · ${t().files((b.usage || {}).text_files_read || 0)} · ${t().time} ${ms} ms`));
    return h;
  }

  function isBlock(v) { return v && typeof v === "object" && !Array.isArray(v) && Array.isArray(v.items) && "total" in v; }

  function renderObj(o, parent, depth) {
    if (o && o.status && Object.keys(o).every(k => ["status", "note", "method"].includes(k))) { parent.appendChild(badge(o)); return; }
    if (depth === 0) {  // one compact line for the single values at the top (method, total, source, family id...)
      const flat = Object.entries(o).filter(([, v]) => v !== null && v !== undefined && typeof v !== "object");
      if (flat.length) {
        const sec = el("section", "sec facts-line"); sec.dataset.key = "_facts";
        flat.forEach(([k, v]) => { const f = el("span", "fact-kv"); f.append(el("span", "muted", label(k) + ": "), el("span", "mono", String(val(v)))); sec.appendChild(f); });
        parent.appendChild(sec);
      }
      o = Object.fromEntries(Object.entries(o).filter(([, v]) => v === null || typeof v === "object"));
      const objs = Object.entries(o).filter(([, v]) => v !== null && v !== undefined);
      if (objs.length > 1 && objs.every(([, v]) => isStatus(v)) && new Set(objs.map(([, v]) => v.status + "|" + v.note)).size === 1) {
        const sec = el("section", "sec"); sec.dataset.key = "_status";
        sec.appendChild(el("h3", null, objs.map(([k]) => label(k)).join(" · ")));
        sec.appendChild(badge(objs[0][1])); parent.appendChild(sec); return;  // e.g. case 9 for a non-US patent: one line, not four
      }
    }
    Object.entries(o).forEach(([k, v]) => {
      if (v === null || v === undefined) return;
      const sec = el("section", depth === 0 ? "sec" : "sub"); sec.dataset.key = k;
      sec.appendChild(el(depth === 0 ? "h3" : "h4", null, label(k)));
      if (isBlock(v)) sec.appendChild(block(v, k));
      else if (Array.isArray(v)) sec.appendChild(v.length && typeof v[0] === "object" ? table(v) : el("div", null, v.join(", ") || "—"));
      else if (typeof v === "object") { if (v.status && !v.text) sec.appendChild(badge(v)); else if ("text" in v) sec.appendChild(textBox(v)); else renderObj(v, sec, depth + 1); }
      else sec.appendChild(el("div", "mono", val(v)));
      parent.appendChild(sec);
    });
  }

  function badge(v) {
    const d = el("div", "badge " + v.status, t().status[v.status] || v.status);
    const note = v.status === "extension" ? t().notUs : noteText(v.note);  // positive wording, both languages
    if (note) d.appendChild(el("span", "muted", " · " + note));
    return d;
  }

  function textBox(v) {
    const d = el("div");
    const meta = Object.entries(v).filter(([k]) => k !== "text").map(([k, x]) => `${label(k)}: ${val(x)}`).join(" · ");
    d.appendChild(el("div", "muted", meta));
    const det = el("details", "longtext"); det.appendChild(el("summary", null, (v.text || "").slice(0, 300) + "…"));
    det.appendChild(el("pre", "wrap", v.text)); d.appendChild(det);
    return d;
  }

  function block(v, key) {
    const d = el("div", "block");
    const extra = Object.entries(v).filter(([k]) => !["items", "total", "offset", "next_page_token", "label", "citing_publications"].includes(k) && v[k] !== null && typeof v[k] !== "object");
    const tail = extra.length ? " · " + extra.map(([k, x]) => `${label(k)}: ${noteText(val(x))}`).join(" · ") : "";
    const pubs = v.citing_publications;
    const count = (a, b) => (pubs !== undefined && pubs !== b ? t().links(a, b, pubs) : t().shown(a, b)) + tail;
    if (!v.total && !v.items.length) { d.appendChild(el("div", "muted", t().none + tail)); return d; }
    const info = el("div", "muted", count(v.items.length, v.total));
    d.appendChild(info);
    const tbl = table(v.items); d.appendChild(tbl);
    if (v.next_page_token) {
      const btn = el("button", "more", t().more); btn.type = "button";
      let token = v.next_page_token, shown = v.items.length;
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        const res = await fetch(url(state.last.num, { page_token: token }, state.last.kase, state.last.opts));
        const body = await res.json();
        const next = findBlock(body.data);
        if (!res.ok || !next) { btn.textContent = t().errors.failed; return; }
        appendRows(tbl, next.items); shown += next.items.length;
        applySwitches($("out"), state.last.kase, state.last.opts, true);
        info.textContent = count(shown, next.total);
        token = next.next_page_token; btn.disabled = !token; if (!token) btn.remove();
      });
      d.appendChild(btn);
    }
    return d;
  }

  function findBlock(o) {
    if (!o || typeof o !== "object") return null;
    if (isBlock(o)) return o;
    for (const v of Object.values(o)) { const f = findBlock(v); if (f) return f; }
    return null;
  }

  function obj(x) {  // one object inside a cell, e.g. a publication or a rejection
    if (x === null || typeof x !== "object") return String(x);
    if (x.label) return x.label;
    if (x.publication_number) return x.publication_number + ([x.kind, x.date].filter(Boolean).length ? ` (${[x.kind, x.date].filter(Boolean).join(", ")})` : "");
    if (x.name) return x.name + (x.country ? ` (${x.country})` : "");
    return Object.values(x).filter(y => y !== null && y !== undefined && y !== "").join(" ");
  }
  function cell(v) {
    if (v === null || v === undefined || v === "") return "—";
    if (Array.isArray(v)) return v.length ? v.map(obj).join("; ") : "—";
    if (typeof v === "object") return obj(v);
    if (typeof v === "boolean" && state.lang === "zh") return v ? "是" : "否";
    return String(val(v));
  }

  function table(rows) {
    const tbl = el("table", "xt");
    if (!rows.length) { tbl.appendChild(el("caption", "muted", "—")); return tbl; }
    const empty = x => x === null || x === undefined || x === "" || (Array.isArray(x) && !x.length);
    const cols = []; rows.forEach(r => Object.keys(r).forEach(k => { if (!cols.includes(k)) cols.push(k); }));
    const shownCols = cols.filter(c => rows.some(r => !empty(r[c])));  // leave out columns with no value in any row
    tbl.dataset.cols = JSON.stringify(shownCols.length ? shownCols : cols);
    const tr = el("tr"); JSON.parse(tbl.dataset.cols).forEach(c => tr.appendChild(el("th", "col-" + c, colLabel(c)))); tbl.appendChild(tr);
    appendRows(tbl, rows);
    return tbl;
  }

  function appendRows(tbl, rows) {
    const cols = JSON.parse(tbl.dataset.cols || "[]");
    rows.forEach(r => {
      const tr = el("tr"); if (r.category) tr.dataset.category = r.category;
      cols.forEach(c => {
        const v = r[c];
        if (LONG.has(c) && typeof v === "string" && v.length > 200) {
          const td = el("td", "col-" + c); const det = el("details"); det.appendChild(el("summary", null, v.slice(0, 160) + "…"));
          det.appendChild(el("pre", "wrap", v)); td.appendChild(det); tr.appendChild(td);
        } else tr.appendChild(el("td", "col-" + c + (/number|publication|application|doi|cited_member/.test(c) ? " mono" : ""), cell(v)));
      });
      tbl.appendChild(tr);
    });
  }

  // ---- switches: highlight what an option that is on adds to the answer ----
  function refParam(kase, name) {
    const e = state.ref && state.ref.endpoints[kase];
    return e ? e.params.find(p => p.name === name) : null;
  }
  const zh = () => state.lang === "zh";
  const epText = (e, f) => (zh() && e.zh && e.zh[f] ? e.zh[f] : e[f]);
  const prmText = (e, prm) => (zh() && e.zh && e.zh.params[prm.name] ? e.zh.params[prm.name] : prm.description);
  function what(kase, name) {
    const p = refParam(kase, name), e = state.ref && state.ref.endpoints[kase];
    return p ? prmText(e, p).replace(/^Switch( \(vector only\))?\.\s*/, "").replace(/^开关(（仅向量检索）)?。/, "") : "";
  }
  function tag(container, kase, name, extra, removed) {
    if (!container || container.querySelector(":scope > .switch-tag[data-sw='" + name + "']")) return;
    const d = el("div", "switch-tag", t()[removed ? "removed" : "added"](t().opt[name] || name, extra || what(kase, name)));
    d.dataset.sw = name;
    const h = container.querySelector(":scope > h3, :scope > h4");
    if (h) h.after(d); else container.prepend(d);
  }
  function applySwitches(root, kase, optsStr, rowsOnly) {
    const o = new URLSearchParams(optsStr || "");
    const on = n => o.get(n) === "true";
    if (kase === "timeline" && on("include_bookkeeping")) {
      const rows = root.querySelectorAll("tr[data-category='bookkeeping']");
      rows.forEach(r => r.classList.add("added"));
      if (!rowsOnly) {  // one banner, on the first section with bookkeeping rows (rows are outlined in both)
        const sec = ["application_events", "legal_events"].map(k => root.querySelector(`section[data-key='${k}']`))
          .find(x => x && x.querySelector("tr[data-category='bookkeeping']"));
        if (sec) tag(sec, kase, "include_bookkeeping");
      }
    }
    if (kase === "holder" && on("context")) {
      const sec = root.querySelector("section[data-key='assignee_context']");
      if (sec) { sec.classList.add("added"); if (!rowsOnly) tag(sec, kase, "context"); }
    }
    if (kase === "similar" && o.get("method") === "vector") {
      root.querySelectorAll(".col-score").forEach(c => c.classList.add("added"));
      const sec = root.querySelector("section[data-key='items']");
      if (sec && !rowsOnly) {
        // each banner goes right under the heading, so add the second one first: "method" ends up on top
        if (on("exclude_family")) tag(sec, kase, "exclude_family", t().excludeWhat, true);
        tag(sec, kase, "method", state.lang === "zh" ? "向量检索结果及相似度分数（score）" : "embedding search results with a similarity score");
      }
    }
    if (kase === "examination" && on("include_text")) {
      root.querySelectorAll("section[data-key='office_actions'] .col-text").forEach(c => c.classList.add("added"));
      const sec = root.querySelector("section[data-key='office_actions']");
      if (sec && !rowsOnly) tag(sec, kase, "include_text");
    }
  }

  // ---- API panel: endpoint, parameters, this call, curl, raw response ----
  function currentValues() {
    const v = { number: $("num").value.trim() };
    new URLSearchParams(params().toString()).forEach((val, k) => { v[k] = val; });
    return v;
  }
  function renderApi(r) {
    const box = $("api"); box.replaceChildren();
    const kase = (r && r.kase) || state.case;
    const e = state.ref && state.ref.endpoints[kase];
    box.appendChild(el("h3", null, t().api));
    if (state.ref) box.appendChild(overview(kase));
    if (!e) { box.appendChild(el("div", "muted", "—")); return; }
    box.appendChild(el("div", "muted", epText(e, "summary")));
    const ep = el("div", "endpoint mono"); ep.append(el("span", "verb", e.method), el("span", null, " " + e.path)); box.appendChild(ep);
    box.appendChild(el("p", "apidesc", epText(e, "description")));
    box.appendChild(el("h4", null, t().params));
    const vals = r ? Object.fromEntries(new URLSearchParams(r.opts || "")) : currentValues();
    if (r) vals.number = r.num;
    const tbl = el("table", "xt ptable");
    const hr = el("tr"); [e.params.length ? (zh() ? "参数" : "name") : "", t().value, t().allowed, t().def].forEach(h => hr.appendChild(el("th", null, h))); tbl.appendChild(hr);
    e.params.forEach(p => {
      const tr = el("tr"); if (p.switch) tr.classList.add("is-switch");
      const name = el("td", "mono", p.name); if (p.switch) name.appendChild(el("span", "swbadge", t().switchBadge));
      const sent = vals[p.name] !== undefined ? vals[p.name] : "—";
      tr.append(name, el("td", "mono", sent), el("td", null, p.enum ? p.enum.join(" | ") : (p.type || "")), el("td", "mono", p.default === null || p.default === undefined ? "—" : String(p.default)));
      tbl.appendChild(tr);
      const dr = el("tr", "pdesc"); const dd = el("td", null, prmText(e, p)); dd.colSpan = 4; dr.appendChild(dd); tbl.appendChild(dr);
    });
    box.appendChild(tbl);
    if (state.ref.errors) {
      const det = el("details", "errs"); det.appendChild(el("summary", null, t().errorsTitle));
      const et = el("table", "xt ptable");
      Object.entries(zh() && state.ref.errors_zh ? state.ref.errors_zh : state.ref.errors).forEach(([code, d]) => { const tr = el("tr"); tr.append(el("td", "mono code", code), el("td", null, d)); et.appendChild(tr); });
      det.appendChild(et); box.appendChild(det);
    }
    box.appendChild(el("h4", null, t().thisCall));
    if (!r) { box.appendChild(el("div", "muted", t().notRun)); return; }
    const qs = r.opts ? "?" + r.opts : "";
    const path = e.path.replace("{number}", encodeURIComponent(r.num));
    box.appendChild(el("div", "mono callline", `${e.method} ${path}${qs}  →  ${r.status || "—"} · ${r.ms} ms`));
    box.appendChild(el("div", "muted", t().curl));
    const cmd = `curl -s "${location.origin}${location.pathname.replace(/[^/]*$/, "")}api${path}${qs}"`;
    const pre = el("pre", "mono curl", cmd); box.appendChild(pre);
    const cp = el("button", "more", t().copy); cp.type = "button";
    cp.addEventListener("click", () => { navigator.clipboard.writeText(cmd).then(() => { cp.textContent = t().copied; }); });
    box.appendChild(cp);
    box.appendChild(el("p", "muted", t().demoNote));
    const raw = el("details", "raw"); raw.appendChild(el("summary", null, t().response));
    const body = r.xml ? r.xml.slice(0, 50000) : JSON.stringify(r.body || r.error, null, 2).slice(0, 200000);
    raw.appendChild(el("pre", "mono", body)); box.appendChild(raw);
  }

  // all endpoints: case rows pick that case; meta and resolve can be tried right here (they need no case options)
  function overview(kase) {
    const det = el("details", "overview"); det.open = true;
    det.appendChild(el("summary", null, t().overview));
    const list = el("ul", "eplist");
    const keys = ["meta", "resolve", ...CASES.map(c => c.id)].filter(k => state.ref.endpoints[k]);
    keys.forEach(k => {
      const ep = state.ref.endpoints[k];
      const li = el("li", "ep" + (k === kase ? " on" : ""));
      const tail = ep.path.replace("/v1/patents/{number}", "…").replace(/:path/g, "");
      li.append(el("span", "verb", ep.method), el("span", "mono eppath", " " + tail + " "), el("span", "muted", epText(ep, "summary")));
      const c = CASES.find(x => x.id === k);
      if (c) {
        li.classList.add("pick");
        li.addEventListener("click", () => { state.case = k; renderCases(); renderApi(null); });
      } else {
        const b = el("button", "more try", t().tryIt); b.type = "button";
        const res = el("pre", "mono tryout"); res.hidden = true;
        b.addEventListener("click", async ev => {
          ev.stopPropagation();
          const num = $("num").value.trim();
          const path = k === "meta" ? "api/v1/meta" : `api/v1/resolve/${encodeURIComponent(num)}`;
          res.hidden = false; res.textContent = t().working;
          try {
            const r = await fetch(path); const j = await r.json().catch(() => ({}));
            res.textContent = `GET ${path.slice(3)} → ${r.status}\n` + JSON.stringify(j, null, 2).slice(0, 20000);
          } catch (e) { res.textContent = t().errors.network; }
        });
        li.append(b, res);
      }
      list.appendChild(li);
    });
    det.appendChild(list);
    return det;
  }

  SAMPLES.forEach(s => { const b = el("button", "chip mono", s); b.type = "button"; b.addEventListener("click", () => { $("num").value = s; }); $("samples").appendChild(b); });
  $("lang").addEventListener("change", e => { state.lang = e.target.value; localStorage.setItem("lang", state.lang); applyText(); });
  $("form").addEventListener("submit", run);
  applyText();
  fetch("api_reference.json").then(r => (r.ok ? r.json() : null)).then(j => { state.ref = j; if (state.last) render(state.last); else renderApi(null); }).catch(() => {});
})();
