"""2026-12-19 真机执行：W1/W2 真机验证 + T-13 采 margin 定 c + T-14 域漂移量化。

可复现脚本（非 benchmark，仅自建题集）：读 `results/canonical_questions_seed.json`，
直连真机 ollama 采 margin，跑路由层验证 + c 估计 + 漂移量化，结果写 `results/device_run_2026-12-19.json`。
设备凭据走 `src/lianlian/nodes.json`（不入库）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.cache_registry import prefix_hash
from src.cloud_gate import CloudGate
from src.eval.harness import estimate_c_ci
from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs
from src.orchestrator import Router
from src.plane.management import DeviceInfo
from src.slicer import TaskSlicer

REPO = Path(__file__).resolve().parents[1]
SEED = REPO / "results" / "canonical_questions_seed.json"
OUT = REPO / "results" / "device_run_2026-12-19.json"


class _Stats:
    def __init__(self, m):
        self._m = m
    def wilson_lb(self, did, sid):
        return self._m.get(did, 0.0)


class _Cache:
    def __init__(self, t):
        self._t = t
    def cache_hit(self, did, ph):
        return self._t.get((did, ph), False)


def sample_margins(device: str, prompts: list[str], max_tokens: int = 128) -> list[float]:
    """逐 prompt 采 margin（logprobs top1-top2 平均），失败记 0 不抛。"""
    out = []
    for p in prompts:
        try:
            _, probs, _ = send_chat_logprobs(device, p, max_tokens=max_tokens)
            out.append(margin_mean(extract_pairs(probs)))
        except Exception:
            out.append(0.0)
    return out


def main() -> dict:
    qs = json.loads(SEED.read_text(encoding="utf-8"))
    prompts = [q["prompt"] for q in qs]

    # 各设备采 margin（作 wilson_lb 的代理信号）
    margins = {}
    for dev in ["jiuwen", "synco"]:
        margins[dev] = sample_margins(dev, prompts)
    mean_margin = {d: round(sum(m) / len(m), 4) for d, m in margins.items()}
    wilson = {"self": 0.1, "jiuwen": mean_margin["jiuwen"], "synco": mean_margin["synco"]}

    def dev(id_, cap):
        return DeviceInfo(id_, "192.168.3.5" if id_ == "jiuwen" else "192.168.3.4", cap, "qwen")

    self_d = DeviceInfo("self", "self", [4] * 8, "qwen")

    # W1 粘性
    r = Router(TaskSlicer(n_clusters=4), _Stats(wilson), CloudGate(), bar=0.5, difficulty_threshold=0.5)
    jiuwen, synco = dev("jiuwen", [7] * 8), dev("synco", [5] * 8)
    d1 = r.route_step([5] * 8, self_d, "task-A", [jiuwen, synco], confidence=0.5, difficulty=0.9)
    d2 = r.route_step([5] * 8, self_d, "task-B", [jiuwen, synco], confidence=0.5, difficulty=0.9)
    d3 = r.route_step([5] * 8, self_d, "task-C", [jiuwen], confidence=0.5, difficulty=0.9)
    d4 = r.route_step([5] * 8, self_d, "task-D", [jiuwen, synco], confidence=0.5, difficulty=0.9)
    w1 = {"targets": [d1.target, d2.target, d3.target, d4.target],
          "pass": d1.target == "synco" and d2.target == "synco" and d3.target == "jiuwen" and d4.target == "jiuwen"}

    # W2 缓存命中
    jiuwen_c, synco_c = dev("jiuwen", [5] * 8), dev("synco", [6] * 8)
    shared = "system prompt + few-shot"
    ph = prefix_hash(shared)
    cache = _Cache({("synco", ph): True, ("jiuwen", ph): False})
    r_no = Router(TaskSlicer(n_clusters=4), _Stats(wilson), CloudGate(), bar=0.5, difficulty_threshold=0.5)
    r_cache = Router(TaskSlicer(n_clusters=4), _Stats(wilson), CloudGate(), bar=0.5,
                     difficulty_threshold=0.5, cache_registry=cache)
    d_nocache = r_no.route_step([5] * 8, self_d, shared, [jiuwen_c, synco_c], confidence=0.5, difficulty=0.9, prefix=shared)
    d_cache = r_cache.route_step([5] * 8, self_d, shared, [jiuwen_c, synco_c], confidence=0.5, difficulty=0.9, prefix=shared)
    w2 = {"no_cache_target": d_nocache.target, "cache_target": d_cache.target, "cache_handoff": d_cache.handoff,
          "pass": d_nocache.target == "jiuwen" and d_cache.target == "synco" and d_cache.handoff == "cache"}

    # T-13 采 margin 定 c（初步，非 benchmark 题集）
    c_by_dev = {}
    for dev in ["jiuwen", "synco"]:
        r_ci = estimate_c_ci(margins[dev], k=2, q=0.9, ci=0.95)
        c_by_dev[dev] = {"n": len(margins[dev]), "c": round(r_ci["point"], 6),
                         "ci": [round(r_ci["ci_low"], 6), round(r_ci["ci_high"], 6)]}

    # T-14 域漂移（手标域，非切片；仅记录 margin 分布差）
    drift = {}
    for dev in ["jiuwen", "synco"]:
        per_domain = {}
        by_ds: dict[str, list[float]] = {}
        for q, m in zip(qs, margins[dev]):
            by_ds.setdefault(q["dataset_id"], []).append(m)
        for ds, ms in by_ds.items():
            per_domain[ds] = round(sum(ms) / len(ms), 4)
        vals = list(per_domain.values())
        drift[dev] = {"per_domain": per_domain, "range": round(max(vals) - min(vals), 4)}

    result = {
        "date": "2026-12-19",
        "seed_questions": str(SEED.name),
        "non_benchmark": True,
        "mean_margin": mean_margin,
        "w1_stickiness": w1,
        "w2_cache_hit": w2,
        "t13_k_aware_c": c_by_dev,
        "t14_domain_drift": drift,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    main()
