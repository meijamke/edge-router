"""T-14 域漂移量化口径（重做，docs/真机执行审视.md §二-5「反对」项）。

指标口径（本模块是唯一权威定义；`scripts/logprobs_drift.py` 只做真机采样 + 编排）：

在路由器**真实 32 K-means 切片**（`src/slicer.py` 的 `TaskSlicer(n_clusters=32)` 字符 n-gram
哈希聚类）上分桶采 margin，不再用手标 4 域（en/zh/code/math）。据此定义两个「漂移」指标：

1. within-slice spread（切片内 margin 同质性）：单切片内 margin 的离散度。
   - 用「切片内 margin 样本标准差」（ddof=1）度量，切片内 margin 越集中越同质。
   - 聚合口径 = pooled 切片内标准差（按自由度 Σ(n−1) 加权，见 within_slice_spread），
     另附中位/最大切片内极差（max−min）作稳健参考（对离群不敏感）。
2. across-slice separation（跨切片分离度）：各切片 margin 均值之间的间距。
   - 用「切片均值的标准差」（总体 ddof=0）度量，切片均值差异越大分离越强；
     另附 across_range = 切片均值极差（max−min）。

粒度判据（granularity recommendation：保持 / 增 / 减）——令 within = pooled 切片内标准差，
across = 切片均值的标准差：
   - 非空切片 < 2              → 数据不足（insufficient），无法判断，需覆盖更多切片后重测；
   - across ≈ 0（≤ eps）       → 过细（decrease）：切片均值几乎无差，切片未分离不同置信度水平，
                                 继续细分无增益，应减小 n_clusters；
   - within/across ≤ 0.5       → 保持（keep）：切片内明显比切片间更紧凑，粒度合适；
   - 0.5 < within/across ≤ 1.0 → 边际（marginal）：within 与 across 同量级，倾向保持但需增样复核；
   - within/across > 1.0       → 过粗（increase）：切片内差异不小于切片间差异，应增大 n_clusters。

全部纯函数、确定性、可单测；本模块只做量化与建议，**不参与也不改变路由决策语义**
（路由仍由 orchestrator/device_router/cloud_gate 的既有规则决定）。
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from .slicer import TaskSlicer


def sample_std(xs: Sequence[float]) -> float:
    """样本标准差（ddof=1）。n<2 返回 0.0（单样本/空无离散度）。"""
    n = len(xs)
    if n < 2:
        return 0.0
    mean = sum(xs) / n
    return math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1))


def pop_std(xs: Sequence[float]) -> float:
    """总体标准差（ddof=0）：描述一组确定数值（如切片均值）的离散度。空返回 0.0。"""
    n = len(xs)
    if n == 0:
        return 0.0
    mean = sum(xs) / n
    return math.sqrt(sum((x - mean) ** 2 for x in xs) / n)


def _median(xs: List[float]) -> float:
    """有序中位数（无 numpy）。空返回 0.0。"""
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    if n % 2 == 1:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2.0


def bucket_margins(slicer: TaskSlicer,
                   samples: Sequence[Tuple[str, float]]) -> Dict[int, List[float]]:
    """把 (text, margin) 样本按 slicer.assign(text) 归入「切片 id → margin 列表」。

    分桶与路由一致：用路由真实切片器对查询文本 assign。注意 `TaskSlicer.assign` 是
    惰性在线初始化（首条 text 决定质心种子），故须传入一个**尚未分过桶**的干净 slicer，
    并以 samples 的顺序分桶，结果才确定、可复现（与路由在线归簇同一状态演化）。
    """
    by_slice: Dict[int, List[float]] = {}
    for text, margin in samples:
        k = slicer.assign(text)
        by_slice.setdefault(k, []).append(margin)
    return by_slice


def slice_means(by_slice: Dict[int, List[float]]) -> Dict[int, float]:
    """各非空切片 margin 均值。"""
    return {k: sum(ms) / len(ms) for k, ms in by_slice.items() if ms}


def within_slice_spread(by_slice: Dict[int, List[float]]) -> Dict:
    """within-slice spread：切片内 margin 同质性（越小越同质）。

    返回：
    - pooled_std：pooled 切片内样本标准差 = sqrt(Σ_k (n_k−1)·s_k² / Σ_k (n_k−1))，
      n_k<2 的切片不贡献自由度；无有效自由度返回 0.0。
    - median_range / max_range：各切片内极差（max−min）的中位与最大（稳健参考）。
    - per_slice：逐切片 {n, mean, std, range}。
    - n_nonempty_slices / total_n。
    """
    per_slice: Dict[int, Dict] = {}
    weighted_ss = 0.0
    df_total = 0
    ranges: List[float] = []
    for k in sorted(by_slice):
        ms = by_slice[k]
        n = len(ms)
        s = sample_std(ms)
        rg = max(ms) - min(ms) if n else 0.0
        per_slice[k] = {
            "n": n,
            "mean": sum(ms) / n if n else None,
            "std": s,
            "range": rg,
        }
        if n >= 2:
            weighted_ss += (n - 1) * s * s
            df_total += (n - 1)
        if n >= 1:
            ranges.append(rg)
    pooled_std = math.sqrt(weighted_ss / df_total) if df_total > 0 else 0.0
    return {
        "pooled_std": pooled_std,
        "n_nonempty_slices": len(by_slice),
        "total_n": sum(len(ms) for ms in by_slice.values()),
        "median_range": _median(ranges) if ranges else None,
        "max_range": max(ranges) if ranges else None,
        "per_slice": per_slice,
    }


def across_slice_separation(by_slice: Dict[int, List[float]]) -> Dict:
    """across-slice separation：切片 margin 均值之间的间距（越大分离越强）。

    返回：across_std（切片均值的总体标准差）、across_range（切片均值极差）、
    slice_means（切片 id → 均值）、n_nonempty_slices。
    """
    means = slice_means(by_slice)
    mean_values = list(means.values())
    across_std = pop_std(mean_values)
    across_range = max(mean_values) - min(mean_values) if mean_values else 0.0
    return {
        "across_std": across_std,
        "across_range": across_range,
        "slice_means": means,
        "n_nonempty_slices": len(means),
    }


def assess_granularity(by_slice: Dict[int, List[float]], n_clusters: int = 32,
                       *, ratio_keep: float = 0.5, ratio_coarse: float = 1.0,
                       eps: float = 1e-9) -> Dict:
    """按 within/across 判 32 桶粒度：保持 / 增 / 减（见模块 docstring 的判据）。

    返回 {n_clusters, n_nonempty_slices, total_n, within_pooled_std, across_std,
    within_across_ratio, verdict, recommendation}；verdict ∈
    {"keep", "increase", "decrease", "marginal", "insufficient"}。
    """
    within = within_slice_spread(by_slice)
    across = across_slice_separation(by_slice)
    n = across["n_nonempty_slices"]
    pooled = within["pooled_std"]
    across_std = across["across_std"]

    if n < 2:
        verdict = "insufficient"
        recommendation = (
            f"数据不足：仅 {n} 个非空切片（共 {within['total_n']} 条样本），"
            f"无法判断 {n_clusters} 桶粒度；需在更多切片上采样后重测。"
        )
        ratio = None
    elif across_std <= eps:
        verdict = "decrease"
        recommendation = (
            f"过细（建议减小 n_clusters）：{n_clusters} 桶切片均值几乎无差"
            f"（across_std={across_std:.3g}），切片未分离不同置信度水平，"
            f"减少桶数可去除无效分片。"
        )
        ratio = None
    else:
        ratio = pooled / across_std
        if ratio <= ratio_keep:
            verdict = "keep"
            recommendation = (
                f"保持 {n_clusters}：切片内 margin 同质、切片间分离充分"
                f"（within/across={ratio:.3g} ≤ {ratio_keep}），{n_clusters} 桶粒度合适。"
            )
        elif ratio <= ratio_coarse:
            verdict = "marginal"
            recommendation = (
                f"边际（倾向保持并增样确认）：within 与 across 同量级"
                f"（within/across={ratio:.3g} 落在 ({ratio_keep}, {ratio_coarse}]），"
                f"建议用更大样本量复核 {n_clusters} 桶粒度。"
            )
        else:
            verdict = "increase"
            recommendation = (
                f"过粗（建议增大 n_clusters）：切片内 margin 差异不小于切片间差异"
                f"（within/across={ratio:.3g} > {ratio_coarse}），{n_clusters} 桶粒度过粗。"
            )

    return {
        "n_clusters": n_clusters,
        "n_nonempty_slices": n,
        "total_n": within["total_n"],
        "within_pooled_std": pooled,
        "across_std": across_std,
        "within_across_ratio": ratio,
        "verdict": verdict,
        "recommendation": recommendation,
    }