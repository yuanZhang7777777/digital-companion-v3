"""检索参数与重排辅助：重要度加权、时间衰减、相似度阈值。"""

from datetime import UTC, datetime

# DESIGN.md §4.4 规定的每轮数量上限
MAX_EVENTS = 5
MAX_REL_MEMORIES = 3
MAX_FACTS = 5
MAX_EXEMPLARS = 6

# 低于该余弦相似度视为"无命中"。【待实测】需用真实嵌入模型与人设对话集校准
MIN_SIMILARITY = 0.25
# L5 事实的时间衰减半衰期（天）
FACT_HALF_LIFE_DAYS = 90.0
# 先多取再重排，避免加权后好结果被提前截掉
OVERSAMPLE = 3


def importance_weight(importance: int) -> float:
    """重要度 1-5 映射到 0.68-1.0 的权重。"""
    clamped = max(1, min(5, importance))
    return 0.6 + 0.4 * clamped / 5


def as_utc(dt: datetime) -> datetime:
    """补齐时区，避免 naive 与 aware 比较报错。"""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def time_decay_weight(
    created_at: datetime,
    now: datetime | None = None,
    half_life_days: float = FACT_HALF_LIFE_DAYS,
) -> float:
    """越新权重越大，下限 0.5，保证旧事实不会被完全压没。"""
    now = now or datetime.now(UTC)
    age_days = max(0.0, (as_utc(now) - as_utc(created_at)).total_seconds() / 86400)
    return 0.5 + 0.5 * 0.5 ** (age_days / half_life_days)


def rerank(
    hits: list[tuple[str, float]],
    weights: dict[str, float],
    limit: int,
    min_similarity: float = MIN_SIMILARITY,
) -> list[str]:
    """过滤低相似度命中，按 相似度×权重 降序取前 limit 个 id。"""
    scored = [
        (sim * weights.get(item_id, 1.0), item_id) for item_id, sim in hits if sim >= min_similarity
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item_id for _, item_id in scored[:limit]]
