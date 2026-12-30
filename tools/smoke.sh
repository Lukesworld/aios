set -euo pipefail
source tools/retry.sh
smoke() {
  local rc=0 result
  result=$(python3 eval/eval.py --parent eval/reference.jsonl --child eval/reference.jsonl) || rc=$?
  [[ $rc == 1 ]] && python3 -c '
import json,sys
d=json.load(sys.stdin)
if d["verdict"]!="HOLD_PARENT" or d["regressions"] or d["tasks"]!=20 or d["parent"]!=1 or d["child"]!=1:
    sys.exit(1)
print(json.dumps(d))
' <<<"$result"
}
retry smoke
