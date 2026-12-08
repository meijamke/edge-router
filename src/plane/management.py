"""设备管理面（T-01）：路由层获取「当前可用设备及其能力」的抽象接口。

职责边界：
    - 设备发现 / 加入 / 退出 / 能力维护，由实现者的「设备管理模块」负责。
    - 路由层只依赖 `query()` 拿到设备列表，不管理设备生命周期、不实现发现协议。
    - 真机测试用可控名单（本机控制可见性）模拟加入/退出；实现者据此替换成自己的实现。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Protocol


@dataclass
class DeviceInfo:
    device_id: str
    endpoint: str              # 可达标识（host:port 或设备名）
    capability: List[float]    # 8 维能力向量（规模/量化/吞吐/内存/电量/负载/胜任度/RTT）
    model_family: str = ""     # 模型家族（跨家族判断用）


class DeviceAccess(Protocol):
    """管理面抽象：路由层只靠它拿到「当前可见设备及其能力」。"""

    def query(self) -> List[DeviceInfo]:
        ...
