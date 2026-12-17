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
