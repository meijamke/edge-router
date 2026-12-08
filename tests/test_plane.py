"""T-01 管理面/数据面接口的单测（用最小 mock 验证抽象可被路由层消费）。"""
from src.plane.data import DeviceDataPlane, TaskResult
from src.plane.management import DeviceAccess, DeviceInfo


class _StaticAccess:
    """最小管理面 mock：返回固定设备列表。"""

    def __init__(self, devices):
        self._devices = devices

    def query(self):
        return list(self._devices)


class _StaticPlane:
    """最小数据面 mock：按设备返回预置答案。"""

    def __init__(self, answers):
        self._answers = answers

    def send(self, device_id, subtask, context):
        return TaskResult(self._answers.get(device_id, ""), confidence=0.9)


def test_management_query_returns_devices():
    access = _StaticAccess([DeviceInfo("a", "a", [5] * 8, "qwen")])
    devs = access.query()
    assert len(devs) == 1
    assert devs[0].device_id == "a" and devs[0].model_family == "qwen"


def test_data_plane_send_returns_result():
    plane = _StaticPlane({"b": "yes"})
    r = plane.send("b", "子任务", "上下文")
    assert r.answer == "yes" and r.confidence == 0.9


def test_interfaces_are_protocol_consumable():
    # 路由层只依赖这两个 Protocol，任何实现只要满足 query/send 即可接入
    def route(access: DeviceAccess, plane: DeviceDataPlane):
        devs = access.query()
        return plane.send(devs[0].device_id, "x", "")

    r = route(_StaticAccess([DeviceInfo("a", "a", [5] * 8)]), _StaticPlane({"a": "ok"}))
    assert r.answer == "ok"
