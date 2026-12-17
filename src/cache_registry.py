"""请求级前缀缓存注册表（W2-1）：路由层查询「哪台设备缓存了哪段前缀」的抽象接口。

职责边界：
    - 每设备缓存的前缀摘要，由设备管理面/数据面的实现者上报、维护（KV/传输协议归实现者）。
    - 路由层只调用 `cache_hit()` 查询命中，不实现任何 KV/传输协议（守住「路由层只决策」边界）。
    - `prefix_hash()` 是纯函数：对前缀文本做确定性哈希，租户盐参与哈希 → 不同租户同前缀得不同 key
      （RouteLeak 教训：跨租户前缀不得共享缓存 key）。端端同信任域盐默认空串，多租户云副本才需分盐。

可 mock 范式沿用 `DeviceAccess` / `DeviceDataPlane`：实现者只需提供 `cache_hit` 即可接入路由层。
"""
from __future__ import annotations

import hashlib
from typing import Protocol


class CacheRegistry(Protocol):
    """缓存注册表抽象：判断某台设备是否命中某段前缀的缓存摘要。

    实现者按设备上报缓存前缀摘要；路由层只调用、不实现存储/传输协议。
    """

    def cache_hit(self, device_id: str, prefix_hash: int) -> bool:
        ...


def prefix_hash(text: str, tenant_salt: str = "") -> int:
    """对前缀文本做确定性哈希（复用 slicer.hash_embed 同款 md5 思路），盐参与哈希。

    「text」必须是**共享前缀**（system prompt + few-shot + 稳定会话前缀），而非整段 context：
    整段 context 每多一步就多一段、key 随之变化，跨请求/跨步的共享前缀永不命中。共享前缀
    边界由数据面/引擎定义并在此前完成截取，本函数只对传入的前缀文本哈希（路由层不解析结构）。

    为什么把盐拼进被哈希的字节：只对结果加盐（如 hash ^ salt）无法保证不同租户同前缀得不同 key，
    且易碰撞；把盐作为输入的一部分，才能让「同一前缀、不同租户」严格得到不同 key。
    空文本不崩：缺省盐时哈希 md5("")，返回确定性整数。
    """
    return int(hashlib.md5((tenant_salt + text).encode("utf-8")).hexdigest(), 16)
