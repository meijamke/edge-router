"""T-09 降本三档的单测。"""
from src.handoff import plan_handoff


def test_prefix_hit_wins_even_cross_family():
    p = plan_handoff("qwen", "llama", prefix_in_cache=True)
    assert p.mode == "cache"


def test_same_family_transfers_kv():
    p = plan_handoff("qwen", "qwen")
    assert p.mode == "kv_transfer"


def test_cross_family_recomputes():
    p = plan_handoff("qwen", "llama")
    assert p.mode == "text_recompute"
