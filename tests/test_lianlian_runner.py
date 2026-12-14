"""T-11 联调运行器的单测（mock send，不碰真机）。"""
from src.cloud_gate import CloudGate
from src.lianlian.runner import run_lianlian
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


def test_run_lianlian_local_records_real_latency():
    r = _router({"jiuwen": 0.9})
    self_d = DeviceInfo("jiuwen", "jiuwen", [7] * 8, "qwen")
    peers = [DeviceInfo("synco", "synco", [5] * 8, "qwen")]
    steps = [("planner", 1, "总结一句话", [3] * 8, 0.9, 0.2)]

    def send(dev, prompt):
        return "答案", 1.5

    rows = run_lianlian(r, self_d, peers, steps, send)
    assert rows[0].node == "jiuwen" and abs(rows[0].seconds - 1.5) < 1e-9


def test_run_lianlian_offload_when_self_low():
    r = _router({"jiuwen": 0.1, "synco": 0.9})
    self_d = DeviceInfo("jiuwen", "jiuwen", [2] * 8, "qwen")
    peers = [DeviceInfo("synco", "synco", [5] * 8, "qwen")]
    steps = [("coder", 1, "重构模块", [5] * 8, 0.9, 0.8)]

    calls = []
    def send(dev, prompt):
        calls.append(dev)
        return "x", 2.0

    rows = run_lianlian(r, self_d, peers, steps, send)
    assert rows[0].node == "synco" and calls == ["synco"]


def test_run_lianlian_cloud_no_call():
    r = _router({"jiuwen": 0.1})
    self_d = DeviceInfo("jiuwen", "jiuwen", [2] * 8, "qwen")
    steps = [("coder", 1, "很难的题", [9] * 8, 0.2, 0.9)]

    calls = []
    def send(dev, prompt):
        calls.append(dev)
        return "x", 0.0

    rows = run_lianlian(r, self_d, [], steps, send)
    assert rows[0].node == "cloud" and calls == []


def test_run_lianlian_empty_answer_records_seconds():
    # 空答案路径：send_fn 返回空答案，run_lianlian 仍记 seconds、不崩（回归：此前漏 import sys 会 NameError）
    r = _router({"jiuwen": 0.9})
    self_d = DeviceInfo("jiuwen", "jiuwen", [7] * 8, "qwen")
    steps = [("planner", 1, "x", [3] * 8, 0.9, 0.2)]

    def send(dev, prompt):
        return "", 1.0

    rows = run_lianlian(r, self_d, [], steps, send)
    assert rows[0].node == "jiuwen" and abs(rows[0].seconds - 1.0) < 1e-9
