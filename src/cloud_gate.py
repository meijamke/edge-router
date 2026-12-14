"""端云层决策（T-05）：置信度 + 自校准阈值(切片×K) 决定本机还是上云。

阈值 θ(slice,K) = base(slice) + c·log K：
    - base(slice)：由 ACI 在每切片内在线更新，把「误升级率」控制在目标 α。
    - c·log K：候选池大小修正（ADAPT：池越大最高分越易被随机撑高，阈值应更严）。
误升级 = 该本机却升了云（escalated but local would have been fine）。
"""
from __future__ import annotations

import math
from typing import Dict


class ACIThreshold:
    """Adaptive Conformal Inference：在线把「误升级率」控制在目标 α。"""

    def __init__(self, alpha: float = 0.1, learning_rate: float = 0.05, init: float = 0.5):
        self._alpha = alpha
        self._eta = learning_rate
        self.threshold = init

    def update(self, is_misroute: bool) -> float:
        """误升级→阈值升高（收紧，少升级）；未误升级→阈值降低（放松）。返回新阈值。"""
        if is_misroute:
            self.threshold += self._eta * (1 - self._alpha)
        else:
            self.threshold -= self._eta * self._alpha
        self.threshold = max(0.0, min(1.0, self.threshold))
        return self.threshold


class CloudGate:
    """端云升级门：θ(slice,K) = base(slice) + c·log K；置信度 < θ → 云。"""

    def __init__(self, alpha: float = 0.1, eta: float = 0.05, c: float = 0.1):
        self._alpha = alpha
        self._eta = eta
        self._c = c
        self._base: Dict[int, ACIThreshold] = {}

    def _get_base(self, slice_id: int) -> ACIThreshold:
        return self._base.setdefault(slice_id, ACIThreshold(self._alpha, self._eta))

    def threshold(self, slice_id: int, k: int) -> float:
        """θ(slice,K) = base(slice) + c·log(max(K,1))。K 越大阈值越严。"""
        return self._get_base(slice_id).threshold + self._c * math.log(max(k, 1))

    def decide(self, confidence: float, slice_id: int, k: int) -> str:
        """置信度低于阈值 → 'cloud'（升级）；否则 'local'（本机）。"""
        return "cloud" if confidence < self.threshold(slice_id, k) else "local"

    def update(self, slice_id: int, is_misroute: bool) -> float:
        """回写：本机该切片的 ACI 在线更新，返回该切片新 base 阈值。"""
        return self._get_base(slice_id).update(is_misroute)
