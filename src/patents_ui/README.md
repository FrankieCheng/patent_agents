# Patents demo UI (public page + agent)

Public web page on Cloud Run: anyone asks about a patent, the ADK agent answers through the private patents API,
and every answer shows its actual cost and size. See `DEPLOY.md` for deployment instructions.

- URL (dev): https://patents-ui-000000000000.us-central1.run.app (no login; us-central1; max 1 instance)
- Talks to: patents API https://patents-api-000000000000.us-central1.run.app (private; the UI's service account has
  run.invoker) and Gemini on Vertex AI (`gemini-4-hydrogen`, global, thinking LOW).

## How it works

`static/` holds one page (HTML + plain CSS + vanilla JS; `i18n.js` has all interface text in English and Chinese;
the drop-down choice is kept in the browser). The page posts the question to `POST /api/ask`; `app.py` runs the agent
once in a fresh session (`src/patents_agent`), builds the run record, checks its numbers (`checks.py`), builds the
cost card (`card.py`) and logs one `ask` line. Each question stands alone (no conversation memory).

Card rows: BigQuery read on our lightweight table (or "not used" / "served from 24-hour cache" / "cache skipped"), the
same request on Google's public table (+ times more), Cloud Storage read, answer size + an ESTIMATED US -> China
transfer cost (list price $0.23/GiB, not measured), Gemini tokens + cost, and time split into agent (Gemini), tool
calls (BigQuery, Cloud Storage, API + network - measured by the API; parallel calls counted once) and network to the
visitor (measured in the browser: round trip minus the server's `server_ms`). A part with no measurement is left out.
Sizes are decimal (KB / MB / GB), money is list price (free tiers not deducted).

Additional features:
- "Data behind this demo" fold-out panel: Google's public table vs our lightweight table vs the full-text files (size,
  rows / files, storage $ per month, smallest lookup bill, one file read). From `GET /api/facts` -> the API's
  `GET /v1/data-facts` (table metadata + the build manifest; no query cost), cached 1 hour in the UI server.
- Cache tick box: unticked = BigQuery skips its 24-hour result cache for that question (first-time cost and speed).
  Passed as UI session state -> ADK `header_provider` -> MCP header `X-Skip-Cache: 1` -> `use_query_cache=false`;
  the model never sets it. Per the BigQuery docs ("Disabling retrieval of cached results",
  cloud.google.com/bigquery/docs/cached-results), a run with the cache off still bills but overwrites (fills) the
  cached result, so the next cache-on run of the same question should be a cache hit. The live test requires the second
  cache-on run to hit. The first cache-off question also opens a new MCP session (the header is part of ADK's
  session-pool key), adding one handshake to its "API + network" time; BigQuery time is measured inside the API and is
  not affected.
- Panel / limits wording: limits are "per running server, reset on restart"; the network row is
  "network + Cloud Run front end" (a cold start shows there); parallel tool calls are flagged on the time row; a missing
  value shows "not available"; price source links are shown.
- Limits line from `GET /api/config`, so the page text matches the server.
- Sample questions: drug-discovery patents (KRAS G12C, EGFR pyrimidine, PD-1 antibody families; US + CN members). The
  agent's `bulk_package_info` tool also answers bulk-transfer questions if asked.

## Guards (public page)

| Guard | Value (env) | Answer |
|---|---|---|
| Question length | 500 characters (`UI_MAX_QUESTION_CHARS`) | 400 `too_long` / `empty` |
| Per visitor | OFF by default; set `UI_PER_VISITOR` > 0 to enable (`UI_WINDOW_S`) | 429 `rate` + Retry-After |
| Per running instance | 300 questions / UTC day (`UI_DAILY_CAP`) | 503 `cap` |
| Per running instance | $5 Gemini + data / UTC day, summed from each answer's record (`UI_DAILY_USD`) | 503 `cap` |
| Model calls per question | 6 (ADK `max_llm_calls`) | plain error |
| Tool limits per question | full text <= 5,000 characters per section; <= 20 patents per batch (`src/patents_agent/limits.py`) | capped / tool error the agent explains |
| Output per model call | <= 2,048 tokens | answer cut |
| Request size | 4 KB, read from the Content-Length header (a request without it is not refused here; the 500-character question check still applies) | 413 |
| Explorer page calls (`/api/v1/...`, added 3 Dec) | 2,000 per running instance per UTC day (`UI_DATA_DAILY_CAP`); vector searches 200 (`UI_VECTOR_DAILY_CAP`, ~$0.04-0.06 each); in memory, reset on restart, counted per instance - keep max instances at 1; no per-visitor limit | 503 `cap` |
| Instances | max 1 (Cloud Run) | requests queue |

Cost notes: ~$0.30 is a TYPICAL WORST-CASE ESTIMATE for one question, NOT a hard ceiling. Typical sample questions cost
$0.004-0.017. Known ways a question can cost more: (1) the tool caps apply per tool call, and one model reply can ask
for many tool calls at once (a question naming ~30 US patents could pull ~600k characters of full text; estimated $1+,
not measured); (2) a question that fails (e.g. hits the 6-model-call limit) is not added to the $5 daily spend; (3)
spend is added after each answer, so questions already running when the $5 is reached still finish. Configure a GCP
billing budget alert in your project as an additional safeguard. What bounds the total: 300 questions per running
instance per day, max 1 instance, 2,048 output tokens per model call, 6 model calls per question - and all counters
reset on a restart.

Visitor = the LAST address in X-Forwarded-For (the one Cloud Run's front end appends). Forged leading addresses are
ignored, while distinct client network paths receive independent counts. A visitor who keeps changing address (e.g.
across an IPv6 range) escapes the per-visitor limit; the daily caps still apply. Counters are in memory: a restart
(cold start after idle, new revision, crash) starts them at 0, so the daily cap is not a strict daily bound. The visitor
key is a salted hash; IP addresses are never logged.

## Sample benchmark measurements

Sample run measurements: 3 sample questions $0.0117 / $0.0100 / $0.0128 Gemini (3.9-7.3 s); an uncached 3-patent
lookup billed 35.7 MB ($0.0002); a no-tool answer cost $0.0043; a full-text answer $0.0165.

## Run locally

```bash
.venv/bin/python -m uvicorn src.patents_ui.app:create_app --factory --host 127.0.0.1 --port 18000
```
Uses your gcloud identity token for the API and ADC for Vertex AI. Questions cost Gemini.
