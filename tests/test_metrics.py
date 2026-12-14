"""T-17 评估指标的单测。"""
from src.bench_loader import DeviceLogRow, HCase, P1P2Row
from src.metrics import accuracy, avg_wall, device_ratio


def _p(correct):
    return [P1P2Row(0.0, c, "", "") for c in correct]


def test_accuracy():
    assert abs(accuracy(_p([True, True, False])) - 2 / 3) < 1e-9
    assert accuracy([]) == 0.0


def test_avg_wall_skips_zero():
    cases = [HCase("a", 10.0, []), HCase("b", 0.0, []), HCase("c", 20.0, [])]
    assert avg_wall(cases) == 15.0


def test_device_ratio():
    cases = [
        HCase("x", 0, [DeviceLogRow("r", 1, "jiuwen", 1.0)] * 3),
        HCase("y", 0, [DeviceLogRow("r", 1, "synco", 1.0)]),
    ]
    r = device_ratio(cases)
    assert abs(r["jiuwen"] - 0.75) < 1e-9 and abs(r["synco"] - 0.25) < 1e-9


def test_device_ratio_empty():
    assert device_ratio([]) == {}
