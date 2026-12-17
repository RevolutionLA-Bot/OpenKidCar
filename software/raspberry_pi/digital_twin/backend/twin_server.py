#!/usr/bin/env python3
"""干杯一号 · 双端数字孪生后端（大脑 + 小脑真实协同）

一个进程同时提供两个网页服务，共享同一套「大脑 + 小脑」：
  - http://localhost:8000   小车端（仪表盘区 + 控制区）
  - http://localhost:8001   家长端（GPS / 电量 / 对讲 / 视频，手机友好）

双端通过 WebSocket 看同一辆车的真实状态：
  /ws          小车端：发控制命令，收状态快照；收发对讲/视频帧
  /ws_parent   家长端：读状态 / 远程急刹；收发对讲/视频帧

真实信号链路：
  浏览器操作 → WS 命令 → 大脑决策 → 协议 V0.6 → 小脑执行 → 状态快照 → WS 推送双端

按真实硬件分层的模拟：
  - GPS：大脑层模拟（真实架构由树莓派读 4G/GPS 模块），随车速移动
  - 电量：小脑层模拟（真实架构由小脑 ADC 上报电池电压），按负载消耗

运行（在 software/raspberry_pi 目录）：
  .venv/Scripts/python.exe digital_twin/backend/twin_server.py [小车端口] [家长端口]
  浏览器打开 http://localhost:8000（小车端）、http://localhost:8001（家长端）
"""

import asyncio
import base64
import json
import math
import os
import queue
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

import aiohttp
from aiohttp import web

from car_brain.brain import Brain
from car_brain.cerebellum_sim import CerebellumSim, Pipe
from car_brain.login_guard import LoginGuard
from car_brain.real_cerebellum import RealCerebellum
from car_brain.serial_link import SerialLink
from car_brain.protocol import commands as C
FRONTEND = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
)
KID_DIR = os.path.join(FRONTEND, "kid")
PARENT_DIR = os.path.join(FRONTEND, "parent")
# 换档前置：车辆必须静止（|速度| ≤ 0.5 km/h），与固件 GEAR_CHANGE_MAX_SPEED_KPH 一致
GEAR_CHANGE_MAX_SPEED_KPH = 0.5

# ---- 访问鉴权（P0-2 重做：密码门，方向①）----
# 家长端 8001 需输入密码登录，session cookie 鉴权；token 只在服务端，不下发前端。
# 真车部署**强制**配置密码，未配置则拒绝启动（而非放行）。
# 开发模式用显式开关 --dev-allow-no-password 才允许无密码放行。
AUTH_PASSWORD = os.environ.get("OPENKIDCAR_PASSWORD", "").strip()
_DEV_ALLOW_NO_PASSWORD = "--dev-allow-no-password" in sys.argv
_SESSIONS = set()          # 已登录 session（内存，重启失效，够用）
# 登录失败限速：1 分钟窗口内最多 10 次。窗口从第一次失败起算，失败**不刷新**起点，
# 限速期间也不刷新——否则每 30 秒一次错密码就能把计数攒到 10 并锁死正确密码。
_GUARD = LoginGuard()


def _require_password() -> bool:
    """是否必须密码（真车必须）。开发模式显式开关才可免密码。"""
    if AUTH_PASSWORD:
        return True
    if _DEV_ALLOW_NO_PASSWORD:
        return False
    return True   # 默认视为生产：必须配置密码


def check_auth(request) -> bool:
    """校验 session cookie（家长端页面 / WS / API）。"""
    if not _require_password():
        return True
    sid = request.cookies.get("okc_session", "")
    return sid in _SESSIONS


async def login_handler(request):
    """密码登录：POST {password} → 成功设 session cookie。含失败限速。"""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    if not _require_password():
        return web.json_response({"ok": True, "skip": True})
    # 登录爆破防护：同一来源 1 分钟窗口内失败达 10 次则短暂锁；等满一个窗口必解开
    peer = request.transport.get_extra_info("peername")
    ip = peer[0] if peer else "unknown"
    now_ms = int(time.time() * 1000)
    if not _GUARD.allowed(ip, now_ms):
        return web.json_response({"ok": False, "error": "too many attempts"}, status=429)
    if body.get("password") == AUTH_PASSWORD:
        import uuid
        sid = uuid.uuid4().hex
        _SESSIONS.add(sid)
        _GUARD.clear(ip)   # 成功登录清零失败计数
        resp = web.json_response({"ok": True})
        resp.set_cookie("okc_session", sid, httponly=True, samesite="Lax", max_age=3600 * 8)
        return resp
    _GUARD.record_failure(ip, now_ms)
    return web.json_response({"ok": False, "error": "wrong password"}, status=401)


def require_auth_middleware():
    """给需要鉴权的 app 加中间件：未登录访问页面/API 返回 401。"""
    @web.middleware
    async def auth_mw(request, handler):
        # 只放行登录接口本身；/static/ 必须鉴权
        # （否则局域网任意设备可无密码拉走家长端的 index.html / app.js）
        if request.path in ("/login", "/favicon.ico"):
            return await handler(request)
        # 页面类：未登录时返回登录页（不泄露内容）
        if not check_auth(request):
            if request.path == "/":
                # 返回登录页（家长端内置）
                login_html = "<!doctype html><html><body style='background:#070b12;color:#dbe7f3;font-family:sans-serif;display:flex;justify-content:center;align-items:center;height:100vh'><form id='f' style='text-align:center'><h2>干杯一号 · 家长登录</h2><input id='pw' type='password' placeholder='请输入密码' style='padding:10px;margin:10px;border-radius:8px'><br><button type='submit' style='padding:10px 30px;border-radius:8px'>进入</button><div id='err' style='color:#f87171;font-size:12px;margin-top:8px'></div></form><script>f.onsubmit=async e=>{e.preventDefault();let r=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:pw.value})});let d=await r.json();if(d.ok){location.reload()}else{err.textContent='密码错误'}};</script></body></html>"
                return web.Response(text=login_html, content_type="text/html")
            return web.Response(status=401, text="Unauthorized")
        return await handler(request)
    return auth_mw


def _as_int(value, allowed):
    """把外部输入转成整数并校验白名单；非法输入返回 None。"""
    try:
        v = int(value)
    except (TypeError, ValueError):
        return None
    return v if v in allowed else None


class TwinCore:
    """大脑 + 小脑核心：双端共享的同一辆车。"""

    def __init__(self, real_serial: str | None = None):
        if real_serial:
            # ---- 真实硬件模式：大脑直接连 Arduino 串口 ----
            from car_brain.app import SerialPort
            port = SerialPort(real_serial, 115200)
            self.brain = Brain(SerialLink(port))
            self.ceb = RealCerebellum(self.brain)   # 真实小脑适配器
            print(f"[硬件] 真实模式：连接 Arduino {real_serial} @ 115200", flush=True)
        else:
            # ---- 仿真模式（默认）：内存管道连接大脑与小脑 ----
            self.bp, self.cp = Pipe(), Pipe()
            self.bp.peer, self.cp.peer = self.cp, self.bp
            self.ceb = CerebellumSim(self.cp)          # 小脑（虚拟）
            self.brain = Brain(SerialLink(self.bp))    # 大脑（真实决策）
        self.mode = "real" if real_serial else "sim"   # 运行模式：real=真实硬件, sim=仿真

        # 先把事件出口准备好，再启动大脑线程；否则心跳/上线事件可能在
        # outbox 创建之前触发，导致后端启动竞态。
        self.kid_clients = set()       # 小车端 WebSocket
        self.parent_clients = set()    # 家长端 WebSocket
        # 跨线程互斥（#28.2）：pump 在线程池里跑，事件循环（WS 命令）与大脑心跳线程
        # 会并发碰 ceb/brain —— 用一把可重入锁把它们串起来
        self._lock = threading.RLock()
        # 状态泵健康度（#28.1）：pump 抛异常时状态流会停更，/healthz 必须能看出来
        self.last_pump_ok = 0.0   # 0 = 从未成功过：启动后第一次 pump 成功前 /healthz 就是 503
        self.pump_errors = 0
        self.pump_stale = False
        self.outbox = queue.Queue(maxsize=4)   # ("state"|"log", data)，有界：状态帧可丢，积压不可接受
        self.voice = None
        self.voice_on = False

        # 大脑层模拟：GPS（真实架构由 4G/GPS 模块读取）
        self.gps_lat = 39.9087
        self.gps_lng = 116.3975
        self.gps_heading = 0.0
        self.gps_sat = 11
        self.gps_history = []      # 轨迹历史（轨迹回放用，限 500 点）
        self.gps_history_limit = 500

        self.brain.on_event = self._on_brain_event
        self.brain.start()

    def close(self):
        """停止大脑线程并关闭真实串口（仿真模式的 Pipe 无 close，忽略）。"""
        self.brain.stop()
        ser = getattr(self.brain.link, "ser", None)
        close = getattr(ser, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    # ---------- 大脑事件 ----------
    def _on_brain_event(self, event, data):
        msgs = {
            "light": f"大灯 -> {'开' if data else '关'}",
            "mute": f"静音 -> {'开' if data else '关'}",
            "ebrk": "⚠️ 急刹触发！",
        }
        if event in msgs:
            self.log(msgs[event])
        if event == "seat":
            self.log(f"就座 -> {'ON' if data else 'OFF'}")
        if event == "offline":
            self.log("⚠️ 小脑离线，已进入安全停车")
        elif event == "online":
            self.log("小脑已重新上线")
        elif event == "ack_timeout":
            self.log(f"⚠️ 安全命令 {data} 未收到 ACK")
        if event == "status" and isinstance(self.ceb, RealCerebellum):
            # 真实模式：解析 Arduino 上报的 STAT 状态
            old_fault = getattr(self.ceb, "fault", 0)
            self.ceb.on_status(data)
            self.brain.gear = self.ceb.gear   # 档位以小脑为准（家长设置 + 掉电保持）
            if self.ceb.fault != old_fault:
                names = []
                if self.ceb.fault & 1: names.append("低压")
                if self.ceb.fault & 2: names.append("过流")
                if self.ceb.fault & 4: names.append("过温")
                if self.ceb.fault & 8: names.append("传感器故障")
                if self.ceb.fault & 16: names.append("轮速传感器故障")
                self.log("⚠️ 保护: " + ("/".join(names) if names else "恢复正常"))

    # ---------- 小车端命令入口 ----------
    def handle_kid_command(self, msg):
        with self._lock:
            return self._handle_kid_command(msg)

    def _handle_kid_command(self, msg):
        t = msg.get("type")
        if t == "btn":
            name = msg.get("name")
            if isinstance(name, str) and name:
                self.ceb.press_button(name)
        elif t == "throttle":
            try:
                self.ceb.set_throttle(float(msg.get("value")))
            except (TypeError, ValueError):
                return
        elif t == "brake":
            try:
                self.ceb.set_brake(float(msg.get("value")))
            except (TypeError, ValueError):
                return
        elif t == "gear":
            # 档位控制权归家长：小车端只读显示，不接受换档（PRD F-DRV-04 / F-APP-01）
            self.log("⚠️ 小车端不能换档：请在家长端设置")
            return {"type": "error", "text": "档位由家长端设置"}
        elif t == "steer":
            try:
                self.ceb.set_steer(float(msg.get("value")))
            except (TypeError, ValueError):
                return
        elif t == "light":
            self.brain.set_light(bool(msg.get("value")))
        elif t == "mute":
            self.brain.set_mute(bool(msg.get("value")))
        elif t == "strip":
            self.brain.set_strip(1 if msg.get("value") else 0)
        elif t == "horn":
            self.ceb.set_horn(bool(msg.get("value")))
        elif t == "voice":
            self.toggle_voice()

    # ---------- 家长端命令入口 ----------
    def handle_parent_command(self, msg):
        with self._lock:
            return self._handle_parent_command(msg)

    def _handle_parent_command(self, msg):
        t = msg.get("type")
        if t == "remote_ebrk":
            self.brain.remote_ebrake()
            self.log("📱 家长远程急刹！")
        elif t == "release_ebrk":
            # 解除急刹（仅家长端授权）
            self.brain.release_ebrake()
            self.log("📱 家长解除急刹")
        elif t == "gear":
            # 家长远程设置档位（F-DRV-04 / F-APP-01），-1=R倒车
            g = _as_int(msg.get("value"), {-1, 1, 2, 3, 4})
            if g is None:
                return {"type": "error", "text": "档位参数非法"}
            # 换档前置：车辆必须静止（行进中挂 R 会让电调先急刹再反转）
            if abs(self.ceb.speed) > GEAR_CHANGE_MAX_SPEED_KPH:
                self.log("⚠️ 车辆行驶中，拒绝换档")
                return {"type": "error", "text": "车辆行驶中不能换档，请先停车"}
            self.brain.set_gear(g)
            self.log(f"📱 家长设置档位 → {'R' if g == -1 else 'D' + str(g)}")
        elif t == "seat":
            # 家长远程上下电（F-PWR-01/02 模拟）
            on = bool(msg.get("value"))
            try:
                self.ceb.set_seat(on)
            except NotImplementedError as e:
                # 真实模式继电器未接入：显式拒绝，不让 UI 显示"运行"而实际无动作
                self.log(f"⚠️ 远程上下电不可用：{e}")
                return {"type": "error", "text": str(e)}
            self.log(f"📱 家长{'上电' if on else '下电'}")

    # ---------- 语音识别（vosk，可选） ----------
    def toggle_voice(self):
        if self.voice is None:
            try:
                from car_brain.voice import VoiceController

                self.voice = VoiceController()
                self.voice.on_command = self._voice_cmd
                self.voice.on_status = lambda t: self.log(f"[语音] {t}")
                # 保留唤醒词：常开模式下电视/音响里出现「刹车」「开灯」就会直接作用在这辆
                # 载人车上，误触发代价太高。需要常开时可以改这一行，但**前提是先有抗误触发设计**：
                # 指令与唤醒词必须来自同一段音频流（而不是"听到某个词就执行"），
                # 并且对电视/音响的频段或声源有抑制（例如要求近场音量、或做声源分离）。
                # 这两条都没有就打开 always_awake，等于把一个已知的高代价风险重新放回车端。
                self.voice.always_awake = False
                self.voice.start()
                self.voice_on = True
                self.log("[语音] 已开启：先说唤醒词，再说指令")
                print("[语音] 已开启：先说唤醒词，再说指令", flush=True)
            except Exception as e:
                self.log(f"[语音] 启动失败: {e}")
                print(f"[语音] 启动失败: {e}", flush=True)
                self.voice = None
                return
            return

        # 已初始化过：真正停 / 真正起
        if self.voice_on:
            self.voice.stop()          # 置 _stop 并 join 监听线程，麦克风真正释放
            self.voice_on = False
            self.log("[语音] 已暂停（麦克风已停止监听）")
            print("[语音] 已暂停（麦克风已停止监听）", flush=True)
        else:
            self.voice.restart()       # stop() 之后 _stop 仍是 set 状态，不能直接 start()
            self.voice_on = True
            self.log("[语音] 已恢复")
            print("[语音] 已恢复", flush=True)

    def _voice_cmd(self, cmd, params):
        self.log(f"[语音] 识别指令: {cmd} {params}")
        if cmd == "light":
            self.brain.set_light(params == "on")
        elif cmd == "mute":
            self.brain.set_mute(params == "on")
        elif cmd == "ebrk":
            self.brain.remote_ebrake()
        elif cmd == "strip":
            self.brain.set_strip(1 if params == "on" else 0)
        elif cmd == "horn":
            self.ceb.set_horn(True)
        # 语音不提供档位控制：档位由家长端设置（见 issue #9）

    # ---------- 状态 ----------
    def pump(self):
        """处理一帧：大脑收帧 + 小脑 tick，产出状态快照。"""
        with self._lock:
            f = self.brain.link.receive()
            if f:
                self.brain.handle_frame(*f)
            # 真实模式下 Arduino 自己跑循环上报，无需 tick
            if isinstance(self.ceb, CerebellumSim):
                self.ceb.tick()
            state = self._state()
            # 真实模式没有 4G/GPS 模块：不再用仿真轨迹假装实时定位
            if self.mode == "sim":
                self._update_gps(state["speed"])
            self._emit_state(state)

    def _update_gps(self, speed):
        """模拟 GPS：速度越大移动越快，行驶中缓慢右转形成轨迹。倒车（负速度）反向移动。"""
        dt = 0.02
        dist = speed * dt  # 米（负=倒车）
        if abs(speed) > 0.1:
            # 前进右转，倒车反向（heading + 180°）
            turn = self.gps_heading + (180.0 if speed < 0 else 0.0)
            self.gps_heading = (self.gps_heading + 0.9 * (abs(speed) / 25.0)) % 360.0
            move_heading = turn
        else:
            move_heading = self.gps_heading
        m_per_deg = 111320.0
        self.gps_lat += dist * math.cos(math.radians(move_heading)) / m_per_deg
        self.gps_lng += dist * math.sin(math.radians(move_heading)) / (
            m_per_deg * math.cos(math.radians(self.gps_lat))
        )
        # 记录轨迹历史（轨迹回放用，去重：车不动不重复记）
        if not self.gps_history or self.gps_history[-1][0] != round(self.gps_lat, 6) \
           or self.gps_history[-1][1] != round(self.gps_lng, 6):
            self.gps_history.append([round(self.gps_lat, 6), round(self.gps_lng, 6),
                                     round(self.gps_heading, 1), int(time.time() * 1000)])
            if len(self.gps_history) > self.gps_history_limit:
                self.gps_history.pop(0)

    def _battery_pct(self, voltage):
        # 24.6V 满电 -> 100%，22.2V 空电 -> 0%
        pct = (voltage - 22.2) / (24.6 - 22.2) * 100.0
        return max(0.0, min(100.0, pct))

    def _state(self):
        # 单一事实源：适配器快照。真实模式 = STAT 解析结果 + 大脑命令态，
        # 不再直接读适配器字段（历史上两个适配器各缺字段，状态流一启动就崩）。
        snap = self.ceb.snapshot()
        return {
            "mode": self.mode,   # "sim" 仿真 / "real" 真实硬件
            "online": self.brain.cerebellum_online,
            # 状态泵异常（串口断开等）时置真：两端据此知道"这帧是停更标记"（#28.1）
            "stale": self.pump_stale,
            **snap,
            "battery_pct": self._battery_pct(snap["voltage"]),
            "gps": {
                # 真实模式下 4G/GPS 未接入：lat/lng 是写死的初值，simulated=true 让前端显式标注
                "simulated": True,
                "lat": self.gps_lat,
                "lng": self.gps_lng,
                "sat": self.gps_sat,
                "heading": self.gps_heading,
                # 只给长度，不给历史本身：轨迹是低频可回溯数据，不该走 50 Hz 的状态流。
                # 前端拿它判断「有没有新点」，历史由前端按收到的点自行累积（见 parent/app.js）。
                "history_len": len(self.gps_history),
            },
            # 能力边界：真实模式远程上下电未实现（继电器未接入），前端据此置灰按钮
            "seat_supported": self.ceb.seat_supported,
        }

    def _emit_state(self, state):
        # 状态是快照：队列满时丢最旧的帧，永远比积压正确。
        # 原来 outbox 无上限，一个慢客户端就能让队列无界增长、延迟越积越大。
        try:
            self.outbox.put_nowait(("state", state))
        except queue.Full:
            try:
                self.outbox.get_nowait()      # 丢掉最旧的一帧，给新快照让位
            except queue.Empty:
                pass
            try:
                self.outbox.put_nowait(("state", state))
            except queue.Full:
                pass                          # 实在塞不进就放弃这一帧，状态本来就可以丢

    def log(self, text):
        # 日志是低频事件流，队列满说明确实在积压；此时丢日志也不要阻塞事件循环
        try:
            self.outbox.put_nowait(("log", text))
        except queue.Full:
            print(text, flush=True)

    # ---------- 对讲 / 视频转发（双端互转） ----------
    async def _relay(self, target_set, msg):
        for ws in list(target_set):
            try:
                await ws.send_str(json.dumps(msg))
            except Exception:
                target_set.discard(ws)

    async def relay_to_parents(self, msg):
        await self._relay(self.parent_clients, msg)

    async def relay_to_kids(self, msg):
        await self._relay(self.kid_clients, msg)

    async def broadcast_to_kids(self, text: str):
        """把小智桥接的回复/日志推给小车端（text 已是 JSON 字符串）。"""
        for ws in list(self.kid_clients):
            try:
                await ws.send_str(text)
            except Exception:
                self.kid_clients.discard(ws)

    # ---------- 事件循环统一发送 ----------
    @staticmethod
    async def _safe_send(ws, msg):
        try:
            await ws.send_str(msg)
            return True
        except Exception:
            return False

    async def drain(self):
        while not self.outbox.empty():
            try:
                kind, data = self.outbox.get_nowait()
            except queue.Empty:
                return
            msg = json.dumps({"type": kind, "data": data}) if kind == "state" \
                else json.dumps({"type": kind, "text": data})
            targets = list(self.kid_clients) + list(self.parent_clients)
            if not targets:
                continue
            # 并发发送：原来逐客户端串行 await，一个慢客户端会把所有人一起拖住
            results = await asyncio.gather(
                *(self._safe_send(ws, msg) for ws in targets), return_exceptions=True)
            for ws, ok in zip(targets, results):
                if ok is not True:
                    self.kid_clients.discard(ws)
                    self.parent_clients.discard(ws)


# ================= 全局核心（双端共享同一辆车） =================
core = TwinCore()


# ================= 小智桥接客户端（转发给独立 xiaozhi_bridge 进程） =================
class XiaozhiBridgeClient:
    """连接本地 xiaozhi_bridge（8010），把小车端的 xiaozhi 消息转发给它，
    并把小智回复推回小车端。"""

    BRIDGE_URL = "ws://127.0.0.1:8010/xiaozhi"

    def __init__(self):
        self.ws = None
        self._connected = False

    async def connect(self):
        """连桥接，失败自动重连。"""
        while True:
            try:
                async with aiohttp.ClientSession() as sess:
                    async with sess.ws_connect(self.BRIDGE_URL) as ws:
                        self.ws = ws
                        self._connected = True
                        print("[小智] 桥接已连接", flush=True)
                        async for msg in ws:
                            if msg.type == web.WSMsgType.TEXT:
                                # 把桥接的回复/日志推给小车端
                                data = msg.json() if isinstance(msg.json(), dict) else {}
                                await core.broadcast_to_kids(json.dumps(data))
            except Exception as e:
                print(f"[小智] 桥接连接断开: {e}", flush=True)
            self._connected = False
            await asyncio.sleep(3)

    async def send(self, msg: dict):
        if self.ws and not self.ws.closed:
            try:
                await self.ws.send_str(json.dumps(msg))
                return True
            except Exception:
                pass
        print("[小智] 桥接未连接，丢弃消息", flush=True)
        return False


xiaozhi_bridge = XiaozhiBridgeClient()


# ================= WebSocket 处理器 =================
async def _ws_loop(ws, clients, command_handler, relay_to_peer):
    clients.add(ws)
    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except Exception:
                    continue
                t = data.get("type")
                if t == "xiaozhi":
                    # 小智对话：转发给桥接进程（不进大脑/小脑）
                    await xiaozhi_bridge.send(data)
                elif t in ("audio", "video", "call", "hangup"):
                    # 多媒体消息：转发给对端
                    data["from"] = data.get("from", "kid" if clients is core.kid_clients else "parent")
                    if t in ("call", "hangup"):
                        print(f"[媒体] {data['from']} -> {t}", flush=True)
                    await relay_to_peer(data)
                else:
                    reply = command_handler(data)
                    if reply:
                        await ws.send_str(json.dumps(reply))
            elif msg.type == web.WSMsgType.ERROR:
                break
    finally:
        clients.discard(ws)
    return ws


def _origin_allowed(request) -> bool:
    """本机页面发起的 WS/HTTP 才放行；浏览器里任意网页都能连 127.0.0.1（#20.2）。"""
    origin = request.headers.get("Origin", "")
    if not origin:
        return True          # 非浏览器客户端（桥接进程、脚本）不带 Origin
    return origin.startswith(("http://127.0.0.1:", "http://localhost:",
                              "http://[::1]:"))


async def ws_kid_handler(request):
    # 小车端只监听本机，但仍要挡跨站：浏览器里任意网页都能连 ws://127.0.0.1:8000/ws
    if not _origin_allowed(request):
        return web.Response(status=403, text="cross-site forbidden")
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    return await _ws_loop(ws, core.kid_clients, core.handle_kid_command,
                          core.relay_to_parents)


async def ws_parent_handler(request):
    # 家长端鉴权由 require_auth_middleware 拦截（/ws 非白名单路径）
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    return await _ws_loop(ws, core.parent_clients, core.handle_parent_command,
                          core.relay_to_kids)


# ================= 状态泵（只跑一次，服务双端） =================
async def pump_loop():
    """状态泵：任何异常都不能让这个 task 死掉（#28.1，与 #7 同型的结构性缺陷）。

    真机模式下 core.pump() 会同步读串口（pyserial timeout=0.5），直接在事件循环里调用
    会把 HTTP/WS 一起拖住（实测只有约 19Hz）。这里放到线程池里跑，事件循环保持空闲（#28.2）。
    """
    loop = asyncio.get_running_loop()
    next_tick = time.monotonic()
    while True:
        try:
            await loop.run_in_executor(None, core.pump)
            core.last_pump_ok = time.monotonic()
            core.pump_stale = False
        except Exception as e:                      # 串口断开 / 解析失败 / 属性错误……
            core.pump_errors += 1
            core.pump_stale = True
            core.log(f"⚠️ 状态泵异常（{type(e).__name__}: {e}），状态流已停更")
            try:
                core.brain.cerebellum_online = False
                core._emit_state(core._state())     # 让两端看到"停更"而不是静默无帧
            except Exception:
                pass
            await asyncio.sleep(0.2)                 # 退避，别把日志刷爆
        await core.drain()
        # 固定 50Hz 节拍：按"下一拍时刻"而不是"干完再睡 20ms"，否则线程池往返 +
        # drain 的开销会把帧率拖到 30Hz 出头（#28.2）
        next_tick += 0.02
        delay = next_tick - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        else:
            next_tick = time.monotonic()             # 落后太多就重新起拍，别追帧


# ================= HTTP 服务器构造 =================
@web.middleware
async def no_cache(request, handler):
    """强制不缓存，确保浏览器刷新总是加载最新前端代码。"""
    resp = await handler(request)
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ================= 本地控制 API（干杯助手 MCP 工具 → 大脑） =================
# 状态泵超过该秒数没有成功过，/healthz 就不能再说"我很好"（#28.1）
PUMP_STALE_SECONDS = 2.0


async def health_handler(request):
    """本机健康检查：服务是否起来、当前模式、小脑在线状态、状态泵是否新鲜。"""
    age = time.monotonic() - core.last_pump_ok
    stale = age > PUMP_STALE_SECONDS
    return web.json_response({
        "ok": not stale,
        "mode": core.mode,
        "online": core.brain.cerebellum_online,
        "voice": core.voice_on,
        "pump_age_s": round(age, 3),
        "pump_errors": core.pump_errors,
        "stale": stale,
    }, status=503 if stale else 200)


async def control_handler(request):
    """接收干杯助手 MCP 工具的控制命令，调用大脑执行。
    body: {"action": "light"|"strip"|"mute"|"gear"|"horn"|"ebrk", "value": ...}
    小车端 8000 仅监听本机（127.0.0.1），此接口只允许本机干杯助手桥接调用。
    """
    # 仅允许本机来源（防远程直接调用）
    peer = request.transport.get_extra_info("peername")
    host = peer[0] if peer else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        return web.json_response({"ok": False, "error": "forbidden"}, status=403)
    # 跨站防护：浏览器里的任意网页都能用"简单请求"POST 到 127.0.0.1:8000（aiohttp 的
    # request.json() 不校验 Content-Type），所以必须自己挡：
    #   ① 带 Origin 且不是本机页面 → 403；
    #   ② Content-Type 不是 application/json（表单/simple 请求）→ 403。
    origin = request.headers.get("Origin", "")
    if origin and not origin.startswith(("http://127.0.0.1:", "http://localhost:")):
        return web.json_response({"ok": False, "error": "cross-site forbidden"}, status=403)
    ctype = request.headers.get("Content-Type", "")
    if not ctype.startswith("application/json"):
        return web.json_response({"ok": False, "error": "json content-type required"}, status=403)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    action = body.get("action")
    value = body.get("value")
    brain = core.brain
    if action == "light":
        brain.set_light(bool(value))
    elif action == "strip":
        brain.set_strip(1 if value else 0)
    elif action == "mute":
        brain.set_mute(bool(value))
    elif action == "horn":
        brain.set_horn(bool(value))
    elif action == "ebrk":
        brain.remote_ebrake()
    else:
        # 档位（gear）故意不在这里：档位控制权归家长端，AI/语音不能挂档
        return web.json_response({"ok": False, "error": f"unknown action {action}"}, status=400)
    # 日志只写白名单里的动作名与规范化后的值，绝不把外部输入原样拼进日志（防 XSS 面）
    shown = value if isinstance(value, (int, float, bool)) else bool(value)
    core.log(f"🎙 干杯助手控制: {action}={shown}")
    return web.json_response({"ok": True})



def build_kid_app():
    # 小车端默认仅本地（127.0.0.1），不对外暴露；仅干杯助手桥接本机调用
    app = web.Application(middlewares=[no_cache])
    app.router.add_get("/ws", ws_kid_handler)
    app.router.add_get("/healthz", health_handler)
    app.router.add_get("/", lambda r: web.FileResponse(os.path.join(KID_DIR, "index.html")))
    app.router.add_static("/static", KID_DIR)
    # 本地控制 API（供干杯助手 MCP 工具调用大脑）
    app.router.add_post("/api/control", control_handler)
    return app


def build_parent_app():
    # 家长端 8001：密码门鉴权（真车必须设密码），局域网访问需先登录
    app = web.Application(middlewares=[no_cache, require_auth_middleware()])
    app.router.add_post("/login", login_handler)
    app.router.add_get("/ws", ws_parent_handler)
    app.router.add_get("/", lambda r: web.FileResponse(os.path.join(PARENT_DIR, "index.html")))
    app.router.add_static("/static", PARENT_DIR)
    return app


async def main():
    global core
    # 密码门强制（P0-2）：生产模式必须配置 OPENKIDCAR_PASSWORD，否则拒绝启动
    if _require_password() and not AUTH_PASSWORD:
        print("=" * 58)
        print("  ⚠️ 未设置家长端访问密码（OPENKIDCAR_PASSWORD）")
        print("  真车部署必须设置密码，否则拒绝启动（防局域网任意设备遥控载人车）")
        print("  设置方法：OPENKIDCAR_PASSWORD=你的密码 python twin_server.py 8000 8001")
        print("  仅开发测试可加 --dev-allow-no-password 临时放行")
        print("=" * 58)
        sys.exit(1)
    # 参数解析用 argparse：旧实现只去掉 --real-serial 标志本身、没去掉它后面的串口名，
    # 于是 `--real-serial COM3 8000 8001` 会把家长端端口解析成 8000（两端抢同一个端口，#28.3）
    import argparse
    parser = argparse.ArgumentParser(prog="twin_server.py")
    parser.add_argument("kid_port", nargs="?", type=int, default=8000)
    parser.add_argument("parent_port", nargs="?", type=int, default=8001)
    parser.add_argument("--real-serial", dest="real_serial", default=None,
                        help="真实硬件模式：Arduino 串口，如 /dev/ttyACM0 或 COM3")
    parser.add_argument("--dev-allow-no-password", action="store_true",
                        help="仅开发：允许不设密码启动")
    opts = parser.parse_args()
    real_serial = opts.real_serial
    kid_port, parent_port = opts.kid_port, opts.parent_port

    if real_serial:
        # 重新构建 core（真实硬件模式）
        core = TwinCore(real_serial=real_serial)
        print("=" * 50)
        print(f"  🚗 干杯一号 · 真实硬件模式")
        print(f"  小脑: Arduino {real_serial} @ 115200")
        print("=" * 50)

    # 状态泵只启动一次（双端共享核心）
    asyncio.create_task(pump_loop())

    # 小智桥接连接（独立进程 xiaozhi_bridge 已启动于 8010）
    asyncio.create_task(xiaozhi_bridge.connect())

    kid_runner = web.AppRunner(build_kid_app())
    await kid_runner.setup()
    kid_site = web.TCPSite(kid_runner, "127.0.0.1", kid_port)   # 小车端仅本机（P0-2）
    await kid_site.start()

    parent_runner = web.AppRunner(build_parent_app())
    await parent_runner.setup()
    parent_site = web.TCPSite(parent_runner, "0.0.0.0", parent_port)  # 家长端走局域网+密码
    await parent_site.start()

    print("=" * 58)
    print("  🚗 干杯一号 · 双端数字孪生（大脑 + 小脑真实协同）")
    print(f"  小车端: http://localhost:{kid_port}    (仪表盘 + 控制区)")
    print(f"  家长端: http://localhost:{parent_port}  (GPS/电量/对讲/视频)")
    print("  手机访问家长端：用局域网 IP（同一 Wi-Fi），如 http://192.168.x.x:8001")
    print("  按 Ctrl+C 停止")
    print("=" * 58)

    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        core.close()
        await kid_runner.cleanup()
        await parent_runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
