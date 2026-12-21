"""W1/W2 真机验证脚本（scripts/w_verify.py）的机制接线层单测（mock，不碰真机）。

覆盖：W1 反事实对照（恢复者更优仍粘）+ W2 决策接线（命中者优先 / 共享 prefix key 稳定）
+ W2 wall 时延差纯函数与 mock 端到端。机制的「PASS」指「决策正确」；端到端「收益 PASS」
需真机实测 wall 省时，见 scripts/w_verify.py 模块头「机制接线 PASS vs 端到端收益 PASS」。
"""
from scripts.w_verify import (
    DEFAULT_DEVICE,
    _device,
    build_parser,
    make_router,
    run_all,
    run_w2_wall,
    w1_offline_reselect,
    w1_recover_still_sticky,
    w1_sticky_hold_counterfactual,
    w2_cache_decision,
    w2_shared_prefix_stability,
    wall_delta,
)


# ---- W1 反事实：恢复者更优，粘性仍 hold ----

def test_w1_counterfactual_sticky_holds_when_recoverer_better():
    # a 当前目标（能力 [6]、Wilson 0.6）；b 恢复上线且「更优」（能力 [5] 更匹配 + Wilson 0.9）。
    # 非粘性每步重选会切 b；粘性应仍 hold a → 省一次切换（省一次 re-prefill）。
    r = w1_sticky_hold_counterfactual({"self": 0.1, "a": 0.6, "b": 0.9})
    assert r["step1_target"] == "a"
    assert r["sticky_target"] == "a"              # 粘性 hold
    assert r["counterfactual_target"] == "b"      # 非粘性会切到更优的恢复者
    assert r["holds"] is True
    assert r["saves_switch"] is True


def test_w1_offline_reselects_survivor():
    # last_target 下线 → 平滑重选存活者（synco 下线 → 重选 jiuwen 的零停机路径）
    decs = w1_offline_reselect({"self": 0.1, "a": 0.9, "b": 0.9})
    assert decs[0].target == "a"
    assert decs[1].target == "b"


def test_w1_recover_lower_margin_is_weak_evidence():
    # 恢复者 margin 更低 → 粘性 hold，但非粘性重选也选 a（弱证据，不能隔离粘性效应）
    r = w1_recover_still_sticky({"self": 0.1, "a": 0.9, "b": 0.6})
    assert r["step1_target"] == "a"
    assert r["step2_target"] == "a"
    assert r["weak_evidence"] is True


# ---- W2 决策层接线（机制接线层，可 mock）----

def test_w2_cache_decision_no_cache_vs_hit():
    # 无缓存 → 距离选近者 near、同家族 kv_transfer；注入命中 far → 命中者优先、handoff=cache
    r = w2_cache_decision("system prompt + few-shot", hit_device="far", miss_device="near")
    assert r["no_cache_target"] == "near"
    assert r["no_cache_handoff"] == "kv_transfer"
    assert r["cache_target"] == "far"
    assert r["cache_handoff"] == "cache"


def test_w2_shared_prefix_key_stable_with_explicit_prefix():
    # 显式传共享 prefix → 跨步 key 稳定命中（cache/cache）；不传 → 整段 context key 变化未命中
    # （cache/text_recompute，跨家族设备使命中/未命中在 handoff 标签上泾渭分明）
    r = w2_shared_prefix_stability("system prompt + few-shot", hit_device="peer")
    assert r["with_prefix_step1_handoff"] == "cache"
    assert r["with_prefix_step2_handoff"] == "cache"
    assert r["without_prefix_step1_handoff"] == "cache"
    assert r["without_prefix_step2_handoff"] == "text_recompute"


# ---- W2 端到端 wall 时延差 ----

def test_wall_delta_saved_when_cold_slower():
    # 冷（未命中需 prefill）=2.0s，热（命中）=0.5s → 省时、delta>0
    r = wall_delta(2.0, 0.5)
    assert r["cold_s"] == 2.0 and r["warm_s"] == 0.5
    assert r["delta_s"] == 1.5
    assert r["saved"] is True


def test_wall_delta_not_saved_when_warm_not_faster():
    # 热 >= 冷 → 无省时（噪声/测量不准），saved=False，不误报收益
    r = wall_delta(0.5, 2.0)
    assert r["saved"] is False
    assert wall_delta(1.0, 1.0)["saved"] is False


def test_run_w2_wall_mock_deterministic_no_credentials():
    # mock 数据面：第一步冷、第二步热 → 确定性省时，且不读 nodes.json（可重跑）
    calls = []

    def send(device_id, prompt):
        calls.append(device_id)
        return ("ok", 3.0 if len(calls) == 1 else 1.0)

    r = run_w2_wall("fake-device", "shared prefix", " step", send)
    assert r["saved"] is True and r["delta_s"] == 2.0
    assert calls == ["fake-device", "fake-device"]


def test_mock_run_all_mechanism_only():
    # --mock 汇总：反事实成立 + 决策标签正确 + mock wall 明确标注不代表真实收益
    result = run_all(mock=True, device=DEFAULT_DEVICE)
    assert result["mock"] is True
    assert result["w1"]["counterfactual"]["saves_switch"] is True
    assert result["w2"]["decision"]["cache_handoff"] == "cache"
    assert "mock" in result["w2"]["wall"]["note"]        # mock 时延不得冒充真实收益
    assert "机制接线" in result["wording_boundary"]       # 措辞边界明确写出


def test_parser_defaults_mock_off_real_device_on():
    args = build_parser().parse_args([])
    assert args.mock is False
    assert args.device == DEFAULT_DEVICE
    assert args.out is None
    args2 = build_parser().parse_args(["--mock", "--device", "synco", "--out", "r.json"])
    assert args2.mock is True
    assert args2.device == "synco"
    assert args2.out == "r.json"


def test_make_router_no_cache_registry_legacy_handoff():
    # 未注入 CacheRegistry → cache_hit=None，offload 退化为同家族 KV（向后兼容，机制接线）
    router = make_router({"self": 0.1, "peer": 0.9})
    d = router.route_step([5] * 8, _device("self", [5] * 8), "hard", [_device("peer", [5] * 8)],
                          confidence=0.8, difficulty=0.9)
    assert d.action == "offload" and d.handoff == "kv_transfer"