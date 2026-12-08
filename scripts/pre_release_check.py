#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布记录校验器：两栏必填（可回滚版本号 / 是否含不可逆数据库变更）。

退出码：
  0  通过
  1  文件不存在或参数错误
  2  YAML 不可解析 / 顶层不是映射
  3  rollback_target_version 缺失、为空、为 latest、或等于本次 version
  4  contains_irreversible_db_migration 缺失或不是布尔值
  5  标记为 true 但 db_rollback_plan_ref / db_owner 为空
  6  frontend_static_version 缺失或为空

用法：
  python3 pre_release_check.py --record deploy/release-record.yaml
  python3 pre_release_check.py --dry          # 校验 examples/release-record.good.yaml
"""
import argparse
import os
import sys

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.stderr.write("FATAL: 需要 PyYAML（pip install pyyaml）\n")
    sys.exit(1)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def fail(code, msg):
    sys.stderr.write("FAIL[%d] %s\n" % (code, msg))
    sys.exit(code)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", default=None)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    path = args.record or (os.path.join(ROOT, "examples", "release-record.good.yaml")
                           if args.dry else None)
    if not path:
        fail(1, "必须给 --record <release-record.yaml>")
    if not os.path.isfile(path):
        fail(1, "文件不存在: %s" % path)

    try:
        with open(path, encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except Exception as e:
        fail(2, "YAML 解析失败: %s" % e)

    if not isinstance(doc, dict):
        fail(2, "顶层必须是映射（key: value），实际是 %s" % type(doc).__name__)

    errors = []

    # 检查 3：可回滚版本号
    version = str(doc.get("version") or "").strip()
    target = doc.get("rollback_target_version")
    target_s = str(target).strip() if target is not None else ""
    if not target_s:
        errors.append((3, "rollback_target_version 缺失或为空（必须写明可回滚到的版本号）"))
    elif target_s.lower() == "latest":
        errors.append((3, "rollback_target_version 不得为 latest（必须固定版本）"))
    elif version and target_s == version:
        errors.append((3, "rollback_target_version 与本次 version 相同（应为上一稳定版本）"))

    # 检查 4：不可逆变更标记必须是布尔
    flag = doc.get("contains_irreversible_db_migration", "__MISSING__")
    if flag == "__MISSING__":
        errors.append((4, "contains_irreversible_db_migration 缺失（必须显式写 true 或 false）"))
        is_irreversible = None
    elif not isinstance(flag, bool):
        errors.append((4, "contains_irreversible_db_migration 必须是布尔 true/false，实际为 %r" % (flag,)))
        is_irreversible = None
    else:
        is_irreversible = flag

    # 检查 5：true 时的配套字段
    if is_irreversible is True:
        for key in ("db_rollback_plan_ref", "db_owner"):
            val = doc.get(key)
            if not (isinstance(val, str) and val.strip()):
                errors.append((5, "%s 为空（含不可逆数据库变更时必须填写）" % key))

    # 检查 6：前端静态包版本
    fes = doc.get("frontend_static_version")
    if not (isinstance(fes, str) and fes.strip()):
        errors.append((6, "frontend_static_version 缺失或为空"))

    if errors:
        for code, msg in errors:
            sys.stderr.write("FAIL[%d] %s\n" % (code, msg))
        sys.exit(errors[0][0])

    print("PASS: %s" % path)
    print("  rollback_target_version = %s" % target_s)
    print("  contains_irreversible_db_migration = %s" % str(is_irreversible).lower())
    print("  frontend_static_version = %s" % fes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
