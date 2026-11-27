# -*- coding: utf-8 -*-
"""Build a non-destructive occurrence-level annotation template."""
import csv
from pathlib import Path
import re

from 期末论文_第二步_清理与抽查 import (
    CANDIDATES,
    DUPLICATES,
    SECTION,
    SOURCE,
    TOC_LABELS,
    VISUAL_TERMS,
    clean_obvious_boilerplate,
)


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "期末论文_第三步_全量标注表.csv"

COLLECTION_HEADINGS = {
    "魯迅原創作品及文章",
    "鲁迅原创作品及文章",
    "吶喊",
    "呐喊",
    "彷徨",
    "故事新編",
    "故事新编",
    "朝花夕拾",
    "野艸",
    "野草",
    "墳",
    "华盖集",
    "華蓋集",
    "華蓋集續編",
    "華蓋集續編補編",
    "而已集",
    "三閒集",
    "二心集",
    "偽自由書",
    "南腔北調集",
    "准風月談",
    "集外集",
    "集外集拾遺",
    "集外集拾遺補編",
    "且介亭雜文",
    "且介亭雜文附集",
    "且介亭雜文末編",
    "花邊文學",
    "且介亭雜文二集",
    "魯迅詩集",
}


def find_toc_title_starts(
    lines: list[str], cleaned_lines: list[str]
) -> tuple[dict[int, str], int]:
    title_starts: dict[int, str] = {}
    unresolved = 0
    for index, line in enumerate(lines):
        if line.strip() not in TOC_LABELS:
            continue

        seen: set[str] = set()
        body_start = None
        upper_bound = min(len(lines), index + 180)
        for candidate_index in range(index + 1, upper_bound):
            candidate = lines[candidate_index].strip()
            if SECTION.match(candidate):
                break
            if not candidate:
                continue
            if candidate in seen and len(seen) >= 3:
                body_start = candidate_index
                break
            seen.add(candidate)

        if body_start is None:
            unresolved += 1
            continue

        toc_titles = {
            lines[toc_index].strip()
            for toc_index in range(index + 1, body_start)
            if lines[toc_index].strip()
        }
        for body_index in range(body_start, len(lines)):
            body_line = cleaned_lines[body_index].strip()
            if (
                SECTION.match(lines[body_index].strip())
                or lines[body_index].strip() in TOC_LABELS
            ):
                break
            if body_line in toc_titles:
                title_starts[body_index + 1] = body_line

    return title_starts, unresolved


def find_page_title_starts(lines: list[str]) -> dict[int, str]:
    title_starts: dict[int, str] = {}
    for author_index, line in enumerate(lines):
        if not re.match(r"^\s*作者[:：]", line):
            continue

        title_index = author_index - 1
        while title_index >= 0 and not lines[title_index].strip():
            title_index -= 1
        if title_index < 0:
            continue

        title = lines[title_index].strip()
        for navigation_index in range(
            author_index + 1, min(len(lines), author_index + 25)
        ):
            navigation_line = lines[navigation_index].strip()
            if SECTION.match(navigation_line) or re.match(
                r"^\s*作者[:：]", lines[navigation_index]
            ):
                break
            if "→" in navigation_line:
                title_starts[navigation_index + 2] = title
                break

    return title_starts


def duplicate_line_map() -> dict[int, str]:
    result: dict[int, str] = {}
    duplicate_csv = ROOT / "期末论文_第二步_疑似重复段落.csv"
    with duplicate_csv.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            source_lines = row["source_lines"]
            for line_number in source_lines.split("; "):
                result[int(line_number)] = source_lines
    return result


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(
            f"Refusing to overwrite an existing annotation table: {OUTPUT}"
        )
    if not CANDIDATES.exists() or not DUPLICATES.exists():
        raise FileNotFoundError(
            "Run the second-step cleaning and sampling script before this script."
        )

    original_lines = SOURCE.read_text(encoding="utf-8-sig").splitlines()
    cleaned_lines, _, unresolved_tocs = clean_obvious_boilerplate(original_lines)
    toc_title_starts, _ = find_toc_title_starts(original_lines, cleaned_lines)
    page_title_starts = find_page_title_starts(original_lines)
    duplicates = duplicate_line_map()

    with CANDIDATES.open(encoding="utf-8-sig", newline="") as file:
        candidate_rows = list(csv.DictReader(file))
    candidates_by_line = {
        int(row["source_line"]): row for row in candidate_rows
    }

    output_rows: list[dict[str, object]] = []
    current_work_title = ""
    title_status = "待核对"
    for line_number, original_line in enumerate(original_lines, start=1):
        section_match = SECTION.match(original_line.strip())
        if section_match:
            current_heading = section_match.group(1).strip()
            if current_heading in COLLECTION_HEADINGS:
                current_work_title = ""
                title_status = "待按篇名边界核实"
            else:
                current_work_title = current_heading
                title_status = "暂用最近分隔标题，需核实"

        if line_number in page_title_starts:
            current_work_title = page_title_starts[line_number]
            title_status = "页面标题，需核实正文范围"

        if line_number in toc_title_starts:
            current_work_title = toc_title_starts[line_number]
            title_status = "目录篇名在清理后正文中匹配"

        candidate = candidates_by_line.get(line_number)
        if candidate is None:
            continue

        for occurrence_index, match in enumerate(
            VISUAL_TERMS.finditer(candidate["full_paragraph"]), start=1
        ):
            duplicate_sources = duplicates.get(line_number, "")
            output_rows.append(
                {
                    "annotation_id": f"{candidate['candidate_id']}-O{occurrence_index}",
                    "source_line": line_number,
                    "collection_or_group": candidate["collection"],
                    "nearest_section_heading": candidate["source_heading"],
                    "work_title": current_work_title,
                    "work_title_status": title_status,
                    "genre": candidate["genre"],
                    "original_context": candidate["full_paragraph"],
                    "matched_term": match.group(0),
                    "match_start_char_1based": match.start() + 1,
                    "match_end_char_inclusive": match.end(),
                    "manual_category": "",
                    "viewer": "",
                    "viewed_object": "",
                    "source_status": "",
                    "decision_reason": "",
                    "duplicate_status": (
                        "POSSIBLE_EXACT_DUPLICATE"
                        if duplicate_sources
                        else "NO_LONG_EXACT_DUPLICATE_FLAG"
                    ),
                    "duplicate_source_lines": duplicate_sources,
                }
            )

    fieldnames = [
        "annotation_id",
        "source_line",
        "collection_or_group",
        "nearest_section_heading",
        "work_title",
        "work_title_status",
        "genre",
        "original_context",
        "matched_term",
        "match_start_char_1based",
        "match_end_char_inclusive",
        "manual_category",
        "viewer",
        "viewed_object",
        "source_status",
        "decision_reason",
        "duplicate_status",
        "duplicate_source_lines",
    ]
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(output_rows)

    print(f"Candidate passages: {len(candidate_rows)}")
    print(f"Occurrence-level rows: {len(output_rows)}")
    print(f"TOC title starts matched: {len(toc_title_starts)}")
    print(f"Page title starts matched: {len(page_title_starts)}")
    print(f"Unresolved TOC blocks: {unresolved_tocs}")
    possible_duplicates = sum(
        bool(row["duplicate_source_lines"]) for row in output_rows
    )
    print(f"Possible duplicate occurrence rows: {possible_duplicates}")
    print(f"Annotation template: {OUTPUT}")


if __name__ == "__main__":
    main()
