"""虚拟组视图（W1-1）：把一次 `query()` 的候选集合包成组级视图，并提供成员指纹与 diff。

职责边界：
    - 组视图只做「视图 + diff」，不实现设备发现协议。
    - 设备上下线由 `DeviceAccess.query()` 返回的变化体现；本模块只观察两次指纹的差异，
      据此给出「新增设备 / 退出设备」，供粘性、重选、零停机切换挂靠。
    - 路由层只消费本模块，不管理设备生命周期、不实现发现协议。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Set, Tuple

from .plane.management import DeviceInfo


@dataclass
class VirtualGroup:
    """组级视图：group_id + 一次 query() 得到的成员集合。

    为什么是 dataclass 而非类方法：路由层每步拿到的是「某一时刻的设备集合快照」，
    组视图只负责承载这份快照，比较逻辑交给纯函数，保持无副作用、可独立单测。
    """
    group_id: str
    members: List[DeviceInfo]


def membership_key(members: List[DeviceInfo]) -> Tuple[str, ...]:
    """成员确定性指纹：排序去重后的 device_id 元组。

    为什么排序：同组设备在 query() 返回时可能顺序不同，排序使「同一集合」得到同一 key，
    便于判断两次快照是否指向同一组，而非把「同组列表重排」误判为上下线。
    为什么去重：device_id 是成员身份，重复出现不应改变指纹，否则同一组会得到不同 key。
    O(k log k)，k 为成员数，近零成本。
    """
    return tuple(sorted({m.device_id for m in members}))


def diff(prev_key: Tuple[str, ...], curr_key: Tuple[str, ...]) -> Tuple[Set[str], Set[str]]:
    """对比两次指纹，返回 (added, removed)。

    added = curr 有而 prev 无的设备（新加入/上线）；removed = prev 有而 curr 无的设备（退出/下线）。
    为什么不返回重排信息：重排不影响成员身份，属同一组；只把「身份集合变化」暴露为显式 diff。
    """
    prev = set(prev_key)
    curr = set(curr_key)
    return curr - prev, prev - curr