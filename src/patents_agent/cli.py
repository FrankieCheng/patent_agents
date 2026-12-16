# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Console for the patents agent.

Interactive:  .venv/bin/python -m src.patents_agent.cli
Batch:        .venv/bin/python -m src.patents_agent.cli --prompts tests/agent/prompts.yaml [--only id1,id2]
                  (records: reports/agent_runs/run_<UTC time>.jsonl)
Report:       .venv/bin/python -m src.patents_agent.cli --prompts tests/agent/prompts.yaml \
                  --report-from reports/agent_runs/a.jsonl reports/agent_runs/b.jsonl --report docs/check_results.md
                  (latest record per prompt across the files; checks recomputed with the current code)
Needs: gcloud login (identity token for the private service) and ADC with Vertex AI access in the project.
"""

import argparse
import asyncio
import datetime as dt
import json
import os
import shutil
import subprocess  # noqa: S404 - git / gcloud for run metadata
from pathlib import Path
from typing import Any

import yaml

from src.patents_agent import checks, report, settings
from src.patents_agent.agent import ask, make_runner
from src.patents_agent.records import build_record


def run_info(model: str, url: str, revision: str | None) -> dict[str, Any]:
    """Service revision + repo commit for every record (the system under test is never changed for a run)."""
    return {
        "service_url": url,
        "service_revision": revision or _gcloud_revision(),
        "commit": _git(["describe", "--always", "--dirty", "--abbrev=7"]),  # "-dirty" = uncommitted code ran
        "model": model,
        "project": settings.PROJECT,
        "location": os.environ.get("GOOGLE_CLOUD_LOCATION", settings.LOCATION),
        "started_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def summary_lines(record: dict[str, Any]) -> list[str]:
    """What the console prints after each answer: tool calls, data cost, agent cost."""
    lines = []
    for call in record["tool_calls"]:
        bq = (call.get("metrics") or {}).get("bigquery") or {}
        extra = f" error={call['error']}" if call.get("error") else ""
        billed = f" billed={bq.get('bytes_billed', 0) / 1e6:.1f} MB" if bq else ""
        lines.append(f"  tool {call['name']} {json.dumps(call['args'], ensure_ascii=False)}{billed}{extra}")
    d, g = record["data_cost"], record["gemini"]
    lines.append(
        f"  data cost: BigQuery {d['bigquery_bytes_billed'] / 1e6:.1f} MB ${d['bigquery_cost_usd']:.5f}, "
        f"storage {d['storage_objects_read']} object(s)"
    )
    lines.append(
        f"  agent cost: {g['input_tokens']:,} in + {g['output_tokens'] + g['thinking_tokens']:,} out tokens, "
        f"${g['cost_usd']:.5f}"
    )
    return lines


async def batch(args: argparse.Namespace, model: str) -> None:  # pragma: no cover - needs Gemini + the service
    prompts = yaml.safe_load(Path(args.prompts).read_text())["prompts"]
    if args.only:
        wanted = set(args.only.split(","))
        prompts = [p for p in prompts if p["id"] in wanted]
    info = run_info(model, settings.SERVICE_URL, args.revision)
    runner, toolset = make_runner(model, settings.SERVICE_URL, settings.identity_token_provider())
    rows = []
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("a") as f:
            for p in prompts:
                try:
                    events, ms = await ask(runner, p["text"])
                    rec = build_record(p, events, model=model, run=info, total_ms=ms)
                except Exception as exc:  # keep going; the failure is recorded and fails the prompt
                    rec = failed_record(p, info, exc)
                rec["checks"] = checks.check(p, rec)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                rows.append((p, rec, rec["checks"]))
                print(f"{p['id']}: {'PASS' if rec['checks']['pass'] else 'FAIL'}")
                print("\n".join(summary_lines(rec)))
    finally:
        await toolset.close()
    if args.report:
        Path(args.report).write_text(report.to_markdown(rows, info))


def failed_record(prompt: dict[str, Any], info: dict[str, Any], exc: Exception) -> dict[str, Any]:
    """Record for a prompt whose run raised (no answer); the error is kept so the report shows it."""
    zero_data = ("bigquery_bytes_billed", "bigquery_cost_usd", "storage_objects_read", "storage_cost_usd")
    zero_gemini = ("input_tokens", "output_tokens", "thinking_tokens", "cached_tokens", "model_calls", "cost_usd")
    return {
        "prompt_id": prompt["id"],
        "prompt": prompt["text"],
        **info,
        "tool_calls": [],
        "answer": "",
        "data_cost": dict.fromkeys(zero_data, 0),
        "gemini": dict.fromkeys(zero_gemini, 0),
        "error_code": f"{type(exc).__name__}: {exc}"[:300],
        "total_ms": 0,
        "tool_ms": 0,
        "model_and_overhead_ms": 0,
    }


def rows_from_records(prompts: list[dict[str, Any]], files: list[str]) -> list[tuple[dict, dict, dict]]:
    """Latest record per prompt across run files (later files win), checks recomputed with the current code."""
    latest: dict[str, dict[str, Any]] = {}
    for f in files:
        for line in Path(f).read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                latest[rec["prompt_id"]] = rec
    rows = []
    for p in prompts:
        if p["id"] in latest:
            rec = latest[p["id"]]
            rows.append((p, rec, checks.check(p, rec)))
    return rows


async def interactive(model: str) -> None:  # pragma: no cover - manual console
    info = run_info(model, settings.SERVICE_URL, None)
    runner, toolset = make_runner(model, settings.SERVICE_URL, settings.identity_token_provider())
    print(f"Patents agent ({model}) on {settings.SERVICE_URL}. Empty line to quit.")
    try:
        while text := input("\n> ").strip():
            events, ms = await ask(runner, text)
            rec = build_record({"id": "console", "text": text}, events, model=model, run=info, total_ms=ms)
            print("\n" + rec["answer"])
            print("\n".join(summary_lines(rec)))
    finally:
        await toolset.close()


def main() -> None:  # pragma: no cover
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prompts")
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%d_%H%M%S")
    parser.add_argument("--out", default=f"reports/agent_runs/run_{stamp}.jsonl")
    parser.add_argument("--report-from", nargs="+", help="build --report from these run files (no Gemini calls)")
    parser.add_argument("--notes", default="tests/agent/review_notes.yaml", help="human review notes per prompt id")
    parser.add_argument("--report")
    parser.add_argument("--only", help="comma-separated prompt ids")
    parser.add_argument("--revision", help="service revision (default: asked from gcloud)")
    parser.add_argument("--model", default=settings.MODEL)
    a = parser.parse_args()
    if not a.model:
        parser.error("no model: set AGENT_MODEL or --model (the id checked in the project)")
    if a.report_from:
        if not (a.prompts and a.report):
            parser.error("--report-from needs --prompts and --report")
        prompts = yaml.safe_load(Path(a.prompts).read_text())["prompts"]
        rows = rows_from_records(prompts, a.report_from)
        notes = yaml.safe_load(Path(a.notes).read_text())["notes"] if Path(a.notes).exists() else {}
        Path(a.report).write_text(report.to_markdown(rows, {"sources": a.report_from}, notes))
        return
    asyncio.run(batch(a, a.model) if a.prompts else interactive(a.model))


def _git(cmd: list[str]) -> str:
    git = shutil.which("git")
    if not git:
        return "unknown"
    out = subprocess.run([git, *cmd], capture_output=True, text=True, check=False)  # noqa: S603
    return out.stdout.strip() or "unknown"


def _gcloud_revision() -> str:  # pragma: no cover - needs gcloud
    gcloud = shutil.which("gcloud")
    if not gcloud:
        return "unknown"
    cmd = [gcloud, "run", "services", "describe", "patents-api", "--project", settings.PROJECT, "--region",
           "us-central1", "--format", "value(status.latestReadyRevisionName)"]  # fmt: skip
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    return out.stdout.strip() or "unknown"


if __name__ == "__main__":  # pragma: no cover
    main()
