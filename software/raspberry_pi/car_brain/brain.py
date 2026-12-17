"""大脑状态机（Brain）。

职责：
  - 维护执行状态视图（档位 / 灯光 / 静音 / 就座 / 急刹 / 小脑在线）
  - 处理小脑上行帧：READY / PONG / ACK / BTN / SEAT / EBRK / STAT
  - 将按钮事件转换为具体命令下发
  - 心跳保活 + 离线检测
  - 供上层（语音 / APP / 桌面模拟）调用的主动命令接口

事件通过 on_event 回调对外暴露（测试可注入），事件名：
  ready / ack / button / seat / ebrk / status / light / mute / offline
"""

import logging
import threading
import time

from .protocol import commands as C
from .serial_link import SerialLink

log = logging.getLogger("brain")


class Brain:
    def __init__(self, link: SerialLink, heartbeat_interval: float = 1.0):
        self.link = link
        self.heartbeat_interval = heartbeat_interval

        # ---- 大脑维护的状态视图（以大脑决策为准）----
        self.gear = 1
        self.light = False
        self.strip = False
        self.mute = False
        self.seat = False
        self.ebrk = False
        self.cerebellum_online = False

        # 待 ACK 确认的命令（简化：记最近一条，收到 ACK 即清除）
        self._pending_cmd = None
        self._last_ack = 0.0

        # 安全命令可靠重发：key=命令名，value=重发状态（EBRK/GEAR 可并存）
        self._reliable = {}
        self._reliable_lock = threading.Lock()

        # 最后一次收到小脑任意有效帧的时间，用于离线检测
        self._last_rx = time.monotonic()

        # 事件回调：on_event(事件名, 数据)
        self.on_event = None

        # 链路类命令的滚动序号（防重放，#19.5）：PING/STATUS/GEAR/EBRK 每次发送都递增
        self._seq = 0
        self._seq_lock = threading.Lock()

        self._running = False
        self._heartbeat_thread = None

    # ================= 内部 =================
    def _emit(self, event: str, data=None):
        if self.on_event:
            self.on_event(event, data)

    def _send(self, cmd: str, params: str | None = None):
        """发送命令；非心跳命令记为待确认。"""
        self.link.send(cmd, params)
        if cmd != C.PING:
            self._pending_cmd = cmd

    def _send_link(self, cmd: str, value: str | None = None):
        """链路类命令：参数末尾带滚动序号（PING:12 / GEAR:3:12 / EBRK:ON:12）。

        取号与发送在**同一个**临界区里：心跳线程与事件循环并发时，如果后取号的先发，
        对端会判 REPLAY（#19）。
        """
        with self._seq_lock:
            self._seq = (self._seq + 1) % 65536
            params = f"{value}:{self._seq}" if value else str(self._seq)
            self.link.send(cmd, params)

    def _send_reliable(self, cmd: str, params: str, interval: float = 0.1,
                       timeout: float = 2.0):
        """安全命令可靠投递：按 interval 重发，直到 timeout。

        ACK 不带命令名，无法区分是哪条命令的应答；因此 EBRK 选择
        “发满 2 秒”的策略。EBRK:ON/OFF 都是幂等的，重复发送是安全的。
        同一命令的新状态会覆盖旧状态（例如先 GEAR:3 再 GEAR:1，只发 GEAR:1）。
        """
        now = time.monotonic()
        with self._reliable_lock:
            self._reliable[cmd] = {
                "value": params,        # 重发时重新取序号（见 _heartbeat_loop）
                "interval": interval,
                "next": now + interval,
                "start": now,
                "deadline": now + timeout,
            }
        self._send_link(cmd, params)

    # ================= 处理上行帧 =================
    def handle_frame(self, cmd: str, params: str):
        self._last_rx = time.monotonic()
        if not self.cerebellum_online:
            self.cerebellum_online = True
            self._emit("online")
        if cmd == C.READY:
            self._emit("ready", params)
            # 握手：向小脑重新同步灯光/静音状态。
            # **不同步档位**：档位由家长设置并在小脑侧掉电保持（EEPROM），
            # 大脑再推一次会把家长设的档位覆盖掉。
            self._send(C.LIGHT, "ON" if self.light else "OFF")
            self._send(C.MUTE, "ON" if self.mute else "OFF")
        elif cmd == C.PONG:
            pass
        elif cmd == C.ACK:
            self._pending_cmd = None
            self._last_ack = time.monotonic()
            if params != "OK":
                log.warning("小脑拒绝命令: %s", params)
            self._emit("ack", params)
        elif cmd == C.BTN:
            self._handle_btn(params)
        elif cmd == C.SEAT:
            self.seat = (params == "ON")
            self._emit("seat", self.seat)
        elif cmd == C.EBRK:
            # 小脑本地急刹触发（硬件按钮直连），大脑同步状态
            self.ebrk = True
            self._emit("ebrk")
        elif cmd == C.STAT:
            self._emit("status", params)
        else:
            log.debug("未处理帧: %s %s", cmd, params)

    def _handle_btn(self, params: str):
        name, _, action = params.partition(",")
        if action not in ("PRESS", "RELEASE"):
            return
        is_press = action == "PRESS"
        if name == C.LIGHT_BTN:
            if not is_press:
                return
            self.light = not self.light
            self._send(C.LIGHT, "ON" if self.light else "OFF")
            self._emit("light", self.light)
        elif name == C.MUTE_BTN:
            if not is_press:
                return
            self.mute = not self.mute
            self._send(C.MUTE, "ON" if self.mute else "OFF")
            self._emit("mute", self.mute)
        elif name == C.EBRK_BTN:
            # 物理自锁按钮**只负责触发**：按下或旋转复位都不会解除急刹。
            # 解除只能由家长端显式下发 EBRK:OFF —— 否则"按钮按着→远程解除→按钮又置位"
            # 会三方活锁，而自锁按钮旋转复位后也没有任何路径发出 EBRK:OFF（#19.3）。
            if not is_press:
                return
            self.ebrk = True
            self._send_reliable(C.EBRK, "ON")
            self._emit("ebrk", self.ebrk)
        elif name == C.STRIP_BTN:
            # 灯带：大脑决策切换，下发 STRIP 命令给小脑执行
            if not is_press:
                return
            self.strip = not self.strip
            self._send(C.STRIP, f"{1 if self.strip else 0},FFFFFF,100")
            self._emit("strip", self.strip)
        elif name == C.HORN_BTN:
            self._emit("horn_btn", action)
        elif name == C.TALK_BTN:
            self._emit("talk_btn", action)
        else:
            self._emit("button", params)

    # ================= 主动命令（供上层调用）=================
    def set_gear(self, gear: int):
        if gear == -1 or 1 <= gear <= 4:   # -1 = R 倒车，1-4 = 前进档
            self.gear = gear
            # 档位是限速安全参数：250ms 重发 1s，防丢帧后停留在高档位
            self._send_reliable(C.GEAR, str(gear), interval=0.25, timeout=1.0)

    def set_light(self, on: bool):
        self.light = on
        self._send(C.LIGHT, "ON" if on else "OFF")

    def set_mute(self, on: bool):
        self.mute = on
        self._send(C.MUTE, "ON" if on else "OFF")

    def remote_ebrake(self):
        """APP 远程急刹（最高优先级）。"""
        self.ebrk = True
        self._send_reliable(C.EBRK, "ON")

    def release_ebrake(self):
        """APP 解除急刹（仅家长端授权）。"""
        self.ebrk = False
        self._send_reliable(C.EBRK, "OFF")

    def set_strip(self, mode: int, color: int = 0xFFFFFF, brightness: int = 100):
        """RGB 灯带：mode(0 关/1 常亮/2 呼吸...), color(0xRRGGBB), brightness(0-255)。"""
        self._send(C.STRIP, f"{mode},{color:06X},{brightness}")

    def set_turn(self, direction: str):
        """转向灯：'L' / 'R' / 'off'。"""
        d = direction.upper() if direction in ("L", "R") else "OFF"
        self._send(C.TURN, d)

    def set_steer(self, angle: int):
        """转向：0-180 角度（90=直行）。"""
        a = max(0, min(180, int(angle)))
        self._send(C.STEER, str(a))

    def set_horn(self, on: bool):
        """鸣笛：True 开始，False 停止。"""
        self._send(C.HORN, "ON" if on else "OFF")

    # ================= 心跳 =================
    def start(self):
        self._running = True
        self._heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop, daemon=True
        )
        self._heartbeat_thread.start()

    def stop(self):
        self._running = False
        if self._heartbeat_thread:
            self._heartbeat_thread.join(timeout=2)

    def _heartbeat_loop(self):
        next_ping = time.monotonic()
        while self._running:
            now = time.monotonic()

            # 1) 心跳（带滚动序号，固件据此拒绝重放）
            if now >= next_ping:
                self._send_link(C.PING)
                next_ping = now + self.heartbeat_interval

            # 2) 安全命令重发（EBRK 100ms/2s；GEAR 250ms/1s）
            with self._reliable_lock:
                pending = list(self._reliable.items())
            for cmd, reliable in pending:
                if now >= reliable["deadline"]:
                    with self._reliable_lock:
                        if self._reliable.get(cmd) is reliable:
                            del self._reliable[cmd]
                    if self._last_ack < reliable["start"]:
                        self._emit("ack_timeout", cmd)
                elif now >= reliable["next"]:
                    self._send_link(cmd, reliable["value"])
                    with self._reliable_lock:
                        if self._reliable.get(cmd) is reliable:
                            reliable["next"] = now + reliable["interval"]

            # 3) 小脑离线检测：连续 3 个心跳周期没有任何有效帧。
            #    online 只在收到有效帧时置位，避免启动瞬间误报“重新上线”。
            if now - self._last_rx > self.heartbeat_interval * 3:
                if self.cerebellum_online:
                    self.cerebellum_online = False
                    self._emit("offline")

            time.sleep(0.05)
