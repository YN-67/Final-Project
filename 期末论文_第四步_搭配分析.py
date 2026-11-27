# -*- coding: utf-8 -*-
"""Explore word collocates around the cleaned Lu Xun visual-term candidates."""
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
import math
from pathlib import Path
import re
from typing import Any

import jieba
from scipy.stats import fisher_exact

from 期末论文_第二步_清理与抽查 import (
    CANDIDATES,
    CLEANED,
    DUPLICATES,
    SOURCE,
    VISUAL_TERMS,
)


ROOT = Path(__file__).resolve().parent
ANNOTATIONS = ROOT / "期末论文_第三步_全量标注表.csv"
STOPWORDS = ROOT / "期末论文_第四步_停用词.txt"
DEDUPED_TEXT = ROOT / "期末论文_第四步_去重分析版.txt"
WINDOWS = ROOT / "期末论文_第四步_搭配分析_窗口表.csv"
COLLOCATES = ROOT / "期末论文_第四步_搭配分析_PPMI.csv"
FISHER = ROOT / "期末论文_第四步_搭配分析_Fisher.csv"
TERM_COUNTS = ROOT / "期末论文_第四步_搭配分析_词形频数.csv"
REPORT = ROOT / "期末论文_第四步_搭配分析说明.md"

WINDOW_SIZE = 5
MIN_WINDOW_FREQUENCY = 5
TOKENIZER_USER_WORDS = (
    "仔細",
    "參看",
    "雖然",
    "飄飄然",
    "偶然",
    "肅然",
    "悽然",
    "驟然",
    "然後",
)
SENTENCE_ENDINGS = frozenset("。！？!?；;")
WORD_TOKEN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[A-Za-z0-9]+")
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(
    path: Path, fieldnames: list[str], rows: list[dict[str, Any]]
) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def load_later_duplicate_lines(cleaned_lines: list[str]) -> tuple[set[int], int]:
    later_lines: set[int] = set()
    duplicate_groups = read_csv(DUPLICATES)
    for row in duplicate_groups:
        source_lines = [int(value) for value in row["source_lines"].split("; ")]
        if len(source_lines) < 2:
            continue
        expected = " ".join(row["paragraph"].split())
        for line_number in source_lines:
            if not 1 <= line_number <= len(cleaned_lines):
                raise ValueError(f"Duplicate line is outside the corpus: {line_number}")
            actual = " ".join(cleaned_lines[line_number - 1].split())
            if actual != expected:
                raise ValueError(
                    f"Duplicate text no longer matches at source line {line_number}"
                )
        later_lines.update(source_lines[1:])
    return later_lines, len(duplicate_groups)


def tokenize_line(
    tokenizer: jieba.Tokenizer, line: str
) -> tuple[dict[int, list[tuple[str, int, int]]], list[int]]:
    sentence_boundaries = [
        index for index, character in enumerate(line)
        if character in SENTENCE_ENDINGS
    ]
    sentences: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    for word, start, end in tokenizer.tokenize(line, HMM=False):
        if not WORD_TOKEN.fullmatch(word):
            continue
        sentence_id = bisect_left(sentence_boundaries, start)
        sentences[sentence_id].append((word, start, end))
    return sentences, sentence_boundaries


def update_background_pairs(
    sentences: dict[int, list[tuple[str, int, int]]],
    stopwords: set[str],
    counts: Counter[str],
) -> int:
    pair_total = 0
    for tokens in sentences.values():
        for center_index in range(len(tokens)):
            left = range(max(0, center_index - WINDOW_SIZE), center_index)
            right = range(
                center_index + 1,
                min(len(tokens), center_index + WINDOW_SIZE + 1),
            )
            for neighbor_index in (*left, *right):
                neighbor = tokens[neighbor_index][0]
                if neighbor in stopwords:
                    continue
                counts[neighbor] += 1
                pair_total += 1
    return pair_total


def sentence_text(line: str, boundaries: list[int], start: int, end: int) -> str:
    sentence_start = 0
    sentence_end = len(line)
    for boundary in boundaries:
        if boundary < start:
            sentence_start = boundary + 1
        elif boundary >= end:
            sentence_end = boundary + 1
            break
    return line[sentence_start:sentence_end].strip()


def build_line_events(
    line_number: int,
    line: str,
    annotations: list[dict[str, str]],
    later_duplicate_lines: set[int],
    stopwords: set[str],
    tokenizer: jieba.Tokenizer,
) -> list[dict[str, Any]]:
    sentence_tokens, boundaries = tokenize_line(tokenizer, line)
    grouped: dict[tuple[int, int, int], dict[str, Any]] = {}

    for annotation in annotations:
        target_start = int(annotation["match_start_char_1based"]) - 1
        target_end = int(annotation["match_end_char_inclusive"])
        target_term = annotation["matched_term"]
        if line[target_start:target_end] != target_term:
            raise ValueError(
                f"Annotation span mismatch at {annotation['annotation_id']}"
            )

        sentence_id = bisect_left(boundaries, target_start)
        tokens = sentence_tokens.get(sentence_id, [])
        overlapping = [
            token for token in tokens
            if token[1] < target_end and token[2] > target_start
        ]
        if not overlapping:
            raise ValueError(
                f"No token overlaps target {annotation['annotation_id']}"
            )

        anchor_start = min(token[1] for token in overlapping)
        anchor_end = max(token[2] for token in overlapping)
        key = (sentence_id, anchor_start, anchor_end)
        if key not in grouped:
            grouped[key] = {
                "sentence_id": sentence_id,
                "anchor_start": anchor_start,
                "anchor_end": anchor_end,
                "anchor_token": "".join(token[0] for token in overlapping),
                "annotations": [],
                "tokens": tokens,
                "sentence": sentence_text(
                    line, boundaries, anchor_start, anchor_end
                ),
            }
        grouped[key]["annotations"].append(annotation)

    events: list[dict[str, Any]] = []
    for (_, anchor_start, anchor_end), event in sorted(grouped.items()):
        tokens = event["tokens"]
        left_tokens = [
            token[0] for token in tokens if token[2] <= anchor_start
        ][-WINDOW_SIZE:]
        right_tokens = [
            token[0] for token in tokens if token[1] >= anchor_end
        ][:WINDOW_SIZE]
        selected = left_tokens + right_tokens
        collocates = [word for word in selected if word not in stopwords]

        annotations_for_event = event["annotations"]
        forms = sorted({row["matched_term"] for row in annotations_for_event})
        families = {
            "KAN" if form.startswith("看") else "OTHER"
            for form in forms
        }
        family = next(iter(families)) if len(families) == 1 else "MIXED"
        first = annotations_for_event[0]
        source_line = int(first["source_line"])
        events.append(
            {
                "event_id": f"L{source_line:05d}-T{anchor_start + 1}",
                "source_line": source_line,
                "annotation_ids": ";".join(
                    row["annotation_id"] for row in annotations_for_event
                ),
                "match_count_in_anchor": len(annotations_for_event),
                "matched_terms": ";".join(forms),
                "anchor_token": event["anchor_token"],
                "lexical_family": family,
                "work_title": first["work_title"],
                "genre": first["genre"],
                "left_window": " ".join(left_tokens),
                "right_window": " ".join(right_tokens),
                "collocate_tokens": collocates,
                "sentence_context": event["sentence"],
                "duplicate_source_lines": first["duplicate_source_lines"],
                "include_in_primary": source_line not in later_duplicate_lines,
            }
        )
    return events


def calculate_ppmi(
    events: list[dict[str, Any]],
    background_counts: Counter[str],
    background_pair_total: int,
    variant: str,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    groups = {
        "ALL_CANDIDATES": events,
        "KAN_FAMILY": [event for event in events if event["lexical_family"] == "KAN"],
        "OTHER_VISUAL_TERMS": [
            event for event in events if event["lexical_family"] == "OTHER"
        ],
    }

    for group_name, group_events in groups.items():
        cooccurrences: Counter[str] = Counter()
        window_frequency: Counter[str] = Counter()
        for event in group_events:
            cooccurrences.update(event["collocate_tokens"])
            window_frequency.update(set(event["collocate_tokens"]))

        target_pair_total = sum(
            len(event["collocate_tokens"]) for event in group_events
        )
        if target_pair_total == 0:
            continue
        for word, observed_pairs in cooccurrences.items():
            windows_with_word = window_frequency[word]
            background_pairs = background_counts[word]
            if (
                windows_with_word < MIN_WINDOW_FREQUENCY
                or background_pairs == 0
            ):
                continue
            mi = math.log2(
                observed_pairs * background_pair_total
                / (target_pair_total * background_pairs)
            )
            result.append(
                {
                    "corpus_variant": variant,
                    "target_group": group_name,
                    "collocate": word,
                    "target_event_windows": len(group_events),
                    "windows_with_collocate": windows_with_word,
                    "cooccurrence_pairs": observed_pairs,
                    "target_context_pair_total": target_pair_total,
                    "background_pair_frequency": background_pairs,
                    "background_pair_total": background_pair_total,
                    "MI": mi,
                    "PPMI": max(0.0, mi),
                }
            )
    return result


def benjamini_hochberg(rows: list[dict[str, Any]]) -> None:
    ordered = sorted(rows, key=lambda row: row["p_value"])
    total = len(ordered)
    minimum = 1.0
    for rank in range(total, 0, -1):
        row = ordered[rank - 1]
        adjusted = min(1.0, row["p_value"] * total / rank)
        minimum = min(minimum, adjusted)
        row["q_value"] = minimum


def calculate_fisher(
    events: list[dict[str, Any]], variant: str
) -> list[dict[str, Any]]:
    kan_events = [
        event for event in events if event["lexical_family"] == "KAN"
    ]
    other_events = [
        event for event in events if event["lexical_family"] == "OTHER"
    ]
    kan_frequency: Counter[str] = Counter()
    other_frequency: Counter[str] = Counter()
    for event in kan_events:
        kan_frequency.update(set(event["collocate_tokens"]))
    for event in other_events:
        other_frequency.update(set(event["collocate_tokens"]))

    result: list[dict[str, Any]] = []
    words = set(kan_frequency) | set(other_frequency)
    for word in words:
        kan_with = kan_frequency[word]
        other_with = other_frequency[word]
        if kan_with + other_with < MIN_WINDOW_FREQUENCY:
            continue
        table = [
            [kan_with, len(kan_events) - kan_with],
            [other_with, len(other_events) - other_with],
        ]
        test = fisher_exact(table, alternative="two-sided")
        result.append(
            {
                "corpus_variant": variant,
                "collocate": word,
                "kan_event_windows": len(kan_events),
                "kan_windows_with_word": kan_with,
                "other_event_windows": len(other_events),
                "other_windows_with_word": other_with,
                "odds_ratio": float(test.statistic),
                "p_value": float(test.pvalue),
                "q_value": 1.0,
            }
        )
    benjamini_hochberg(result)
    return result


def main() -> None:
    if not CLEANED.exists() or not ANNOTATIONS.exists() or not STOPWORDS.exists():
        raise FileNotFoundError("Run the corpus cleaning and annotation-template steps first.")

    cleaned_text = CLEANED.read_text(encoding="utf-8")
    cleaned_lines = cleaned_text.splitlines()
    source_lines = SOURCE.read_text(encoding="utf-8-sig").splitlines()
    if len(cleaned_lines) != len(source_lines):
        raise ValueError("The cleaned copy no longer preserves source line numbers.")

    annotations = read_csv(ANNOTATIONS)
    if len(annotations) != 1578:
        raise ValueError(
            f"Expected 1,578 candidate occurrences after TOC cleanup; found {len(annotations)}."
        )
    if len({row["annotation_id"] for row in annotations}) != len(annotations):
        raise ValueError("Annotation IDs are not unique.")
    candidate_rows = read_csv(CANDIDATES)
    if sum(int(row["match_count"]) for row in candidate_rows) != len(annotations):
        raise ValueError("Candidate and occurrence-level counts do not agree.")
    for row in candidate_rows:
        expected_matches = list(VISUAL_TERMS.finditer(row["full_paragraph"]))
        if len(expected_matches) != int(row["match_count"]):
            raise ValueError(
                f"Candidate match count changed at source line {row['source_line']}"
            )

    later_duplicate_lines, duplicate_group_count = load_later_duplicate_lines(
        cleaned_lines
    )
    rows_by_line: dict[int, list[dict[str, str]]] = defaultdict(list)
    for row in annotations:
        source_line = int(row["source_line"])
        if row["original_context"] != cleaned_lines[source_line - 1].strip():
            raise ValueError(
                f"Annotation context differs from cleaned source at line {source_line}"
            )
        rows_by_line[source_line].append(row)

    stopwords = {
        line.strip()
        for line in STOPWORDS.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    }
    tokenizer = jieba.Tokenizer()
    for term in {row["matched_term"] for row in annotations}:
        tokenizer.add_word(term, freq=100_000_000)
    for word in TOKENIZER_USER_WORDS:
        tokenizer.add_word(word, freq=100_000_000)

    all_background: Counter[str] = Counter()
    primary_background: Counter[str] = Counter()
    all_pair_total = 0
    primary_pair_total = 0
    events: list[dict[str, Any]] = []
    cjk_all = 0
    cjk_primary = 0
    nonempty_all = 0
    nonempty_primary = 0
    deduped_lines = list(cleaned_lines)

    for line_number, line in enumerate(cleaned_lines, start=1):
        if line.strip():
            nonempty_all += 1
            cjk_all += len(CJK.findall(line))
        included_primary = line_number not in later_duplicate_lines
        if not included_primary:
            deduped_lines[line_number - 1] = ""
        elif line.strip():
            nonempty_primary += 1
            cjk_primary += len(CJK.findall(line))

        sentence_tokens, _ = tokenize_line(tokenizer, line)
        all_pair_total += update_background_pairs(
            sentence_tokens, stopwords, all_background
        )
        if included_primary:
            primary_pair_total += update_background_pairs(
                sentence_tokens, stopwords, primary_background
            )

        line_annotations = rows_by_line.get(line_number, [])
        if line_annotations:
            events.extend(
                build_line_events(
                    line_number,
                    line.strip(),
                    line_annotations,
                    later_duplicate_lines,
                    stopwords,
                    tokenizer,
                )
            )

    if sum(len(event["annotation_ids"].split(";")) for event in events) != len(annotations):
        raise ValueError("Some annotation matches were lost or merged incorrectly.")

    deduped_text = "\n".join(deduped_lines)
    if cleaned_text.endswith(("\n", "\r")):
        deduped_text += "\n"
    DEDUPED_TEXT.write_text(deduped_text, encoding="utf-8")

    primary_events = [event for event in events if event["include_in_primary"]]
    all_ppmi = calculate_ppmi(
        events, all_background, all_pair_total, "with_duplicates"
    )
    primary_ppmi = calculate_ppmi(
        primary_events, primary_background, primary_pair_total, "deduplicated"
    )
    ppmi_rows = all_ppmi + primary_ppmi
    write_csv(
        COLLOCATES,
        [
            "corpus_variant",
            "target_group",
            "collocate",
            "target_event_windows",
            "windows_with_collocate",
            "cooccurrence_pairs",
            "target_context_pair_total",
            "background_pair_frequency",
            "background_pair_total",
            "MI",
            "PPMI",
        ],
        ppmi_rows,
    )

    fisher_rows = calculate_fisher(events, "with_duplicates")
    fisher_rows.extend(calculate_fisher(primary_events, "deduplicated"))
    write_csv(
        FISHER,
        [
            "corpus_variant",
            "collocate",
            "kan_event_windows",
            "kan_windows_with_word",
            "other_event_windows",
            "other_windows_with_word",
            "odds_ratio",
            "p_value",
            "q_value",
        ],
        fisher_rows,
    )

    term_all: Counter[str] = Counter()
    term_primary: Counter[str] = Counter()
    for row in annotations:
        term_all[row["matched_term"]] += 1
        if int(row["source_line"]) not in later_duplicate_lines:
            term_primary[row["matched_term"]] += 1
    write_csv(
        TERM_COUNTS,
        ["matched_term", "all_occurrences", "deduplicated_occurrences"],
        [
            {
                "matched_term": term,
                "all_occurrences": term_all[term],
                "deduplicated_occurrences": term_primary[term],
            }
            for term in sorted(term_all, key=lambda value: (-term_all[value], value))
        ],
    )

    window_rows = [
        {
            "event_id": event["event_id"],
            "source_line": event["source_line"],
            "annotation_ids": event["annotation_ids"],
            "match_count_in_anchor": event["match_count_in_anchor"],
            "matched_terms": event["matched_terms"],
            "anchor_token": event["anchor_token"],
            "lexical_family": event["lexical_family"],
            "work_title": event["work_title"],
            "genre": event["genre"],
            "left_window": event["left_window"],
            "right_window": event["right_window"],
            "include_in_primary": event["include_in_primary"],
            "duplicate_source_lines": event["duplicate_source_lines"],
            "sentence_context": event["sentence_context"],
        }
        for event in events
    ]
    write_csv(
        WINDOWS,
        [
            "event_id",
            "source_line",
            "annotation_ids",
            "match_count_in_anchor",
            "matched_terms",
            "anchor_token",
            "lexical_family",
            "work_title",
            "genre",
            "left_window",
            "right_window",
            "include_in_primary",
            "duplicate_source_lines",
            "sentence_context",
        ],
        window_rows,
    )

    write_report(
        events,
        primary_events,
        ppmi_rows,
        fisher_rows,
        len(annotations),
        duplicate_group_count,
        len(later_duplicate_lines),
        cjk_all,
        cjk_primary,
        nonempty_all,
        nonempty_primary,
        all_pair_total,
        primary_pair_total,
    )
    print(f"Candidate occurrence rows: {len(annotations)}")
    print(f"Candidate token anchors: {len(events)}")
    print(f"Deduplicated token anchors: {len(primary_events)}")
    print(f"Long exact duplicate groups: {duplicate_group_count}")
    print(f"Later duplicate source lines removed: {len(later_duplicate_lines)}")
    print(f"PPMI rows: {len(ppmi_rows)}; Fisher rows: {len(fisher_rows)}")
    print(f"Report: {REPORT}")


def write_report(
    events: list[dict[str, Any]],
    primary_events: list[dict[str, Any]],
    ppmi_rows: list[dict[str, Any]],
    fisher_rows: list[dict[str, Any]],
    annotation_count: int,
    duplicate_group_count: int,
    duplicate_line_count: int,
    cjk_all: int,
    cjk_primary: int,
    nonempty_all: int,
    nonempty_primary: int,
    all_pair_total: int,
    primary_pair_total: int,
) -> None:
    primary_all = [
        row for row in ppmi_rows
        if row["corpus_variant"] == "deduplicated"
        and row["target_group"] == "ALL_CANDIDATES"
    ]
    primary_kan = [
        row for row in ppmi_rows
        if row["corpus_variant"] == "deduplicated"
        and row["target_group"] == "KAN_FAMILY"
    ]
    duplicate_all = [
        row for row in ppmi_rows
        if row["corpus_variant"] == "with_duplicates"
        and row["target_group"] == "ALL_CANDIDATES"
    ]
    significant = [
        row for row in fisher_rows
        if row["corpus_variant"] == "deduplicated"
        and row["q_value"] < 0.05
    ]

    def top_rows(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
        return sorted(
            rows,
            key=lambda row: (
                -row[key],
                -row["windows_with_collocate"],
                row["collocate"],
            ),
        )[:12]

    top10_overlap = len(
        {row["collocate"] for row in top_rows(primary_all, "PPMI")[:10]}
        & {row["collocate"] for row in top_rows(duplicate_all, "PPMI")[:10]}
    )

    lines = [
        "# 第四步：搭配词分析（候选用法探索）",
        "",
        "## 语料与去重",
        "",
        f"- 清理版候选命中：{annotation_count:,} 处；按长段落完全重复、每组只留最早文本后，保留 {len(primary_events):,} 个搭配窗口。",
        f"- 长段落重复组：{duplicate_group_count} 组；删除较晚副本所在行 {duplicate_line_count} 行。主结果使用去重语料；另保留含重复的敏感性对照。",
        f"- 去重前／后非空行：{nonempty_all:,}／{nonempty_primary:,}；汉字数：{cjk_all:,}／{cjk_primary:,}。",
        "",
        "## 统一的计算办法",
        "",
        f"- 用 Jieba {jieba.__version__} 精确模式（HMM 关闭）分词；每个匹配词加入用户词典，并把抽查确认被错误拆开的传统词形（{'、'.join(TOKENIZER_USER_WORDS)}）作为词典补充。一个匹配落在较大的分词词语内部时，以该完整词语作为中心锚点；同一锚点内多处匹配不重复建立窗口。",
        f"- 窗口取同一原文行、同一句中中心词前后各 {WINDOW_SIZE} 个分词词语；句末标点不跨越。停用词只从搭配统计中排除，不改变窗口距离。停用词表见 `{STOPWORDS.name}`。",
        f"- MI 按“目标窗口中的搭配词位置”与全语料背景位置的独立期望计算。背景也以每个词为中心，取同句前后各 {WINDOW_SIZE} 个词，使用与目标窗口一致的邻词范围和停用词规则；PPMI 将负 MI 置为 0。仅列至少出现在5个目标窗口中的词，避免少数例子造成高分。",
        "- Fisher 精确检验比较“看”字族与其他视觉词族的窗口中，某词是否出现；对同时检验的词计算 Benjamini–Hochberg q 值。此比较是词族差异，不等同于人工语义类别比较。",
        "",
        "## 初步结果",
        "",
        f"- 分词后的候选锚点：去重前 {len(events):,} 个，主分析 {len(primary_events):,} 个；全语料背景词对数（去重前／后）：{all_pair_total:,}／{primary_pair_total:,}。",
        "- 下表列出去重语料中全候选组的 PPMI 前列词。分数表示它们在候选窗口附近比在全语料一般位置更常出现，不证明因果或作者意图。",
        f"- 去重敏感性检查：含重复与去重语料的全候选组前十搭配词有 {top10_overlap}/10 重合，排名整体稳定。",
        "",
        "| 搭配词 | 窗口数 | 共现位置数 | PPMI |",
        "|---|---:|---:|---:|",
    ]
    for row in top_rows(primary_all, "PPMI"):
        lines.append(
            f"| {row['collocate']} | {row['windows_with_collocate']} | "
            f"{row['cooccurrence_pairs']} | {row['PPMI']:.3f} |"
        )

    lines.extend(
        [
            "",
            "### “看”字族的搭配",
            "",
            "| 搭配词 | 窗口数 | 共现位置数 | PPMI |",
            "|---|---:|---:|---:|",
        ]
    )
    for row in top_rows(primary_kan, "PPMI"):
        lines.append(
            f"| {row['collocate']} | {row['windows_with_collocate']} | "
            f"{row['cooccurrence_pairs']} | {row['PPMI']:.3f} |"
        )

    lines.extend(
        [
            "",
            "### Fisher 检验",
            "",
            f"去重后有 {len(significant)} 个搭配词在“看”字族与其他视觉词族之间达到 q < .05。完整效应量、原始 p 值和校正后的 q 值见 `{FISHER.name}`。",
        ]
    )
    if significant:
        lines.extend(
            [
                "",
                "| 搭配词 | 看字族中出现 | 其他词族中出现 | 优势比 | q值 |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for row in sorted(significant, key=lambda item: item["q_value"])[:15]:
            lines.append(
                f"| {row['collocate']} | {row['kan_windows_with_word']}/"
                f"{row['kan_event_windows']} | {row['other_windows_with_word']}/"
                f"{row['other_event_windows']} | {row['odds_ratio']:.3g} | "
                f"{row['q_value']:.3g} |"
            )

    lines.extend(
        [
            "",
            "## 阅读结果时的限制",
            "",
            "原句抽查显示，排名高不等于能直接当作主题结论：例如「定睛再看」和「瞥了小栓一眼」是可解释的观看搭配；「頁」有不少来自「參看本卷第11頁」一类查阅注释；未修正分词时的「仔」其实是「仔細」被拆开，因此已补入词典并重算。「雖然」是连接词，已列入停用词，不把它当作主题搭配。另有「嫦娥」集中在《奔月》，「天天」集中在《过客》的少数句子，不能据此概括全部作品。",
            "这一轮是候选命中的搭配探索：全量标注表中的语义类别、引文来源尚未全部填写。因此不能把词族差异写成“看人／围观”与“社会观察”的最终比较。标注完成后应按人工确认的类别重新筛选，并回到窗口表中的原句检查代表例和反例。",
            "窗口单位是分词词语而非字数；“看不起”“看不透”“你看”等语义仍需依上下文判断。当前的清理、去重和分词设置固定一致，但传统字形和历史用语可能影响分词；这些统计只适用于本语料。",
            "",
            "## 可复核输出",
            "",
            f"- `{WINDOWS.name}`：每个分词锚点的前后窗口与原句。",
            f"- `{COLLOCATES.name}`：去重前后各词族的 MI／PPMI 与原始共现计数。",
            f"- `{FISHER.name}`：词族窗口差异的 Fisher 检验及多重比较校正。",
            f"- `{TERM_COUNTS.name}`：关键词表面形式的去重前后频数。去重分析副本 `{DEDUPED_TEXT.name}` 由脚本运行时重新生成，本仓库默认不含该大文本。",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
