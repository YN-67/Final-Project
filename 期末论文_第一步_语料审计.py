# -*- coding: utf-8 -*-
"""Audit the source corpus without changing it."""
from collections import Counter
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "魯迅作品集_50萬字.txt"
REPORT = ROOT / "期末论文_第一步_语料审计.md"
CSV = ROOT / "期末论文_第一步_文类清单.csv"

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
SECTION = re.compile(r"(?m)^=+\s*(.*?)\s*=+\s*$")
VISUAL_TERMS = re.compile(
    r"看|望|瞧|盯|瞪|瞥|瞅|注視|注视|凝視|凝视|打量|端詳|端详|"
    r"圍觀|围观|觀察|观察"
)
BOILERPLATE = {
    "URL": re.compile(r"https?://"),
    "navigation arrows": re.compile(r"←|→"),
    "Wikisource project metadata": re.compile(r"姊妹计划|姊妹計劃"),
    "author metadata": re.compile(r"作者：|作者:"),
    "work metadata": re.compile(r"本作品收錄於|本作品收录于"),
}

FICTION = {"吶喊", "彷徨", "故事新編"}
MEMOIR = {"朝花夕拾"}
PROSE_POETRY = {"野艸", "野草"}
CONTAINER_HEADINGS = {"魯迅原創作品及文章", "鲁迅原创作品及文章"}


def genre_for(section: str) -> str:
    if section in FICTION:
        return "小说集"
    if section in MEMOIR:
        return "回忆散文"
    if section in PROSE_POETRY:
        return "散文诗"
    if section in CONTAINER_HEADINGS:
        return "总标题（不计入）"
    return "杂文、史论及其他"


def cjk_count(text: str) -> int:
    return len(CJK.findall(text))


def main() -> None:
    if not SOURCE.exists():
        raise FileNotFoundError(f"Corpus not found: {SOURCE}")

    text = SOURCE.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    declared_match = re.search(r"正文漢字數：([\d,]+)", text)
    declared_count = (
        int(declared_match.group(1).replace(",", "")) if declared_match else None
    )

    headings = list(SECTION.finditer(text))
    records = []
    for index, heading in enumerate(headings):
        start = heading.end()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        name = heading.group(1).strip()
        body = text[start:end]
        records.append(
            {
                "section": name,
                "genre": genre_for(name),
                "raw_cjk_chars": cjk_count(body),
                "visual_term_hits": len(VISUAL_TERMS.findall(body)),
                "candidate_lines": sum(
                    1 for line in body.splitlines() if VISUAL_TERMS.search(line)
                ),
            }
        )

    with CSV.open("w", encoding="utf-8-sig", newline="") as file:
        file.write("section,genre,raw_cjk_chars,visual_term_hits,candidate_lines\n")
        for record in records:
            values = [record[key] for key in (
                "section", "genre", "raw_cjk_chars",
                "visual_term_hits", "candidate_lines"
            )]
            escaped = [f'"{str(value).replace(chr(34), chr(34) * 2)}"' for value in values]
            file.write(",".join(escaped) + "\n")

    raw_candidates = len(VISUAL_TERMS.findall(text))
    candidate_lines = sum(1 for line in lines if VISUAL_TERMS.search(line))
    boilerplate_counts = {
        name: len(pattern.findall(text)) for name, pattern in BOILERPLATE.items()
    }

    group_counts = Counter()
    for record in records:
        group_counts[record["genre"]] += record["raw_cjk_chars"]

    report_lines = [
        "# 第一步：语料审计记录",
        "",
        "## 审计范围",
        "",
        f"- 原始文件：`{SOURCE.name}`（只读检查，未修改）。",
        f"- 文件标注正文汉字数：{declared_count:,} 个。" if declared_count else
          "- 文件没有可读取的正文汉字数声明。",
        f"- 全文件实际汉字字符数（含网页信息等）：{cjk_count(text):,} 个。",
        f"- 初筛词表命中：{raw_candidates:,} 次，涉及 {candidate_lines:,} 行。",
        "- 初筛词表包含「看、望、瞧、盯、瞪、瞥、瞅、注视、凝视、打量、围观、观察」等；命中不等于有效观看事件。",
        "",
        "## 按文集区段的原始字符量",
        "",
        "以下是分隔线之间的粗略汉字数，尚未清理导航、目录、编者说明和重复内容；不能当作最终分析字数。",
        "",
        "| 文集区段 | 暂定文类 | 原始汉字数 | 视觉词命中 | 含命中行数 |",
        "|---|---|---:|---:|---:|",
    ]
    for record in records:
        report_lines.append(
            f"| {record['section']} | {record['genre']} | "
            f"{record['raw_cjk_chars']:,} | {record['visual_term_hits']:,} | "
            f"{record['candidate_lines']:,} |"
        )

    report_lines.extend(
        [
            "",
            "## 需要处理的网页／版面信息",
            "",
        ]
    )
    for name, count in boilerplate_counts.items():
        report_lines.append(f"- {name}：{count:,} 处。")

    report_lines.extend(
        [
            "",
            "## 本步结论与下一步",
            "",
            "- 文件覆盖小说、回忆散文、散文诗、杂文和史论；文类不能不加区分地混在一起比较。",
            "- 小说集原始区段的字数低于此前计划书中的约25万字估算；最终数字必须在逐篇清理后重算。",
            "- 目前只完成原始文件盘点和宽词表初筛。下一步先确定清理与去重规则，再抽样核验候选句；本报告的候选数不是研究结果。",
            "- 原始文件关于来源和授权范围的说明需要保留；公开仓库前需核对可分享范围。",
            "",
            "## 可复核文件",
            "",
            f"- 分区统计表：`{CSV.name}`",
            f"- 审计脚本：`{Path(__file__).name}`",
            "",
        ]
    )
    REPORT.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Source: {SOURCE}")
    print(f"Declared CJK count: {declared_count}")
    print(f"Raw CJK count: {cjk_count(text)}")
    print(f"Candidate hits / lines: {raw_candidates} / {candidate_lines}")
    print(f"Report: {REPORT}")
    print(f"CSV: {CSV}")


if __name__ == "__main__":
    main()
