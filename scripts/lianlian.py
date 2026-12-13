"""T-11 三台联调：真实 3 台 mac 跑 edge-router 端到端，产出 device_ratio + wall。

用法（需 venv python 有 paramiko）：python scripts/lianlian.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bench_loader import HCase
from src.cloud_gate import CloudGate
from src.lianlian.runner import run_lianlian
from src.lianlian.ssh_ollama import send_timed
from src.metrics import device_ratio
from src.orchestrator import Router
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer


class _Stats:
    def __init__(self, m):
        self._m = m

    def wilson_lb(self, device_id, slice_id):
        return self._m.get(device_id, 0.0)


def main():
    self_d = DeviceInfo("jiuwen", "jiuwen", [7] * 8, "qwen")
    peers = [DeviceInfo("synco", "synco", [5] * 8, "qwen"),
             DeviceInfo("admin", "admin", [3] * 8, "llama")]
    router = Router(TaskSlicer(n_clusters=8),
                    _Stats({"jiuwen": 0.9, "synco": 0.7, "admin": 0.1}),
                    CloudGate(c=0.1), bar=0.5, difficulty_threshold=0.5)

    steps = [
        ("summarize", 1, "用一句话总结：什么是机器学习", [3] * 8, 0.9, 0.2),
        ("translate", 1, "把'今天天气很好'翻译成英文", [3] * 8, 0.9, 0.2),
        ("code", 1, "用Python写一个斐波那契函数", [5] * 8, 0.9, 0.6),
        ("reason", 1, "解释一下什么是量子纠缠", [5] * 8, 0.9, 0.7),
        ("math", 1, "证明根号2是无理数", [8] * 8, 0.4, 0.9),
        ("essay", 1, "写一段关于人工智能未来的短文", [8] * 8, 0.3, 0.9),
    ]

    t0 = time.time()
    rows = run_lianlian(router, self_d, peers, steps, send_timed)
    wall = time.time() - t0

    result = {
        "device_ratio": device_ratio([HCase("lianlian", wall, rows)]),
        "wall_s": round(wall, 1),
        "rows": [(r.role, r.node, round(r.seconds, 1)) for r in rows],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    main()