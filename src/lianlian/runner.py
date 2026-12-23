"""真机联调运行器（T-11）：用 Router 决策 + 真实 send 产出 device_log。

每个 step：route_step → 决策 target → send(target) 拿真实时延 → 记 device_log。
cloud 目标不调用真机（占位 seconds=0），其余真实。

send_fn 两种契约（向后兼容）：
  - use_logprobs=False（默认）：``send_fn(node, prompt) -> (answer, seconds)``；
    confidence/difficulty 沿用 Step 元组外部传入（ssh_ollama 等无 logprobs 路径的退化）。
  - use_logprobs=True：``send_fn(node, prompt) -> (answer, logprobs, seconds)``；
    运行器先在本机（self_device）采样一次，用 route_signals(logprobs, prompt, vocab_size)
    算出本机真实 (confidence, difficulty) 再 route_step —— 信号真正驱动决策；
    decision=local 时复用本机采样答案，否则把本步发送到目标机。

latency_ema（可选，FO-2）：注入 :class:`LatencyEMA` 后，每步**真实 wall 秒数**按
（目标设备, ``RoutingDecision.slice_id``）记入 EMA；cloud 目标无真实测量（占位 0）不记。
不注入（None，缺省）时行为与现状逐字等价（向后兼容）。
"""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from ..bench_loader import DeviceLogRow
from ..latency import LatencyEMA
from ..orchestrator import Router
from ..plane.management import DeviceInfo
from ..signals import route_signals


Step = Tuple[str, int, str, List[float], float, float]   # (role, turn, prompt, need, confidence, difficulty)


def run_lianlian(router: Router, self_device: DeviceInfo, candidates: List[DeviceInfo],
                 steps: List[Step],
                 send_fn: Callable[[str, str], Tuple],
                 vocab_size: int = 32000,
                 use_logprobs: bool = False,
                 latency_ema: Optional[LatencyEMA] = None) -> List[DeviceLogRow]:
    rows: List[DeviceLogRow] = []
    for role, turn, prompt, need, confidence, difficulty in steps:
        local_answer = None
        local_seconds = 0.0
        if use_logprobs:
            # 本机先采样拿「本机采样分布」→ route_signals 算真实信号（§6：置信度来源）
            answer, logprobs, seconds = send_fn(self_device.device_id, prompt)
            confidence, difficulty = route_signals(logprobs, prompt, vocab_size)
            local_answer, local_seconds = answer, seconds
        d = router.route_step(need, self_device, prompt, candidates, confidence, difficulty)
        node = d.target
        slice_id = d.slice_id
        if node == "cloud":
            # cloud 无真实 wall（占位 seconds=0），不记 EMA（避免 0 污染自校准观测）。
            rows.append(DeviceLogRow(role, turn, node, 0.0))
        elif use_logprobs and node == self_device.device_id:
            # 复用本机采样答案；本机 wall 已在采样时实测，记入（self_device, slice_id）。
            rows.append(DeviceLogRow(role, turn, node, local_seconds))
            if latency_ema is not None:
                latency_ema.record(node, slice_id, local_seconds)
        else:
            if use_logprobs:
                _, _, seconds = send_fn(node, prompt)
            else:
                _, seconds = send_fn(node, prompt)
            rows.append(DeviceLogRow(role, turn, node, seconds))
            if latency_ema is not None:
                latency_ema.record(node, slice_id, seconds)
    return rows
