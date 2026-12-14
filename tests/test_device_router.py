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
