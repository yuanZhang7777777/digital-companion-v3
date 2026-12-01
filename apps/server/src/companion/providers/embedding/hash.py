"""确定性哈希词袋向量，仅用于测试与离线，语义能力很弱。"""

import hashlib
import math
import re

from companion.config import Settings
from companion.providers.base import ProviderHealth, ProviderRequires

_CJK = re.compile(r"[一-鿿]+")
_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """中文按字 bigram（单字片段取单字），英文数字按词。"""
    text = text.lower()
    tokens: list[str] = []
    for run in _CJK.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    tokens.extend(_WORD.findall(text))
    return tokens


class HashEmbedding:
    name = "hash"
    requires = ProviderRequires(gpu=False, network=False, license_note="仅测试/离线，非语义向量")
    dim = 256

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for tok in tokenize(text):
            digest = hashlib.md5(tok.encode("utf-8"), usedforsecurity=False).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            vec[idx] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec] if norm else vec

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, detail="本地哈希向量，无需联网", latency_ms=0.0)
