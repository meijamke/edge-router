"""真值评测 harness（调整 2）：判分 + 聚合 + 阈值标定，为 T-13 标定 / 评估铺路。

判分/聚合/标定是纯函数（可单测、复用 LLMRouterBench 的 exact/lenient 口径）；
真正「读题→route_step→send」的编排由 scripts/eval_canonical.py 在真机到位后跑。
"""
from __future__ import annotations

import math
import random
import re
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

_FRACTION_RE = re.compile(r"^([+-]?\d+)\s*/\s*(\d+)\s*$")


@dataclass
class Question:
    prompt: str
    ground_truth: str
    need: List[float]


def normalize(text: str, answer_type: str) -> str:
    """判分前统一归一化入口（A4a/A3）：所有分支共用一套口径，不散落在单个数据集里。

    gt 与模型答案进入 judge / judge_numeric / judge_expression 之前都先经过本函数：
    - 一律 strip 前后空白（消除「gsm8k 有 strip、其它没有」这类分支差异）；
    - letter：转大写，大小写无关；
    - numeric：去货币符（$／￥）、千分位逗号、百分号与全部空白，统一数值字符串口径
      （百分号按 A1 口径作格式符剥离，不做 ÷100 换算；分数/科学计数法留待 judge_numeric 解析）；
    - expression：LaTeX 表达式归一化字符串（去空白/尺寸/间距命令、\\frac→a/b、乘除记号→*/），
      见 _normalize_expression；
    - 其它类型显式抛错（不静默落到错误口径）。

    新增数据集无需重复写归一逻辑，按题目的 answer_type 传入即可。
    """
    text = text.strip()
    if answer_type == "letter":
        return text.upper()
    if answer_type == "numeric":
        for ch in (",", "$", "￥", "%"):
            text = text.replace(ch, "")
        return "".join(text.split())
    if answer_type == "expression":
        return _normalize_expression(text)
    raise ValueError(f"未知 answer_type: {answer_type}")


# ---- 数值作答抽取（A2） -------------------------------------------------------

# 全角→半角：把中文/全角标点归一成 ASCII，使「答案：」「＝」「，」「＄」「／」等
# 与半角版走同一套规则，避免同一答案因书写形式不同被抽成不同结果。
_FULLWIDTH = str.maketrans({
    "：": ":", "＝": "=", "，": ",", "．": ".",
    "＄": "$", "／": "/", "＋": "+", "－": "-",
})

# ---- LaTeX 表达式归一化（A3 · expression 口径） --------------------------------

# 分数 `\frac{a}{b}`（含 dfrac/tfrac/cfrac）→ `a/b`；分子/分母含运算符时才加括号，
# 避免 `\frac{1}{2}` 归一成 `(1)/(2)` 与手写 `1/2` 不等价。
_EXPR_FRAC = re.compile(r"\\(?:dfrac|tfrac|cfrac|frac)\{([^{}]*)\}\{([^{}]*)\}")
_EXPR_SQRT = re.compile(r"\\sqrt(?:\[([^\]]*)\])?\{([^{}]*)\}")

# 反斜杠 + 单个标点（间距命令）：`\,` `\!` `\;` `\:`，无语义，判分前删掉。
_EXPR_PUNCT = re.compile(r"\\[,!;:]")

# 反斜杠 + 字母命令。用 `\\[a-zA-Z]+` 一次匹配完整命令名，天然不会把 `\left` 误当成
# `\leftarrow` 之类长命令的前缀；再按命令名查表决定删/替换/保留。
_EXPR_CMD = re.compile(r"\\[a-zA-Z]+")

# 尺寸/定界与间距命令：归一化时直接删除。
_EXPR_DROP_CMDS = {
    "\\left", "\\right", "\\middle", "\\mleft", "\\mright",
    "\\big", "\\bigl", "\\bigr", "\\Big", "\\Bigl", "\\Bigr",
    "\\bigg", "\\biggl", "\\biggr", "\\Bigg", "\\Biggl", "\\Biggr",
    "\\quad", "\\qquad", "\\enspace", "\\enskip", "\\thinspace",
    "\\medspace", "\\thickspace", "\\negthinspace", "\\negmedspace", "\\negthickspace",
}

# 乘除记号 → ASCII 运算符。
_EXPR_OP_CMDS = {
    "\\cdot": "*", "\\times": "*", "\\ast": "*", "\\star": "*",
    "\\div": "/",
}


def _frac_repl(m: "re.Match") -> str:
    num, den = m.group(1), m.group(2)

    def wrap(s: str) -> str:
        return f"({s})" if re.search(r"[+\-*/^=<>]", s) else s

    return f"{wrap(num)}/{wrap(den)}"


def _expr_cmd_repl(m: "re.Match") -> str:
    name = m.group(0)
    if name in _EXPR_DROP_CMDS:
        return ""
    return _EXPR_OP_CMDS.get(name, name)   # 未知命令原样保留（符号身份不变）


def _normalize_expression(text: str) -> str:
    """LaTeX 表达式归一化字符串（A3 的 expression 口径，非 CAS 符号等价）。

    只做确定性的字符串规范化：全角→半角、去空白、去尺寸/间距命令、分数展开为 `a/b`、
    `\\sqrt`→`sqrt`、乘除记号→`*/`。隐式乘法（`xy`）不展开成 `x*y`，等价性以归一化后
    字符串相等为准；不能归一化的差异（如 `\\pi` 与 `pi`）仍按字符串不同判为不等。
    """
    t = text.translate(_FULLWIDTH)
    t = _EXPR_FRAC.sub(_frac_repl, t)       # 分数先展开（带 {a}{b} 参数）
    t = _EXPR_SQRT.sub(
        lambda m: f"sqrt[{m.group(1)}]({m.group(2)})" if m.group(1) else f"sqrt({m.group(2)})",
        t,
    )
    t = _EXPR_PUNCT.sub("", t)              # `\,` `\!` `\;` `\:` 删掉
    # 命令在去空白**之前**处理：LaTeX 命令以非字母为界，去空白前 `\quad y` 能正确
    # 识别出命令 `quad`，否则去空白后变成 `\quady` 会被当成一个未知长命令。
    t = _EXPR_CMD.sub(_expr_cmd_repl, t)    # 尺寸/间距删掉，乘除→*/，其余命令保留
    t = re.sub(r"\s+", "", t)               # LaTeX 空白无语义，最后统一去掉
    t = t.replace("{}", "")
    return t


# 显式答案标记：`答案=` / `答案:` / `Answer:`（大小写无关）。这是模型自报「答案在这之后」
# 的最强信号，优先级最高。
_ANSWER_MARKER = re.compile(r"答案\s*[=:]|answer\s*:", re.IGNORECASE)

# 数值 token：分数 `a/b`（整数分子/正整数分母，与 A1 的 _FRACTION_RE 同构）优先，
# 其次 小数/整数/科学计数法（可带符号）。分数放在前半支：`re.search` 在最左位置取
# 第一个匹配，`1/2` 会被整体命中而非先取 `1`。
_NUMBER_TOKEN = re.compile(
    r"[-+]?\d+\s*/\s*\d+"
    r"|[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"
)


def _rhs_of_last_equals(text: str) -> Optional[str]:
    """返回最后一个「裸等号」右侧的文本；无裸等号返回 None。

    「裸等号」= 左右相邻字符不是比较运算符的部分（排除 `>=` `<=` `==` `!=` `=>` `=<`），
    因为多步推理里最后一步的结果写在最后一个裸 `=` 右边。
    """
    best = -1
    start = 0
    while True:
        i = text.find("=", start)
        if i == -1:
            break
        left = text[i - 1] if i > 0 else ""
        right = text[i + 1] if i + 1 < len(text) else ""
        if left not in "<>=!" and right not in "=>":
            best = i
        start = i + 1
    if best == -1:
        return None
    return text[best + 1:]


def _parse_number_from_region(region: str) -> Optional[float]:
    """把定位到的区域归一后取第一个数值 token，交给 _parse_number 解析成 float。

    归一与 judge_numeric 同口径（复用 normalize(numeric)：去货币符/千分位逗号/百分号/空白）；
    随后取第一个数值 token（分数优先命中），再复用 A1 的 _parse_number 解析（分母 0 /
    空串 / 非法 / 非有限值都显式返回 None，不做任何静默兜底）。

    注：与 A1 的 _parse_number 不同——它只收「归一后的单一数值串」，本函数负责从
    自由文本区域里先定位出那个 token。
    """
    region = normalize(region, "numeric")
    m = _NUMBER_TOKEN.search(region)
    if m is None:
        return None
    return _parse_number(m.group(0))


def _answer_regions(text: str) -> List[str]:
    """按优先级产出候选答案区域：显式标记之后 → 最后一个裸等号右边 → 最终答案行。

    只做「定位」，不负责解析；extract_number 依序尝试，第一个能解析出数值的区域即为答案。
    """
    regions: List[str] = []
    marker = None
    for m in _ANSWER_MARKER.finditer(text):
        marker = m
    if marker is not None:
        regions.append(text[marker.end():])
    rhs = _rhs_of_last_equals(text)
    if rhs is not None:
        regions.append(rhs)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines:
        regions.append(lines[-1].strip())
    return regions


def extract_number(content: str) -> Optional[float]:
    """从模型数值题作答中确定性抽取「最终答案数值」（A2）。

    语义：要抽的是「模型最终得到的那个数」（显式答案 / 最终表达式的结果 / 最终答案行），
    不是「文本里最后出现的数字」。同一输入必得同一输出；任何定位或解析失败都显式返回
    None（供下游计入「未判分」），**不再保留「取末数值」这类静默兜底**。

    定位优先级（先命中先得）：
      1. 显式答案标记 `答案=` / `答案:` / `Answer:`（大小写无关）之后；
      2. 最后一个裸等号 `=` 右边（多步推理最后一步的结果，如 `12+5=17` → 17）；
      3. 最终答案行（最后一条非空行）。
    命中的区域先归一（全角→半角、去千分位逗号/货币符，与 normalize(numeric) 同口径；
    分数 `a/b` 求值），再取第一个数值 token 解析成 float。
    """
    if not content:
        return None
    text = content.translate(_FULLWIDTH).strip()
    if not text:
        return None
    for region in _answer_regions(text):
        value = _parse_number_from_region(region)
        if value is not None:
            return value
    return None


def judge(answer: str, ground_truth: str, mode: str = "lenient") -> bool:
    """判分：exact=归一化全等；lenient=ground_truth 含于 answer（大写子串）。

    真值缺失（gt 空）返回 False，避免脏真值把 KPI 静默判成全对；非法 mode 抛错。
    answer 与 ground_truth 统一经 normalize(letter) 归一（单一入口，见 A4a），
    不再在各判分路径里各自 strip/lower。
    """
    a = normalize(answer, "letter")
    g = normalize(ground_truth, "letter")
    if not g:
        return False
    if mode == "exact":
        return a == g
    if mode == "lenient":
        return g in a
    raise ValueError(f"未知判分模式: {mode}")


def _parse_number(text: str) -> Optional[float]:
    """把归一后的数值字符串解析为 float（A1 数值口径的解析一步）。

    - 简单分数 `a/b`（整数分子/正整数分母）→ 小数；分母为 0 显式返回 None；
    - 其它交给 `float`（科学计数法如 `1e3` 原样保留、可正确解析）；
    - 空串 / 解析失败 / 非有限值（nan、inf）显式返回 None，供上层计入「未判分」，
      绝不静默兜成某个数值。
    """
    m = _FRACTION_RE.fullmatch(text)
    if m:
        denominator = int(m.group(2))
        if denominator == 0:
            return None
        return int(m.group(1)) / denominator
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _numeric_verdict(answer: str, ground_truth: str) -> Optional[bool]:
    """数值等价判分的三态版本：True/False 为已判分结果，None 表示未判分（解析失败/真值缺失）。

    judge_numeric 在此基础上把 None 收敛成 False（保持 A1 的 bool 契约），
    judge_by_type 则保留 None 供上层显式计数「未判分」，不静默计入分母当错。
    """
    a = _parse_number(normalize(answer, "numeric"))
    g = _parse_number(normalize(ground_truth, "numeric"))
    if a is None or g is None:
        return None
    tolerance = max(1e-6, 1e-9 * abs(g))
    return abs(a - g) <= tolerance


def judge_numeric(answer: str, ground_truth: str) -> bool:
    """数值等价判分（A1）：数学题数值等价 ≠ 字符串相等，`18.0` 与 `18`、`1,200`、`$18` 判对。

    answer 与 ground_truth 同口径归一（normalize numeric：去货币符/千分位逗号/百分号/空白，
    分数 a/b → 小数）后解析为 float，按 `|a−b| ≤ max(1e-6, 1e-9×|b|)` 判等价：
    - 绝对容差 1e-6 兜底日常量级（`18.0` vs `18`、`0.5` vs `0.4999999`）；
    - 相对项 1e-9×|b| 只对极大数放大容差（`1e12` 级别的舍入差不再误判）。

    任一解析失败显式返回 False（bool 契约）；三态「未判分」见 _numeric_verdict / judge_by_type。
    与字母判分 judge 走不同入口，互不影响。
    """
    return _numeric_verdict(answer, ground_truth) is True


def judge_expression(answer: str, ground_truth: str) -> bool:
    """LaTeX 表达式判分（A3）：归一化字符串比较（非数值等价、非 CAS 符号等价）。

    answer 与 ground_truth 都经 normalize(expression) 归一后判字符串相等；
    真值缺失（gt 空）返回 False，不静默判对。数值题应走 judge_numeric（`1/2` vs `0.5`
    这类数值等价在 expression 口径下不等，归一化后仍是 `1/2` 与 `0.5` 两个不同字符串）。
    """
    a = normalize(answer, "expression")
    g = normalize(ground_truth, "expression")
    if not g:
        return False
    return a == g


def infer_answer_type(ground_truth: str, answer: Optional[str] = None) -> Optional[str]:
    """从真值/答案推断判分类型（A3 的类型推断回退；显式 answer_type 优先）。

    规则：数值优先（gt 可解析为有限 float → numeric）；含 LaTeX 命令/数学记号 → expression；
    单字母 A-D → letter（MC 选择题）；数字与字母混排（隐式乘法如 `2x`）→ expression；
    其余按字母/文本路径（lenient 子串）。真值缺失返回 None（未判分）。
    """
    gt = (ground_truth or "").strip()
    if not gt:
        return None
    if _parse_number(normalize(gt, "numeric")) is not None:
        return "numeric"
    if re.search(r"\\|\^|_|\{|\}|[=<>]|[+\-*/]", gt):
        return "expression"
    if re.fullmatch(r"[A-Da-d]", gt):
        return "letter"
    if re.search(r"[0-9][A-Za-z]|[A-Za-z][0-9]", gt):
        return "expression"
    return "letter"


def judge_by_type(answer: str, ground_truth: str, answer_type: Optional[str] = None) -> Optional[bool]:
    """按题类型分派判分（A3）：numeric→数值等价，letter→字母 lenient，expression→归一化比较。

    显式 answer_type 优先；缺省/空时用 infer_answer_type 从真值推断。返回 True/False 为已判分，
    None 表示未判分（类型不明确 / 数值解析失败 / 真值缺失），由上层显式计数并打印，不静默当错。
    不再按 dataset_id 猜判分方式。
    """
    atype = answer_type or infer_answer_type(ground_truth, answer)
    if atype == "numeric":
        return _numeric_verdict(answer, ground_truth)
    if atype == "letter":
        g = normalize(ground_truth, "letter")
        if not g:
            return None
        return g in normalize(answer, "letter")
    if atype == "expression":
        g = normalize(ground_truth, "expression")
        if not g:
            return None
        return normalize(answer, "expression") == g
    return None   # 未知类型 → 未判分（不抛错，显式计数）


def grade_all(items) -> Dict:
    """批量按类型判分并统计（A3 未判分计数）。

    items = 可迭代的 (answer, ground_truth, answer_type) 三元组（answer_type 可为 None/空 → 推断）。
    返回 {n, correct, wrong, graded, ungraded, accuracy, ungraded_ratio}：
    - accuracy 的分母 = 已判分题数（graded），未判分不计入分母当错；
    - ungraded_ratio = ungraded / n（在总题里的占比，供打印「未判分 n 题，占 x%」）。
    """
    correct = wrong = ungraded = 0
    for answer, ground_truth, answer_type in items:
        verdict = judge_by_type(answer, ground_truth, answer_type)
        if verdict is None:
            ungraded += 1
        elif verdict:
            correct += 1
        else:
            wrong += 1
    n = correct + wrong + ungraded
    graded = correct + wrong
    return {
        "n": n,
        "correct": correct,
        "wrong": wrong,
        "graded": graded,
        "ungraded": ungraded,
        "accuracy": (correct / graded) if graded else 0.0,
        "ungraded_ratio": (ungraded / n) if n else 0.0,
    }


def format_ungraded(summary: Dict) -> str:
    """把 grade_all 的统计格式化成「未判分 n 题，占 x%」一行（A3 可观测要求）。"""
    return f"未判分 {summary['ungraded']} 题，占 {summary['ungraded_ratio']:.1%}"


def aggregate(decisions: List[Tuple[str, bool, float]]) -> Dict:
    """聚合：正确率 / 设备占比 / 平均真实时延。
    decisions = [(node, correct, seconds)]，cloud 的 correct 记 False、seconds 记 0。"""
    n = len(decisions)
    if n == 0:
        return {"accuracy": 0.0, "device_ratio": {}, "avg_seconds": 0.0}

    acc = sum(1 for _, c, _ in decisions if c) / n

    nodes = Counter(node for node, _, _ in decisions)
    ratio = {k: v / n for k, v in nodes.items()}

    real = [s for node, _, s in decisions if node != "cloud" and s > 0]
    avg_seconds = sum(real) / len(real) if real else 0.0

    return {"accuracy": acc, "device_ratio": ratio, "avg_seconds": avg_seconds}


def calibrate_threshold(margin_correct: List[Tuple[float, bool]], cost_weight: float = 1.0) -> Tuple[float, float]:
    """扫 θ 选一个切片的最优上云阈值（T-13 c 标定）。

    rows = [(margin, correct)]；对每个候选 θ：margin<θ 上云（视为对、计成本）。
    目标 = 准确率 − cost_weight×上云率，返回 (best_theta, best_score)。
    对每个切片独立跑一遍，即为 base(slice)。

    注意：这是**离线初值标定**，不是 cloud_gate 在线 ACI 的替代；单数据集实测的 θ
    不能固化为全局常量（方案 §9 明确「无固定设备集标定」）。
    """
    thetas = [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]
    n = len(margin_correct)
    if n == 0:
        return 0.5, 0.0

    margins = sorted(m for m, _ in margin_correct)
    best_theta, best_score = 0.5, -1.0
    for theta in thetas:
        esc = bisect_left(margins, theta)           # margin < θ → 上云
        acc_local = sum(c for m, c in margin_correct if m >= theta)
        acc = (acc_local + esc) / n                 # 上云视为对
        score = acc - cost_weight * (esc / n)
        if score > best_score:
            best_theta, best_score = theta, score
    return best_theta, best_score


def quantile(xs: List[float], q: float) -> float:
    """线性插值分位数（与 numpy.percentile 的默认 linear 口径一致，不引入 numpy）。

    q ∈ [0, 1]；xs 必须非空。B2 把 c 估计对齐到阈值 θ 实际作用的高分位，
    故先把「单机分布」与「K 台取 max 分布」映射到同一分位再比差。
    """
    if not xs:
        raise ValueError("分位目标为空")
    ordered = sorted(xs)
    n = len(ordered)
    pos = q * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def escalation_quantile(margins: List[float], theta: float) -> float:
    """阈值 θ 在 margin 分布上的实际操作分位 q_θ = P(margin < θ)（低 margin → 上云）。

    与 cloud_gate / calibrate_threshold 的「margin < θ → 上云」口径一致：统计**严格小于** θ
    的样本占比（bisect_left 落在第一个 ≥θ 的位置，其下标即严格小于 θ 的样本数）。
    这就是「固定阈值 θ 下 K=1 组态的上云率」。

    B1 用它把 estimate_c 的分位对齐到 θ 的实际作用点：给定 θ → 反推 q_θ → 在同一分位下
    比较 K=1 与 K=K（取 max）两个组态的阈值（等价于反推 θ(K)），见 estimate_c。
    空样本返回 0.0（无数据 → 无上云率）。
    """
    if not margins:
        return 0.0
    ordered = sorted(margins)
    return bisect_left(ordered, theta) / len(ordered)


def bootstrap_max(margins: List[float], k: int, n_boot: int = 1000, seed: int = 0) -> List[float]:
    """单机 margin 自举出「K 台独立取 max」的 margin 分布（同源、不含设备异质）。

    每次自举：从 margins 有放回抽 k 个、取 max，模拟「K 台同分布设备各自独立采样、取最高置信度」
    的随机撑高效应（对应 cloud_gate 的 c·logK 修正）。固定 seed 保证可复现；空输入或 k≤1 返回 []。

    注意：它只生成**同一设备**的 K=K 组态分布；与 K=1 组态（margins 本身）同源，
    两者的同一分位差才是纯 K 效应，是 B2 配对同源基线的一半（另一半见 estimate_c）。
    """
    if not margins or k <= 1:
        return []
    rng = random.Random(seed)
    n = len(margins)
    return [max(margins[rng.randrange(n)] for _ in range(k)) for _ in range(n_boot)]


def estimate_c(margins: List[float], k: int, q: float = 0.9,
               theta: Optional[float] = None,
               n_boot: int = 1000, seed: int = 0) -> float:
    """K-aware 基线估 c（B2 配对同源 + B1 分位对齐阈值 θ）：c = 阈值抬升量 / log(k)。

    margins = 同一设备在 K=1 组态下的单机 margin 样本（唯一输入，结构上只能传一台设备）；
    margins_k = 从**同一份** margins 自举「K 台同分布设备各自独立取 max」的 margin（见 bootstrap_max）。
    基线隔离「K 效应」、不含设备异质项：K=1 与 K=K 两个组态共享同一份设备样本、按同一分位
    成对比较，而非两台不同设备的均值比差 / 取 min（不做 min(mean1, mean2) 这类跨设备基线）。

    B1 把分位口径对齐到阈值 θ 的实际作用点（θ 作用在 margin 的高分位：margin<θ → 上云），
    两种等价口径按是否传 theta 二选一：
    - θ 路径（传 theta）：先反推 θ 在 K=1 分布上的操作分位 q_θ = P(margin<θ)
      （escalation_quantile，即固定 θ 下的上云率），再取 K=K 组态在**同一分位**下的阈值
      θ(K) = Q_{q_θ}(margins_k)，c = (θ(K) − θ) / log(k)。这是「固定 θ 下上云率变化」反推
      θ(K) 的口径，θ 本身作参考点，无需假设固定 q。
    - q 路径（不传 theta，向后兼容）：显式指定分位 q，c = (Q_q(margins_k) − Q_q(margins))/log(k)。
      默认 q=0.9 是 max-of-K 撑高效应集中的**高分位尾部**，仅是可覆盖的默认值、不是 θ 的
      替代——一旦有 θ，应走 θ 路径让分位与判据自洽。

    k≤1 或无样本返回 0（K=1 时 c·logK 修正应为 0）。
    """
    if k <= 1 or not margins:
        return 0.0
    margins_k = bootstrap_max(margins, k, n_boot=n_boot, seed=seed)
    if not margins_k:
        return 0.0
    if theta is not None:
        q_theta = escalation_quantile(margins, theta)
        return (quantile(margins_k, q_theta) - theta) / math.log(k)
    return (quantile(margins_k, q) - quantile(margins, q)) / math.log(k)


def estimate_c_ci(margins: List[float], k: int, q: float = 0.9,
                  theta: Optional[float] = None,
                  n_boot: int = 1000, seed: int = 0,
                  ci: float = 0.95) -> Dict[str, float]:
    """estimate_c 的 bootstrap（百分位）置信区间（B3）。

    外循环把 margins 当作有限总体做**有放回重抽样**（bootstrap）：每次抽 n 个 margin，
    用与点估计完全相同的 estimate_c 口径重算一个 c；对这批 c 的 bootstrap 分布取
    (1−ci)/2 与 1−(1−ci)/2 分位作下/上界。内层 estimate_c 固定用同一 seed（同一 Monte
    Carlo 轨迹），使区间只反映 margins 本身的抽样不确定性，而不被 bootstrap_max 的 MC
    噪声撑宽——n 越小区间越宽，正好把「n=40 单数据集不能当定论」显式化（B3 门禁）。

    k≤1 或无样本：c 恒为 0（与 estimate_c 一致），CI 恒为 [0, 0]。
    返回 {"point", "ci_low", "ci_high", "n", "n_boot", "ci"}。
    """
    if k <= 1 or not margins:
        return {"point": 0.0, "ci_low": 0.0, "ci_high": 0.0,
                "n": len(margins), "n_boot": n_boot, "ci": ci}
    point = estimate_c(margins, k, q=q, theta=theta, n_boot=n_boot, seed=seed)
    rng = random.Random(seed)
    n = len(margins)
    samples: List[float] = []
    for _ in range(n_boot):
        resampled = [margins[rng.randrange(n)] for _ in range(n)]
        samples.append(estimate_c(resampled, k, q=q, theta=theta,
                                  n_boot=n_boot, seed=seed))
    alpha = 1.0 - ci
    ci_low = quantile(samples, alpha / 2)
    ci_high = quantile(samples, 1 - alpha / 2)
    return {"point": point, "ci_low": ci_low, "ci_high": ci_high,
            "n": n, "n_boot": n_boot, "ci": ci}
