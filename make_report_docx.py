# -*- coding: utf-8 -*-
"""报告排版辅助脚本（作者独立完成论文后，用于把 markdown 文稿转成课程要求的 Word 格式）。

只调整版式：宋体、12 号字、双倍行距；不改动任何正文内容。
正文文稿：期末论文_第六步_报告文稿.md
输出文件：期末论文_第六步_期末报告.docx
"""
import re
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_LINE_SPACING
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "期末论文_第六步_报告文稿.md"
DST = ROOT / "期末论文_第六步_期末报告.docx"

doc = Document()
style = doc.styles["Normal"]
style.font.name = "Times New Roman"
style.font.size = Pt(12)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.DOUBLE
style.paragraph_format.space_after = Pt(0)


def add_runs(p, text):
    for part in re.split(r"(\*\*.+?\*\*)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            r = p.add_run(part[2:-2])
            r.bold = True
        else:
            p.add_run(part)


lines = SRC.read_text(encoding="utf-8").splitlines()
for line in lines:
    line = line.rstrip()
    if not line:
        continue
    if line.startswith("# "):
        p = doc.add_paragraph()
        r = p.add_run(line[2:])
        r.bold = True
        r.font.size = Pt(16)
        p.alignment = 1
    elif line.startswith("## "):
        p = doc.add_paragraph()
        r = p.add_run(line[3:])
        r.bold = True
        r.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
    else:
        p = doc.add_paragraph()
        add_runs(p, line)

doc.save(DST)
print("saved:", DST)
