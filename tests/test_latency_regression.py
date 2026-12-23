"""FO-4 · p99 时延回归测试：近零成本红线 p99≤10ms 的 CI 守护。

做法（docs/audits/fix-plan.md §4-FO-4）：用合成 mock 容器（同 test_orchestrator.py 的
``_Stats``）连续 N=1000 步跑 ``route_step`` 三条路径（local / offload / cloud），各自取
99 分位时延断言 < SLACK_MS。SLACK_MS=25ms 是吸收 CI 机器抖动的保守 slack；产品红线仍为
10ms（本机实测 p99 ≈ 2.0–2.3ms，量级远低于 slack，不引入训练与新依赖）。

标记 ``@pytest.mark.slow``，默认不跑（由根 conftest.py 的 collection 钩子跳过），用
``pytest -m slow`` 独立选择运行，不污染快速基线。
"""
from __future__ import annotations

import math
import time

import pytest

from src.cloud_gate import CloudGate
from src.orchestrator import Router
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer

N_STEPS = 1000      # 连续步数
WARMUP = 20         # 计时前预热，吸收首次分配 / 懒初始化（CloudGate._base 等）抖动
SLACK_MS = 25.0      # 保守 slack（25ms），吸收 CI 机器抖动；产品红线为 10ms
RED_LINE_MS = 10.0  # 方案 §2 近零成本红线，仅供文档对照，不做 CI 门禁（避免抖动误报）


class _Stats:
    """最小 Wilson 统计 mock（同 test_orchestrator.py:10-17）。"""

    def __init__(self, wilson_map):
        self._m = wilson_map

    def wilson_lb(self, device_id, slice_id):
        return self._m.get(device_id, 0.0)


def _router(wilson_map):
    return Router(TaskSlicer(n_clusters=4), _Stats(wilson_map), CloudGate(),
                  bar=0.5, difficulty_threshold=0.5)


_SELF = DeviceInfo("self", "self", [5] * 8, "qwen")
_PEER = DeviceInfo("peer", "peer", [8] * 8, "qwen")

# (wilson_map, need, context, peers, confidence, difficulty, expected_action)
CASES = [
    pytest.param({"self": 0.9}, [5] * 8, "easy question", [],
                 0.8, 0.1, "local", id="local"),
    pytest.param({"self": 0.1, "peer": 0.9}, [5] * 8, "hard question", [_PEER],
                 0.8, 0.9, "offload", id="offload"),
    pytest.param({"self": 0.1}, [9] * 8, "oversized question", [],
                 0.2, 0.9, "cloud", id="cloud"),
]


def _p99_ms(durations_s):
    """nearest-rank 99 分位，单位毫秒。"""
    data = sorted(durations_s)
    return data[math.ceil(0.99 * len(data)) - 1] * 1000.0


@pytest.mark.slow
@pytest.mark.parametrize(
    "wilson_map,need,context,peers,confidence,difficulty,expected", CASES)
def test_p99_latency_route_step(wilson_map, need, context, peers, confidence,
                                difficulty, expected):
    router = _router(wilson_map)

    # 先验证该配置确实落入期望路径，避免基准静默量到别的分支。
    first = router.route_step(need, _SELF, context, peers,
                              confidence=confidence, difficulty=difficulty)
    assert first.action == expected

    # 预热 + 连续 N 步计时。
    for _ in range(WARMUP):
        router.route_step(need, _SELF, context, peers,
                          confidence=confidence, difficulty=difficulty)
    durations = []
    for _ in range(N_STEPS):
        t0 = time.perf_counter()
        router.route_step(need, _SELF, context, peers,
                          confidence=confidence, difficulty=difficulty)
        durations.append(time.perf_counter() - t0)

    p99 = _p99_ms(durations)
    # CI 门禁：p99 < 保守 slack。低于红线只是本路径的期望量级，不做硬断言。
    assert p99 < SLACK_MS, \
        f"{expected} 路径 p99={p99:.3f}ms 超出 slack {SLACK_MS:.1f}ms"