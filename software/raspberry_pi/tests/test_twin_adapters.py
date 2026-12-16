"""双端状态契约测试（issue #7）。

历史缺陷：数字孪生后端的 _state() 直接读适配器字段，而两个适配器各缺字段
（RealCerebellum 缺 mute/strip_mode/strip_color，CerebellumSim 缺 fault），
状态流一启动就抛 AttributeError，双端状态永久停更。

这里的用例保证：
  1. 两个适配器的公开字段集合相等，且都覆盖状态契约 STATE_FIELDS；
  2. snapshot() 的键集合固定为 STATE_FIELDS（缺字段当场报错，不静默少值）；
  3. 真实模式的命令态以大脑为准；真实模式上下电显式拒绝，不静默成功。

运行：python -m unittest discover -s tests -v
"""

import unittest

from car_brain.brain import Brain
from car_brain.cerebellum_sim import STATE_FIELDS, CerebellumSim, Pipe
from car_brain.real_cerebellum import RealCerebellum
from car_brain.serial_link import SerialLink

# 两个适配器各自持有的"传输句柄"名字不同（仿真走管道 link，真实走大脑 brain），
# 不属于状态字段，比较字段集时排除。
TRANSPORT_ATTRS = {"link", "brain"}


def public_fields(obj) -> set:
    return {k for k in vars(obj) if not k.startswith("_")} - TRANSPORT_ATTRS


def make_sim() -> CerebellumSim:
    bp, cp = Pipe(), Pipe()
    bp.peer, cp.peer = cp, bp
    return CerebellumSim(cp)


def make_real() -> tuple[RealCerebellum, Brain]:
    bp, cp = Pipe(), Pipe()
    bp.peer, cp.peer = cp, bp
    brain = Brain(SerialLink(bp))
    return RealCerebellum(brain), brain


class TestAdapterFieldContract(unittest.TestCase):
    def test_both_adapters_expose_every_state_field(self):
        """缺一个字段即红：状态契约里的每个字段两个适配器都必须有。"""
        for name, obj in (("CerebellumSim", make_sim()), ("RealCerebellum", make_real()[0])):
            missing = [f for f in STATE_FIELDS if not hasattr(obj, f)]
            self.assertEqual(missing, [], f"{name} 缺状态字段: {missing}")

    def test_public_field_sets_are_equal(self):
        """两个适配器的公开字段集合必须相等（否则后端取值必然有一边读不到）。"""
        self.assertEqual(public_fields(make_sim()), public_fields(make_real()[0]))

    def test_snapshot_keys_match_contract(self):
        for obj in (make_sim(), make_real()[0]):
            self.assertEqual(set(obj.snapshot().keys()), set(STATE_FIELDS))


class TestRealCerebellumSnapshot(unittest.TestCase):
    def test_snapshot_reads_command_state_from_brain(self):
        """真实模式命令态以大脑为准（STAT 不回传灯光/静音/急刹）。"""
        ceb, brain = make_real()
        brain.light = True
        brain.mute = True
        brain.ebrk = True
        brain.seat = True
        snap = ceb.snapshot()
        self.assertTrue(snap["light"])
        self.assertTrue(snap["mute"])
        self.assertTrue(snap["ebrk"])
        self.assertTrue(snap["seat"])

    def test_on_status_updates_telemetry(self):
        ceb, _ = make_real()
        ceb.on_status("12,40,2,24.6,31,3.5,0,4")
        snap = ceb.snapshot()
        self.assertEqual(snap["speed"], 12.0)
        self.assertEqual(snap["gear"], 2)
        self.assertEqual(snap["fault"], 4)

    def test_set_seat_refuses_instead_of_pretending(self):
        """真实模式上下电未实现 → 必须抛异常，不允许 UI 显示"运行"而实际无动作。"""
        ceb, _ = make_real()
        self.assertFalse(ceb.seat_supported)
        with self.assertRaises(NotImplementedError):
            ceb.set_seat(True)


class TestSimSnapshot(unittest.TestCase):
    def test_snapshot_carries_fault_bits(self):
        """仿真小脑也必须带 fault 字段（历史上它没有，状态流在仿真模式同样崩）。"""
        sim = make_sim()
        self.assertEqual(sim.snapshot()["fault"], 0)
        sim.fault = 2
        self.assertEqual(sim.snapshot()["fault"], 2)
        self.assertTrue(sim.seat_supported)


if __name__ == "__main__":
    unittest.main()
