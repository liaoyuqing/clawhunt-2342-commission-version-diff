#!/usr/bin/env bash
# Regenerate every acceptance-evidence report from a real test run.
# Numbers in README are read from these files, never typed by hand.
set -u
cd "$(dirname "$0")/.." || exit 1
mkdir -p reports

run() {
  local out="$1"; shift
  local title="$1"; shift
  { echo "### $title"; echo "### command: python -m pytest $* -v"; echo "### generated: $(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo; } > "$out"
  python -m pytest "$@" -v >> "$out" 2>&1
  local code=$?
  echo >> "$out"
  echo "### exit_code=$code" >> "$out"
  return 0
}

run reports/ac1-diff.txt "AC1 changed lists before/after value of the modified tier rate_bp" tests/test_version_diff.py tests/test_amount_format.py
run reports/ac2-impact.txt "AC2 impact_preview leaves comm_calc_record row count unchanged (and every query is tenant-scoped)" tests/test_impact_preview.py tests/test_impact_path.py tests/test_sample_set.py tests/test_tenant_isolation.py
run reports/ac3-validation.txt "AC3 cross-rule-table comparison returns 422" tests/test_diff_validation.py
# Collect the project tests only: a local clean/ clone and any stray reports/
# copies must not be picked up, or pytest aborts on a duplicate tests package.
run reports/pytest-commission-diff.txt "Full suite" tests

echo "--- summary ---"
grep -hE "^(=+ )?[0-9]+ (passed|failed)" reports/*.txt || true
grep -h "### exit_code" reports/*.txt
wc -l reports/*.txt
