"""W1/W2 真机验证脚本：粘性反事实对照 + 前缀命中端到端时延差（docs/真机执行审视.md §二-2/3 补证）。

背景：真机执行审视结论 §二-2/3 把 W1/W2 判为「存疑」——
  · W1「无谓切换 0」无反事实对照：固定 margin 下非粘性策略也不会切换，故「切换 0」不区分粘性与非粘性；
  · W2「命中」是注入桩（CacheRegistry 返回 True），非真实共享前缀在真实 KV 命中，也未测 prefill 省时。
本脚本补两条用例（对应审视 §四.4）：
  1. W1 反事实：last_target 仍在线且达标、但非粘性重选会选另一台（恢复者更优）→ 验证粘性仍 hold（省一次切换）；
  2. W2 端到端：数据面显式传共享 prefix + 命中 vs 未命中的 wall 时延差 → 测真实 prefill 省时。

用法：
  python scripts/w_verify.py --mock              # 假设备，只跑机制接线层（无需 nodes.json，可重跑）
  python scripts/w_verify.py --device jiuwen      # 真机（含端到端 wall 时延差），需 src/lianlian/nodes.json

措辞边界（机制接线 PASS vs 端到端收益 PASS）——本脚本的验收口径，务必分两档，不得混称：
  · 机制接线 PASS = 路由「决策」正确：粘性 hold、命中者优先、handoff=cache、共享 prefix key 稳定。
    确定性、可 mock、无真机即可验证（本脚本 --mock 模式与单测覆盖的就是这一档）。
  · 端到端收益 PASS = 真实 wall 时延「命中 < 未命中」的实测省时。需真机 + nodes.json。且该时延差
    来自「同一设备同一共享前缀连续两步骤」的实测，复用 ollama keep_alive 的内部 KV 缓存——这与路由器
    prefix_hash/CacheRegistry 的「哪台设备缓存哪段前缀」是两条不同机制。它证明「免 prefill 有真实收益」，
    不证明「prefix_hash → CacheRegistry 命中链路已闭环」（后者仍是 Protocol，仓库无真实 KV 实现）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.cache_registry import prefix_hash
from src.cloud_gate import CloudGate
from src.orchestrator import Router, RoutingDecision
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer

# 真机数据面（仅在真机模式调用；import 安全——nodes.json 懒加载，纯逻辑不读凭据）。
from src.lianlian.ssh_ollama import send_timed, warm

DEFAULT_DEVICE = "jiuwen"

# 机制接线层用固定、可解释的假能力/假 margin；真机「Wilson 标定」需带真值判分的 SliceStats，
# 不在本脚本范围——本脚本 W1 只验证「粘性机制对达标/不达标标量的响应」（见模块头措辞边界）。
W1_NEED = [5] * 8


class _Stats:
    """Wilson 下界 mock：按 device_id 查表。真机「Wilson 标定」见 scripts/eval_canonical.py。"""

    def __init__(self, m: Dict[str, float]):
        self._m = m

    def wilson_lb(self, device_id: str, slice_id: int) -> float:
        return self._m.get(device_id, 0.0)


class _Cache:
    """CacheRegistry mock：按 (device_id, prefix_hash) 查表。真机「哪台设备缓存哪段前缀」的
    上报实现不在仓库（CacheRegistry 只是 Protocol），本脚本用注入表验证路由决策层接线。"""

    def __init__(self, table: Dict[Tuple[str, int], bool]):
        self._t = table

    def cache_hit(self, device_id: str, ph: int) -> bool:
        return self._t.get((device_id, ph), False)


def _device(did: str, cap: List[float], family: str = "qwen") -> DeviceInfo:
    return DeviceInfo(did, did, cap, family)


def _self() -> DeviceInfo:
    return _device("self", [5] * 8)


def make_router(wilson_map: Dict[str, float],
                cache: Optional[_Cache] = None) -> Router:
    """构建 Router：TaskSlicer + Wilson mock + CloudGate，可选注入 CacheRegistry mock。"""
    return Router(TaskSlicer(n_clusters=8), _Stats(wilson_map), CloudGate(),
                  bar=0.5, difficulty_threshold=0.5, cache_registry=cache)


# ---------------------------------------------------------------------------
# W1 决策粘性：三场景 + 反事实对照（机制接线层，可 mock，无真机）
# ---------------------------------------------------------------------------

def w1_offline_reselect(wilson_map: Dict[str, float]) -> List[RoutingDecision]:
    """W1-1：last_target 下线 → 平滑重选存活者（对应「synco 下线 → 重选 jiuwen」零停机路径）。"""
    router = make_router(wilson_map)
    self_d = _self()
    d1 = router.route_step(W1_NEED, self_d, "hard step 1",
                           [_device("a", [5] * 8)], confidence=0.8, difficulty=0.9)
    d2 = router.route_step(W1_NEED, self_d, "hard step 2",
                           [_device("b", [5] * 8)], confidence=0.8, difficulty=0.9)
    return [d1, d2]


def w1_sticky_hold_counterfactual(wilson_map: Dict[str, float]) -> dict:
    """W1 反事实（核心补证）：last_target 仍在线且达标、但「恢复者更优」→ 粘性仍 hold。

    场景：step1 只有 a 在线（选 a，last_target=a）；step2 b 恢复上线且「更优」
    （能力 [5] 更匹配 need + Wilson 0.9 更高）——非粘性每步重选会切到 b，粘性应仍 hold a。

    反事实 = 用一台无粘性历史的路由器直接决策 step2（即「非粘性策略每步重选最优」），
    它应选到更优的 b。两者目标不同 → 粘性「省一次切换」（省一次 re-prefill）。
    """
    router = make_router(wilson_map)
    self_d = _self()
    # step1：只有 a 在线（b 尚未恢复）
    d1 = router.route_step(W1_NEED, self_d, "hard step 1",
                           [_device("a", [6] * 8)], confidence=0.8, difficulty=0.9)
    # step2：b 恢复上线且「更优」（能力更匹配 + Wilson 更高）
    peers = [_device("a", [6] * 8), _device("b", [5] * 8)]
    d2 = router.route_step(W1_NEED, self_d, "hard step 2", peers, confidence=0.8, difficulty=0.9)

    # 反事实：非粘性策略 = 无粘性历史的「每步重选最优」→ 单独一台 Router 直接决策 step2
    nosticky = make_router(wilson_map)
    d2_ref = nosticky.route_step(W1_NEED, self_d, "hard step 2", peers,
                                 confidence=0.8, difficulty=0.9)

    holds = d2.target == "a"
    saves_switch = holds and d2_ref.target != "a"
    return {
        "scenario": "W1 反事实：恢复者更优，粘性仍 hold（省一次切换）",
        "step1_target": d1.target,
        "sticky_target": d2.target,
        "counterfactual_target": d2_ref.target,
        "holds": holds,
        "saves_switch": saves_switch,
    }


def w1_recover_still_sticky(wilson_map: Dict[str, float]) -> dict:
    """W1-3 弱证据场景：恢复者上线但 margin 更低 → 粘性 hold（与「重选最优」结果兼容，属弱证据）。

    非粘性重选也会选 margin 更高的 a，故本场景「粘住 a」无法隔离粘性效应——这正是审视 §二-2-3
    指出的弱证据，脚本保留它只为与反事实场景对照，不单独作为「粘性有价值」的证据。
    """
    router = make_router(wilson_map)
    self_d = _self()
    d1 = router.route_step(W1_NEED, self_d, "hard step 1",
                           [_device("a", [5] * 8)], confidence=0.8, difficulty=0.9)
    # b 恢复但更远、Wilson 更低（仍达标）→ 非粘性重选也选 a（更近/更高 Wilson）
    peers = [_device("a", [5] * 8), _device("b", [6] * 8)]
    d2 = router.route_step(W1_NEED, self_d, "hard step 2", peers, confidence=0.8, difficulty=0.9)
    return {"step1_target": d1.target, "step2_target": d2.target, "weak_evidence": True}


# ---------------------------------------------------------------------------
# W2 前缀缓存：决策层接线（可 mock）+ 端到端 wall 时延差（真机）
# ---------------------------------------------------------------------------

def w2_cache_decision(shared_prefix: str, hit_device: str, miss_device: str) -> dict:
    """W2 决策层接线（机制接线，可 mock）：无缓存按距离选近者；注入命中 → 命中者优先 + handoff=cache。

    返回 handoff 标签与选中目标，验证「决策分派」正确——这是机制接线层，不是端到端收益。
    """
    self_d = _self()
    near = _device(miss_device, [5] * 8)   # 距离 0（更近）
    far = _device(hit_device, [8] * 8)     # 距离 sqrt(72)（更远）
    peers = [near, far]

    # 1) 无缓存（未注入 CacheRegistry）→ 距离排序选 near，同家族 handoff=kv_transfer
    r_none = make_router({"self": 0.1, miss_device: 0.9, hit_device: 0.9})
    d_none = r_none.route_step(W1_NEED, self_d, shared_prefix, peers,
                               confidence=0.8, difficulty=0.9)

    # 2) 注入命中 far → 命中者优先（far），handoff=cache（数据面显式传共享 prefix）
    cache = _Cache({(hit_device, prefix_hash(shared_prefix)): True})
    r_cache = make_router({"self": 0.1, miss_device: 0.9, hit_device: 0.9}, cache=cache)
    d_cache = r_cache.route_step(W1_NEED, self_d, shared_prefix, peers,
                                 confidence=0.8, difficulty=0.9, prefix=shared_prefix)

    return {
        "no_cache_target": d_none.target,
        "no_cache_handoff": d_none.handoff,
        "cache_target": d_cache.target,
        "cache_handoff": d_cache.handoff,
    }


def w2_shared_prefix_stability(shared: str, hit_device: str) -> dict:
    """W2 口径修正（#43）：数据面显式传共享 prefix → key 稳定跨步命中；不传 → 整段 context
    key 变化 → 未命中。这是「共享前缀 → 正确 key → 命中」链路在路由层的机制接线验证。

    命中目标设为跨家族（llama）设备：命中时第一档 cache，未命中退到第三档 text_recompute，
    使「命中 vs 未命中」在 handoff 标签上泾渭分明。
    """
    self_d = _self()
    peer = _device(hit_device, [5] * 8, family="llama")
    cache = _Cache({(hit_device, prefix_hash(shared)): True})
    router = make_router({"self": 0.1, hit_device: 0.9}, cache=cache)

    # 显式传 prefix：两步 context 增长但 prefix 不变 → key 稳定 → 两步都命中 cache
    d1 = router.route_step([5] * 8, self_d, shared + " step 1", [peer],
                           confidence=0.8, difficulty=0.9, prefix=shared)
    d2 = router.route_step([5] * 8, self_d, shared + " step 1 step 2", [peer],
                           confidence=0.8, difficulty=0.9, prefix=shared)

    # 不传 prefix：整段 context 哈希，context 增长 → key 变化 → 第二步未命中
    cache2 = _Cache({(hit_device, prefix_hash("question")): True})
    router2 = make_router({"self": 0.1, hit_device: 0.9}, cache=cache2)
    m1 = router2.route_step([5] * 8, self_d, "question", [peer], confidence=0.8, difficulty=0.9)
    m2 = router2.route_step([5] * 8, self_d, "question more", [peer], confidence=0.8, difficulty=0.9)

    return {
        "with_prefix_step1_handoff": d1.handoff,
        "with_prefix_step2_handoff": d2.handoff,
        "without_prefix_step1_handoff": m1.handoff,
        "without_prefix_step2_handoff": m2.handoff,
    }


def wall_delta(cold_seconds: float, warm_seconds: float) -> dict:
    """命中 vs 未命中 wall 时延差：delta = cold - warm；>0 表示命中（warm）更省时。

    纯函数，可单测。注意：这只是「时延差」的算术，不附带「是否等于路由 CacheRegistry 命中」的
    语义——后者见 run_w2_wall 的措辞边界注释。
    """
    return {
        "cold_s": round(cold_seconds, 3),
        "warm_s": round(warm_seconds, 3),
        "delta_s": round(cold_seconds - warm_seconds, 3),
        "saved": cold_seconds > warm_seconds,
    }


def run_w2_wall(device_id: str, shared_prefix: str, step_prompt: str,
                send_fn: Callable[[str, str], Tuple[str, float]]) -> dict:
    """W2 端到端 wall 时延差：同一设备、同一共享前缀，连续两步实测时延（第一步冷、第二步热）。

    措辞边界：测的是「同一设备同一前缀连续两步骤」的 wall 时延差，复用的是 ollama keep_alive 的
    内部 KV 缓存——与路由器 prefix_hash/CacheRegistry 的「哪台设备缓存哪段前缀」是两条不同机制。
    它证明「免 prefill 有真实时延收益」，不证明「prefix_hash → CacheRegistry 命中链路闭环」。
    """
    _, cold = send_fn(device_id, shared_prefix + step_prompt)
    _, warm = send_fn(device_id, shared_prefix + step_prompt)
    return wall_delta(cold, warm)


def _mock_send_factory(cold_s: float, warm_s: float) -> Callable[[str, str], Tuple[str, float]]:
    """假设备数据面：第一次返回 cold_s，之后返回 warm_s（模拟「同前缀第二步命中缓存更省时」）。"""
    state = {"calls": 0}

    def send(device_id: str, prompt: str) -> Tuple[str, float]:
        state["calls"] += 1
        return ("mock-answer", cold_s if state["calls"] == 1 else warm_s)

    return send


# ---------------------------------------------------------------------------
# 汇总 + CLI
# ---------------------------------------------------------------------------

def run_all(mock: bool, device: str) -> dict:
    """跑全部 W1/W2 用例，返回结构化 verdict。mock=True 用假设备（可重跑、无凭据）。"""
    # W1 用一套假 margin：self 弱、a 中等、b 更优（恢复者）。
    wilson_map = {"self": 0.1, "a": 0.6, "b": 0.9}
    w1_cf = w1_sticky_hold_counterfactual(wilson_map)
    w1_off = w1_offline_reselect(wilson_map)
    w1_weak = w1_recover_still_sticky(wilson_map)

    # W2 决策层（假设备）与端到端 wall（假设备 mock 或真机）。
    shared = "system prompt + few-shot"
    w2_decision = w2_cache_decision(shared, hit_device="far", miss_device="near")
    w2_prefix = w2_shared_prefix_stability(shared, hit_device="peer")

    if mock:
        send_fn = _mock_send_factory(cold_s=2.0, warm_s=0.5)
        w2_wall = run_w2_wall("mock-device", shared, " step", send_fn)
        w2_wall["note"] = "假设备 mock：时延为脚本内置常量，仅演示端到端接线，不代表真实收益"
    else:
        warm(device)
        w2_wall = run_w2_wall(device, shared, " 用一句话总结机器学习", send_timed)
        w2_wall["note"] = ("真机实测：ollama keep_alive 内部 KV 复用，与路由器 CacheRegistry 无关"
                           "（见模块头措辞边界）")

    return {
        "mock": mock,
        "device": device,
        "w1": {
            "counterfactual": w1_cf,
            "offline_reselect": {"step1_target": w1_off[0].target,
                                 "step2_target": w1_off[1].target},
            "recover_still_sticky": w1_weak,
        },
        "w2": {
            "decision": w2_decision,
            "shared_prefix_stability": w2_prefix,
            "wall": w2_wall,
        },
        "wording_boundary": (
            "机制接线 PASS（决策正确，可 mock）≠ 端到端收益 PASS（wall 省时，需真机实测）。"
            "W1 粘性 hold / W2 命中者优先 / handoff=cache / 共享 prefix key 稳定属前者；"
            "wall 时延差属后者，且依赖 ollama 内部 KV，不证明 CacheRegistry 命中链路闭环。"
        ),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="W1/W2 真机验证：粘性反事实 + 前缀命中端到端时延差")
    p.add_argument("--mock", action="store_true",
                   help="假设备模式：只跑机制接线层（无需 nodes.json，可重跑）")
    p.add_argument("--device", type=str, default=DEFAULT_DEVICE,
                   help="真机设备名（默认 jiuwen；--mock 时忽略）")
    p.add_argument("--out", type=str, default=None,
                   help="输出 JSON 路径（默认只打印，不落盘）")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_all(mock=args.mock, device=args.device)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"已写出 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
