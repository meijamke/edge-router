"""降本三档（T-09）：跨设备上下文交接方式选择（免 re-prefill）。

三档（全免训练、走数据面接口，不实现 KV 传输协议）：
    1. 前缀缓存命中 → 复用缓存 KV（免 prefill）
    2. 同家族       → KV 直传（免 prefill）
    3. 跨家族/无缓存 → 文本前缀接力 + 重算（付 prefill）

明确不做跨家族 KV 翻译（O(家族²) mapper，需训练、过拟合），这是规模约束下的取舍。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class HandoffPlan:
    mode: str          # cache / kv_transfer / text_recompute
    reason: str


def plan_handoff(src_family: str, dst_family: str,
                 prefix_in_cache: bool = False) -> HandoffPlan:
    """决定 src→dst 的上下文交接方式。优先级：前缀缓存 > 同家族 KV > 文本重算。

    prefix_in_cache 语义 = 「目标设备本次查得的命中结果」：由调用方用
    cache_hit(dst_device_id, prefix_hash) 解析后传入（保持纯函数 bool 签名），
    而非全局「某台设备命中」的布尔。缺省 False（未命中）→ 退到同家族/重算档。
    """
    if prefix_in_cache:
        return HandoffPlan("cache", "前缀命中缓存，免 prefill")
    if src_family == dst_family:
        return HandoffPlan("kv_transfer", "同家族，KV 直传免 prefill")
    return HandoffPlan("text_recompute", "跨家族且无缓存，文本接力+重算")
