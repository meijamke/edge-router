"""T-03 免训练任务切片的单测。"""
from src.slicer import TaskSlicer, hash_embed


def test_hash_embed_deterministic_and_normalized():
    a = hash_embed("hello world")
    b = hash_embed("hello world")
    assert a == b
    assert abs(sum(x * x for x in a) - 1.0) < 1e-9   # L2 归一


def test_assign_same_text_same_slice():
    s = TaskSlicer(n_clusters=8)
    assert s.assign("write a function") == s.assign("write a function")


def test_assign_valid_slice():
    s = TaskSlicer(n_clusters=8)
    assert 0 <= s.assign("any text") < 8


def test_update_moves_centroid_closer():
    s = TaskSlicer(n_clusters=8)
    text = "translate this to French"
    k = s.assign(text)
    v = hash_embed(text)

    def d():
        return sum((a - b) ** 2 for a, b in zip(s._centroids[k], v)) ** 0.5

    before = d()
    s.update(text, lr=1.0)   # lr=1 → 质心=该文本向量 → 距离归 0
    after = d()
    assert after < before
