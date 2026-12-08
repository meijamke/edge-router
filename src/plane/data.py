"""设备数据面（T-01）：路由层「发任务 / 收结果 / 传上下文」的抽象接口。

职责边界：
    - 设备协商 / 交互 / 传输协议，由实现者的传输栈负责。
    - 路由层只调用 `send()` 把「子任务 + 上下文」派发给目标设备、拿回结果，不实现传输协议。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class TaskResult:
    answer: str
    confidence: float = 0.0    # 本机置信度（供升级信号用）


class DeviceDataPlane(Protocol):
    """数据面抽象：把子任务 + 上下文派发到目标设备，返回结果。"""

    def send(self, device_id: str, subtask: str, context: str) -> TaskResult:
        ...
