"""小脑仿真引擎（无 GUI 依赖，可在单元测试与数字孪生后端里直接 import）。

桌面模拟器（car_brain/simulator.py）只负责画界面，引擎逻辑放在这里，
这样后端与测试都不必安装 pygame / sounddevice。
"""

import threading
import time

from .protocol import commands as C
from .serial_link import SerialLink

# ============ 状态契约 ============
# 两个小脑适配器（CerebellumSim / RealCerebellum）必须同时提供这些字段，
# 且 snapshot() 只能从这里取值——数字孪生后端不再直接读适配器字段。
STATE_FIELDS = (
    "speed", "throttle", "brake", "gear", "light", "strip", "strip_mode",
    "strip_color", "mute", "turn", "horn", "ebrk", "brake_light", "motor",
    "voltage", "temp", "current", "steer", "seat", "fault",
)

# ============ 内存管道 ============
class Pipe:
    def __init__(self, peer=None):
        self.peer = peer
        self.buf = b""
        self.lock = threading.Lock()

    def write(self, data):
        with self.peer.lock:
            self.peer.buf += data

    def read(self, size, timeout=0.05):
        with self.lock:
            if self.buf:
                chunk, self.buf = self.buf[:size], self.buf[size:]
                return chunk
        return b""


# ============ 小脑引擎 ============
# GB 6675.2-2025（2026-11-01 实施）：3–6 岁档上限 12 km/h
GEAR_SPEED_MAX = {1: 4, 2: 6, 3: 9, 4: 12}
R_SPEED_MAX = 3   # R 档倒车速度上限（km/h），慢速安全


class CerebellumSim:
    """仿真小脑：状态由本地物理推算，命令通过内存管道收发。"""

    seat_supported = True   # 仿真模式上下电可用（发 SEAT 帧）

    def __init__(self, pipe):
        self.link = SerialLink(pipe)
        self.throttle = 0
        self.brake = 0
        self.gear = 1
        self.light = False
        self.strip = False
        self.strip_mode = 0
        self.strip_color = 0xFFFFFF
        self.mute = False
        self.turn = " "
        self.horn = False
        self.ebrk = False
        self.brake_light = 0
        self.motor = 0
        self.speed = 0
        self.voltage = 24.6
        self.temp = 32
        self.current = 0.0
        self.steer = 0.0          # 转向 -1..1（方向盘传感）
        self.seat = False         # 坐垫检测：坐下 True（上电），离座 False
        self.fault = 0            # 保护故障位：1=低压 2=过流 4=过温 8=传感器 16=轮速
        # ---- 以下是仿真专用注入量，不属于双端状态契约（用方法/属性访问）----
        self._slope = 0.0         # 下坡坡度：>0 时重力把车推过档位上限，复现"下坡超速断油"
        self._drop_pings = False  # 模拟小脑失联：不再回 PONG
        self._overspeed_cuts = 0  # 累计"超速断油"次数（验证用）
        self._battery = 100.0     # 电池 SOC（0-100%），由小脑 ADC 侧模拟
        self._ready = False
        # 链路类命令的滚动序号（与固件同口径的防重放，#19.5）
        self._last_seq = None
        self._last_seq_time = None

    def snapshot(self) -> dict:
        """状态快照（单一事实源）：后端只认这个字典。"""
        return {f: getattr(self, f) for f in STATE_FIELDS}

    def press_button(self, name):
        self.link.send(C.BTN, f"{name},PRESS")

    def set_seat(self, on: bool):
        """坐垫压力：坐下上电，离座下电（F-PWR-01/02）。"""
        self.seat = bool(on)
        self.link.send(C.SEAT, "ON" if on else "OFF")

    def set_throttle(self, v):
        self.throttle = max(0, min(100, int(v)))

    def set_brake(self, v):
        self.brake = max(0, min(100, int(v)))

    def set_steer(self, v):
        v = max(-1.0, min(1.0, float(v)))
        self.steer = v
        # 转向灯自动联动：手柄打左/右亮对应转向灯（真实车辆行为）
        if v < -0.25:
            self.turn = "L"
        elif v > 0.25:
            self.turn = "R"
        else:
            self.turn = " "

    def set_horn(self, on):
        self.horn = bool(on)

    # ---------- 故障注入（验证用，issue #23.1）----------
    # 保护阈值与固件 protection.h 同口径（21.0V / 28A / 75℃）。这里是**镜像**，
    # 权威判定在固件；仿真侧的目的是让"物理量 → 故障位"这条链可被验证。
    VOLTAGE_CUTOFF_V = 21.0
    CURRENT_CUTOFF_A = 28.0
    TEMP_CUTOFF_C = 75.0

    def inject_physical(self, voltage_v=None, current_a=None, temp_c=None):
        """按**物理量**注入：让保护判定自己跑出故障位（推荐用法）。

        直接写故障位（inject_fault）绕过判定，只适合测"故障位能不能传到前端"。
        """
        bits = 0
        if voltage_v is not None and voltage_v < self.VOLTAGE_CUTOFF_V:
            bits |= 1
        if current_a is not None and current_a >= self.CURRENT_CUTOFF_A:
            bits |= 2
        if temp_c is not None and temp_c >= self.TEMP_CUTOFF_C:
            bits |= 4
        self.fault = bits
        return bits

    def inject_fault(self, bits: int):
        """直接写故障位（绕过保护判定，仅用于"位能不能传到 STAT/前端"的测试）。"""
        self.fault = int(bits) & 0x1F

    def clear_faults(self):
        self.fault = 0

    def set_slope(self, slope: float):
        """设置下坡坡度（>0 时车速会被重力推过档位上限）。"""
        self._slope = float(slope)

    def set_link_down(self, down: bool):
        """模拟小脑失联：不再回 PONG、也不再发 STAT，大脑会判定离线并进入安全停车。"""
        self._drop_pings = bool(down)

    @property
    def overspeed_cuts(self) -> int:
        """累计"超速断油"次数（验证用）。"""
        return self._overspeed_cuts

    def tick(self):
        if self._drop_pings:
            # 链路断开：只把管道里的大脑命令读掉（模拟"没人在听"），什么都不回
            self.link.receive()
            return
        if not self._ready:
            self.link.send(C.READY, "V0.6")
            self._ready = True
        frame = self.link.receive()
        if frame:
            self._handle(frame)
        if int(time.time() * 10) != getattr(self, "_t10", -1):
            self._t10 = int(time.time() * 10)
            self._report()

    SEQ_RESYNC_S = 3.0   # 链路断超过心跳超时（3s）→ 允许重新同步（与固件同口径）

    def _seq_ok(self, seq_text: str) -> bool:
        """序号必须严格递增（允许 16 位回绕）；重放/倒退一律拒绝（#19.5）。

        例外：链路已断超过 3 秒（大脑重启、序号从 1 重来）→ 接受并重置基准。
        """
        try:
            seq = int(seq_text)
        except (TypeError, ValueError):
            return False
        if not 0 <= seq <= 65535:
            return False
        now = time.monotonic()
        link_was_down = (self._last_seq_time is not None and
                         now - self._last_seq_time > self.SEQ_RESYNC_S)
        self._last_seq_time = now
        if self._last_seq is None or link_was_down:
            self._last_seq = seq
            return True
        diff = (seq - self._last_seq) % 65536
        if diff == 0 or diff > 32768:
            return False
        self._last_seq = seq
        return True

    def _ack_err(self, reason: str):
        self.link.send(C.ACK, f"ERR:{reason}")

    def _handle(self, frame):
        cmd, params = frame
        if cmd == C.PING:
            if not self._seq_ok(params):
                self._ack_err("REPLAY")
                return
            if not self._drop_pings:     # 模拟失联：不回 PONG
                self.link.send(C.PONG)
        elif cmd == C.LIGHT:
            self.light = (params == "ON")
            self._ack()
        elif cmd == C.STRIP:
            try:
                parts = params.split(",")
                self.strip_mode = int(parts[0])
                if len(parts) > 1:
                    self.strip_color = int(parts[1], 16)
                self.strip = self.strip_mode > 0
            except ValueError:
                pass
            self._ack()
        elif cmd == C.MUTE:
            self.mute = (params == "ON")
            self._ack()
        elif cmd == C.GEAR:
            value, _, seq = params.partition(":")
            if not self._seq_ok(seq):
                self._ack_err("REPLAY")
                return
            try:
                v = int(value)
            except ValueError:
                self._ack_err("INVALID_ARG")
                return
            if v == -1 or (1 <= v <= 4):   # -1=R倒车, 1-4前进
                self.gear = v
            self._ack()
        elif cmd == C.TURN:
            self.turn = params if params in ("L", "R", "OFF") else " "
            self._ack()
        elif cmd == C.HORN:
            self.horn = (params == "ON")
            self._ack()
        elif cmd == C.BRAKE:
            self.ebrk = False
            self._ack()
        elif cmd == C.EBRK:
            value, _, seq = params.partition(":")
            if not self._seq_ok(seq):
                self._ack_err("REPLAY")
                return
            if value not in ("ON", "OFF"):
                self._ack_err("INVALID_ARG")
                return
            self.ebrk = (value == "ON")
            self.brake = 100 if self.ebrk else 0
            self._ack()

    def _ack(self):
        self.link.send(C.ACK, "OK")

    def _report(self):
        # 速度物理（积分式）：油门加速逼近目标，刹车/急刹减速
        # 前进 R 档目标为负（倒车）
        reverse = (self.gear == -1)
        max_spd = R_SPEED_MAX if reverse else GEAR_SPEED_MAX.get(self.gear, 10)
        target_dir = -1 if reverse else 1
        if self.ebrk or self.brake > 10:
            # 刹车越深，减速越快；急刹立即停（按方向钳位）
            decel = 60 if self.ebrk else self.brake * 0.25
            if target_dir > 0:
                self.speed = max(0, self.speed - decel)      # 前进：刹到 0
            else:
                self.speed = min(0, self.speed + decel)      # 倒车：刹到 0（从负回升）
        else:
            target = target_dir * self.throttle * max_spd / 100   # 负目标=倒车
            # 下坡：重力把车推过目标速度（复现"下坡超速"，闭环必须断油）
            if self._slope > 0:
                # 下坡：重力持续把车往更快推（不等到达目标速度才生效），
                # 用来复现"下坡超速 → 轮速闭环断油"
                target = max(target, self.speed + self._slope * 5.0)
            self.speed += (target - self.speed) * 0.12   # 平滑逼近目标速度
        # 轮速闭环（与固件 compute_motor_pwm 同口径）：超过档位上限就断油
        over = abs(self.speed) > max_spd + 0.01
        if over and not (self.ebrk or self.brake > 10):
            self._overspeed_cuts += 1
        self.motor = 0 if (self.ebrk or self.brake > 10 or over) else self.throttle
        self.brake_light = 255 if (self.ebrk or self.brake > 10) else 0
        self.current = self.motor * 0.05
        # 电池消耗：基础自耗 + 负载（油门）消耗；电压 = SOC 换算（ADC 上报）
        # 速率调低：约 0.3%/分钟，演示 1~2 小时可见下降，不至于几十分钟耗尽
        self._battery = max(0.0, self._battery - (0.0005 + self.motor * 0.0002))
        self.voltage = 22.2 + (self._battery / 100.0) * (24.6 - 22.2)
        self.link.send(C.STAT, f"{self.speed},{self.throttle},{self.gear},"
                                f"{self.voltage:.1f},{self.temp},{self.current:.1f},"
                                f"{self.brake},{self.fault}")
