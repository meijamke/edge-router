"""端到端合成 demo：把 14 个模块串起来跑一遍，验证全链 + 产出样例对比。

用途：无真机时验证「切片→Wilson→端端/端云→降本→评估」全链可跑通；
产出合成数据的样例 device_ratio + scorecard。真机时把合成输入替换为真实数据。
正确率数字（0.75/0.92/0.70）为占位，真机实测替换。
"""
from __future__ import annotations

from typing import Dict

from .async_adapter import Step, run_bench
from .bench_loader import HCase
from .cloud_gate import CloudGate
from .compare import build_scorecard, gap_to_oracle
from .metrics import device_ratio
from .orchestrator import Router
from .plane.management import DeviceInfo
from .slicer import TaskSlicer


def run_demo() -> Dict:
    self_d = DeviceInfo("jiuwen", "jiuwen", [7] * 8, "qwen")
    candidates = [
        DeviceInfo("synco", "synco", [5] * 8, "qwen"),
        DeviceInfo("admin", "admin", [3] * 8, "llama"),
    ]
    # 合成 Wilson 历史：jiuwen/synco 达标，admin 冷启动（下界低）
    wilson = {"jiuwen": 0.9, "synco": 0.7, "admin": 0.1}

    class _Stats:
        def wilson_lb(self, did, sid):
            return wilson.get(did, 0.0)

    router = Router(TaskSlicer(n_clusters=8), _Stats(), CloudGate(c=0.1), bar=0.5)
    steps = [
        Step("planner", 1, [3] * 8, "总结这段文字", 0.9, 0.2),   # → local jiuwen
        Step("coder", 1, [5] * 8, "重构这个模块", 0.8, 0.7),      # → offload synco
        Step("coder", 2, [8] * 8, "证明一道难题", 0.2, 0.9),      # → cloud
    ]
    rows = run_bench(router, self_d, candidates, steps)
    ratio = device_ratio([HCase("demo", 0, rows)])
    scorecard = build_scorecard(0.75, 0.92, 0.70, {"本地全量": 0.5, "全升级": 0.9})
    return {"device_ratio": ratio, "scorecard": scorecard,
            "gap_to_oracle": gap_to_oracle(0.75, 0.92)}


if __name__ == "__main__":
    import json
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
