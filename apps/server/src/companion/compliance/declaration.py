"""年龄声明：以 declaration_record 的最新一条为当前状态，历史只追加不删除。"""

from datetime import timedelta

from sqlmodel import Session, col, select

from companion.db.models import AgeGroup, DeclarationRecord
from companion.db.models.base import utcnow

EMERGENCY_CONTACT_MIN_LEN = 3


class DeclarationError(ValueError):
    """声明内容不合规（映射为 400，中文可操作提示）。"""


def latest_declaration(session: Session) -> DeclarationRecord | None:
    """最新一条声明记录；从未声明过返回 None。"""
    return session.exec(
        select(DeclarationRecord)
        .order_by(col(DeclarationRecord.created_at).desc(), col(DeclarationRecord.id).desc())
        .limit(1)
    ).first()


def is_declared(session: Session) -> bool:
    """是否已有有效（已同意）的声明。"""
    current = latest_declaration(session)
    return current is not None and current.agreed


def is_minor(session: Session) -> bool:
    """当前声明是否为未成年人；没有声明时按未知处理（返回 False，由 ensure_declared 兜住）。"""
    current = latest_declaration(session)
    return current is not None and current.agreed and current.age_group == AgeGroup.MINOR.value


def record_declaration(
    session: Session,
    age_group: str,
    agreed: bool,
    emergency_contact: str | None = None,
    confirm_downgrade: bool = False,
) -> DeclarationRecord:
    """追加一条声明。

    - 未同意协议 -> 拒绝；
    - minor 必须有紧急联系人（沿用上一条 minor 声明里的也可以）；
    - adult -> minor 立即生效；minor -> adult 必须 confirm_downgrade=True，并标记留痕。
    """
    if not agreed:
        raise DeclarationError("需要先阅读并同意用户协议与使用须知，才能继续使用。")
    try:
        group = AgeGroup(age_group)
    except ValueError:
        raise DeclarationError("年龄段只能是 adult（成年）或 minor（未成年）。") from None

    current = latest_declaration(session)
    contact = (emergency_contact or "").strip() or None
    was_minor = current is not None and current.agreed and current.age_group == AgeGroup.MINOR
    if group == AgeGroup.MINOR:
        if contact is None and was_minor and current is not None:
            contact = current.emergency_contact
        if contact is None or len(contact) < EMERGENCY_CONTACT_MIN_LEN:
            raise DeclarationError(
                "未成年人需要填写紧急联系人（监护人姓名与电话），请补充后再提交。"
            )
    is_downgrade = group == AgeGroup.ADULT and was_minor
    if is_downgrade and not confirm_downgrade:
        raise DeclarationError(
            "当前声明为未成年人，改回成年需要额外确认：请勾选“我确认自己已年满 18 周岁”后重试。"
        )

    created_at = utcnow()
    if current is not None and created_at <= current.created_at:
        # 保证时间戳严格递增，“最新一条”才有确定含义
        created_at = current.created_at + timedelta(microseconds=1)
    record = DeclarationRecord(
        age_group=group.value,
        agreed=True,
        is_downgrade_confirmation=is_downgrade,
        emergency_contact=contact,
        created_at=created_at,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record
