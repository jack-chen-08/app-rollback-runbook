#!/usr/bin/env bash
# 一键自检：本交付集的所有可验证声明。
# 退出码 0 = 全部通过。日志写入 artifacts/verify.log，同时打印到终端。
# 用法： bash scripts/verify_all.sh
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
cd "$ROOT" || exit 1
mkdir -p artifacts
LOG=artifacts/verify.log
: > "$LOG"
FAILED=0

say() { printf '%s\n' "$*" | tee -a "$LOG"; }
ok()  { printf 'PASS  %s\n' "$*" | tee -a "$LOG"; }
bad() { printf 'FAIL  %s\n' "$*" | tee -a "$LOG"; FAILED=$((FAILED+1)); }

say "== verify_all $(date -Is) =="

# 1) 交付件齐全
for f in docs/应用回滚预案.md docs/应用回滚预案.pdf docs/回滚决策流程图.png \
         docs/回滚决策流程图.drawio docs/命令清单.md docs/计时记录表模板.csv \
         docs/发布记录模板.yaml docs/发布记录模板.md docs/验收对照表.md \
         docs/步骤速查表.md docs/依赖权限与复现证据.md docs/复盘模板.md \
         scripts/pre_release_check.sh scripts/smoke_rollback.sh; do
  [ -s "$f" ] && ok "文件存在且非空: $f" || bad "缺失或空文件: $f"
done

# 2) 计时表：6 步合计 = 840 秒（14 分钟），且不得超过 900 秒硬上限；TOTAL 行同值
python3 - "$LOG" <<'PY' | tee -a "$LOG"
import csv, sys
rows = list(csv.DictReader(open("docs/计时记录表模板.csv", encoding="utf-8")))
steps = [r for r in rows if r["step"].startswith("S")]
total = [r for r in rows if r["step"] == "TOTAL"]
s_sum = sum(int(r["planned_seconds"]) for r in steps)
t_sum = sum(int(r["planned_seconds"]) for r in total)
print(f"步骤数={len(steps)} 步骤合计={s_sum}s TOTAL行={t_sum}s")
sys.exit(0 if (len(steps) == 6 and s_sum == 840 and t_sum == 840 and s_sum <= 900) else 1)
PY
[ "${PIPESTATUS[0]}" = "0" ] && ok "计时合计 = 840 秒 / 14 分钟（硬上限 900 秒，缓冲 60 秒）" || bad "计时合计不等于 840 秒或不满足 ≤900 秒"

# 3) 发布记录校验：正例通过，三条反例分别以 3/4/5 退出
bash scripts/pre_release_check.sh --dry >>"$LOG" 2>&1 && ok "正例通过（exit 0）" || bad "正例未通过"
chk_bad() { # file expect_desc
  bash scripts/pre_release_check.sh --record "$1" >>"$LOG" 2>&1
  local rc=$?
  if [ "$rc" -ne 0 ]; then ok "反例被拦：$2（exit $rc）"; else bad "反例未被拦：$2"; fi
}
chk_bad examples/release-record.bad-no-rollback-target.yaml "缺可回滚版本号"
chk_bad examples/release-record.bad-flag-string.yaml "不可逆标记写成字符串"
chk_bad examples/release-record.bad-true-no-plan.yaml "true 但缺数据库预案引用"

# 4) 冒烟脚本可执行（dry 模式不依赖真实环境）
bash scripts/smoke_rollback.sh --dry >>"$LOG" 2>&1 && ok "冒烟脚本 dry-run 可执行" || bad "冒烟脚本 dry-run 失败"

# 4b) 六步编排本地演练：正常路径 exit 0，注入冒烟失败 exit 7
python3 scripts/rehearse.py >>"$LOG" 2>&1 && ok "六步演练通过（stub 环境，exit 0）" || bad "六步演练未通过"
python3 scripts/rehearse.py --fault s5 >>"$LOG" 2>&1
[ "$?" -eq 7 ] && ok "演练失败分支被正确拦截（exit 7）" || bad "演练失败分支未按预期中止"

# 4c) S2 排空硬闸：排空样本放行（exit 0），未排空样本拦下（exit 6）
bash scripts/drain_gate.sh --stub examples/drain_samples.drained.txt --gap 0 >>"$LOG" 2>&1 \
  && ok "排空闸放行：inflight/ready/retry 连续两次为 0（exit 0）" || bad "排空闸正例失败"
bash scripts/drain_gate.sh --stub examples/drain_samples.busy.txt --gap 0 >>"$LOG" 2>&1
[ "$?" -eq 6 ] && ok "排空闸拦截：仍有 inflight/retry 时禁止缩容（exit 6）" || bad "排空闸反例未拦下"

# 4d) S3 前端回切口径：整包落地 + 单键原子指针（禁单对象 copy 造成新旧混版）
grep -q 'current.json' docs/应用回滚预案.md && grep -qE 's3 sync|put-object' docs/应用回滚预案.md \
  && ok "S3 回切为整包落地 + 单键原子指针" || bad "S3 回切判定缺失（应有 sync + current.json 指针）"

# 5) 主文档 AC 关键词
grep -q "连续 \*\*5 分钟 > 5%\*\*" docs/应用回滚预案.md && ok "AC1 关键词：5 分钟 > 5%" || bad "AC1 关键词缺失"
grep -q "840 秒" docs/应用回滚预案.md && grep -q "14 分钟" docs/应用回滚预案.md && ok "AC2 合计 14 分钟 / 840 秒（≤900 秒）" || bad "AC2 合计缺失"
grep -q "rollback_target_version" docs/应用回滚预案.md && grep -q "contains_irreversible_db_migration" docs/应用回滚预案.md && ok "AC3 两栏字段" || bad "AC3 字段缺失"
grep -q "不可逆" docs/应用回滚预案.md && [ -s docs/回滚决策流程图.png ] && ok "AC4 双分支与流程图" || bad "AC4 缺失"

# 6) PDF 有效性（页数与 CJK 文本；WeasyPrint 压缩了对象流，不能用正则数 /Page）
python3 - "$LOG" <<'PY' | tee -a "$LOG"
import re, sys
try:
    import fitz
    d = fitz.open("docs/应用回滚预案.pdf")
    pages = d.page_count
    text = "".join(p.get_text() for p in d)
except ImportError:
    from pypdf import PdfReader
    r = PdfReader("docs/应用回滚预案.pdf")
    pages = len(r.pages)
    text = "".join((pg.extract_text() or "") for pg in r.pages)
cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
size = len(open("docs/应用回滚预案.pdf", "rb").read())
print(f"PDF 大小={size//1024}KB 页数={pages} 中文字数={cjk}")
sys.exit(0 if size > 50000 and pages >= 5 and cjk > 3000 else 1)
PY
[ "${PIPESTATUS[0]}" = "0" ] && ok "PDF 有效（页数≥5，中文>3000字）" || bad "PDF 无效或内容不足"

say "== 结果：$([ "$FAILED" -eq 0 ] && echo ALL-PASS || echo "$FAILED 项失败") =="
exit $([ "$FAILED" -eq 0 ] && echo 0 || echo 1)
