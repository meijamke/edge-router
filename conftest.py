"""让 tests/ 能 import 到 src 包。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "slow: 时延/性能基准，默认跳过（用 pytest -m slow 选择运行）",
    )


def pytest_collection_modifyitems(config, items):
    """slow 基准默认不跑：未用 -m 选中 slow 时，给 slow 项补 skip 标记。"""
    if "slow" in (config.getoption("markexpr") or ""):
        return
    skip_slow = pytest.mark.skip(reason="slow 基准：用 pytest -m slow 选择运行")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip_slow)
