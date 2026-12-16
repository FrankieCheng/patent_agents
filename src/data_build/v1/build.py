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

"""v1 data build runner (schema v1, 2 Dec 2026).

Runs the build in named steps. Each step is either the table definitions from
`schema/v1_tables.sql` (with the dataset names filled in) or one SQL file under
`v1/sql/`. Every query job is labelled `app=patents-build` and `step=<name>`.

Usage (requires active gcloud credentials with access to the target project):
  python3 src/data_build/v1/build.py --list
  python3 src/data_build/v1/build.py --dry <step>     # bytes the step will bill
  python3 src/data_build/v1/build.py --run <step>

Dataset names: `--static` (default patents_data_static) and `--build` (default patents_data_b<today, UTC>).
"""

import argparse
import csv
import datetime
import pathlib
import re
import time

from google.cloud import bigquery

PROJECT = "your-gcp-project"
PRICE_PER_TIB = 6.25  # BigQuery on-demand, US multi-region, USD
HERE = pathlib.Path(__file__).resolve().parent
SCHEMA_FILE = HERE.parent / "schema" / "v1_tables.sql"

# step name -> (kind, value). kind "ddl" = table definitions whose name uses this placeholder;
# kind "sql" = a file under v1/sql/; kind "load" = a reviewed CSV under schema/ (see LOADS).
STEPS = {
    "static_dataset": ("sql", "00_static_dataset.sql"),
    "static_tables": ("ddl", "{static}"),
    "us_events": ("sql", "10_us_events.sql"),
    "check_us_events": ("sql", "19_check_us_events.sql"),
    "us_transfers": ("sql", "20_us_transfers.sql"),
    "check_us_transfers": ("sql", "29_check_us_transfers.sql"),
    "event_codes": ("load", "event_codes_seed.csv"),
    "check_event_codes": ("sql", "39_check_event_codes.sql"),
    # core build (one dataset per Google update; always pass --build explicitly)
    "build_dataset": ("sql", "40_build_dataset.sql"),
    "build_tables": ("ddl", "{build}"),
    "build_log_table": ("ddl", "patents_data"),
    "src": ("sql", "41_src.sql"),
    "res": ("sql", "42_res.sql"),
    "publications_meta": ("sql", "43_publications_meta.sql"),
    "links": ("sql", "44_links.sql"),
    "publication_lists": ("sql", "45_publication_lists.sql"),
    "lookup_tables": ("sql", "46_lookup_tables.sql"),
    "cited_by_groups": ("sql", "47_cited_by_groups.sql"),
    "claimed_by": ("sql", "48_claimed_by.sql"),
    "us_office_actions": ("sql", "49_us_office_actions.sql"),
    "check_build": ("sql", "58_check_build.sql"),
    "build_log": ("sql", "59_build_log.sql"),
    "drop_work_tables": ("sql", "60_drop_work_tables.sql"),
    "grant_api": ("sql", "61_grant_api.sql"),
    "switch_live": ("sql", "62_switch_live.sql"),
    "live_views": ("sql", "63_live_views.sql"),
    # switch: vector search (case 6)
    "embeddings": ("sql", "70_embeddings.sql"),
    "vector_index": ("sql", "71_vector_index.sql"),
    "check_vector_index": ("sql", "72_check_vector_index.sql"),
    "switch_embeddings_on": ("sql", "73_switch_embeddings_on.sql"),
}

# switch tables are created only by their own steps when the switch is on (schema rule 8)
SWITCH_TABLES = ("openalex_works", "embeddings")

# load steps: CSV under schema/ -> table in {static}; only the table's columns are loaded
LOADS = {"event_codes_seed.csv": "event_codes"}


def fill(sql: str, names: dict[str, str]) -> str:
    """Put the dataset names into the {static} / {build} placeholders."""
    for key, value in names.items():
        sql = sql.replace("{" + key + "}", value)
    return sql


def ddl_statements(placeholder: str) -> list[str]:
    """CREATE TABLE statements from v1_tables.sql for tables in the given dataset placeholder."""
    text = SCHEMA_FILE.read_text(encoding="utf-8")
    statements = [s.strip() for s in re.split(r";\s*\n", text) if s.strip()]
    out = []
    for s in statements:
        body = "\n".join(line for line in s.splitlines() if not line.lstrip().startswith("--")).strip()
        head = body.split("(")[0]
        if body.startswith("CREATE TABLE") and f"{PROJECT}.{placeholder}." in head:
            if not any(head.rstrip().endswith(f".{t}`") for t in SWITCH_TABLES):
                out.append(body)
    return out


def step_sql(step: str, names: dict[str, str]) -> list[str]:
    kind, value = STEPS[step]
    if kind == "ddl":
        return [fill(s, names) for s in ddl_statements(value)]
    return [fill((HERE / "sql" / value).read_text(encoding="utf-8"), names)]


def load(client: bigquery.Client, step: str, csv_name: str, names: dict[str, str], dry: bool) -> None:
    """Load a reviewed CSV (schema/ folder) into its {static} table, replacing the rows. Load jobs are free."""
    table_id = f"{PROJECT}.{names['static']}.{LOADS[csv_name]}"
    table = client.get_table(table_id)
    cols = [f.name for f in table.schema]
    with (SCHEMA_FILE.parent / csv_name).open(encoding="utf-8", newline="") as fh:
        rows = [{c: (r[c] or None) for c in cols} for r in csv.DictReader(fh)]
    if dry:
        print(f"[{step}] DRY RUN load {len(rows)} rows into {table_id} (load jobs are free)")
        return
    cfg = bigquery.LoadJobConfig(
        schema=table.schema, write_disposition="WRITE_TRUNCATE", labels={"app": "patents-build", "step": step}
    )
    job = client.load_table_from_json(rows, table_id, job_config=cfg, location="US")
    job.result()
    print(f"[{step}] job={job.job_id} loaded {job.output_rows} rows into {table_id}")


def run(client: bigquery.Client, step: str, sql: str, dry: bool) -> None:
    cfg = bigquery.QueryJobConfig(dry_run=dry, use_query_cache=False, labels={"app": "patents-build", "step": step})
    t0 = time.time()
    job = client.query(sql, job_config=cfg, location="US")
    if dry:
        b = job.total_bytes_processed or 0
        print(f"[{step}] DRY RUN {b / 1e9:.2f} GB, about ${b / 2**40 * PRICE_PER_TIB:.2f}")
        return
    rows = list(job.result())
    billed = job.total_bytes_billed or 0
    print(
        f"[{step}] job={job.job_id} billed={billed / 1e9:.2f} GB (${billed / 2**40 * PRICE_PER_TIB:.2f}) "
        f"wall={time.time() - t0:.1f}s"
    )
    if job.statement_type == "SELECT" or (job.statement_type == "SCRIPT" and rows):
        if rows:
            print("\t".join(rows[0].keys()))
        for r in rows:
            print("\t".join("" if v is None else str(v) for v in r.values()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dry")
    ap.add_argument("--run")
    ap.add_argument("--static", default="patents_data_static")
    ap.add_argument("--build", default="patents_data_b" + datetime.datetime.now(datetime.UTC).strftime("%Y%m%d"))
    a = ap.parse_args()
    if a.list or not (a.dry or a.run):
        for name, (kind, value) in STEPS.items():
            print(f"{name:20s} {kind:4s} {value}")
        return
    step = a.dry or a.run
    names = {"static": a.static, "build": a.build}
    client = bigquery.Client(project=PROJECT)
    kind, value = STEPS[step]
    if kind == "load":
        load(client, step, value, names, dry=bool(a.dry))
        return
    for sql in step_sql(step, names):
        run(client, step, sql, dry=bool(a.dry))


if __name__ == "__main__":
    main()
