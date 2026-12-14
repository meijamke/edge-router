"""T-10 端到端编排的单测（合成设备 + 最小 mock 依赖）。"""
from src.cloud_gate import CloudGate
from src.orchestrator import Router
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer


class _Stats:
    """最小 Wilson 统计 mock。"""

    def __init__(self, wilson_map):
        self._m = wilson_map

    def wilson_lb(self, device_id, slice_id):
        return self._m.get(device_id, 0.0)


def _router(wilson_map):
    return Router(TaskSlicer(n_clusters=4), _Stats(wilson_map), CloudGate(c=0.0),
                  bar=0.5, difficulty_threshold=0.5)


def test_local_when_self_ok_and_easy():
    r = _router({"self": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d = r.route_step([5] * 8, self_d, "easy question", [], confidence=0.8, difficulty=0.1)
    assert d.action == "local"


def test_offload_when_self_bad_peer_ok():
    r = _router({"self": 0.1, "peer": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "qwen")]
    d = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.target == "peer"
    assert d.handoff == "kv_transfer"   # 同家族


def test_cloud_when_nothing_fits_and_low_confidence():
    r = _router({"self": 0.1})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d = r.route_step([9] * 8, self_d, "hard", [], confidence=0.2, difficulty=0.9)
    assert d.action == "cloud"


def test_local_fallback_when_confident():
    r = _router({"self": 0.1})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d = r.route_step([9] * 8, self_d, "hard", [], confidence=0.8, difficulty=0.9)
    assert d.action == "local"
