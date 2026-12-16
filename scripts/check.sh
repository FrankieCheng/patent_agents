#!/usr/bin/env bash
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

# One list of checks. Each tool runs only if installed AND the project has files it checks.
# A missing tool (or its settings file) is reported NOT INSTALLED / NOT CHECKED (never a pass).
# A missing ESSENTIAL tool fails the run; missing optional tools are listed, not blocking.
# Usage: scripts/check.sh [--fast | --push] [--strict]
#   --fast    commit hook: secrets in the staged change, dependencies, lint / format, notebooks, SQL,
#             Terraform format + security
#   --push    push hook: --fast checks (secrets in the git history) + types (mypy), code security scan (Semgrep),
#             tests + coverage (pytest)
#   (none)    full run before handover: --push checks + terraform validate + load test (Locust, needs TARGET_URL)
#   --strict  a missing tool counts as a failure (use it only where every tool is installed)
# Output: reports/ (one file per check). Exit 1 if any check fails.
cd "$(dirname "$0")/.." || exit 1
mkdir -p reports
mode=full; strict=0
for a in "$@"; do case "$a" in --fast) mode=fast;; --push) mode=push;; --strict) strict=1;; esac; done
fail=0; ran=0; notrun=0; summary=()
have() { command -v "$1" > /dev/null 2>&1; }
# Use the project virtualenv first when it exists, so tests run with the project's dependencies
# (hooks run with the caller's PATH, which does not activate the venv).
if [ -x .venv/bin/python ]; then PATH="$PWD/.venv/bin:$PATH"; export PATH; fi
record() { summary+=("$(printf '%-16s %s' "$1" "$2")"); }
notchecked() { record "$1" "$2"; notrun=$((notrun+1)); if [ "$strict" = 1 ]; then fail=1; fi; }
essential=" gitleaks ruff pytest terraform nbstripout "   # keep in step with preflight.sh
missing() {  # missing <check name> [tool, if different]
  local tool=${2:-$1} label="NOT INSTALLED"
  if [ "$tool" != "$1" ]; then label="NOT INSTALLED ($tool)"; fi
  if [ "${essential#* "$tool" }" != "$essential" ]; then
    record "$1" "$label - essential, please install it"; notrun=$((notrun+1)); fail=1
  else notchecked "$1" "$label"; fi
}
run() {  # run <name> <command...>
  local name=$1; shift
  ran=$((ran+1))
  if "$@" > "reports/$name.txt" 2>&1; then record "$name" "PASS"; else record "$name" "FAIL (reports/$name.txt)"; fail=1; fi
}
# project files only: copied skills / plugins under .agents/ and tool folders are not ours to lint
prune=( \( -path ./.git -o -path ./.agents -o -path ./.venv -o -path ./node_modules -o -path ./.terraform \
  -o -path '*/.terraform' -o -path ./reports \) -prune -o )
files() { find . "${prune[@]}" -type f \( "$@" \) -print; }
files0() { find . "${prune[@]}" -type f \( "$@" \) -print0; }
# check <name> <tool> <settings file or -> <file-pattern...> -- <command...>       (command runs on the project)
# checkf: same, but the command gets the matching project files as arguments
check() { _check plain "$@"; }
checkf() { _check files "$@"; }
_check() {
  local how=$1 name=$2 tool=$3 cfg=$4; shift 4
  local pat=(); while [ "$1" != "--" ]; do pat+=("$1"); shift; done; shift
  [ -z "$(files "${pat[@]}" | head -1)" ] && return 0      # nothing of this kind in the project
  if ! have "$tool"; then missing "$name" "$tool"; return 0; fi
  if [ "$cfg" != - ] && [ ! -f "$cfg" ]; then notchecked "$name" "NOT CHECKED (no $cfg - restore it from the template)"; return 0; fi
  if [ "$how" = files ]; then run "$name" xargs -0 -r "$@" < <(files0 "${pat[@]}"); else run "$name" "$@"; fi
}
tf_dir=infra/terraform
# network checkers (osv-scanner, Semgrep) require network access and a writable home directory
OFFLINE_HINT="no network or read-only home; re-run scripts/check.sh with network access"
offline() { grep -qE "not allowed by policy|status=\"40[0-9]|Read-only file system|HTTPSConnectionPool|Max retries exceeded|Failed to download|NameResolutionError|Name or service not known|no such host|dial tcp|connection refused" "$1"; }

# --- fast (commit hook) ---
# Security: secrets - the staged change at commit; the whole git history at push and in the full run
if ! have gitleaks; then missing gitleaks
elif [ ! -d .git ]; then notchecked gitleaks "NOT CHECKED (not a git repository)"
elif [ "$mode" = fast ]; then run gitleaks gitleaks git --pre-commit --staged --no-banner --redact
else run gitleaks gitleaks git --no-banner --redact
fi
# Security: vulnerable dependencies (exit 128 = no package files found; licences are listed, not judged)
if have osv-scanner; then
  osv-scanner scan source -r --licenses . > reports/osv-scanner.txt 2>&1; rc=$?
  if [ "$rc" = 0 ]; then ran=$((ran+1)); record osv-scanner PASS
  elif [ "$rc" = 128 ]; then record osv-scanner "NOTHING TO SCAN (no package files)"
  elif offline reports/osv-scanner.txt && grep -q "Total 0 packages affected" reports/osv-scanner.txt; then
    notchecked osv-scanner "NOT CHECKED (could not reach osv.dev - $OFFLINE_HINT)"
  else ran=$((ran+1)); record osv-scanner "FAIL (reports/osv-scanner.txt)"; fail=1; fi
else missing osv-scanner; fi
# Code quality: Python lint + format, shell, YAML, SQL
check ruff ruff pyproject.toml -name '*.py' -- ruff check .
check ruff-format ruff pyproject.toml -name '*.py' -- ruff format --check .
checkf shellcheck shellcheck - -name '*.sh' -- shellcheck
checkf yamllint yamllint .yamllint -name '*.yaml' -o -name '*.yml' -- yamllint -c .yamllint
checkf sqlfluff sqlfluff .sqlfluff -name '*.sql' -- sqlfluff lint
# Data protection: notebook outputs (can hold customer data) must be stripped before commit
checkf nbstripout nbstripout - -name '*.ipynb' -- nbstripout --verify
# Infrastructure: Terraform format and security misconfigurations (Terraform code lives in infra/terraform/)
tf_out=$(files -name '*.tf' | grep -v "^\./$tf_dir/" | head -1)
if [ -n "$tf_out" ]; then notchecked terraform-other "NOT CHECKED (.tf outside $tf_dir/, e.g. $tf_out)"; fi
if [ -n "$(files -name '*.tf' | grep "^\./$tf_dir/" | head -1)" ]; then
  if have terraform; then run terraform-fmt terraform fmt -check -recursive "$tf_dir"; else missing terraform-fmt terraform; fi
  if have checkov; then run checkov checkov -d "$tf_dir" --quiet --compact; else missing checkov; fi
fi

# --- push hook adds ---
if [ "$mode" != fast ]; then
  check mypy mypy pyproject.toml -name '*.py' -- mypy .
  if [ -n "$(files -name '*.py' -o -name '*.js' -o -name '*.ts' -o -name '*.go' -o -name '*.java' -o -name '*.tf' | head -1)" ]; then
    if ! have semgrep; then missing semgrep
    elif semgrep scan --config p/default --metrics=off --error --quiet --exclude=.agents --exclude=.venv \
        --exclude=node_modules > reports/semgrep.txt 2>&1; then ran=$((ran+1)); record semgrep PASS
    elif offline reports/semgrep.txt && ! grep -q "Code Finding" reports/semgrep.txt; then
      notchecked semgrep "NOT CHECKED (could not fetch rules - $OFFLINE_HINT)"
    else ran=$((ran+1)); record semgrep "FAIL (reports/semgrep.txt)"; fail=1; fi
  fi
  if [ -n "$(find tests -name 'test_*.py' -o -name '*_test.py' 2>/dev/null | head -1)" ]; then
    # coverage pass mark: pyproject.toml
    check pytest pytest pyproject.toml -path './tests/*' -name '*.py' -- pytest tests
  elif [ -d tests ]; then
    record pytest "NO TESTS YET (warning; add tests/unit/test_*.py)"
  fi
fi

# --- full run (before handover) adds ---
if [ "$mode" = full ]; then
  # Infrastructure: Terraform validate per environment (downloads providers; no backend, no cloud calls)
  for d in "$tf_dir"/envs/*/; do
    [ -n "$(find "$d" -maxdepth 1 -name '*.tf' 2>/dev/null | head -1)" ] || continue
    n="terraform-validate-$(basename "$d")"
    if have terraform; then
      run "$n" sh -c "terraform -chdir='$d' init -backend=false -input=false >/dev/null && terraform -chdir='$d' validate"
    else missing "$n" terraform; fi
  done
  # Performance: load test pass marks (needs a running target)
  if [ -f tests/load/locustfile.py ]; then
    if [ -z "${TARGET_URL:-}" ]; then notchecked locust "NOT RUN (set TARGET_URL)"
    elif have locust; then run locust locust -f tests/load/locustfile.py --headless -u 5 -r 1 -t 30s --host "$TARGET_URL"
    else missing locust; fi
  fi
fi

echo "Check summary ($mode)"; printf '  %s\n' "${summary[@]}"
if [ "$fail" != 0 ]; then echo "RESULT: FAIL"; exit 1; fi
if [ "$ran" = 0 ]; then echo "WARNING: NO CHECKS RAN - nothing was checked (install the required tools above)"; exit 0; fi
if [ "$notrun" != 0 ]; then echo "RESULT: PASS for $ran checks; $notrun not checked (see above)"; else echo "RESULT: PASS"; fi
exit 0
