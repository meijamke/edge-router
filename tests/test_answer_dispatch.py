"""A3 按题类型分派判分 + 未判分计数的单测。

覆盖：expression 归一化判分、answer_type 推断、judge_by_type 三态分派（True/False/None）、
grade_all 未判分计数（不计入分母当错）、format_ungraded 输出。
"""
import pytest

from src.eval.harness import (
    format_ungraded,
    grade_all,
    infer_answer_type,
    judge,
    judge_by_type,
    judge_expression,
    judge_numeric,
    normalize,
)


# ---- expression 归一化判分 -----------------------------------------------------

def test_normalize_expression_strips_whitespace_and_fullwidth():
    assert normalize("x^2 + 1", "expression") == "x^2+1"
    assert normalize("x＝1", "expression") == "x=1"


def test_normalize_expression_frac_to_plain():
    # \frac{1}{2} 与手写 1/2 归一一致（分子/分母无运算符不加括号）
    assert normalize("\\frac{1}{2}", "expression") == "1/2"
    assert normalize("\\dfrac{3}{4}", "expression") == "3/4"


def test_normalize_expression_frac_with_operator_wraps():
    # 分子/分母含运算符时加括号，避免 x+1/x-1 的歧义
    assert normalize("\\frac{x+1}{x-1}", "expression") == "(x+1)/(x-1)"


def test_normalize_expression_removes_sizing_and_spacing():
    assert normalize("\\left( x \\right)", "expression") == "(x)"
    assert normalize("x \\, + \\; y", "expression") == "x+y"
    assert normalize("x \\quad y", "expression") == "xy"


def test_normalize_expression_mul_and_sqrt():
    assert normalize("x \\cdot y", "expression") == "x*y"
    assert normalize("x \\times y", "expression") == "x*y"
    assert normalize("\\sqrt{x}", "expression") == "sqrt(x)"
    assert normalize("\\sqrt[3]{x}", "expression") == "sqrt[3](x)"


def test_judge_expression_normalized_equality():
    assert judge_expression("\\frac{1}{2}", "1/2") is True
    assert judge_expression("x \\cdot y", "x*y") is True
    assert judge_expression("\\left( x + 1 \\right)", "(x+1)") is True   # \left/\right 只定界，括号保留
    assert judge_expression("x^2", "x^3") is False


def test_judge_expression_empty_gt_returns_false():
    assert judge_expression("anything", "") is False


# ---- answer_type 推断 ----------------------------------------------------------

def test_infer_answer_type_numeric():
    assert infer_answer_type("18") == "numeric"
    assert infer_answer_type("0.5") == "numeric"
    assert infer_answer_type("$18") == "numeric"      # 货币符归一后可解析
    assert infer_answer_type("1/2") == "numeric"      # 分数优先按数值解析


def test_infer_answer_type_letter():
    assert infer_answer_type("B") == "letter"
    assert infer_answer_type("Paris") == "letter"


def test_infer_answer_type_expression():
    assert infer_answer_type("\\frac{1}{2}") == "expression"   # LaTeX 命令
    assert infer_answer_type("x^2+1") == "expression"          # 上标/运算符
    assert infer_answer_type("2x") == "expression"             # 隐式乘法


def test_infer_answer_type_empty_returns_none():
    assert infer_answer_type("") is None
    assert infer_answer_type("   ") is None


# ---- judge_by_type 分派 --------------------------------------------------------

def test_judge_by_type_numeric_dispatch():
    assert judge_by_type("18.0", "18", "numeric") is True
    assert judge_by_type("$18", "18", "numeric") is True
    assert judge_by_type("17", "18", "numeric") is False


def test_judge_by_type_letter_dispatch():
    assert judge_by_type("Paris", "paris", "letter") is True
    assert judge_by_type("The capital is Paris", "paris", "letter") is True
    assert judge_by_type("London", "paris", "letter") is False


def test_judge_by_type_expression_dispatch():
    assert judge_by_type("\\frac{1}{2}", "1/2", "expression") is True
    assert judge_by_type("x^2", "x^2", "expression") is True
    assert judge_by_type("x^2", "x^3", "expression") is False


def test_judge_by_type_infers_when_type_missing():
    assert judge_by_type("18.0", "18") is True                    # 数值推断
    assert judge_by_type("Paris", "paris") is True                # 字母推断
    assert judge_by_type("x^2+1", "x^2+1") is True                # 表达式推断


def test_judge_by_type_unknown_type_is_ungraded():
    assert judge_by_type("a", "a", "bool") is None
    assert judge_by_type("x", "x", "whatever") is None


def test_judge_by_type_empty_gt_is_ungraded():
    assert judge_by_type("anything", "", "letter") is None
    assert judge_by_type("", "", "numeric") is None


def test_ungraded_distinct_from_wrong():
    # 数值解析失败 = 未判分(None)，不等于判错(False)
    assert judge_by_type("abc", "18", "numeric") is None
    assert judge_numeric("abc", "18") is False            # judge_numeric 保持 bool 契约
    assert judge_by_type("17", "18", "numeric") is False  # 判错仍是 False


def test_math500_numeric_not_letter_branch():
    # 数值题走 numeric 等价：1/2 与 0.5 判对，字母口径（子串）判不等
    assert judge_by_type("1/2", "0.5", "numeric") is True
    assert judge("1/2", "0.5") is False


def test_math500_latex_not_letter_branch():
    # LaTeX 表达式走归一化比较：\frac{1}{2} 与 1/2 判对，字母口径判不等
    assert judge_by_type("\\frac{1}{2}", "1/2", "expression") is True
    assert judge("\\frac{1}{2}", "1/2") is False


# ---- 未判分计数 ----------------------------------------------------------------

def test_grade_all_counts_and_excludes_ungraded():
    items = [
        ("18.0", "18", "numeric"),     # 对
        ("17", "18", "numeric"),       # 错
        ("abc", "18", "numeric"),      # 未判分（解析失败）
        ("Paris", "paris", "letter"),  # 对
    ]
    s = grade_all(items)
    assert s["n"] == 4
    assert s["correct"] == 2
    assert s["wrong"] == 1
    assert s["graded"] == 3
    assert s["ungraded"] == 1
    assert abs(s["accuracy"] - 2 / 3) < 1e-9        # 分母=已判分 3 题，不含未判分
    assert abs(s["ungraded_ratio"] - 0.25) < 1e-9


def test_grade_all_all_ungraded():
    s = grade_all([("abc", "18", "numeric"), ("", "", None)])
    assert s["ungraded"] == 2
    assert s["graded"] == 0
    assert s["accuracy"] == 0.0
    assert s["ungraded_ratio"] == 1.0


def test_format_ungraded_observable():
    s = grade_all([("18.0", "18", "numeric"), ("abc", "18", "numeric")])
    assert format_ungraded(s) == "未判分 1 题，占 50.0%"


def test_judge_numeric_regression_bool_contract():
    # A1 契约不回归：judge_numeric 仍返回 bool（解析失败 → False）
    assert judge_numeric("1/0", "18") is False
    assert judge_numeric("nan", "18") is False
    assert judge_numeric("inf", "18") is False
