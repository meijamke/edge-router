"""Async-RBench 数据加载（T-16）：读 h-*.json + p1p2-*.jsonl 转成方案能消费的结构。

数据形貌（Async-ABCD）：
    ABCD/h-{A,B,C,D}-results.json = [{case, wall, device_log: [{role,turn,seconds,t0,seq,node}]}]
    p1p2-{A,B,C,D}-v3.jsonl       = 每行 {seconds, correct, ground_truth, answer}

场景语义：A=单M5 / B=单M4 / C=双M5 / D=三机（设备池 K=1/2/3）。
加载器路径可配，空/缺失字段容错。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List

GROUP_POOL = {"A": 1, "B": 1, "C": 2, "D": 3}   # 场景 → 设备池大小


@dataclass
class DeviceLogRow:
    role: str
    turn: int
    node: str
    seconds: float


@dataclass
class HCase:
    case: str
    wall: float
    device_log: List[DeviceLogRow]


@dataclass
class P1P2Row:
    seconds: float
    correct: bool
    ground_truth: str
    answer: str


class AsyncRBenchLoader:
    def __init__(self, base: str):
        self._base = Path(base)

    def load_h(self, group: str) -> List[HCase]:
        f = self._base / "ABCD" / f"h-{group}-results.json"
        if not f.exists():
            return []
        data = json.loads(f.read_text(encoding="utf-8"))
        cases = []
        for x in data:
            log = [DeviceLogRow(r.get("role", "?"), r.get("turn", 0),
                                r.get("node", "?"), r.get("seconds", 0.0))
                   for r in x.get("device_log", [])]
            cases.append(HCase(x.get("case", "?"), x.get("wall", 0.0), log))
        return cases

    def load_p1p2(self, group: str) -> List[P1P2Row]:
        f = self._base / f"p1p2-{group}-v3.jsonl"
        if not f.exists():
            return []
        rows = []
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            rows.append(P1P2Row(r.get("seconds", 0.0), bool(r.get("correct", False)),
                                str(r.get("ground_truth", "")), str(r.get("answer", ""))))
        return rows
