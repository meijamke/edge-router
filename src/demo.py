"""端到端合成 demo：把 14 个模块串起来跑一遍，验证全链 + 产出样例对比。

用途：无真机时验证「切片→Wilson→端端/端云→降本→评估」全链可跑通；
产出合成数据的样例 device_ratio + scorecard。真机时把合成输入替换为真实数据。
正确率数字（0.75/0.92/0.70）为占位，真机实测替换。
"""
from __future__ import annotations

import math
from typing import Dict, List

from .async_adapter import Step, run_bench
from .bench_loader import HCase
from .cloud_gate import CloudGate
from .compare import build_scorecard, gap_to_oracle
from .metrics import device_ratio
from .orchestrator import Router
from .plane.management import DeviceInfo
from .signals import route_signals
from .slicer import TaskSlicer
from .wilson import DeviceSliceStats

_VOCAB = 32   # 合成 demo 的假想词表大小（仅用于 route_signals 的熵归一化）


def _synthetic_logprobs(*top_probs: float) -> List[dict]:
    """构造单 token 的 llama.cpp logprobs content：末 token top_logprobs 决定信号。"""
    return [{"token": "t", "logprob": top_probs[0],
             "top_logprobs": [{"logprob": lp} for lp in top_probs]}]


def run_demo() -> Dict:
    self_d = DeviceInfo("jiuwen", "jiuwen", [7] * 8, "qwen")
    candidates = [
        DeviceInfo("synco", "synco", [5] * 8, "qwen"),
        DeviceInfo("admin", "admin", [3] * 8, "llama"),
    ]
    # 真实「设备 × 切片」Wilson 容器：预录到「本步路由会命中的切片」（device × prompt 切片）。
    # jiuwen 在 planner 切片达标（本机闸通过），synco 在 coder 切片达标（精判可卸载），
    # admin 只录 1 次 → 冷启动下界低，装不下 [8] 需求自然落云。
    slicer = TaskSlicer(n_clusters=8)
    stats = DeviceSliceStats()
    history = {
        "jiuwen": {"总结这段文字": 5},
        "synco": {"重构这个模块": 5},
        "admin": {"总结这段文字": 1},
    }
    for device, per_prompt in history.items():
        for prompt, ok in per_prompt.items():
            sid = slicer.assign(prompt)
            for _ in range(ok):
                stats.record(device, sid, True)

    router = Router(slicer, stats, CloudGate(), bar=0.5)

    # 合成 logprobs → route_signals 算出 (confidence, difficulty)，真正驱动 route_step：
    #   easy   末 token 高置信、低熵  → 难度低   → local jiuwen
    #   medium 近均匀分布（高熵）     → 难度高   → offload synco
    #   hard   均匀分布 + 低置信 margin → 低置信 → cloud
    easy = _synthetic_logprobs(*[math.log(p) for p in (0.7, 0.15, 0.1, 0.05)])
    medium = _synthetic_logprobs(*[math.log(0.05)] * 20)
    hard = _synthetic_logprobs(*[math.log(1.0 / _VOCAB)] * _VOCAB)
    steps = [
        Step("planner", 1, [3] * 8, "总结这段文字",
             *route_signals(easy, "总结这段文字", _VOCAB)),      # → local jiuwen
        Step("coder", 1, [5] * 8, "重构这个模块",
             *route_signals(medium, "重构这个模块", _VOCAB)),    # → offload synco
        Step("coder", 2, [8] * 8, "证明一道难题",
             *route_signals(hard, "证明一道难题", _VOCAB)),      # → cloud
    ]
    rows = run_bench(router, self_d, candidates, steps)
    ratio = device_ratio([HCase("demo", 0, rows)])
    scorecard = build_scorecard(0.75, 0.92, 0.70, {"本地全量": 0.5, "全升级": 0.9})
    return {"device_ratio": ratio, "scorecard": scorecard,
            "gap_to_oracle": gap_to_oracle(0.75, 0.92)}


if __name__ == "__main__":
    import json
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
