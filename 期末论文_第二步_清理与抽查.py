# -*- coding: utf-8 -*-
"""Create a conservative cleaned copy and auditable candidate lists."""
from collections import Counter, defaultdict
import csv
import random
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "魯迅作品集_50萬字.txt"
CLEANED = ROOT / "期末论文_第二步_清理版.txt"
REPORT = ROOT / "期末论文_第二步_清理规则与抽查.md"
CANDIDATES = ROOT / "期末论文_第二步_候选句清单.csv"
SAMPLE = ROOT / "期末论文_第二步_抽查样本.csv"
PILOT = ROOT / "期末论文_第三步_试标样本.csv"
DUPLICATES = ROOT / "期末论文_第二步_疑似重复段落.csv"

SECTION = re.compile(r"^=+\s*(.*?)\s*=+\s*$")
TOC_LABELS = {"目錄", "目录"}
MANUALLY_VERIFIED_TOC_RANGES = (
    (9974, 9990),
    (11126, 11476),
    (11748, 11874),
)
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
VISUAL_TERMS = re.compile(
    r"看(?:了看|一看|看|不见|不見|不透|不起|不下|不得|不惯|不慣|"
    r"见|見|着|著|到|过|過|了|出|破|作|做|成|向|上|下|去|来|來|得|一眼)?|"
    r"瞧|盯|瞪|瞥|瞅|注視|注视|凝視|凝视|打量|端詳|端详|"
    r"圍觀|围观|觀察|观察|審視|审视|注目|凝眸|瞻仰|俯瞰|"
    r"眺望|遠眺|远眺|張望|张望|瞭望|遠望|远望|遙望|遥望|仰望|"
    r"望着|望著|望見|望见|望向|望去|望一眼"
)

FICTION_COLLECTIONS = {"吶喊", "呐喊", "彷徨", "故事新編", "故事新编"}
MEMOIR_COLLECTIONS = {"朝花夕拾"}
PROSE_POETRY_COLLECTIONS = {"野艸", "野草"}

BOILERPLATE_PATTERNS = {
    "URL": re.compile(r"^\s*https?://\S+\s*$", re.IGNORECASE),
    "navigation line": re.compile(r"^\s*[^。！？]{0,80}(?:←|→)[^。！？]{0,80}\s*$"),
    "Wikisource project metadata": re.compile(r"姊妹计划|姊妹計劃|姐妹计划|姐妹計劃"),
    "Wikisource category metadata": re.compile(
        r"^\s*(?:百科|大典|粤典|粵典|图册分类|圖冊分類|数据项|數據項)"
    ),
    "author metadata": re.compile(r"^\s*作者[:：]\s*[^。！？]{0,40}\s*$"),
    "work publication metadata": re.compile(r"^\s*本作品收錄於|^\s*本作品收录于"),
}


def chinese_character_count(text: str) -> int:
    return len(CJK.findall(text))


def clean_obvious_boilerplate(
    lines: list[str],
) -> tuple[list[str], Counter[str], list[int]]:
    """Blank only explicit page boilerplate; preserve line numbers and all prose."""
    cleaned = list(lines)
    removed: Counter[str] = Counter()
    unresolved_toc_lines: list[int] = []

    for start_line, end_line in MANUALLY_VERIFIED_TOC_RANGES:
        if (
            start_line > len(lines)
            or end_line > len(lines) + 1
            or lines[start_line - 1].strip() not in TOC_LABELS
            or not SECTION.match(lines[end_line - 1].strip())
        ):
            raise ValueError(
                f"Verified table-of-contents boundary changed: "
                f"{start_line}-{end_line}"
            )

    i = 0
    while i < len(lines):
        if lines[i].strip() not in TOC_LABELS:
            i += 1
            continue

        manual_end_line = next(
            (
                end_line
                for start_line, end_line in MANUALLY_VERIFIED_TOC_RANGES
                if start_line == i + 1
            ),
            None,
        )
        if manual_end_line is not None:
            for j in range(i, manual_end_line - 1):
                if cleaned[j]:
                    cleaned[j] = ""
                    removed["manually verified table of contents block"] += 1
            i = manual_end_line - 1
            continue

        seen: set[str] = set()
        repeated_title_index = None
        upper_bound = min(len(lines), i + 180)
        for j in range(i + 1, upper_bound):
            candidate = lines[j].strip()
            if SECTION.match(candidate):
                break
            if not candidate:
                continue
            if candidate in seen and len(seen) >= 3:
                repeated_title_index = j
                break
            seen.add(candidate)

        if repeated_title_index is None:
            unresolved_toc_lines.append(i + 1)
            i += 1
            continue

        for j in range(i, repeated_title_index):
            cleaned[j] = ""
        removed["table of contents block"] += repeated_title_index - i
        i = repeated_title_index

    i = 0
    while i < len(lines):
        if lines[i].strip() != "←":
            i += 1
            continue

        navigation_end = None
        upper_bound = min(len(lines), i + 25)
        for j in range(i + 1, upper_bound):
            if SECTION.match(lines[j].strip()):
                break
            if lines[j].strip() == "→":
                navigation_end = j
                break

        if navigation_end is None or not any(
            re.match(r"^\s*作者[:：]", line)
            for line in lines[i:navigation_end + 1]
        ):
            i += 1
            continue

        for j in range(i, navigation_end + 1):
            if cleaned[j]:
                cleaned[j] = ""
                removed["Wikisource navigation block"] += 1
        i = navigation_end + 1

    for index, line in enumerate(lines):
        if not cleaned[index]:
            continue
        for reason, pattern in BOILERPLATE_PATTERNS.items():
            if pattern.search(line):
                cleaned[index] = ""
                removed[reason] += 1
                break

    return cleaned, removed, unresolved_toc_lines


def infer_collection(section_title: str) -> str:
    title = section_title.strip()
    known = FICTION_COLLECTIONS | MEMOIR_COLLECTIONS | PROSE_POETRY_COLLECTIONS
    if title in known:
        return title
    return "其他／待细分"


def genre_for_collection(collection: str) -> str:
    if collection in FICTION_COLLECTIONS:
        return "小说"
    if collection in MEMOIR_COLLECTIONS:
        return "回忆散文"
    if collection in PROSE_POETRY_COLLECTIONS:
        return "散文诗"
    return "杂文／史论及其他"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def load_existing_sample_ids() -> dict[str, list[str]]:
    if not SAMPLE.exists():
        return {}
    existing: dict[str, list[str]] = defaultdict(list)
    with SAMPLE.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            existing[row["genre"]].append(row["candidate_id"])
    return existing


def main() -> None:
    if not SOURCE.exists():
        raise FileNotFoundError(f"Corpus not found: {SOURCE}")

    original_text = SOURCE.read_text(encoding="utf-8-sig")
    original_lines = original_text.splitlines()
    cleaned_lines, removed, unresolved_toc_lines = clean_obvious_boilerplate(original_lines)
    cleaned_text = "\n".join(cleaned_lines)
    if original_text.endswith(("\n", "\r")):
        cleaned_text += "\n"
    CLEANED.write_text(cleaned_text, encoding="utf-8")

    candidate_rows: list[dict[str, object]] = []
    duplicate_map: dict[str, list[int]] = defaultdict(list)
    current_section = ""
    current_collection = ""
    for line_number, line in enumerate(cleaned_lines, start=1):
        section_match = SECTION.match(line.strip())
        if section_match:
            current_section = section_match.group(1).strip()
            current_collection = infer_collection(current_section)

        normalized = " ".join(line.split())
        if chinese_character_count(normalized) >= 80:
            duplicate_map[normalized].append(line_number)

        matches = list(VISUAL_TERMS.finditer(line))
        if not matches:
            continue
        terms = Counter(match.group(0) for match in matches)
        candidate_rows.append(
            {
                "candidate_id": f"L{line_number:05d}",
                "source_line": line_number,
                "source_heading": current_section,
                "collection": current_collection or "未分组",
                "genre": genre_for_collection(current_collection),
                "match_count": len(matches),
                "matched_terms": "; ".join(
                    f"{term}×{count}" for term, count in sorted(terms.items())
                ),
                "full_paragraph": line.strip(),
            }
        )

    write_csv(
        CANDIDATES,
        [
            "candidate_id",
            "source_line",
            "source_heading",
            "collection",
            "genre",
            "match_count",
            "matched_terms",
            "full_paragraph",
        ],
        candidate_rows,
    )

    grouped: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in candidate_rows:
        grouped[str(row["genre"])].append(row)
    rng = random.Random(3242)
    existing_sample_ids = load_existing_sample_ids()
    sample_rows: list[dict[str, object]] = []
    pilot_rows: list[dict[str, object]] = []
    for genre in sorted(grouped):
        rows = grouped[genre]
        by_id = {str(row["candidate_id"]): row for row in rows}
        prior_ids = existing_sample_ids.get(genre, [])
        if prior_ids and all(candidate_id in by_id for candidate_id in prior_ids):
            chosen = [by_id[candidate_id] for candidate_id in prior_ids]
        else:
            chosen = rng.sample(rows, min(8, len(rows)))
        for row in sorted(chosen, key=lambda item: int(item["source_line"])):
            paragraph = str(row["full_paragraph"])
            for occurrence_index, match in enumerate(
                VISUAL_TERMS.finditer(paragraph), start=1
            ):
                pilot_rows.append(
                    {
                        "pilot_id": f"{row['candidate_id']}-O{occurrence_index}",
                        "candidate_id": row["candidate_id"],
                        "source_line": row["source_line"],
                        "collection": row["collection"],
                        "genre": row["genre"],
                        "matched_term": match.group(0),
                        "full_context": paragraph,
                        "manual_category": "",
                        "viewer": "",
                        "target": "",
                        "source_status": "",
                        "decision_note": "",
                    }
                )
            first_term = VISUAL_TERMS.search(paragraph)
            excerpt = paragraph
            if first_term and len(paragraph) > 360:
                start = max(0, first_term.start() - 150)
                end = min(len(paragraph), first_term.end() + 210)
                excerpt = ("…" if start else "") + paragraph[start:end] + (
                    "…" if end < len(paragraph) else ""
                )
            sample_rows.append(
                {
                    "candidate_id": row["candidate_id"],
                    "source_line": row["source_line"],
                    "collection": row["collection"],
                    "genre": row["genre"],
                    "matched_terms": row["matched_terms"],
                    "excerpt_for_review": excerpt,
                    "manual_label": "",
                    "review_note": "",
                }
            )
    write_csv(
        SAMPLE,
        [
            "candidate_id",
            "source_line",
            "collection",
            "genre",
            "matched_terms",
            "excerpt_for_review",
            "manual_label",
            "review_note",
        ],
        sample_rows,
    )
    write_csv(
        PILOT,
        [
            "pilot_id",
            "candidate_id",
            "source_line",
            "collection",
            "genre",
            "matched_term",
            "full_context",
            "manual_category",
            "viewer",
            "target",
            "source_status",
            "decision_note",
        ],
        pilot_rows,
    )

    repeated_rows = [
        {
            "cjk_chars": chinese_character_count(paragraph),
            "occurrences": len(line_numbers),
            "source_lines": "; ".join(map(str, line_numbers)),
            "paragraph": paragraph,
        }
        for paragraph, line_numbers in duplicate_map.items()
        if len(line_numbers) > 1
    ]
    repeated_rows.sort(key=lambda row: (-int(row["occurrences"]), -int(row["cjk_chars"])))
    write_csv(
        DUPLICATES,
        ["cjk_chars", "occurrences", "source_lines", "paragraph"],
        repeated_rows,
    )

    remaining_hits = sum(
        len(VISUAL_TERMS.findall(line)) for line in cleaned_lines
    )
    remaining_candidate_lines = len(candidate_rows)
    report_lines = [
        "# 第二步：清理规则与候选句抽查",
        "",
        "## 清理规则",
        "",
        "原始语料保持不变；清理版保留原行号（被排除的行以空行代替），方便回查原文。",
        "",
        "1. 统一为 UTF-8，并保留原有繁简字形和正文标点；不擅自改写文本。",
        "2. 删除可明确识别的独立网页地址、完整前后页导航块、残留箭头、维基姊妹计划／分类信息、作者元数据行和作品收录说明。",
        "3. 目录通常须能确认正文起点才删除；另将三处目录逐行核对到下一个文集分隔标题后，按已核实范围清理。无法确认的目录仍保留。",
        "4. 不自动删除重复段落、不删除日期和标题、不因含有目标词就改动正文；疑似重复段落单独列出供人工判断。",
        "5. 清理版只用于后续抽查和加工，仍需人工核对文本边界后才可作为最终分析语料。",
        "",
        "## 清理结果",
        "",
        f"- 原始行数：{len(original_lines):,}；清理后行数：{len(cleaned_lines):,}（行号保持一致）。",
        f"- 已清理页面导航／元数据：{sum(removed.values()):,} 行。",
        "- 人工核实的目录范围（起始目录行至下一文集分隔标题前）：9974–9989、11126–11475、11748–11873。",
    ]
    for reason, count in removed.items():
        report_lines.append(f"  - {reason}：{count:,} 行。")
    report_lines.extend(
        [
            f"- 未能安全判断正文边界、因此保留的目录块：{len(unresolved_toc_lines)} 处"
            + (
                f"（原文行号：{', '.join(map(str, unresolved_toc_lines))}）。"
                if unresolved_toc_lines
                else "。"
            ),
            f"- 清理后目标词仍命中 {remaining_hits:,} 次，分布在 {remaining_candidate_lines:,} 行。",
            f"- 长度至少80字且逐字完全重复的段落：{len(repeated_rows):,} 组；暂不自动删除。",
            "",
            "## 抽查说明",
            "",
            f"- 抽查表按文类分层，每类最多抽取8段，共 {len(sample_rows)} 段；首次抽样随机种子为3242，重跑时保留现有样本编号。",
            f"- 试标表将这些段落里的每个关键词命中拆成单独记录，共 {len(pilot_rows)} 处；相同段落中不同用法可以分别标注。",
            "- 抽查时重点判断：命中词是否真的表示视觉／观察；上下文能否判明观看者和对象；文本是否为正文；是否为同一段重复收录。",
            "- 抽样只能检查清理规则是否合理，不能代替对全部候选句的分类。",
            "",
            "## 输出文件",
            "",
            f"- 清理副本：`{CLEANED.name}`",
            f"- 全部候选段落：`{CANDIDATES.name}`",
            f"- 分层抽查表：`{SAMPLE.name}`（留有人工标签和备注栏）",
            f"- 逐次试标表：`{PILOT.name}`（每次命中一行；初步标签见第三步人工编码文件）",
            "- 第三步试标规则与初步编码：`期末论文_第三步_试标规则.md`、`期末论文_第三步_试标人工编码.csv`",
            "- 全量标注表模板：`期末论文_第三步_全量标注表.csv`（由 `期末论文_第三步_整理全量标注表.py` 生成；人工编码栏留空）",
            f"- 疑似重复段落：`{DUPLICATES.name}`",
            f"- 本脚本：`{Path(__file__).name}`",
            "",
        ]
    )
    REPORT.write_text("\n".join(report_lines), encoding="utf-8")

    print(
        f"Removed lines: {sum(removed.values())}; "
        f"unresolved TOCs: {len(unresolved_toc_lines)}"
    )
    print(f"Candidate lines after cleaning: {remaining_candidate_lines}")
    print(f"Long exact duplicate groups: {len(repeated_rows)}")
    print(f"Stratified sample size: {len(sample_rows)}")
    print(f"Occurrence-level pilot rows: {len(pilot_rows)}")
    print(f"Cleaned copy: {CLEANED}")
    print(f"Report: {REPORT}")


if __name__ == "__main__":
    main()
