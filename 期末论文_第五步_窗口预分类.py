# -*- coding: utf-8 -*-
"""第五步预分类：把试标确认的规则外推到全部候选窗口。

只做机器预分类，不做最终结论。每条输出标签与触发的规则，供作者人工核对。
"""
import csv
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = ROOT / "期末论文_第四步_搭配分析_窗口表.csv"
OUT = ROOT / "期末论文_第五步_窗口预分类.csv"

# 简繁双形词表：语料以繁体为主，词面按「简体＝繁体」成对登记，匹配时两侧都查。
FIGURATIVE_LITERALS = [
    "看法", "看法", "看破", "看破", "看不起", "看不起", "看得起", "看得起",
    "看待", "看待", "看作", "看作", "看做", "看做",
    "看来", "看來", "看透", "看透", "看穿", "看穿", "难看", "難看",
    "看家", "看家", "看门", "看門", "看护", "看護",
    "看中", "看中", "看轻", "看輕", "看重", "看重",
    "看不上", "看不上", "看开", "看開", "看不上眼", "看不上眼",
]
FIGURATIVE_AMBIGUOUS = ["好看", "好看"]

READ_TERMS = [
    "看书", "看書", "看信", "看信", "看报", "看報", "看文", "看文",
    "看字", "看字", "看稿", "看稿", "看卷", "看卷",
    "看榜", "看榜", "看账", "看賬", "看谱", "看譜",
    "看地图", "看地圖", "看表", "看錶", "看报室", "看報室",
    "参看", "參看", "参阅", "參閱", "参见", "參見",
    "查考", "查考", "查阅", "查閱", "查看", "查看",
    "翻看", "翻看", "批阅", "批閱", "阅看", "閱看",
    "披阅", "披閱", "细读", "細讀", "读看", "讀看",
]

CROWD_TERMS = [
    "围观", "圍觀", "围看", "圍看", "看热闹", "看熱鬧", "看客", "看客",
    "众人看", "眾人看", "大家看", "大家看",
    "围拢", "圍攏", "侧目", "側目", "驻足", "駐足", "围着看", "圍著看",
]

# 4) 社会／历史／思想对象（简繁双形）。
SOCIAL_OBJECTS = [
    "社会", "社會", "历史", "歷史", "人生", "人生", "国民", "國民",
    "风俗", "風俗", "世态", "世態", "时代", "時代",
    "现实", "現實", "文化", "文化", "人性", "人性", "人心", "人心",
    "国情", "國情", "民情", "民情", "事实", "事實",
    "现象", "現象", "民族", "民族", "国家", "國家",
    "道德", "道德", "礼教", "禮教", "制度", "制度", "文明", "文明",
    "世界", "世界", "天地", "天地", "命运", "命運",
    "前途", "前途", "道理", "道理", "真理", "真理", "人情", "人情",
    "凡事", "凡事", "世故", "世故", "风气", "風氣",
    "趋势", "趨勢", "局面", "局面", "志气", "志氣",
]

# 5) 人称／人名代词：出现在候选词紧邻位置（左右各一个词）才提示 PERSON。
PERSON_PRONOUNS = [
    "他", "她", "伊", "我", "你", "您",
    "自己", "人家", "别人", "別人",
    "他們", "她們", "他们", "她们",
]

# 6) 景物／物件／方向：提示 OBJECT。
OBJECT_TERMS = [
    "风景", "風景", "景物", "景物", "景致", "景致",
    "火光", "火光", "灯", "燈", "月亮", "月亮", "月光", "月光",
    "太阳", "太陽", "星光", "星光", "画片", "畫片",
    "照片", "照片", "地图", "地圖",
    "银子", "銀子", "衣服", "衣服",
    "周圍", "周围", "四周", "四周", "屋裏", "屋里",
    "四处看", "四處看", "四面看", "四面看", "环境", "環境",
    "场所", "場所", "形状", "形狀",
    "影子", "影子", "图案", "圖案", "字迹", "字跡",
    "痕迹", "痕跡", "尸体", "屍體", "尸身", "屍身", "病人", "病人",
]

# UNCLEAR 二次判定用：扩大到整句范围后再找一遍宾语线索。
WIDE_SOCIAL_OBJECTS = SOCIAL_OBJECTS + [
    "婚姻", "婚姻", "家庭", "家庭", "妇女", "婦女",
    "青年", "青年", "儿童", "兒童", "学界", "學界",
    "思想", "思想", "精神", "精神", "灵魂", "靈魂",
    "态度", "態度", "行为", "行為", "习惯", "習慣",
    "传统", "傳統", "科举", "科舉", "革命", "革命", "维新", "維新",
    "奴隶", "奴隸", "奴才", "奴才", "主子", "主子",
    "等级", "等級", "阶级", "階級", "面子", "面子",
]
WIDE_OBJECT_TERMS = OBJECT_TERMS + [
    "水", "水", "山", "山", "树", "樹", "花", "花", "草", "草",
    "雪", "雪", "云", "雲", "雨", "雨",
    "门", "門", "窗", "窗", "桌", "桌", "墙", "牆", "街", "街", "巷", "巷",
    "船", "船", "轿", "轎", "车", "車", "马", "馬",
    "牛", "牛", "羊", "羊", "狗", "狗", "猫", "貓",
    "鸟", "鳥", "鱼", "魚", "虫", "蟲", "骨", "骨", "血", "血",
    "药", "藥", "枪", "槍", "炮", "炮", "刀", "刀",
    "烟", "煙", "图像", "圖像", "画像", "畫像",
]

def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def left_context(window: dict[str, str], width: int = 2) -> str:
    tokens = window["left_window"].split()
    return "".join(tokens[-width:])


def right_context(window: dict[str, str], width: int = 3) -> str:
    tokens = window["right_window"].split()
    return "".join(tokens[:width])


def classify(window: dict[str, str]) -> tuple[str, str, str]:
    """返回 (预分类标签, 命中的规则, 置信级别)。

    层级（先命中先分类）：
    1. 固定引申词面（medium）
    2. 「好看」（low，歧义）
    3. 阅读（high）
    4. 围观（high，比喻用法在人工复核时归 FIGURATIVE）
    5. 社会抽象宾语（medium）
    6. 人称代词紧邻（medium）
    7. 景物／物件宾语（medium）
    8. 都不命中 → UNCLEAR（low）
    """
    sentence = window["sentence_context"]
    matched_terms = window["matched_terms"]
    left = left_context(window)
    right = right_context(window)
    neighborhood = left + right
    context = neighborhood + matched_terms
    full = sentence

    # 1) 固定词面：只要命中，就按 FIGURATIVE 处理（试标确认）。
    for term in FIGURATIVE_LITERALS:
        if term in context or term in full:
            return "FIGURATIVE", f"literal:{term}", "medium"

    # 1b) 「好看」歧义大（可能是实际视觉评价，也可能是引申），标记供人工复核。
    for term in FIGURATIVE_AMBIGUOUS:
        if term in context or term in full:
            return "FIGURATIVE", f"literal_ambiguous:{term}", "low"

    # 2) 阅读类：命中词面即判 READ。
    for term in READ_TERMS:
        if term in context or term in full:
            return "READ", f"read_literal:{term}", "high"

    # 3) 围观：词面落在本行的句子里。
    for term in CROWD_TERMS:
        if term in full:
            return "CROWD", f"crowd_literal:{term}", "high"

    # 4) 社会抽象宾语：宾语候补词出现在候选词邻域或全句。
    for term in SOCIAL_OBJECTS:
        if term in neighborhood or term in full:
            return "SOCIAL", f"social_object:{term}", "medium"

    # 5) 人称代词邻域：提示看人。
    for pronoun in PERSON_PRONOUNS:
        if pronoun in neighborhood:
            return "PERSON", f"pronoun:{pronoun}", "medium"

    # 6) 民物／景物宾语：邻域命中即 OBJECT。
    for term in OBJECT_TERMS:
        if term in neighborhood:
            return "OBJECT", f"object_term:{term}", "medium"

    # 7) 都不命中：放宽到整句再做一次宽泛判定，结果仍标 UNCLEAR 级别。
    for term in WIDE_SOCIAL_OBJECTS:
        if term in full:
            return "SOCIAL", f"wide_social:{term}", "low"
    for term in WIDE_OBJECT_TERMS:
        if term in full:
            return "OBJECT", f"wide_object:{term}", "low"
    for pronoun in PERSON_PRONOUNS:
        if pronoun in full:
            return "PERSON", f"wide_pronoun:{pronoun}", "low"

    # 8) 无法判断。
    return "UNCLEAR", "no_match", "low"


def main() -> None:
    windows = read_csv(WINDOWS)

    results = []
    for window in windows:
        label, rule, confidence = classify(window)
        results.append(
            {
                "event_id": window["event_id"],
                "source_line": window["source_line"],
                "matched_terms": window["matched_terms"],
                "work_title": window["work_title"],
                "genre": window["genre"],
                "sentence_context": window["sentence_context"],
                "prelabel": label,
                "prelabel_matcher": rule,
                "prelabel_confidence": confidence,
                "manual_confirmed": 0,
                "final_category": "",
            }
        )

    with OUT.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "event_id", "source_line", "matched_terms", "work_title",
                "genre", "sentence_context", "prelabel", "prelabel_matcher",
                "prelabel_confidence",
                "manual_confirmed", "final_category",
            ],
        )
        writer.writeheader()
        writer.writerows(results)

    counts = Counter(row["prelabel"] for row in results)
    primary = [
        row for row in results
        if row["event_id"] in {r["event_id"] for r in windows}
        and True
    ]
    print("windows:", len(results))
    for label in sorted(counts):
        print(f"{label}: {counts[label]}")


if __name__ == "__main__":
    main()
