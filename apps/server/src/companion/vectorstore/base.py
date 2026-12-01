"""向量检索接口。默认实现见 numpy_store。"""

from typing import Protocol


class VectorStore(Protocol):
    def search(
        self, query: list[float], candidates: list[tuple[str, bytes]], k: int
    ) -> list[tuple[str, float]]:
        """candidates 为 (id, float32 小端 embedding 字节)，返回 (id, 余弦相似度) 降序前 k 个。"""
        ...
