"""T-18 路由器接入 Async-RBench 的单测（合成 workload + 最小 mock）。"""
from src.async_adapter import Step, run_bench
from src.bench_loader import HCase
from src.cloud_gate import CloudGate
from src.metrics import device_ratio
from src.orchestrator import Router
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer


class _Stats:
    def __init__(self, m):
        self._m = m

    def wilson_lb(self, device_id, slice_id):
        return self._m.get(device_id, 0.0)


def _router(m):
    return Router(TaskSlicer(n_clusters=4), _Stats(m), CloudGate(c=0.0),
                  bar=0.5, difficulty_threshold=0.5)


def test_run_bench_all_local_when_self_ok():
    r = _router({"jiuwen": 0.9})
    self_d = DeviceInfo("jiuwen", "jiuwen", [5] * 8, "qwen")
    peers = [DeviceInfo("synco", "synco", [5] * 8, "qwen")]
    steps = [Step("r", 1, [5] * 8, "easy", 0.8, 0.1),
             Step("r", 2, [5] * 8, "easy", 0.8, 0.1)]
    rows = run_bench(r, self_d, peers, steps)
    assert all(x.node == "jiuwen" for x in rows)
    assert device_ratio([HCase("x", 0, rows)]) == {"jiuwen": 1.0}


def test_run_bench_offloads_when_self_bad():
    r = _router({"jiuwen": 0.1, "synco": 0.9})
    self_d = DeviceInfo("jiuwen", "jiuwen", [5] * 8, "qwen")
    peers = [DeviceInfo("synco", "synco", [8] * 8, "qwen")]
    rows = run_bench(r, self_d, peers, [Step("r", 1, [5] * 8, "hard", 0.8, 0.9)])
    assert rows[0].node == "synco"


def test_run_bench_cloud_when_low_confidence():
    r = _router({"jiuwen": 0.1})
    self_d = DeviceInfo("jiuwen", "jiuwen", [5] * 8, "qwen")
    rows = run_bench(r, self_d, [], [Step("r", 1, [9] * 8, "hard", 0.2, 0.9)])
    assert rows[0].node == "cloud"
