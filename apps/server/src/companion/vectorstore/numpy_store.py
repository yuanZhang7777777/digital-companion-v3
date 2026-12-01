"""numpy 暴力余弦检索，默认 VectorStore 实现。"""

import numpy as np


def encode_vec(vec: list[float]) -> bytes:
    """float 列表 -> float32 小端字节。"""
    return np.asarray(vec, dtype="<f4").tobytes()


def decode_vec(data: bytes) -> np.ndarray:
    """float32 小端字节 -> 一维数组。"""
    return np.frombuffer(data, dtype="<f4")


class NumpyVectorStore:
    def search(
        self, query: list[float], candidates: list[tuple[str, bytes]], k: int
    ) -> list[tuple[str, float]]:
        """返回 (id, 余弦相似度) 降序前 k 个。零向量与维度不符的候选被跳过。"""
        if not candidates or k <= 0:
            return []
        q = np.asarray(query, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))
        if q.ndim != 1 or q.size == 0 or q_norm == 0.0:
            return []
        ids: list[str] = []
        rows: list[np.ndarray] = []
        for cid, blob in candidates:
            if not blob or len(blob) != q.size * 4:
                continue
            ids.append(cid)
            rows.append(decode_vec(blob))
        if not rows:
            return []
        mat = np.stack(rows)
        norms = np.linalg.norm(mat, axis=1)
        keep = np.flatnonzero(norms > 0)
        sims = np.zeros(len(ids), dtype=np.float32)
        sims[keep] = (mat[keep] @ q) / (norms[keep] * q_norm)
        # 稳定排序：相似度相同时保持输入顺序
        order = keep[np.argsort(-sims[keep], kind="stable")][:k]
        return [(ids[i], float(sims[i])) for i in order]
