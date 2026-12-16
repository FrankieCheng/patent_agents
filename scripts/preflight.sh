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

# Read-only environment check for local development. Changes nothing.
# Exit 1 if a required item fails.
cd "$(dirname "$0")/.." || exit 1
fail=0
ok()   { echo "  [PASS] $1"; }
bad()  { echo "  [FAIL] $1"; fail=1; }
warn() { echo "  [INFO] $1"; }
have() { command -v "$1" > /dev/null 2>&1; }
need() { if have "$1"; then ok "$1"; else bad "$1 not installed"; fi; }   # need <command>

echo "Required"
need git
need python3
if have gcloud; then
  acct=$(gcloud config get-value account 2>/dev/null)
  if [ -n "$acct" ]; then ok "gcloud account: $acct"; else bad "gcloud has no active account (gcloud auth login)"; fi
  proj=$(gcloud config get-value project 2>/dev/null)
  if [ -n "$proj" ]; then ok "gcloud project: $proj"; else bad "gcloud has no project (gcloud config set project PROJECT_ID)"; fi
  adc="${GOOGLE_APPLICATION_CREDENTIALS:-$HOME/.config/gcloud/application_default_credentials.json}"
  if [ -f "$adc" ]; then
    ok "Application Default Credentials found"
    # ADC must be the same identity as gcloud, with a quota project (Developer Knowledge / MCP servers need both)
    quota=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('quota_project_id') or '')" "$adc" 2>/dev/null)
    if [ -n "$quota" ]; then ok "ADC quota project: $quota"
    else bad "ADC has no quota project (gcloud auth application-default set-quota-project PROJECT_ID)"; fi
    token=$(gcloud auth application-default print-access-token 2>/dev/null)
    if [ -z "$token" ]; then
      bad "ADC token could not be made (gcloud auth application-default login)"
    elif ! have curl; then
      bad "curl not installed: cannot check that the ADC account matches gcloud"
    else
      adc_acct=$(printf 'access_token=%s' "$token" | curl -s --data @- "https://oauth2.googleapis.com/tokeninfo" \
        | python3 -c "import json,sys; print(json.load(sys.stdin).get('email',''))" 2>/dev/null)
      if [ -z "$adc_acct" ]; then bad "ADC account could not be read (tokeninfo); check the network, then re-run"
      elif [ "$adc_acct" = "$acct" ]; then ok "ADC account matches gcloud: $adc_acct"
      else bad "ADC account $adc_acct differs from gcloud account $acct (gcloud auth application-default login)"; fi
    fi
  else
    bad "no ADC (gcloud auth application-default login)"
  fi
else
  bad "gcloud not installed"
fi

echo "Git hooks (run scripts/check.sh at commit and push)"
if [ ! -d .git ]; then
  bad "not a git repository: run git init, then the pre-commit install line below"
else
  for h in pre-commit pre-push; do
    if grep -q "pre-commit" ".git/hooks/$h" 2>/dev/null; then ok "$h hook installed"
    else bad "$h hook not installed (pre-commit install --hook-type pre-commit --hook-type pre-push)"; fi
  done
fi

echo "Essential checkers"
for t in pre-commit gitleaks ruff pytest terraform nbstripout; do need "$t"; done
if have pytest && ! pytest --help 2>/dev/null | grep -q -- "--cov="; then
  bad "pytest-cov not installed (coverage pass mark)"
fi
echo "Optional checkers (install as needed)"
for t in mypy shellcheck yamllint sqlfluff osv-scanner checkov semgrep locust; do
  if have "$t"; then ok "$t"; else warn "$t not installed"; fi
done
if [ "$fail" != 0 ]; then
  echo "NOTE: in restricted/offline environments, gcloud and ADC checks may fail due to lack of network access."
fi
exit $fail
