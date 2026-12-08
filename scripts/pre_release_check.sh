#!/usr/bin/env bash
# 发布前检查入口（CI 用）。缺栏即非 0 退出，阻断发布。
# 用法：
#   bash scripts/pre_release_check.sh --record deploy/release-record.yaml
#   bash scripts/pre_release_check.sh --dry      # 用 examples/release-record.good.yaml 自检
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "${HERE}/pre_release_check.py" "$@"
