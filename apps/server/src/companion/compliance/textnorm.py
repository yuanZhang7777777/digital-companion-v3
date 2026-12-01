"""文本归一化：NFKC、去空白与零宽字符、常见繁体转简体。

供未成年人关系校验与危机词检测共用，用来对抗全角、空格拆字、零宽字符夹字等绕过写法。
繁简映射只覆盖本项目词表会用到的常见字，不引入第三方依赖。
"""

import re
import unicodedata

# 繁体 -> 简体（仅常用于亲属、伴侣、师生、自伤相关词汇的字）
_TRAD = (
    "媽爺嬸親愛寶貝戀對師學虛構閨長輩導練戲動說遊擬嶽兒孫後夥侶曖紅"
    "顏殺輕結這藥傷麼沒義樓歲盡繼續從來個們開關應當總與專業為無書買賣"
)
_SIMP = (
    "妈爷婶亲爱宝贝恋对师学虚构闺长辈导练戏动说游拟岳儿孙后伙侣暧红"
    "颜杀轻结这药伤么没义楼岁尽继续从来个们开关应当总与专业为无书买卖"
)
_TRAD_TO_SIMP = str.maketrans(_TRAD, _SIMP)

# 零宽字符、不可见格式字符一律去除；Unicode 类别 Cf/Cc 覆盖 ZWSP、ZWJ、BOM、软连字符等
_INVISIBLE_CATEGORIES = {"Cf", "Cc"}
_NON_WORD = re.compile(r"[\W_]+")


def strip_invisible(text: str) -> str:
    """去掉零宽/控制字符，保留普通空白（空白由调用方决定是否删除）。"""
    return "".join(
        ch for ch in text if ch.isspace() or unicodedata.category(ch) not in _INVISIBLE_CATEGORIES
    )


def normalize_text(text: str) -> str:
    """NFKC -> 小写 -> 去零宽 -> 繁转简；保留空白与标点，便于按词切分。"""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return strip_invisible(folded).translate(_TRAD_TO_SIMP)


def compact_text(text: str) -> str:
    """在 normalize_text 基础上删除所有空白与标点，得到可做子串匹配的紧凑串。"""
    return _NON_WORD.sub("", normalize_text(text))
