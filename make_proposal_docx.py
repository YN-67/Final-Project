# -*- coding: utf-8 -*-
"""计划书排版辅助脚本（作者独立撰写计划书后，用于把 markdown 文稿转成 Word 格式）。

只调整版式：宋体、12 号字、单倍行距；不改动任何正文内容。
正文文稿：期末专题计划书.md
输出文件：期末专题计划书.docx
"""
import re
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_LINE_SPACING
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "期末专题计划书.md"
DST = ROOT / "期末专题计划书.docx"

doc = Document()
style = doc.styles["Normal"]
style.font.name = "Times New Roman"
style.font.size = Pt(12)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
style.paragraph_format.space_after = Pt(4)

def add_runs(p, text):
    for part in re.split(r"(\*\*.+?\*\*)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            r = p.add_run(part[2:-2])
            r.bold = True
        else:
            p.add_run(part)

with open(SRC, encoding="utf-8") as f:
    lines = f.read().splitlines()

for line in lines:
    line = line.rstrip()
    if not line or line == "---":
        continue
    if line.startswith("# "):
        p = doc.add_paragraph()
        r = p.add_run(line[2:])
        r.bold = True
        p.paragraph_format.space_after = Pt(8)
    elif line.startswith("## "):
        p = doc.add_paragraph()
        r = p.add_run(line[3:])
        r.bold = True
        r.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
        p.paragraph_format.space_before = Pt(6)
    elif re.match(r"^\d+\. ", line):
        p = doc.add_paragraph(style="List Number")
        add_runs(p, re.sub(r"^\d+\. ", "", line))
    elif line.startswith("- "):
        p = doc.add_paragraph(style="List Bullet")
        add_runs(p, line[2:])
    else:
        p = doc.add_paragraph()
        add_runs(p, line)

doc.save(DST)
print("saved:", DST)
