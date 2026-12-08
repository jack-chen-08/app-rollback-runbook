#!/usr/bin/env bash
# 回滚冒烟：3 条核心链路。退出码 0 = 全通过；非 0 = 有失败。
# 用法： bash scripts/smoke_rollback.sh --base https://ws.example.com --timeout 120 [--dry]
set -uo pipefail

BASE="https://ws.example.com"
TIMEOUT=120
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    --dry) DRY=1; shift ;;
    *) echo "unknown arg: $1" >&2; exit 64 ;;
  esac
done

PASS=0; FAIL=0
report() { printf '%-42s %s\n' "$1" "$2"; }

check() { # name expected_substr url
  local name="$1" expect="$2" url="$3" body code
  if [ "$DRY" = "1" ]; then report "$name" "SKIP(dry)"; return 0; fi
  body="$(curl -sS -m 20 -w '\n%{http_code}' -H 'Accept: application/json' "$url" 2>&1)" || {
    report "$name" "FAIL(transport)"; FAIL=$((FAIL+1)); return 1; }
  code="$(printf '%s' "$body" | tail -n1)"
  body="$(printf '%s' "$body" | sed '$d')"
  if [ "$code" = "200" ] && printf '%s' "$body" | grep -q "$expect"; then
    report "$name" "PASS($code)"; PASS=$((PASS+1)); return 0
  fi
  report "$name" "FAIL(code=$code body=${body:0:200})"; FAIL=$((FAIL+1)); return 1
}

echo "== smoke @ ${BASE} $(date -Is)"
# 1) 登录（示例账号为虚构测试号）
LOGIN_BODY='{"username":"smoke_tester","password":"smoke_test_pass"}'
if [ "$DRY" = "1" ]; then
  report "1. login POST /api/v1/auth/login" "SKIP(dry)"
else
  RESP="$(curl -sS -m 20 -w '\n%{http_code}' -X POST -H 'Content-Type: application/json' \
        -d "$LOGIN_BODY" "$BASE/api/v1/auth/login" 2>&1)" || RESP=$'\n000'
  CODE="$(printf '%s' "$RESP" | tail -n1)"; BODY="$(printf '%s' "$RESP" | sed '$d')"
  if [ "$CODE" = "200" ] && printf '%s' "$BODY" | grep -q '"access_token"'; then
    report "1. login POST /api/v1/auth/login" "PASS($CODE)"; PASS=$((PASS+1))
  else
    report "1. login POST /api/v1/auth/login" "FAIL(code=$CODE body=${BODY:0:200})"; FAIL=$((FAIL+1))
  fi
fi
# 2) 工作台会员列表
check "2. workbench GET /api/v1/members?page=1" '"total"' "$BASE/api/v1/members?page=1&page_size=1"
# 3) 小程序端会员查询
check "3. mini GET /api/v1/mini/members/{id}" '"id"' "$BASE/api/v1/mini/members/00000000-0000-0000-0000-000000000001"

echo "-- PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ] || exit 1
