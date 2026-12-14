"""T-07 ABC 一致性共识的单测。"""
from src.consensus import consensus


def test_unanimous_accepted():
    r = consensus(["yes", "yes", "yes"], threshold=0.67)
    assert r.accepted and r.answer == "yes" and r.agreement == 1.0


def test_split_not_accepted():
    r = consensus(["a", "b"], threshold=0.67)
    assert not r.accepted and r.answer == ""


def test_empty_not_accepted():
    r = consensus([])
    assert not r.accepted and r.agreement == 0.0


def test_normalization_groups_same_answer():
    # 大小写/空格不同 → 归一化后算同一簇
    r = consensus(["Yes", " yes ", "YES"], threshold=0.67)
    assert r.accepted and r.answer == "yes"
