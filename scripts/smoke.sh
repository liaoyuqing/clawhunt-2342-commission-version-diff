#!/usr/bin/env bash
# End-to-end smoke test against a real uvicorn process and a throwaway SQLite file.
# All data is fabricated. Produces reports/live-smoke.txt.
set -u
cd "$(dirname "$0")/.." || exit 1
mkdir -p reports

PORT="${PORT:-8138}"
DB_FILE="smoke.db"
OUT="reports/live-smoke.txt"
rm -f "$DB_FILE" smoke-post.json

export DATABASE_URL="sqlite:///./$DB_FILE"
# Signing key for the fabricated admin tokens; env-only, throwaway value.
export AUTH_TOKEN_SECRET="smoke-only-secret"
python seed_demo.py > reports/seed-demo.txt 2>&1
SEED_CODE=$?

python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning > reports/uvicorn.log 2>&1 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null; rm -f "$DB_FILE" smoke-post.json' EXIT

for _ in $(seq 1 80); do
  if curl -sf "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then break; fi
  sleep 0.5
done

BASE=$(python -c "import json;print(json.load(open('demo-ids.json'))['base_version_id'])")
TARGET=$(python -c "import json;print(json.load(open('demo-ids.json'))['target_version_id'])")
OTHER=$(python -c "import json;print(json.load(open('demo-ids.json'))['other_table_version_id'])")
URL="http://127.0.0.1:$PORT/api/admin/commission/versions/diff"
# Every request carries the signed bearer token a logged-in admin would present;
# the tenant comes from that token's payload, so a plain X-Org-Id header alone
# cannot put a caller into a tenant (the check below proves it).
TOKEN=$(python -c "import json;print(json.load(open('demo-ids.json'))['admin_token'])")
OTHER_TOKEN=$(python -c "import json;print(json.load(open('demo-ids.json'))['other_org_token'])")
AUTH=(-H "Authorization: Bearer $TOKEN")

python - "$BASE" "$TARGET" > smoke-post.json <<'PY'
import json, sys
base, target = sys.argv[1], sys.argv[2]
body = {
    "base": base,
    "target": target,
    "sample_set": [
        {"amount_fen": 100000, "channel": "direct", "member_level": "gold"},
        {"amount_fen": 300000, "channel": "direct", "member_level": "gold"},
    ],
}
print(json.dumps(body, ensure_ascii=False))
PY

{
  echo "### live smoke test (real HTTP via uvicorn, fabricated demo data)"
  echo "### generated: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "### seed exit_code=$SEED_CODE"
  echo "### endpoints: GET|POST $URL"
  echo
  echo "--- GET /health ---"
  curl -s "http://127.0.0.1:$PORT/health"; echo
  echo -n "HTTP:"; curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:$PORT/health"
  echo
  echo "--- auth: a bare X-Org-Id header without a token -> 401 ---"
  curl -s -H "X-Org-Id: org-demo" "$URL?base=$BASE&target=$TARGET"; echo
  echo -n "HTTP:"; curl -s -o /dev/null -w "%{http_code}\n" -H "X-Org-Id: org-demo" "$URL?base=$BASE&target=$TARGET"
  echo
  echo "--- auth: a token for another org -> 422 (its version uuid is invisible) ---"
  curl -s -H "Authorization: Bearer $OTHER_TOKEN" "$URL?base=$BASE&target=$TARGET"; echo
  echo -n "HTTP:"; curl -s -H "Authorization: Bearer $OTHER_TOKEN" -o /dev/null -w "%{http_code}\n" "$URL?base=$BASE&target=$TARGET"
  echo
  echo "--- AC1 + AC2: GET diff base->target (changed lists tiers[tier_index=2].rate_bp before/after; impact_preview) ---"
  curl -s "${AUTH[@]}" "$URL?base=$BASE&target=$TARGET"; echo
  echo -n "HTTP:"; curl -s "${AUTH[@]}" -o /dev/null -w "%{http_code}\n" "$URL?base=$BASE&target=$TARGET"
  echo
  echo "--- AC2: POST diff with a request-supplied fabricated sample_set ---"
  curl -s "${AUTH[@]}" -X POST "$URL" -H "Content-Type: application/json" -d @smoke-post.json; echo
  echo -n "HTTP:"; curl -s "${AUTH[@]}" -o /dev/null -w "%{http_code}\n" -X POST "$URL" -H "Content-Type: application/json" -d @smoke-post.json
  echo
  echo "--- AC3: cross rule-table -> 422 (detail carries both rule_table ids) ---"
  curl -s "${AUTH[@]}" "$URL?base=$BASE&target=$OTHER"; echo
  echo -n "HTTP:"; curl -s "${AUTH[@]}" -o /dev/null -w "%{http_code}\n" "$URL?base=$BASE&target=$OTHER"
  echo
  echo "--- AC3: missing target -> 422 ---"
  curl -s "${AUTH[@]}" "$URL?base=$BASE"; echo
  echo -n "HTTP:"; curl -s "${AUTH[@]}" -o /dev/null -w "%{http_code}\n" "$URL?base=$BASE"
  echo
  echo "--- AC1: changed exposes the column name rate_bp as a top-level key with before/after ---"
  python - <<'PY'
import json, urllib.request
ids = json.load(open('demo-ids.json'))
url = "http://127.0.0.1:PORT/api/admin/commission/versions/diff" + (
    "?base={}&target={}".format(ids['base_version_id'], ids['target_version_id'])
)
url = url.replace("PORT", str(__import__("os").environ.get("PORT", "8138")))
req = urllib.request.Request(url, headers={"Authorization": "Bearer " + ids["admin_token"]})
data = json.load(urllib.request.urlopen(req))
entry = next(e for e in data['changed'] if e['item_code'] == 'ITEM-A')
print("top_level_key rate_bp present:", "rate_bp" in entry)
print("rate_bp before/after:", entry['rate_bp'][0]['before'], "->", entry['rate_bp'][0]['after'])
print("tier_index:", entry['rate_bp'][0]['tier_index'], "path:", entry['rate_bp'][0]['path'])
print("detailed changes entry:", json.dumps(entry['changes'][0], ensure_ascii=False))
PY
  echo
  echo "--- AC2: comm_calc_record row count before and after a diff call ---"
  python - <<'PY'
import os
from sqlalchemy import create_engine, text
e = create_engine(os.environ["DATABASE_URL"])
with e.connect() as c:
    print("row_count_before:", c.execute(text("select count(*) from comm_calc_record")).scalar_one())
PY
  curl -s "${AUTH[@]}" -o /dev/null "$URL?base=$BASE&target=$TARGET"
  curl -s "${AUTH[@]}" -o /dev/null -X POST "$URL" -H "Content-Type: application/json" -d @smoke-post.json
  python - <<'PY'
import os
from sqlalchemy import create_engine, text
e = create_engine(os.environ["DATABASE_URL"])
with e.connect() as c:
    print("row_count_after:", c.execute(text("select count(*) from comm_calc_record")).scalar_one())
PY
} > "$OUT" 2>&1

cat "$OUT"
