"""eval harness 判分/聚合/阈值标定的单测。"""
import pytest

from src.eval.harness import (
    aggregate,
    calibrate_threshold,
    extract_number,
    judge,
    judge_numeric,
    normalize,
)


def test_judge_exact_and_lenient():
    assert judge("  Paris ", "paris", "exact") is True
    assert judge("The capital is Paris, a city", "paris", "lenient") is True
    assert judge("London", "paris", "lenient") is False


def test_judge_empty_gt_returns_false():
    assert judge("anything", "", "lenient") is False   # 真值缺失不判对


def test_judge_unknown_mode_raises():
    with pytest.raises(ValueError):
        judge("a", "a", "unknown")


def test_normalize_letter_strips_and_uppercases():
    assert normalize("  paris  ", "letter") == "PARIS"
    assert normalize("Paris", "letter") == "PARIS"


def test_normalize_numeric_strips_commas_and_currency():
    assert normalize("1,200", "numeric") == "1200"
    assert normalize("$18", "numeric") == "18"
    assert normalize("￥18", "numeric") == "18"


def test_normalize_unknown_type_raises():
    with pytest.raises(ValueError):
        normalize("a", "unknown")


def test_judge_consistent_across_gt_formats():
    # 同一真值不同格式（前后空白 / 大小写）在字母口径下判分一致
    assert judge("Paris", "  paris  ", "exact") is True
    assert judge("PARIS", "paris", "exact") is True
    assert judge("  Paris  ", "paris", "exact") is True


def test_normalize_numeric_same_gt_different_formats_consistent():
    # 同一数值真值不同格式（千分位逗号 / 货币符）归一后口径一致，供 judge_numeric 复用
    assert normalize("1,200", "numeric") == normalize("1200", "numeric") == "1200"
    assert normalize("$18", "numeric") == normalize("18", "numeric") == "18"
    assert normalize(" ￥1,200 ", "numeric") == "1200"


def test_judge_numeric_acceptance_cases():
    # 工单验收四例：小数/千分位/货币符/分数均判对（数值等价 ≠ 字符串相等）
    assert judge_numeric("18.0", "18") is True
    assert judge_numeric("1,200", "1200") is True
    assert judge_numeric("$18", "18") is True
    assert judge_numeric("1/2", "0.5") is True


def test_judge_numeric_currency_and_thousands():
    assert judge_numeric("￥1,200", "1200") is True
    assert judge_numeric("$1,200", "1200") is True


def test_judge_numeric_percent_stripped():
    # 百分号按 A1 口径作格式符剥离（不做 ÷100 换算）："50%" 与 "50" 判对
    assert judge_numeric("50%", "50") is True
    assert judge_numeric("50%", "0.5") is False


def test_judge_numeric_fraction():
    assert judge_numeric("3/4", "0.75") is True
    assert judge_numeric("1/3", "0.333333") is True   # 1/3 ≈ 0.333333…，差值在 1e-6 内


def test_judge_numeric_scientific_notation():
    # 科学计数法保留并正确解析
    assert judge_numeric("1e3", "1000") is True
    assert judge_numeric("1.5e0", "1.5") is True


def test_judge_numeric_whitespace_internal():
    # 内部空白同口径归一后被去掉
    assert judge_numeric(" 1 000 ", "1000") is True


def test_judge_numeric_absolute_tolerance():
    # 绝对容差 1e-6 兜底：差值 4e-7 判对，2e-6 判错
    assert judge_numeric("1.0000004", "1") is True
    assert judge_numeric("1.000002", "1") is False


def test_judge_numeric_relative_tolerance():
    # 相对项 1e-9×|b| 只对极大数放大容差：1e12 下容差=1e3
    assert judge_numeric("1000000000001", "1000000000000") is True
    assert judge_numeric("1000000002000", "1000000000000") is False


def test_judge_numeric_invalid_returns_false():
    # 非法数值显式返回 False（计入「未判分」），不静默吞成「判错」
    assert judge_numeric("abc", "18") is False
    assert judge_numeric("18", "abc") is False
    assert judge_numeric("", "18") is False
    assert judge_numeric("1/0", "18") is False
    assert judge_numeric("nan", "18") is False
    assert judge_numeric("inf", "18") is False


def test_extract_number_answer_marker_priority():
    # 显式答案标记优先级最高：尾部验算里的等号不抢结果
    assert extract_number("Answer: 17") == 17.0
    assert extract_number("Answer: 17. 验算 17×2=34") == 17.0
    assert extract_number("答案=17") == 17.0
    assert extract_number("答案：17") == 17.0
    assert extract_number("ANSWER:  17") == 17.0


def test_extract_number_last_equals_rhs():
    # 无标记时取「最后一步等号右边」，而非最后一个出现的数字
    assert extract_number("3×4=12，12+5=17") == 17.0
    assert extract_number("小明有 3 个苹果，又买了 4 个，一共 3+4=7 个") == 7.0
    assert extract_number("x = -5") == -5.0


def test_extract_number_final_answer_line():
    # 无等号、无标记时落到最终答案行
    assert extract_number("步骤一……\n步骤二……\n所以答案是 17") == 17.0
    assert extract_number("第一行是 3\n最后一行是 42") == 42.0


def test_extract_number_comma_and_currency_normalized():
    # 千分位逗号 / 货币符先归一，整段是一个数，不被拆成多个数
    assert extract_number("1,234") == 1234.0
    assert extract_number("$18") == 18.0
    assert extract_number("￥1,200") == 1200.0


def test_extract_number_fraction():
    assert extract_number("1/2") == 0.5
    assert extract_number("3/4") == 0.75
    assert extract_number("答案是 1 / 2") == 0.5


def test_extract_number_scientific_notation_and_decimal():
    assert extract_number("1e3") == 1000.0
    assert extract_number("2.5e2") == 250.0
    assert extract_number(".5") == 0.5


def test_extract_number_returns_none_on_failure():
    # 失败必须显式返回 None（未判分），不做「取末数值」静默兜底
    assert extract_number("") is None
    assert extract_number("这里没有任何数字") is None
    assert extract_number("The answer is blue") is None
    assert extract_number("1/0") is None   # 分母为 0 显式失败


def test_extract_number_deterministic():
    # 同一输入同一输出（规则确定，无随机/兜底）
    samples = ["1,234", "Answer: 17. 验算 17×2=34", "3/4", "12+5=17"]
    for s in samples:
        assert extract_number(s) == extract_number(s)


def test_extract_number_consistent_with_normalize():
    # 与 normalize(numeric) 归一化口径一致：去逗号/货币符后数值相同
    assert extract_number("1,200") == float(normalize("1,200", "numeric"))
    assert extract_number("$18") == float(normalize("$18", "numeric"))


def test_aggregate():
    dec = [("jiuwen", True, 2.0), ("synco", False, 3.0), ("cloud", False, 0.0)]
    r = aggregate(dec)
    assert abs(r["accuracy"] - 1 / 3) < 1e-9
    assert r["device_ratio"] == {"jiuwen": 1 / 3, "synco": 1 / 3, "cloud": 1 / 3}
    assert abs(r["avg_seconds"] - 2.5) < 1e-9   # 只统计非 cloud 且 >0


def test_aggregate_empty():
    r = aggregate([])
    assert r == {"accuracy": 0.0, "device_ratio": {}, "avg_seconds": 0.0}


def test_calibrate_threshold_escalates_more_when_cheap():
    # 过自信：题都 high margin 但一半错，margin 信号弱；上云便宜时应倾向高 θ（多上云换准确率）
    rows = [(0.85, True), (0.88, False), (0.90, True), (0.92, False)]
    theta, score = calibrate_threshold(rows, cost_weight=0.2)
    assert theta >= 0.9


def test_calibrate_threshold_cheap_escalation_prefers_accuracy():
    rows = [(0.85, True), (0.88, False), (0.90, True), (0.92, False)]
    # 上云极便宜 → 全上云（θ 最高 0.95）拿到 accuracy=1.0
    theta, score = calibrate_threshold(rows, cost_weight=0.0)
    assert theta == 0.95 and abs(score - 1.0) < 1e-9


def test_calibrate_threshold_empty():
    theta, score = calibrate_threshold([], cost_weight=1.0)
    assert theta == 0.5 and score == 0.0


def test_calibrate_threshold_all_correct_keeps_lowest_theta():
    # 全对且 margin 都高 → 无需上云，θ 取最低 0.6（cost 0 即最优）
    rows = [(0.9, True), (0.95, True), (0.99, True)]
    theta, score = calibrate_threshold(rows, cost_weight=1.0)
    assert theta == 0.6 and abs(score - 1.0) < 1e-9
