"""仿真故障注入与"下坡超速断油"验证（issue #23.1）。

历史缺陷：仿真里速度按"油门 × 档位上限"构造，按定义不可能超速；STAT 的故障位硬编码为 0；
温度/电流/电压恒定。四个保护在双端演示里永远触发不了，公式写错（#12/#13）也因此长期未被发现。

运行：python -m unittest discover -s tests -v
"""

import time
import unittest

from car_brain.brain import Brain
from car_brain.cerebellum_sim import CerebellumSim, Pipe
from car_brain.serial_link import SerialLink
from car_brain.status import parse_stat


def make_pair():
    bp, cp = Pipe(), Pipe()
    bp.peer, cp.peer = cp, bp
    return CerebellumSim(cp), Brain(SerialLink(bp))


def pump_until_stat(sim, brain, timeout=1.5):
    """跑到小脑发出一帧 STAT 为止，返回解析后的字段。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        sim.tick()
        frame = brain.link.receive()
        if frame:
            brain.handle_frame(*frame)
            if frame[0] == "STAT":
                return parse_stat(frame[1])
        time.sleep(0.02)
    raise AssertionError("1.5 秒内没有收到 STAT")


def pump_until_fault(sim, brain, bits, timeout=2.0):
    """跑到收到 fault==bits 的 STAT 为止（管道里可能有注入前发出的旧帧）。"""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = pump_until_stat(sim, brain, timeout=0.4)
        if last["fault"] == bits:
            return last
    raise AssertionError(f"2 秒内没有收到 fault={bits} 的 STAT（最后收到 {last}）")


class TestSimFaultInjection(unittest.TestCase):
    def test_physical_injection_runs_the_protection_logic(self):
        """按物理量注入：保护判定自己跑出故障位（不是直接写位，#23.1）。"""
        sim, brain = make_pair()
        cases = [
            ({"voltage_v": 20.0}, 1),          # 低压
            ({"current_a": 28.0}, 2),          # 过流
            ({"temp_c": 75.0}, 4),             # 过温
        ]
        for kwargs, bits in cases:
            sim.inject_physical(**kwargs)
            pump_until_fault(sim, brain, bits)
        # 边界：刚好不越界不置位
        sim.inject_physical(voltage_v=21.5, current_a=27.9, temp_c=74.9)
        self.assertEqual(sim.fault, 0)
        sim.clear_faults()
        pump_until_fault(sim, brain, 0)

    def test_fault_bits_reach_the_brain(self):
        """直接写位仍然要能传到 STAT（测的是"位能不能传到前端"，不是判定）。"""
        sim, brain = make_pair()
        for bits in (1, 2, 4):
            sim.inject_fault(bits)
            pump_until_fault(sim, brain, bits)
        sim.clear_faults()
        pump_until_fault(sim, brain, 0)

    def test_downhill_overspeed_cuts_drive(self):
        """下坡时车速被推过档位上限，闭环必须断油（复现"下坡超速断油"）。"""
        sim, brain = make_pair()
        sim.set_slope(3.0)          # 陡下坡（每拍约 +1.8 km/h）
        sim.set_throttle(100)
        sim.gear = 4                # 上限 12 km/h
        cut = False
        for _ in range(60):
            sim.tick()
            frame = brain.link.receive()
            if frame:
                brain.handle_frame(*frame)
            if sim.overspeed_cuts > 0 and sim.motor == 0:
                cut = True
                break
            time.sleep(0.02)
        self.assertTrue(cut, "下坡超速时没有断油")
        self.assertGreater(sim.speed, 12, "车速应被下坡推过 12 km/h 上限")

    def test_flat_ground_never_overspeeds(self):
        """对照组：平路时按定义不会超速（证明上一条不是恒真）。"""
        sim, brain = make_pair()
        sim.set_slope(0.0)
        sim.set_throttle(100)
        sim.gear = 4
        for _ in range(20):
            sim.tick()
            frame = brain.link.receive()
            if frame:
                brain.handle_frame(*frame)
            time.sleep(0.02)
        self.assertEqual(sim.overspeed_cuts, 0)
        self.assertLessEqual(sim.speed, 12.01)

    def test_drop_pings_makes_brain_go_offline(self):
        """模拟心跳丢失：大脑应判定小脑离线。"""
        sim, brain = make_pair()
        brain.heartbeat_interval = 0.1
        brain.start()
        try:
            pump_until_stat(sim, brain)
            self.assertTrue(brain.cerebellum_online)
            sim.set_link_down(True)
            deadline = time.time() + 2.0
            while time.time() < deadline and brain.cerebellum_online:
                sim.tick()
                frame = brain.link.receive()
                if frame:
                    brain.handle_frame(*frame)
                time.sleep(0.02)
            self.assertFalse(brain.cerebellum_online, "小脑不回 PONG 时大脑应判定离线")
        finally:
            brain.stop()


if __name__ == "__main__":
    unittest.main()
