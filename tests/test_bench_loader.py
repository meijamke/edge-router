"""T-16 Async-RBench 数据加载的单测（用临时 fixture，不依赖真数据）。"""
import json

from src.bench_loader import AsyncRBenchLoader


def _make_fixture(tmp_path):
    (tmp_path / "ABCD").mkdir()
    (tmp_path / "ABCD" / "h-A-results.json").write_text(json.dumps([
        {"case": "c1", "wall": 10.0, "device_log": [
            {"role": "r1", "turn": 1, "node": "jiuwen", "seconds": 1.0},
            {"role": "r2", "turn": 1, "node": "synco", "seconds": 2.0},
        ]},
        {"case": "c2", "wall": 0, "device_log": []},   # 空 device_log 容错
    ]), encoding="utf-8")
    (tmp_path / "p1p2-A-v3.jsonl").write_text(
        json.dumps({"seconds": 0.5, "correct": True, "ground_truth": "x", "answer": "x"}) + "\n" +
        json.dumps({"seconds": 1.0, "correct": False, "ground_truth": "y", "answer": "z"}) + "\n",
        encoding="utf-8")


def test_load_h(tmp_path):
    _make_fixture(tmp_path)
    cases = AsyncRBenchLoader(str(tmp_path)).load_h("A")
    assert len(cases) == 2
    assert cases[0].device_log[0].node == "jiuwen"
    assert cases[1].device_log == []   # 空容错


def test_load_p1p2(tmp_path):
    _make_fixture(tmp_path)
    rows = AsyncRBenchLoader(str(tmp_path)).load_p1p2("A")
    assert len(rows) == 2 and rows[0].correct is True


def test_missing_file_returns_empty(tmp_path):
    l = AsyncRBenchLoader(str(tmp_path))
    assert l.load_h("Z") == [] and l.load_p1p2("Z") == []
