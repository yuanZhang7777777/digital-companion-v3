"""不可信文本的清洗：折叠空白、去掉能伪造提示词分区的标记符号、限长。"""

import re

# 提示词分区标题用的括号类符号；资料里不允许出现，避免伪造“【事实】”之类的区块
_MARKER_CHARS = re.compile(r"[【】\[\]［］]")


def sanitize_text(text: str, limit: int | None = None) -> str:
    """去掉标记符号、把所有空白（含换行）折叠成单个空格，可选截断到 limit 字符。"""
    text = " ".join(_MARKER_CHARS.sub("", text).split())
    if limit is not None and len(text) > limit:
        return text[: max(limit - 1, 0)] + "…"
    return text
