"""免训练任务切片（T-03）：查询嵌入 + K-means 在线分桶。

用途：Wilson 下界、置信度阈值都按「任务切片」分桶统计，避免任务分布漂移导致过拟合。
免训练、零外部依赖：字符 n-gram 特征哈希做嵌入（确定性的伪语义向量），K-means 纯 Python。
"""
from __future__ import annotations

import hashlib
from typing import List


def hash_embed(text: str, dim: int = 64, ngram: int = 3) -> List[float]:
    """字符 n-gram 特征哈希 → dim 维向量（L2 归一化）。确定性、免训练、无外部依赖。"""
    v = [0.0] * dim
    if not text:
        return v
    t = "#" + text + "#"
    for i in range(len(t) - ngram + 1):
        gram = t[i:i + ngram]
        h = int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h >> 8) & 1 else -1.0
        v[idx] += sign
    norm = sum(x * x for x in v) ** 0.5
    return [x / norm for x in v] if norm > 0.0 else v


def _dist(a: List[float], b: List[float]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


class TaskSlicer:
    """K-means 在线分桶：assign() 归簇返回切片 id，update() 在线移动质心。"""

    def __init__(self, n_clusters: int = 32, dim: int = 64):
        self.n_clusters = n_clusters
        self.dim = dim
        self._centroids: List[List[float]] = []

    def _init_centroids(self, seed: str) -> None:
        """惰性初始化：以首个查询的嵌入为基，加确定性扰动成 n_clusters 个质心。"""
        base = hash_embed(seed, self.dim)
        self._centroids = []
        for k in range(self.n_clusters):
            c = list(base)
            c[k % self.dim] += (k + 1) * 0.001   # 确定性微小扰动，保证各簇可分
            self._centroids.append(c)

    def assign(self, text: str) -> int:
        """返回切片 id（0..n_clusters-1）。同 text 在同状态下属同片（确定性）。"""
        v = hash_embed(text, self.dim)
        if not self._centroids:
            self._init_centroids(text)
        return min(range(self.n_clusters),
                   key=lambda k: _dist(v, self._centroids[k]))

    def update(self, text: str, lr: float = 0.1) -> int:
        """在线更新：把 text 所在簇质心向 text 移动 lr，返回该切片 id。"""
        v = hash_embed(text, self.dim)
        k = self.assign(text)
        c = self._centroids[k]
        self._centroids[k] = [ci + lr * (vi - ci) for ci, vi in zip(c, v)]
        return k
