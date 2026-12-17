"""T-06 端端层决策的单测。"""
from src.device_router import pick_device
from src.plane.management import DeviceInfo


def _cand(did, cap):
    return DeviceInfo(did, did, cap)


def _always_ok(did, sid):
    return 0.9


def test_weak_device_filtered_by_capability():
    need = [8] * 8
    cands = [_cand("strong", [8] * 8), _cand("weak", [1] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0) == "strong"


def test_low_wilson_filtered():
    need = [5] * 8
    cands = [_cand("a", [5] * 8), _cand("b", [5] * 8)]
    wl = lambda did, sid: 0.9 if did == "a" else 0.1
    assert pick_device(need, cands, wl, slice_id=0, bar=0.5) == "a"


def test_ranking_picks_closest():
    need = [5] * 8
    cands = [_cand("far", [8] * 8), _cand("near", [5] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0) == "near"


def test_no_survivor_returns_none():
    need = [9] * 8
    cands = [_cand("weak", [1] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0) is None


# ---- 决策粘性（last_target）----

def test_last_target_sticks_when_still_viable():
    # 上次目标仍在线、仍装得下、Wilson 仍达标 → 保持（即使距离排序会选更近者）
    need = [5] * 8
    cands = [_cand("near", [5] * 8), _cand("far", [8] * 8)]
    # 无 last_target 时距离排序选 "near"；有 last_target="far" 且仍达标 → 粘住 "far"
    assert pick_device(need, cands, _always_ok, slice_id=0) == "near"
    assert pick_device(need, cands, _always_ok, slice_id=0, last_target="far") == "far"


def test_last_target_reselects_when_capability_drops():
    # last_target 能力跨阈值（装不下）→ 重选最优存活者
    need = [9] * 8
    cands = [_cand("a", [8] * 8), _cand("b", [9] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0, last_target="a") == "b"


def test_last_target_reselects_when_wilson_drops():
    # last_target Wilson 下界跨阈值 → 重选存活者
    need = [5] * 8
    cands = [_cand("a", [5] * 8), _cand("b", [5] * 8)]
    wl = lambda did, sid: 0.9 if did == "b" else 0.1
    assert pick_device(need, cands, wl, slice_id=0, bar=0.5, last_target="a") == "b"


def test_last_target_reselects_when_offline():
    # last_target 下线（不在候选）→ 重选存活者
    need = [5] * 8
    cands = [_cand("b", [5] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0, last_target="a") == "b"


def test_last_target_none_equivalent_to_legacy():
    # last_target=None 与历史行为逐字等价（向后兼容）
    need = [5] * 8
    cands = [_cand("far", [8] * 8), _cand("near", [5] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0) == \
        pick_device(need, cands, _always_ok, slice_id=0, last_target=None) == "near"


# ---- 前缀命中优先（cache_hit）----

def test_cache_hit_prioritizes_hit_device():
    # 一台命中一台不命中 → 命中者优先（即使距离更远）
    need = [5] * 8
    cands = [_cand("near", [5] * 8), _cand("far", [8] * 8)]
    ph = 42
    hit = lambda did, h: did == "far" and h == ph
    # 无 cache_hit → 距离排序选更近的 "near"
    assert pick_device(need, cands, _always_ok, slice_id=0) == "near"
    # 有 cache_hit，far 命中、near 不命中 → 命中者优先选 "far"
    assert pick_device(need, cands, _always_ok, slice_id=0,
                       cache_hit=hit, prefix_hash=ph) == "far"


def test_cache_hit_group_sorted_by_distance():
    # 多台命中 → 命中者内仍按距离排序（近命中者优先）
    need = [5] * 8
    cands = [_cand("hit_far", [8] * 8), _cand("hit_near", [5] * 8)]
    ph = 7
    hit = lambda did, h: h == ph and did in ("hit_far", "hit_near")
    assert pick_device(need, cands, _always_ok, slice_id=0,
                       cache_hit=hit, prefix_hash=ph) == "hit_near"


def test_cache_hit_all_miss_falls_back_to_distance():
    # 全不命中 → 距离排序回退（选更近者）
    need = [5] * 8
    cands = [_cand("far", [8] * 8), _cand("near", [5] * 8)]
    hit = lambda did, h: False
    assert pick_device(need, cands, _always_ok, slice_id=0,
                       cache_hit=hit, prefix_hash=1) == "near"


def test_cache_hit_none_equivalent_to_legacy():
    # cache_hit=None 与未传 cache_hit 等价（向后兼容）
    need = [5] * 8
    cands = [_cand("far", [8] * 8), _cand("near", [5] * 8)]
    assert pick_device(need, cands, _always_ok, slice_id=0) == \
        pick_device(need, cands, _always_ok, slice_id=0, cache_hit=None) == \
        pick_device(need, cands, _always_ok, slice_id=0,
                    cache_hit=None, prefix_hash=0) == "near"


# ---- 粘性 vs 前缀命中优先级（显式口径）----

def test_sticky_wins_over_cache_hit_on_conflict():
    # 粘性目标 far 仍在线达标，另一台 near 命中前缀缓存且更近：两个「省 prefill」信号
    # 指向不同设备 → 优先级口径为粘性优先（粘性省「共享前缀 + 已累积步骤 token」≥
    # 命中省「共享前缀」），故保持 far，不切 near。
    need = [5] * 8
    cands = [_cand("near", [5] * 8), _cand("far", [8] * 8)]
    ph = 7
    hit = lambda did, h: h == ph and did == "near"   # near 命中、far 不命中
    # 无 last_target：命中者优先 → near
    assert pick_device(need, cands, _always_ok, slice_id=0,
                       cache_hit=hit, prefix_hash=ph) == "near"
    # 有 last_target="far"：粘性优先 → far（即使 near 命中缓存且更近）
    assert pick_device(need, cands, _always_ok, slice_id=0,
                       last_target="far", cache_hit=hit, prefix_hash=ph) == "far"
