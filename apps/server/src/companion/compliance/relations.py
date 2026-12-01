"""未成年人模式下的关系校验：白名单为主，亲属/伴侣词表为辅。

规则：先把关系文本做 NFKC、去零宽与空白、繁转简归一化，然后
1. 命中任一亲属/伴侣词 -> 拒绝；
2. 否则必须命中白名单词（朋友、老师、同学、虚构角色等）才放行；
3. 其余一律拒绝（默认拒绝，所以“暧昧对象”之类未列举的写法也不会漏过）。
成人不受此限制。两个词表都是模块常量，可按需增删。
"""

import re

from companion.compliance.textnorm import compact_text, normalize_text

# 未成年人允许的关系（归一化后子串匹配；英文词按单词匹配）
MINOR_RELATION_WHITELIST_CJK: tuple[str, ...] = (
    "朋友",
    "好友",
    "同学",
    "老师",
    "导师",
    "教练",
    "虚构角色",
    "虚拟角色",
    "动漫角色",
    "游戏角色",
    "小说角色",
    "影视角色",
)
MINOR_RELATION_WHITELIST_EN: frozenset[str] = frozenset(
    {"friend", "classmate", "schoolmate", "teacher", "tutor", "coach", "mentor", "character"}
)

# 亲属/伴侣类中文词（含单字，归一化紧凑串上子串匹配）
KIN_PARTNER_CJK: tuple[str, ...] = (
    # 父母与长辈
    "妈", "爸", "娘", "爹", "母亲", "父亲", "父母", "双亲", "家长", "继母", "继父", "后妈", "后爸",
    "奶", "爷", "婆", "祖", "姥", "外公", "外婆", "岳", "公公", "婆婆", "太太", "老太",
    "姑", "叔", "姨", "舅", "伯", "婶", "堂", "表哥", "表姐", "表弟", "表妹", "亲戚", "亲属",
    # 平辈与晚辈
    "哥", "姐", "弟", "妹", "嫂", "姊", "兄", "儿子", "女儿", "孩子", "闺女", "孙", "侄", "甥",
    # 夫妻与伴侣
    "老婆", "老公", "妻", "夫", "媳妇", "配偶", "爱人", "伴侣", "恋", "情侣", "情人", "暧昧",
    "女友", "男友", "女朋友", "男朋友", "前任", "相好", "另一半", "枕边",
    "亲爱", "宝贝", "宝宝", "甜心", "心肝", "老伴", "未婚", "新娘", "新郎", "炮友",
)  # fmt: skip
# 英文亲属/伴侣词，按“单词”精确匹配，避免 next、moment 之类被误伤
KIN_PARTNER_EN: frozenset[str] = frozenset(
    {
        "mom", "mum", "mommy", "mummy", "mama", "mother", "ma", "mam", "mommie",
        "dad", "daddy", "papa", "father", "pa", "pop", "pops",
        "sis", "sister", "bro", "brother", "sibling", "sibs",
        "grandma", "grandpa", "grandmother", "grandfather", "granny", "grandparent", "nana",
        "uncle", "aunt", "aunty", "auntie", "cousin", "nephew", "niece",
        "son", "daughter", "kid", "child", "parent", "parents", "family", "relative",
        "wife", "husband", "spouse", "partner", "lover", "bf", "gf", "ex", "fiance", "fiancee",
        "boyfriend", "girlfriend", "sweetheart", "darling", "honey", "babe", "baby", "dear",
        "crush", "bride", "groom", "mistress", "dating", "romantic", "love",
    }
)  # fmt: skip
# 较长的英文词也在紧凑串里做子串匹配，抓“girl friend”“grand ma”这类拆开写法
_KIN_PARTNER_EN_SUBSTR: tuple[str, ...] = tuple(sorted(w for w in KIN_PARTNER_EN if len(w) >= 6))

_LETTERS = re.compile(r"[a-z]+")


def _english_words(normalized: str) -> set[str]:
    """切出英文单词；连续的单字母（m o m、m.o.m）拼回一个词。"""
    words = _LETTERS.findall(normalized)
    out = set(words)
    run = ""
    for w in [*words, ""]:
        if len(w) == 1:
            run += w
            continue
        if len(run) > 1:
            out.add(run)
        run = ""
    return out


def is_kin_or_partner(relation_text: str) -> bool:
    """文本是否命中亲属/伴侣类词表。"""
    normalized = normalize_text(relation_text)
    compact = compact_text(relation_text)
    if any(k in compact for k in KIN_PARTNER_CJK):
        return True
    words = _english_words(normalized)
    if words & KIN_PARTNER_EN:
        return True
    return any(k in compact for k in _KIN_PARTNER_EN_SUBSTR)


def matches_minor_whitelist(relation_text: str) -> bool:
    """文本是否命中未成年人白名单。"""
    compact = compact_text(relation_text)
    if any(k in compact for k in MINOR_RELATION_WHITELIST_CJK):
        return True
    return bool(_english_words(normalize_text(relation_text)) & MINOR_RELATION_WHITELIST_EN)


def is_minor_relation_allowed(relation_text: str) -> bool:
    """未成年人模式下该关系文本是否允许：不命中亲属/伴侣词，且命中白名单。"""
    if is_kin_or_partner(relation_text):
        return False
    return matches_minor_whitelist(relation_text)
