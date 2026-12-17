"""W2-1 CacheRegistry 抽象 + 确定性前缀 hash（含租户盐）的单测。"""
from src.cache_registry import CacheRegistry, prefix_hash


def test_prefix_hash_deterministic():
    assert prefix_hash("hello world") == prefix_hash("hello world")
    assert prefix_hash("hello", "tenant-a") == prefix_hash("hello", "tenant-a")


def test_prefix_hash_salt_changes_key():
    # 同前缀不同租户盐 → 不同 key（RouteLeak 教训：跨租户前缀不得共享缓存 key）
    assert prefix_hash("hello") != prefix_hash("hello", "tenant-a")
    assert prefix_hash("hello", "tenant-a") != prefix_hash("hello", "tenant-b")


def test_prefix_hash_empty_text_does_not_crash():
    # 空文本不崩：缺省盐与带盐都返回确定性整数
    assert isinstance(prefix_hash(""), int)
    assert prefix_hash("") == prefix_hash("")
    assert prefix_hash("", "tenant-a") != prefix_hash("", "tenant-b")


def test_prefix_hash_returns_int():
    assert isinstance(prefix_hash("any text"), int)
    assert prefix_hash("any text", "salt") > 0


def test_cache_registry_lambda_mock_satisfies_protocol():
    # 接口可 mock：lambda 满足 Protocol，路由层只依赖 cache_hit 查询
    reg: CacheRegistry = lambda device_id, ph: device_id == "a" and ph == prefix_hash("hi")
    assert reg("a", prefix_hash("hi")) is True
    assert reg("b", prefix_hash("hi")) is False


def test_cache_registry_dict_mock_satisfies_protocol():
    # dict 亦可 mock：按 (device_id, prefix_hash) 查表
    table = {("a", prefix_hash("hi")): True, ("b", prefix_hash("hi")): False}

    def lookup(device_id: str, ph: int) -> bool:
        return table.get((device_id, ph), False)

    reg: CacheRegistry = lookup
    assert reg("a", prefix_hash("hi")) is True
    assert reg("b", prefix_hash("hi")) is False
    assert reg("c", prefix_hash("hi")) is False   # 未命中 → 安全默认 False
