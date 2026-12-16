"""真实小脑适配器：命令发给 Arduino，状态来自大脑收到的 STAT 帧。

接口对齐 CerebellumSim（press_button / set_* / snapshot），让上层代码不变。
真实模式下油门/刹车是孩子踩物理踏板 → Arduino 直读 A0/A1 → 本地驱动电机，
不经过大脑（协议里没有 THROTTLE/STEER 命令）；网页的油门/刹车只是展示。

⚠️ 真实车辆：远程上下电需要继电器/电源管理，尚未接入——set_seat() 直接抛
NotImplementedError，由调用方回 501/错误提示，绝不静默成功。
"""

from .cerebellum_sim import STATE_FIELDS
from .protocol import commands as C
from .status import parse_stat


class RealCerebellum:
    seat_supported = False   # 真实模式上下电未实现（继电器未接入）

    def __init__(self, brain):
        self.brain = brain
        # ---- 遥测：由 on_status() 从 STAT 帧解析 ----
        self.speed = 0.0
        self.throttle = 0
        self.brake = 0
        self.gear = 1
        self.voltage = 0.0
        self.temp = 0
        self.current = 0.0
        self.fault = 0      # 保护故障位：1=低压 2=过流 4=过温
        # ---- 命令态：snapshot() 以大脑为准（light/mute/strip/ebrk/seat）----
        self.light = False
        self.strip = False
        self.strip_mode = 0
        self.strip_color = 0xFFFFFF
        self.mute = False
        self.turn = " "
        self.horn = False
        self.ebrk = False
        self.seat = False
        # ---- 协议未上报的量：保持 0，前端按"未知"处理 ----
        self.motor = 0
        self.brake_light = 0
        self.steer = 0.0

    # ---------- 状态快照（单一事实源） ----------
    def snapshot(self) -> dict:
        """遥测取 STAT 解析结果，命令态取大脑；后端只认这个字典。

        键集合固定为 STATE_FIELDS：缺字段会当场 KeyError，而不是悄悄少一个值。
        """
        b = self.brain
        sources = dict(vars(self))
        # 命令态以大脑为准（大脑是决策方，STAT 不回传这些量）
        sources.update(light=b.light, strip=b.strip, mute=b.mute,
                       ebrk=b.ebrk, seat=b.seat)
        return {f: sources[f] for f in STATE_FIELDS}

    # ---------- 命令（发给 Arduino，决策类） ----------
    def press_button(self, name):
        # 真实模式下按钮是物理输入，BTN 是上行命令，不能下发给 Arduino。
        # 小车端 UI 的急刹按钮走大脑远程急刹；其余按钮仅供仿真界面使用。
        if name == C.EBRK_BTN:
            self.brain.remote_ebrake()
        # 其余按钮在真实模式下由物理按钮直接产生事件，UI 仅作展示

    def set_throttle(self, v):
        # 真实模式：油门来自物理踏板，不发送（只记录网页值供展示）
        self.throttle = max(0, min(100, int(v)))

    def set_brake(self, v):
        # 真实模式：刹车来自物理踏板，不发送
        self.brake = max(0, min(100, int(v)))

    def set_steer(self, v):
        # 方向盘归一化 -1..1 → 舵机角度 0-180（90=直行）
        # 左打满(v=-1)→左转(小角度)，右打满(v=1)→右转(大角度)
        self.steer = max(-1.0, min(1.0, float(v)))
        angle = 90 + round(self.steer * 90)
        self.brain.set_steer(angle)

    def set_horn(self, on):
        self.horn = bool(on)
        self.brain.set_horn(on)

    def set_seat(self, on):
        """上下电：真实模式未实现（继电器未接入），显式拒绝而不是假装成功。"""
        raise NotImplementedError("真实模式远程上下电未实现：继电器/电源管理尚未接入")

    def tick(self):
        """真实模式下无需 tick（Arduino 自己跑循环上报状态）。"""
        pass

    # ---------- 状态解析（从大脑收到的 STAT 帧） ----------
    def on_status(self, params):
        """解析 STAT:速度,油门,档位,电压,温度,电流[,刹车[,故障位]]"""
        values = parse_stat(params)
        if values is None:
            return
        self.speed = values["speed"]
        self.throttle = values["throttle"]
        self.gear = values["gear"]
        self.voltage = values["voltage"]
        self.temp = values["temp"]
        self.current = values["current"]
        self.brake = values["brake"]
        self.fault = values["fault"]
