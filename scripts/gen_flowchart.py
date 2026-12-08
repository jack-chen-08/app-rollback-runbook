#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成回滚决策流程图：docs/回滚决策流程图.svg / .png / .drawio

三条路径，颜色区分：
  蓝 = 不含数据库迁移（或兼容迁移降级后）的主线 S1–S6，≤15 分钟
  橙 = 含 Alembic 迁移但向后兼容（downgrade -1 后回主线）
  红 = 含不可逆迁移，转《数据库回滚预案》，超出 15 分钟窗口

特性：文字按框宽自动换行（PIL 实测字宽，CJK 逐字断行），并在导出前做
「线段是否穿过无关节点」的几何自检，有问题直接报错而不是产出歪图。

用法： python3 scripts/gen_flowchart.py [--outdir docs]
"""
import argparse
import os
import shutil
import subprocess
import xml.sax.saxutils as sx

from PIL import ImageFont

FONT_FILE = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_FILE_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_CSS = "Noto Sans CJK SC, Source Han Sans SC, sans-serif"

C_DEC = ("#FFF9DB", "#8A6D0B")
C_MAIN = ("#E8F1FB", "#2F6FB2")
C_MIG = ("#FFF3E0", "#C97B18")
C_BAD = ("#FDECEA", "#C0392B")
C_IO = ("#F1F3F5", "#495057")

W, H = 1240, 1180
NODES = {}
EDGES = []


def node(nid, x, y, w, h, text, palette=C_MAIN, kind="proc"):
    NODES[nid] = dict(id=nid, x=x, y=y, w=w, h=h, text=text,
                      palette=palette, kind=kind)


def edge(src, dst, pts, label=None, color="#495057", dashed=False, lpos=None):
    EDGES.append(dict(src=src, dst=dst, pts=pts, label=label, color=color,
                      dashed=dashed, lpos=lpos))


# ---------------- 布局 ----------------
node("n0", 430, 62, 380, 54, "发布完成 · 进入 30 分钟观察窗口", C_IO, "round")

node("n1", 400, 150, 440, 112,
     "触发条件 T1–T4 任一成立？（5xx 率连续 5 分钟 >5% / P0 30 分钟未修复 / 冒烟失败 / 写入异常）", C_DEC, "dec")
node("nA", 40, 170, 300, 54, "触发条件均未成立 → 继续观察", C_IO)
node("nB", 40, 250, 300, 56, "记录理由与二次判据（不回滚也留痕）", C_IO)
node("nC", 40, 340, 300, 66, "发布保持 · 观察窗口结束，无需回滚", C_IO, "term")

node("n2", 400, 300, 440, 100, "技术负责人 5 分钟内决定回滚？", C_DEC, "dec")

node("n3", 400, 442, 440, 112, "本次发布是否含 Alembic 数据库迁移？", C_DEC, "dec")

node("n4", 400, 604, 440, 112, "迁移是否向后兼容？（无删列/改名/收紧约束/数据重写）", C_DEC, "dec")
node("n4a", 40, 620, 300, 76, "alembic downgrade -1（≤1 分钟，与 S2 并行）", C_MIG)
node("n5", 40, 744, 460, 108,
     "转《数据库回滚预案》：PITR/逻辑备份恢复，最长 2 小时；应用层仍切回旧镜像；同步客户项目负责人", C_BAD, "term")

step_txt = [
    ("s1", "S1 确认目标版本", "2 min · 发布负责人"),
    ("s2", "S2 切换镜像并滚动重启", "5 min · 发布负责人"),
    ("s3", "S3 前端静态包切回", "3 min · 发布负责人"),
    ("s4", "S4 清 Redis 白名单前缀", "1 min · 值班 SRE"),
    ("s5", "S5 冒烟 3 条核心用例", "3 min · 值班 SRE"),
    ("s6", "S6 恢复通知与时间线", "1 min · 值班 SRE"),
]
for i, (sid, a, b) in enumerate(step_txt):
    node(sid, 900, 440 + i * 80, 260, 64, a + "\n" + b, C_MAIN)
node("end_ok", 890, 930, 280, 66, "服务恢复\n决定回滚 → 恢复 ≤ 15 分钟", C_MAIN, "term")

# ---------------- 连线 ----------------
edge("n0", "n1", [(620, 116), (620, 150)])
edge("n1", "nA", [(400, 206), (370, 206), (370, 197), (340, 197)], "否", "#2F6FB2", lpos=(348, 194))
edge("nA", "nC", [(60, 224), (20, 224), (20, 373), (40, 373)], color="#868E96", dashed=True)
edge("n1", "n2", [(620, 262), (620, 300)], "是", "#C0392B", lpos=(626, 283))
edge("n2", "nB", [(400, 350), (370, 350), (370, 278), (340, 278)], "否", "#2F6FB2", lpos=(348, 275))
edge("nB", "nC", [(250, 306), (250, 340)], color="#868E96", dashed=True)
edge("n2", "n3", [(620, 400), (620, 442)], "是", "#C0392B", lpos=(626, 424))
edge("n3", "s1", [(840, 498), (870, 498), (870, 472), (900, 472)], "否（不含迁移）", "#2F6FB2", lpos=(700, 484))
edge("n3", "n4", [(620, 554), (620, 604)], "是", "#C97B18", lpos=(626, 583))
edge("n4", "n4a", [(400, 660), (340, 660)], "是（兼容）", "#C97B18", lpos=(346, 648))
edge("n4", "n5", [(620, 716), (620, 744)], "否（不可逆）", "#C0392B", lpos=(626, 733))
# 兼容分支：绕右下角回到 S2（走画布外侧走廊，避开所有节点）
edge("n4a", "s2", [(60, 696), (20, 696), (20, 1040), (1200, 1040), (1200, 552), (1160, 552)],
     color="#C97B18", dashed=True)
for i in range(5):
    a, b = step_txt[i][0], step_txt[i + 1][0]
    edge(a, b, [(1030, 440 + i * 80 + 64), (1030, 440 + (i + 1) * 80)], color="#2F6FB2")
edge("s6", "end_ok", [(1030, 904), (1030, 930)], color="#2F6FB2")

# ---------------- 几何自检 ----------------
def seg_hits_rect(p1, p2, n):
    x1, y1 = p1; x2, y2 = p2
    rx1, ry1, rx2, ry2 = n["x"] + 2, n["y"] + 2, n["x"] + n["w"] - 2, n["y"] + n["h"] - 2
    if x1 == x2:
        return rx1 <= x1 <= rx2 and not (max(y1, y2) < ry1 or min(y1, y2) > ry2)
    if y1 == y2:
        return ry1 <= y1 <= ry2 and not (max(x1, x2) < rx1 or min(x1, x2) > rx2)
    return False


def check_edges():
    problems = []
    for e in EDGES:
        for p1, p2 in zip(e["pts"], e["pts"][1:]):
            for n in NODES.values():
                if n["id"] in (e["src"], e["dst"]):
                    continue
                if seg_hits_rect(p1, p2, n):
                    problems.append(f'{e["src"]}->{e["dst"]} 线段 {p1}->{p2} 穿过节点 {n["id"]}')
    return problems


# ---------------- 文本排版 ----------------
_font_cache = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(FONT_FILE_B if bold else FONT_FILE, size, index=0)
    return _font_cache[key]


def text_w(s, size, bold=False):
    return font(size, bold).getlength(s)


def wrap(text, max_w, size, bold=False):
    lines = []
    for para in text.split("\n"):
        if not para:
            lines.append("")
            continue
        cur = ""
        for ch in para:
            if text_w(cur + ch, size, bold) <= max_w or not cur:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
        lines.append(cur)
    return lines


def fit(node_):
    inner_w = node_["w"] * (0.62 if node_["kind"] == "dec" else 0.88)
    inner_h = node_["h"] * (0.55 if node_["kind"] == "dec" else 0.82)
    for size in (13.5, 12.5, 11.5, 10.5, 9.5):
        lines = wrap(node_["text"], inner_w, size, True)
        lh = size * 1.42
        if len(lines) * lh <= inner_h and all(text_w(l, size, True) <= inner_w for l in lines):
            return lines, size
    return wrap(node_["text"], inner_w, 9.5, True), 9.5


def svg_text(n):
    lines, size = n["lines"], n["size"]
    lh = size * 1.42
    cx = n["x"] + n["w"] / 2
    y0 = n["y"] + n["h"] / 2 - (len(lines) - 1) * lh / 2 + size * 0.36
    out = []
    for i, t in enumerate(lines):
        weight = "700" if i == 0 else "400"
        fill = "#212529" if i == 0 else "#343A40"
        out.append(f'<text x="{cx:.1f}" y="{y0 + i * lh:.1f}" font-family="{FONT_CSS}" '
                   f'font-size="{size if i == 0 else size - 1.5}" font-weight="{weight}" '
                   f'fill="{fill}" text-anchor="middle">{sx.escape(t)}</text>')
    return "".join(out)


def build_svg():
    for n in NODES.values():
        n["lines"], n["size"] = fit(n)
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>']
    markers = {"#495057": ("a", "#495057"), "#2F6FB2": ("ab", "#2F6FB2"),
               "#C97B18": ("ao", "#C97B18"), "#C0392B": ("ar", "#C0392B"),
               "#868E96": ("ag", "#868E96")}
    p.append('<defs>')
    for mid, color in markers.values():
        p.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                 f'markerHeight="7" orient="auto-start-reverse">'
                 f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{color}"/></marker>')
    p.append('</defs>')
    p.append(f'<text x="{W/2}" y="32" font-family="{FONT_CSS}" font-size="18" font-weight="700" '
             f'text-anchor="middle" fill="#212529">应用回滚决策流程图（含 / 不含数据库迁移两条分支）</text>')

    for e in EDGES:
        d = "M " + " L ".join(f"{x} {y}" for x, y in e["pts"])
        mid = markers.get(e["color"], ("a", ""))[0]
        dash = ' stroke-dasharray="7 5"' if e["dashed"] else ""
        p.append(f'<path d="{d}" fill="none" stroke="{e["color"]}" stroke-width="1.9"{dash} '
                 f'marker-end="url(#{mid})"/>')
    for e in EDGES:
        if not e["label"]:
            continue
        lx, ly = e["lpos"]
        tw = text_w(e["label"], 12.5, True)
        p.append(f'<rect x="{lx-4:.1f}" y="{ly-13}" width="{tw+8:.1f}" height="19" fill="#FFFFFF" opacity="0.95"/>')
        p.append(f'<text x="{lx:.1f}" y="{ly}" font-family="{FONT_CSS}" font-size="12.5" '
                 f'font-weight="600" fill="{e["color"]}">{sx.escape(e["label"])}</text>')

    for n in NODES.values():
        fill, stroke = n["palette"]
        x, y, w, h = n["x"], n["y"], n["w"], n["h"]
        if n["kind"] == "dec":
            p.append(f'<polygon points="{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}" '
                     f'fill="{fill}" stroke="{stroke}" stroke-width="1.9"/>')
        else:
            r = 14 if n["kind"] in ("round", "term") else 8
            dash = ' stroke-dasharray="6 4"' if n["kind"] == "term" else ""
            p.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" ry="{r}" '
                     f'fill="{fill}" stroke="{stroke}" stroke-width="1.9"{dash}/>')
        p.append(svg_text(n))

    # 图例
    lx, ly = 40, 1075
    p.append(f'<rect x="{lx}" y="{ly}" width="1160" height="86" rx="10" fill="#F8F9FA" stroke="#DEE2E6"/>')
    items = [(C_MAIN, "主线（不含迁移 / 兼容迁移降级后）：S1–S6，2+5+2+1+3+1 = 14 分钟"),
             (C_MIG, "含 Alembic 迁移且向后兼容：先 downgrade -1（≤1 分钟），再回主线 S2"),
             (C_BAD, "含不可逆迁移：转《数据库回滚预案》，不占用 15 分钟窗口，需同步客户")]
    for i, (pal, txt) in enumerate(items):
        yy = ly + 20 + i * 24
        p.append(f'<rect x="{lx+18}" y="{yy-11}" width="14" height="14" rx="3" fill="{pal[0]}" stroke="{pal[1]}"/>')
        p.append(f'<text x="{lx+40}" y="{yy}" font-family="{FONT_CSS}" font-size="13" fill="#343A40">{sx.escape(txt)}</text>')
    p.append("</svg>")
    return "".join(p)


def build_drawio():
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    for n in NODES.values():
        fill, stroke = n["palette"]
        base = "rhombus" if n["kind"] == "dec" else "rounded=1"
        st = (f"{base};whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
              f"fontSize=13;fontColor=#212529;")
        if n["kind"] == "term":
            st += "dashed=1;"
        label = sx.escape(n["text"]).replace("\n", "&lt;br&gt;")
        cells.append(f'<mxCell id="{n["id"]}" value="{label}" style="{st}" vertex="1" parent="1">'
                     f'<mxGeometry x="{n["x"]}" y="{n["y"]}" width="{n["w"]}" height="{n["h"]}" as="geometry"/></mxCell>')
    for i, e in enumerate(EDGES):
        st = f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor={e['color']};"
        if e["dashed"]:
            st += "dashed=1;"
        val = sx.escape(e["label"] or "")
        cells.append(f'<mxCell id="e{i}" value="{val}" style="{st}" edge="1" parent="1" '
                     f'source="{e["src"]}" target="{e["dst"]}"><mxGeometry relative="1" as="geometry"/></mxCell>')
    return ('<mxfile host="app.diagrams.net"><diagram id="rollback-decision" name="回滚决策流程">'
            f'<mxGraphModel dx="1300" dy="1000" grid="1" gridSize="10" page="1" pageWidth="{W}" pageHeight="{H}">'
            f'<root>{"".join(cells)}</root></mxGraphModel></diagram></mxfile>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="docs")
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    problems = check_edges()
    if problems:
        print("GEOMETRY CHECK FAILED:")
        for s in problems:
            print("  -", s)
        raise SystemExit(3)
    print("geometry check: OK（无连线穿过无关节点）")
    if a.check_only:
        return
    os.makedirs(a.outdir, exist_ok=True)
    svg_path = os.path.join(a.outdir, "回滚决策流程图.svg")
    open(svg_path, "w", encoding="utf-8").write(build_svg())
    open(os.path.join(a.outdir, "回滚决策流程图.drawio"), "w", encoding="utf-8").write(build_drawio())
    print("SVG:", svg_path)
    inkscape = shutil.which("inkscape")
    if inkscape:
        png = os.path.join(a.outdir, "回滚决策流程图.png")
        subprocess.run([inkscape, svg_path, "--export-type=png", f"--export-filename={png}",
                        "--export-dpi=150", "--export-background=white"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("PNG:", png, os.path.getsize(png) // 1024, "KB")
    else:
        print("WARN: 未找到 inkscape，未导出 PNG")


if __name__ == "__main__":
    main()
