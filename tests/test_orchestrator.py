"""T-10 端到端编排的单测（合成设备 + 最小 mock 依赖）。"""
from src.cache_registry import prefix_hash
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


class _Cache:
    """最小 CacheRegistry mock：按 (device_id, prefix_hash) 查表。"""

    def __init__(self, table):
        self._t = table

    def cache_hit(self, device_id, ph):
        return self._t.get((device_id, ph), False)


def _router(wilson_map):
    return Router(TaskSlicer(n_clusters=4), _Stats(wilson_map), CloudGate(),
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


# ---- 决策粘性（route_step 维护上次目标）----

def test_offload_sticks_to_last_target_across_steps():
    # 第 1 步只有 p2 → 选 p2；第 2 步 p0 上线（更近更匹配）但 p2 仍达标在线 → 粘住 p2
    r = _router({"self": 0.1, "p2": 0.9, "p0": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d1 = r.route_step([5] * 8, self_d, "hard",
                      [DeviceInfo("p2", "p2", [8] * 8, "qwen")],
                      confidence=0.8, difficulty=0.9)
    assert d1.target == "p2"
    peers2 = [DeviceInfo("p2", "p2", [8] * 8, "qwen"),
              DeviceInfo("p0", "p0", [5] * 8, "qwen")]
    d2 = r.route_step([5] * 8, self_d, "hard", peers2, confidence=0.8, difficulty=0.9)
    assert d2.target == "p2"


def test_offload_reselects_when_last_target_offline():
    # 上次目标 p1 下线 → 重选到存活者 p2
    r = _router({"self": 0.1, "p1": 0.9, "p2": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("p1", "p1", [5] * 8, "qwen"),
             DeviceInfo("p2", "p2", [8] * 8, "qwen")]
    d1 = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d1.target == "p1"   # p1 距离更近
    d2 = r.route_step([5] * 8, self_d, "hard",
                      [DeviceInfo("p2", "p2", [8] * 8, "qwen")],
                      confidence=0.8, difficulty=0.9)
    assert d2.target == "p2"


def test_offload_reselects_when_last_target_crosses_threshold():
    # 上次目标 p1 的 Wilson 下界垮到阈值下 → 重选到 p2
    stats = _Stats({"self": 0.1, "p1": 0.9, "p2": 0.9})
    r = Router(TaskSlicer(n_clusters=4), stats, CloudGate(),
               bar=0.5, difficulty_threshold=0.5)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("p1", "p1", [5] * 8, "qwen"),
             DeviceInfo("p2", "p2", [8] * 8, "qwen")]
    d1 = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d1.target == "p1"
    stats._m["p1"] = 0.1   # p1 跨阈值
    d2 = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d2.target == "p2"


# ---- 前缀命中接线（cache_registry）----

def test_offload_prefers_cache_hit_device():
    # 距离更近的 peer_near 未命中，peer_far 命中前缀缓存 → 优先 peer_far，且 handoff=cache
    ctx = "hard question about prefix cache"
    cache = _Cache({("peer_far", prefix_hash(ctx)): True,
                    ("peer_near", prefix_hash(ctx)): False})
    r = Router(TaskSlicer(n_clusters=4),
               _Stats({"self": 0.1, "peer_near": 0.9, "peer_far": 0.9}),
               CloudGate(), bar=0.5, difficulty_threshold=0.5, cache_registry=cache)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer_near", "peer_near", [5] * 8, "qwen"),
             DeviceInfo("peer_far", "peer_far", [8] * 8, "qwen")]
    d = r.route_step([5] * 8, self_d, ctx, peers, confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.target == "peer_far"
    assert d.handoff == "cache"


def test_offload_handoff_cache_when_cross_family_target_hits():
    # 选中设备跨家族但前缀命中 → 第一档 cache（覆盖同家族 KV）
    ctx = "hard question"
    cache = _Cache({("peer", prefix_hash(ctx)): True})
    r = Router(TaskSlicer(n_clusters=4), _Stats({"self": 0.1, "peer": 0.9}),
               CloudGate(), bar=0.5, difficulty_threshold=0.5, cache_registry=cache)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "llama")]
    d = r.route_step([5] * 8, self_d, ctx, peers, confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.target == "peer"
    assert d.handoff == "cache"


def test_offload_all_miss_falls_back_to_family_kv():
    # 注入 CacheRegistry 但全不命中 → 手交退化为同家族 KV（非 cache）
    ctx = "hard question"
    cache = _Cache({})
    r = Router(TaskSlicer(n_clusters=4), _Stats({"self": 0.1, "peer": 0.9}),
               CloudGate(), bar=0.5, difficulty_threshold=0.5, cache_registry=cache)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "qwen")]
    d = r.route_step([5] * 8, self_d, ctx, peers, confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.target == "peer"
    assert d.handoff == "kv_transfer"


def test_no_cache_registry_degenerates_to_legacy():
    # 未注入 CacheRegistry → cache_hit=None，offload 手交与现状一致（同家族 KV）
    r = _router({"self": 0.1, "peer": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "qwen")]
    d = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.target == "peer"
    assert d.handoff == "kv_transfer"
