#!/usr/bin/env bash
# S2 排空硬闸：在途写事务与队列 ready 任务必须"连续两次采样都为 0"才允许缩 worker。
# 退出码：0 = 已排空可缩容；6 = 未排空，禁止缩容（走 2.3-fallback 滚动回退）；
#         2 = 参数/文件错误；5 = 指标查询失败（按"未排空"处理，不放行）。
set -uo pipefail

PROM="${PROM:-http://prom.internal/api/v1/query}"
INFLIGHT_Q='sum(ws_inflight_write_tx)'
READY_Q='sum(ws_queue_ready_jobs{state="ready"})'
RETRY_Q='sum(ws_queue_ready_jobs{state="retry"})'
SAMPLES="${SAMPLES:-2}"
GAP="${GAP:-10}"
STUB=""

while [ $# -gt 0 ]; do
  case "$1" in
    --stub) STUB="$2"; shift 2 ;;
    --samples) SAMPLES="$2"; shift 2 ;;
    --gap) GAP="$2"; shift 2 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

num() { printf '%.0f' "${1:-0}" 2>/dev/null || echo 0; }

query() {  # query <expr> -> 数值；失败返回非 0
  local expr="$1" out
  out=$(curl -sS --max-time 10 -G "$PROM" --data-urlencode "query=$expr" 2>/dev/null) || return 1
  printf '%s' "$out" | python3 -c '
import json,sys
try:
    d=json.load(sys.stdin)["data"]["result"]
except Exception:
    sys.exit(1)
if not d:
    print(0); sys.exit(0)
print(int(float(d[0]["value"][1])))
' || return 1
}

ok=0
for i in $(seq 1 "$SAMPLES"); do
  if [ -n "$STUB" ]; then
    [ -f "$STUB" ] || { echo "stub file not found: $STUB" >&2; exit 2; }
    # 每行一次采样：inflight ready retry
    line=$(sed -n "${i}p" "$STUB")
    [ -n "$line" ] || line=$(tail -n 1 "$STUB")   # 样本不足时沿用最后一组
    read -r inf rdy rty <<<"$line"
  else
    inf=$(query "$INFLIGHT_Q") || { echo "METRIC-QUERY-FAILED inflight"; exit 5; }
    rdy=$(query "$READY_Q")    || { echo "METRIC-QUERY-FAILED ready";    exit 5; }
    rty=$(query "$RETRY_Q")    || { echo "METRIC-QUERY-FAILED retry";    exit 5; }
  fi
  inf=$(num "$inf"); rdy=$(num "$rdy"); rty=$(num "${rty:-0}")
  echo "sample$i inflight=$inf ready=$rdy retry=$rty"
  if [ "$inf" -eq 0 ] && [ "$rdy" -eq 0 ] && [ "$rty" -eq 0 ]; then
    ok=$((ok + 1))
  else
    ok=0   # 任何一次非 0 即重新计数：必须是"连续"两次
  fi
  [ "$i" -lt "$SAMPLES" ] && sleep "$GAP"
done

if [ "$ok" -ge "$SAMPLES" ]; then
  echo "DRAIN-OK"
  exit 0
fi
echo "DRAIN-INCOMPLETE  inflight=$inf ready=$rdy retry=$rty"
echo "禁止缩 worker：保持旧镜像继续消费，或执行 2.3-fallback（rollout undo deploy/ws-worker）"
exit 6
