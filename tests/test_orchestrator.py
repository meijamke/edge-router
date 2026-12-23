"""T-10 端到端编排的单测（合成设备 + 最小 mock 依赖）。"""
from src.cache_registry import prefix_hash
from src.cloud_gate import CloudGate
from src.orchestrator import Router
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer
from src.wilson import DeviceSliceStats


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


# ---- 真实 DeviceSliceStats 注入（替换 _Stats mock 验证本机闸 / 精判）----

def _real_stats_good_on(slicer, device, prompts, ok=5):
    """在 prompts 对应切片上给 device 预录 ok 次成功 → Wilson 下界达标（≈0.57 for 5/5）。"""
    stats = DeviceSliceStats()
    for p in prompts:
        sid = slicer.assign(p)
        for _ in range(ok):
            stats.record(device, sid, True)
    return stats


def test_local_gate_with_real_device_slice_stats():
    # 本机闸：本机切片 Wilson 达标 + 难度低 → local（用真实容器，非 _Stats mock）
    slicer = TaskSlicer(n_clusters=4)
    stats = _real_stats_good_on(slicer, "self", ["easy question"])
    r = Router(slicer, stats, CloudGate(), bar=0.5, difficulty_threshold=0.5)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d = r.route_step([5] * 8, self_d, "easy question", [], confidence=0.8, difficulty=0.1)
    assert d.action == "local" and d.target == "self"


def test_offload_precision_with_real_device_slice_stats():
    # 精判：本机冷启动（0）、peer 切片达标 → offload peer（用真实容器，非 _Stats mock）
    slicer = TaskSlicer(n_clusters=4)
    stats = _real_stats_good_on(slicer, "peer", ["hard"])
    r = Router(slicer, stats, CloudGate(), bar=0.5, difficulty_threshold=0.5)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "qwen")]
    d = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.target == "peer"


def test_real_device_slice_stats_cold_start_not_local():
    # 二维隔离：本机在别的切片达标，不影响本步切片冷启动（→ 走 offload/cloud）
    slicer = TaskSlicer(n_clusters=4)
    stats = _real_stats_good_on(slicer, "self", ["other slice"])
    r = Router(slicer, stats, CloudGate(), bar=0.5, difficulty_threshold=0.5)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d = r.route_step([5] * 8, self_d, "this slice", [], confidence=0.2, difficulty=0.9)
    assert d.action != "local"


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


def test_local_resets_sticky_state():
    # 第 1 步卸载到唯一候选 p2；第 2 步本机 local（难度低）→ 粘性清空；
    # 第 3 步再卸载时 p0（更近）与 p2 均在线达标 → 不再粘住 p2，重选到 p0。
    r = _router({"self": 0.9, "p2": 0.9, "p0": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d1 = r.route_step([5] * 8, self_d, "hard",
                      [DeviceInfo("p2", "p2", [8] * 8, "qwen")],
                      confidence=0.8, difficulty=0.9)
    assert d1.action == "offload" and d1.target == "p2"
    # 中间夹一步 local：本机 Wilson 0.9 达标、难度低 → 本地
    d2 = r.route_step([5] * 8, self_d, "easy", [], confidence=0.8, difficulty=0.1)
    assert d2.action == "local"
    # 再卸载：若粘性被 local 清空则选更近的 p0；若未清空会粘住 p2
    peers = [DeviceInfo("p2", "p2", [8] * 8, "qwen"),
             DeviceInfo("p0", "p0", [5] * 8, "qwen")]
    d3 = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d3.action == "offload" and d3.target == "p0"


def test_cloud_resets_sticky_state():
    # 第 1 步卸载到 p2；第 2 步 need 超过本机与候选能力且置信度低 → cloud → 粘性清空；
    # 第 3 步再卸载时 p0（更近）与 p2 均在线达标 → 不再粘住 p2，重选到 p0。
    r = _router({"self": 0.9, "p2": 0.9, "p0": 0.9})
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    d1 = r.route_step([5] * 8, self_d, "hard",
                      [DeviceInfo("p2", "p2", [8] * 8, "qwen")],
                      confidence=0.8, difficulty=0.9)
    assert d1.action == "offload" and d1.target == "p2"
    # 第 2 步：本机能力不足（self 为 [5]）→ offload 无存活候选 → 置信度低 → cloud
    d2 = r.route_step([9] * 8, self_d, "oversized",
                      [DeviceInfo("p2", "p2", [8] * 8, "qwen")],
                      confidence=0.2, difficulty=0.9)
    assert d2.action == "cloud"
    # 第 3 步：p0（更近）上线 → 粘性若被 cloud 清空则选 p0，否则粘住 p2
    peers = [DeviceInfo("p2", "p2", [8] * 8, "qwen"),
             DeviceInfo("p0", "p0", [5] * 8, "qwen")]
    d3 = r.route_step([5] * 8, self_d, "hard", peers, confidence=0.8, difficulty=0.9)
    assert d3.action == "offload" and d3.target == "p0"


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


# ---- 共享前缀规范化/命中（W2-2 口径修正）----

def test_offload_shared_prefix_hits_across_growing_context():
    # 共享前缀稳定 → 跨步/跨请求命中：数据面按「前缀截取口径」截出 prefix 显式传入，
    # 路由层只对 prefix 求 key；整段 context 增长不影响 key，命中率不再恒为 0。
    shared = "system prompt + few-shot"
    cache = _Cache({("peer", prefix_hash(shared)): True})
    r = Router(TaskSlicer(n_clusters=4), _Stats({"self": 0.1, "peer": 0.9}),
               CloudGate(), bar=0.5, difficulty_threshold=0.5, cache_registry=cache)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "llama")]
    d1 = r.route_step([5] * 8, self_d, shared + " step 1", peers,
                      confidence=0.8, difficulty=0.9, prefix=shared)
    d2 = r.route_step([5] * 8, self_d, shared + " step 1 step 2", peers,
                      confidence=0.8, difficulty=0.9, prefix=shared)
    assert d1.action == "offload" and d1.target == "peer" and d1.handoff == "cache"
    assert d2.action == "offload" and d2.target == "peer" and d2.handoff == "cache"


def test_offload_full_context_key_changes_without_prefix():
    # 未传 prefix（口径未落地）→ 退化为整段 context 哈希：context 增长 → key 不同 → 未命中，
    # 跨家族目标退到 text_recompute。这正是被修的「命中率恒为 0」占位接线行为。
    ctx1 = "question"
    cache = _Cache({("peer", prefix_hash(ctx1)): True})
    r = Router(TaskSlicer(n_clusters=4), _Stats({"self": 0.1, "peer": 0.9}),
               CloudGate(), bar=0.5, difficulty_threshold=0.5, cache_registry=cache)
    self_d = DeviceInfo("self", "self", [5] * 8, "qwen")
    peers = [DeviceInfo("peer", "peer", [5] * 8, "llama")]
    d1 = r.route_step([5] * 8, self_d, ctx1, peers, confidence=0.8, difficulty=0.9)
    d2 = r.route_step([5] * 8, self_d, ctx1 + " more", peers, confidence=0.8, difficulty=0.9)
    assert d1.handoff == "cache"
    assert d2.action == "offload" and d2.handoff == "text_recompute"
