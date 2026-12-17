"""W1-1 虚拟组视图 + 成员上下线检测的单测。"""
from src.plane.management import DeviceInfo
from src.virtual_group import VirtualGroup, diff, membership_key


def _dev(did: str) -> DeviceInfo:
    return DeviceInfo(did, did, [1.0] * 8)


# ---- membership_key：确定性指纹 ----

def test_membership_key_deterministic_across_order():
    a, b, c = _dev("a"), _dev("b"), _dev("c")
    assert membership_key([a, b, c]) == membership_key([c, a, b]) == ("a", "b", "c")


def test_membership_key_deduplicates():
    # 同一设备重复出现不应改变指纹（成员身份，而非列表位置）
    a, b = _dev("a"), _dev("b")
    assert membership_key([a, b, a]) == ("a", "b")


def test_membership_key_empty_group():
    assert membership_key([]) == ()


def test_membership_key_single_device():
    assert membership_key([_dev("only")]) == ("only",)


# ---- diff：新增/退出识别 ----

def test_diff_reports_added_and_removed():
    added, removed = diff(("a", "b"), ("a", "c"))
    assert added == {"c"}
    assert removed == {"b"}


def test_diff_unchanged_gives_empty():
    assert diff(("a", "b"), ("a", "b")) == (set(), set())


def test_diff_same_set_different_order_is_unchanged():
    # 同组列表重排不是上下线：两次指纹相同 → 无新增/退出
    assert diff(("a", "b"), ("b", "a")) == (set(), set())


def test_diff_device_join_and_leave():
    # 设备 c 加入、设备 a 退出
    added, removed = diff(("a", "b"), ("b", "c"))
    assert added == {"c"}
    assert removed == {"a"}


def test_diff_empty_to_nonempty_added_only():
    added, removed = diff((), ("a", "b"))
    assert added == {"a", "b"}
    assert removed == set()


def test_diff_nonempty_to_empty_removed_only():
    added, removed = diff(("a", "b"), ())
    assert added == set()
    assert removed == {"a", "b"}


# ---- 纯函数无副作用 ----

def test_membership_key_does_not_mutate_input():
    members = [_dev("a"), _dev("b")]
    snapshot = list(members)
    membership_key(members)
    assert members == snapshot


def test_diff_does_not_mutate_inputs():
    prev, curr = ("a", "b"), ("b", "c")
    prev_before, curr_before = prev, curr
    diff(prev, curr)
    assert prev == prev_before
    assert curr == curr_before


# ---- VirtualGroup 视图 ----

def test_virtual_group_holds_members():
    a, b = _dev("a"), _dev("b")
    g = VirtualGroup(group_id="home", members=[a, b])
    assert g.group_id == "home"
    assert g.members == [a, b]
