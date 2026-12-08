#!/usr/bin/env bash
# 重生成 HTML + PDF：pandoc 把 Markdown 转 HTML 并把 print.css 内嵌（--embed-resources），
# 再由 weasyprint 渲染 PDF。CSS 必须是内嵌的——外链样式在 PDF 里会整体丢失（页脚、表格边框）。
set -euo pipefail
cd "$(dirname "$0")/.."

pandoc docs/应用回滚预案.md \
  -f markdown+pipe_tables+raw_html \
  -t html5 \
  --standalone --embed-resources --css docs/print.css \
  --metadata title="应用版本回滚预案" \
  --metadata lang=zh-CN \
  -o docs/应用回滚预案.html

weasyprint docs/应用回滚预案.html docs/应用回滚预案.pdf

python3 -c "import pypdf;print('Pages', len(pypdf.PdfReader('docs/应用回滚预案.pdf').pages))"
