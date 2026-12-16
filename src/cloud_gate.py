"""端云层决策（T-05）：单机置信度 + 自校准阈值(切片) 决定本机还是上云。

阈值 θ(slice) = base(slice)：
    - base(slice)：由 ACI 在每切片内在线更新，把「误升级率」控制在目标 α。
误升级 = 该本机却升了云（escalated but local would have been fine）。

K 语义（B4 厘清结论，先于 B1/B2/B3 落地）：
    - route_step 走的是「单机置信度判断」：decide 只比较本机单机置信度与阈值；
      传入的 K = 候选池大小（端端卸载的候选设备数），只用于 pick_device 的
      粗筛/精判/排序，不参与任何置信度 max 聚合。
    - ADAPT 的 c·logK 修正是「K 台设备各自独立采样、取 max 后最高置信度被随机撑高」
      的修正：只有对 K 台独立采样取 max 再与阈值比较时才有物理含义。当前代码库
      没有「多设备 max 置信度」路径，故单机阈值不含 c·logK、decide 不收 K。
    - c 的物理含义 = 「每 logK 单位应抬高的阈值量」，适用路径 = 未来的 max-of-K
      路径（不存在于当前代码）。标定口径（B1/B2）：用「K 台独立采样的 max 分布」
      与「单机分布」的高分位差估 c，而非单机均值差；改默认值走 B3 人审门槛。
"""
from __future__ import annotations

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
    """端云升级门：θ(slice) = base(slice)；置信度 < θ → 云（单机路径，无 K 修正）。"""

    def __init__(self, alpha: float = 0.1, eta: float = 0.05):
        self._alpha = alpha
        self._eta = eta
        self._base: Dict[int, ACIThreshold] = {}

    def _get_base(self, slice_id: int) -> ACIThreshold:
        return self._base.setdefault(slice_id, ACIThreshold(self._alpha, self._eta))

    def threshold(self, slice_id: int) -> float:
        """θ(slice) = base(slice)。单机路径阈值，不含 c·logK（K 修正见模块注释）。"""
        return self._get_base(slice_id).threshold

    def decide(self, confidence: float, slice_id: int) -> str:
        """置信度低于阈值 → 'cloud'（升级）；否则 'local'（本机）。"""
        return "cloud" if confidence < self.threshold(slice_id) else "local"

    def update(self, slice_id: int, is_misroute: bool) -> float:
        """回写：本机该切片的 ACI 在线更新，返回该切片新 base 阈值。"""
        return self._get_base(slice_id).update(is_misroute)
