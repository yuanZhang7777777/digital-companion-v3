"""风格例句的创建入口：来源不是用户亲口给出时，默认不确认。"""

from companion.db.models import SourceType, StyleExemplar

# 只有这些来源的例句可以默认视为已确认（用户亲自提供）
_TRUSTED_SOURCES = {SourceType.USER_TOLD.value}


def create_exemplar(
    persona_id: str,
    text: str,
    source_type: str,
    *,
    context: str | None = None,
    source_ref: str | None = None,
    confirmed: bool | None = None,
) -> StyleExemplar:
    """构造例句对象（未入库）。

    抽取、导入、转写等路径来源的例句默认 confirmed=False，确认前不会进 prompt；
    仅 user_told 默认已确认。调用方可显式覆盖。
    """
    return StyleExemplar(
        persona_id=persona_id,
        context=context,
        text=text,
        source_type=source_type,
        source_ref=source_ref,
        confirmed=source_type in _TRUSTED_SOURCES if confirmed is None else confirmed,
    )
