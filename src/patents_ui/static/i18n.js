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

// Interface text in English and Chinese. Answers are written by the agent in the language of the question.
window.I18N = {
  en: {
    title: "Patent data service",
    subtitle: "173.5M patents on Google Cloud · every answer shows its real cost and size",
    language: "Language",
    samples: "Sample questions",
    limits: "Patents are found by publication number (e.g. US-10519146-B2). Claims and description exist for US patents only. No topic or keyword search. Each question is answered on its own.",
    welcome: "Ask about a patent by its publication number, or click a sample question (drug-discovery patents). Under each answer you will see what it really cost and how much data it read.",
    placeholder: "Ask about a patent by its publication number…",
    send: "Ask",
    footnote: "Demo. Questions are logged to run the demo. Costs are list prices; free tiers not deducted.",
    working: s => `Working… ${s} s`,
    costTitle: "Cost and size of this answer",
    bq: "BigQuery read (our lightweight table)", pub: "Same request on Google's public table", gcs: "Cloud Storage read",
    ans: "Answer size", gem: "Agent (Gemini)", time: "Time", tools: "Tool calls",
    none: "not used", cached: "served from 24-hour cache, nothing billed",
    times: x => `${x}× more`, files: n => (n === 1 ? "1 file" : `${n} files`), toChina: (usd, gib) => `est. US → China $${usd} (list price${gib ? ` $${gib}/GiB` : ""}, not measured)`, tokens: "tokens",
    noTools: "no tool was needed",
    checkWarn: "Note: a number in this answer does not match the measured values. Trust the card below.",
    totals: (n, d, g) => `This session: ${n} question${n === 1 ? "" : "s"} · data $${d} · agent $${g}`,
    errors: {
      empty: "Please type a question.",
      too_long: "The question is too long (500 characters at most).",
      rate: "Too many questions from you in a short time. Please wait a few minutes.",
      cap: "The demo has reached today's question limit. Please try again tomorrow.",
      failed: "The agent could not answer this question. Please try again.",
      network: "Could not reach the service. Please check your connection and try again."
    },
    samplesList: [
      "What is patent US-10519146-B2 about, and what did the lookup cost?",
      "Show the Chinese title and abstract of CN-110997668-B and the cost of the lookup.",
      "Show the first claim of US-8946235-B2, and say how the text was read and what it cost.",
      "Look up US-8354509-B2, CN-102131828-B and CN-103702990-B and tell me the total BigQuery cost."
    ],
    useCache: "Use BigQuery's 24-hour cache (off by default, so each answer shows the first-time cost and speed)",
    skipped: "cache skipped (first-time run)",
    nowCached: "not in cache yet: billed, now cached for 24 hours",
    timeServer: "Time on the server",
    tAgent: "Gemini thinking and writing", tTools: "Tool time", tBq: "BigQuery", tGcs: "Cloud Storage", tApi: "API + network",
    tNetwork: "Network + Cloud Run front end (measured in your browser)",
    tParallel: "parallel calls: parts are summed",
    na: "not available",
    fSources: "Prices:",
    limitsLive: l => `Demo limits: ${l.daily_questions} questions and $${l.daily_usd} a day per running server (counters restart when the server restarts); ${l.max_question_chars} characters per question.` +
      (l.per_visitor > 0 ? ` Each visitor: ${l.per_visitor} questions per ${l.window_min} minutes.` : ""),
    factsTitle: "Data behind this demo: sizes and base cost",
    factsMissing: "Sizes are not available right now.",
    fPublic: "Google's public patent table (BigQuery)",
    fPublicNote: "Pay per query: a lookup here reads whole columns.",
    fPublicLookup: (a, ua, b, ub) => `One lookup reads ${a} ($${ua}); with the abstract ${b} ($${ub})`,
    fOurs: "Our lightweight table (BigQuery)",
    fFiles: "Full text, one file per patent (Cloud Storage)",
    fRows: n => `${(n / 1e6).toFixed(1)} million patents`,
    fCompressed: x => `${x} compressed`,
    fStorage: usd => `Storage about $${usd} a month`,
    fLookup: (x, usd) => `An uncached lookup bills at least ${x} ($${usd}; BigQuery's 10 MB minimum)`,
    fFileCount: n => `${(n / 1e6).toFixed(1)} million US patents`,
    fFileRead: usd => `One file read $${usd}`,
    fNote: d => `List prices as of ${d}; free tiers not deducted. The API scales to zero (no cost when idle); this page keeps one warm instance (about $13 a month). The agent (Gemini) cost of each answer is shown under it.`
  },
  zh: {
    title: "专利数据服务",
    subtitle: "Google Cloud 上的 1.735 亿件专利 · 每个回答都显示实际费用和数据量",
    language: "语言",
    samples: "示例问题",
    limits: "按专利公开号查询（例如 US-10519146-B2）。权利要求和说明书仅美国专利有。不支持按主题或关键词搜索。每个问题单独回答。",
    welcome: "输入专利公开号提问，或点击左侧的示例问题（药物研发专利）。每个回答下方都会显示这次查询的实际费用和读取的数据量。",
    placeholder: "输入专利公开号进行查询…",
    send: "提问",
    footnote: "演示版。为运行演示会记录提问内容。费用按目录价计算，未扣除免费额度。",
    working: s => `处理中… ${s} 秒`,
    costTitle: "本次回答的费用与数据量",
    bq: "BigQuery 读取（我们的轻量表）", pub: "同一查询在 Google 公共表上", gcs: "Cloud Storage 读取",
    ans: "回答大小", gem: "助手 (Gemini)", time: "耗时", tools: "工具调用",
    none: "未使用", cached: "命中 24 小时缓存，未计费",
    times: x => `${x} 倍`, files: n => `${n} 个文件`, toChina: (usd, gib) => `估算 美国 → 中国 $${usd}（目录价${gib ? ` $${gib}/GiB` : ""}，未实测）`, tokens: "tokens",
    noTools: "无需调用工具",
    checkWarn: "注意：本回答中有数字与实测值不符，请以下方卡片为准。",
    totals: (n, d, g) => `本次会话：${n} 个问题 · 数据费用 $${d} · 助手费用 $${g}`,
    errors: {
      empty: "请输入问题。",
      too_long: "问题太长（最多 500 个字符）。",
      rate: "您在短时间内提问过多，请几分钟后再试。",
      cap: "演示已达到今日提问上限，请明天再试。",
      failed: "助手未能回答这个问题，请重试。",
      network: "无法连接服务，请检查网络后重试。"
    },
    samplesList: [
      "专利 US-10519146-B2 讲的是什么？这次查询花了多少钱？",
      "请查询专利 CN-110997668-B 的中文标题和摘要，并说明这次查询的费用。",
      "显示 US-8946235-B2 的第一项权利要求，并说明文本如何读取、花了多少钱。",
      "查询 US-8354509-B2、CN-102131828-B 和 CN-103702990-B，并告诉我 BigQuery 总费用。"
    ],
    useCache: "使用 BigQuery 24 小时缓存（默认关闭，每个回答都显示首次查询的费用和速度）",
    skipped: "未使用缓存（首次查询）",
    nowCached: "缓存中尚无：已计费，现已缓存 24 小时",
    timeServer: "服务器耗时",
    tAgent: "Gemini 思考与生成", tTools: "工具耗时", tBq: "BigQuery", tGcs: "Cloud Storage", tApi: "API + 网络",
    tNetwork: "网络及 Cloud Run 前端耗时（浏览器实测）",
    tParallel: "并行调用：各部分为累计值",
    na: "暂无数据",
    fSources: "价格来源：",
    limitsLive: l => `演示限额：每个运行中的服务器每天 ${l.daily_questions} 个问题、$${l.daily_usd}（服务器重启后计数归零）；每个问题最多 ${l.max_question_chars} 个字符。` +
      (l.per_visitor > 0 ? `每位访客每 ${l.window_min} 分钟最多 ${l.per_visitor} 个问题。` : ""),
    factsTitle: "演示背后的数据：数据量与基础费用",
    factsMissing: "暂时无法获取数据量。",
    fPublic: "Google 公共专利表（BigQuery）",
    fPublicNote: "按查询计费：在这里点查会读取整列数据。",
    fPublicLookup: (a, ua, b, ub) => `一次点查读取 ${a}（$${ua}）；含摘要 ${b}（$${ub}）`,
    fOurs: "我们的轻量元数据表（BigQuery）",
    fFiles: "全文，每件专利一个文件（Cloud Storage）",
    fRows: n => `${(n / 1e8).toFixed(3)} 亿件专利`,
    fCompressed: x => `压缩后 ${x}`,
    fStorage: usd => `存储费约每月 $${usd}`,
    fLookup: (x, usd) => `未命中缓存的点查最少计费 ${x}（$${usd}；BigQuery 10 MB 最小计费）`,
    fFileCount: n => `${(n / 1e4).toFixed(0)} 万件美国专利`,
    fFileRead: usd => `读取一个文件 $${usd}`,
    fNote: d => `目录价，截至 ${d}；未扣除免费额度。API 空闲时缩容到零（无闲置费用）；本页面保持一个常驻实例（每月约 $13）。每个回答的助手 (Gemini) 费用显示在回答下方。`
  }
};
