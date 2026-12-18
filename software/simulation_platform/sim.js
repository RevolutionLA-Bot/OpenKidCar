/* ============================================================================
 * 干杯一号 · 仿真内核（纯逻辑，无 DOM）
 * 镜像自仓库真实代码：
 *   firmware/arduino/src/main.cpp        —— 小脑固件主循环 / compute_motor_pwm / handle_command
 *   firmware/arduino/src/hal/protection.h —— 保护判定（确认窗 30ms / 迟滞 / 锁存）
 *   firmware/arduino/src/hal/calibration.h —— ADC 标定（24V 分压 / NTC β 公式 / ACS712）
 *   firmware/arduino/src/hal/wheel_speed.h —— 轮速换算（4 脉冲/圈 · 1.118m · 500ms 窗）
 *   firmware/arduino/lib/protocol/*       —— 帧编解码 + CRC8(0x07)
 *   software/raspberry_pi/car_brain/brain.py —— 大脑状态机 / 心跳 / 可靠重发 / 离线检测
 *   software/raspberry_pi/car_brain/voice.py —— 语音规则（唤醒 3s / 分句否定）
 *   software/raspberry_pi/car_brain/login_guard.py —— 家长端登录限速（10 次/60s）
 * 常量与判定顺序与上述源码一致；物理量（车速/电池/温度）为简化模型。
 * ========================================================================== */
(function (root) {
  'use strict';

  // ---------------- 协议：CRC8 + 帧编解码（镜像 lib/protocol/frame.cpp） ----------------
  function crc8(str) {
    let crc = 0;
    for (let i = 0; i < str.length; i++) {
      crc ^= str.charCodeAt(i) & 0xff;
      for (let j = 0; j < 8; j++) crc = (crc & 0x80) ? (((crc << 1) ^ 0x07) & 0xff) : ((crc << 1) & 0xff);
    }
    return crc;
  }
  function frameEncode(cmd, params) {
    const body = (params !== undefined && params !== null && params !== '') ? (cmd + ':' + params) : cmd;
    const ck = crc8(body).toString(16).toUpperCase().padStart(2, '0');
    return '#' + body + ';CK:' + ck + '\n';
  }
  function frameDecode(line) {
    let s = String(line).replace(/[\r\n]+$/, '');
    if (!s.length || s[0] !== '#') return null;
    const semi = s.indexOf(';');
    if (semi < 0 || s.substr(semi, 4) !== ';CK:') return null;
    if (semi + 4 + 2 !== s.length) return null;
    const body = s.slice(1, semi);
    const expect = parseInt(s.slice(semi + 4), 16);
    if (isNaN(expect) || crc8(body) !== expect) return null;
    const c = body.indexOf(':');
    if (c < 0) return { cmd: body, params: '' };
    return { cmd: body.slice(0, c), params: body.slice(c + 1) };
  }

  // ---------------- 命令常量（commands.h / commands.py） ----------------
  const C = {
    GEAR: 'GEAR', LIGHT: 'LIGHT', STRIP: 'STRIP', TURN: 'TURN', STEER: 'STEER', MUTE: 'MUTE',
    HORN: 'HORN', BRAKE: 'BRAKE', EBRK: 'EBRK', STATUS: 'STATUS', PING: 'PING',
    STAT: 'STAT', BTN: 'BTN', SEAT: 'SEAT', PONG: 'PONG', ACK: 'ACK', READY: 'READY',
    LIGHT_BTN: 'LIGHT_BTN', MUTE_BTN: 'MUTE_BTN', STRIP_BTN: 'STRIP_BTN',
    HORN_BTN: 'HORN_BTN', EBRK_BTN: 'EBRK_BTN', TALK_BTN: 'TALK_BTN',
  };
  const PROTO_VERSION = 'V0.6';

  // ---------------- ADC 标定（镜像 hal/calibration.h，24V 默认值） ----------------
  const CAL = {
    ADC_MAX: 1023, ADC_REF_V: 5.0,
    DIV_TOP: 30.0, DIV_BOT: 4.7,
    NTC_PULLUP: 10.0, NTC_R25: 10.0, NTC_BETA: 3950.0,
    NTC_FAULT_LOW: 20, NTC_FAULT_HIGH: 1000,
    I_ZERO_V: 2.5, I_SENS: 0.066, I_FAULT_LOW: 20, I_FAULT_HIGH: 1000,
    V_FAULT_LOW: 20, V_FAULT_HIGH: 1020,
  };
  function adcPct(adc) { return Math.trunc(adc * 100 / CAL.ADC_MAX); }
  function voltageX10(adc) {
    const v = adc / CAL.ADC_MAX * CAL.ADC_REF_V * (CAL.DIV_TOP + CAL.DIV_BOT) / CAL.DIV_BOT;
    return Math.trunc(v * 10 + 0.5);
  }
  function voltFault(adc) { return adc <= CAL.V_FAULT_LOW || adc >= CAL.V_FAULT_HIGH; }
  function ntcFault(adc) { return adc <= CAL.NTC_FAULT_LOW || adc >= CAL.NTC_FAULT_HIGH; }
  function currentFault(adc) { return adc <= CAL.I_FAULT_LOW || adc >= CAL.I_FAULT_HIGH; }
  function tempC(adc) {
    if (ntcFault(adc)) return 0;
    const r = CAL.NTC_PULLUP * adc / (CAL.ADC_MAX - adc);
    const t = 1.0 / (1.0 / 298.15 + Math.log(r / CAL.NTC_R25) / CAL.NTC_BETA);
    return Math.trunc(t - 273.15 + 0.5);
  }
  function currentX10(adc) {
    if (currentFault(adc)) return 0;
    const v = adc / CAL.ADC_MAX * CAL.ADC_REF_V;
    let a = (v - CAL.I_ZERO_V) / CAL.I_SENS;
    if (a < 0) a = 0;
    return Math.trunc(a * 10 + 0.5);
  }
  // 逆换算（物理量 → ADC，供仿真传感器用）
  function adcFromVolt(v) { return Math.max(0, Math.min(1023, Math.round(v / (CAL.ADC_REF_V * (CAL.DIV_TOP + CAL.DIV_BOT) / CAL.DIV_BOT) * CAL.ADC_MAX))); }
  function adcFromTemp(tc) {
    const t = tc + 273.15;
    const r = CAL.NTC_PULLUP * Math.exp(CAL.NTC_BETA * (1.0 / t - 1.0 / 298.15));
    return Math.max(0, Math.min(1023, Math.round(CAL.ADC_MAX * r / (CAL.NTC_PULLUP + r))));
  }
  function adcFromCurrent(a) { return Math.max(0, Math.min(1023, Math.round((CAL.I_ZERO_V + a * CAL.I_SENS) / CAL.ADC_REF_V * CAL.ADC_MAX))); }

  // ---------------- 轮速换算（镜像 hal/wheel_speed.h） ----------------
  const WHEEL = { TICKS_PER_REV: 4, CIRCUM_M: 1.118, SAMPLE_MS: 500 };   // TICKS_PER_REV=4 为固件占位默认（待实车标定）
  function wheelKph(ticks, dtMs, ticksPerRev) {
    if (!dtMs || !ticks) return 0;
    const tpr = ticksPerRev || WHEEL.TICKS_PER_REV;
    const revPerS = ticks * 1000.0 / dtMs / tpr;
    return revPerS * WHEEL.CIRCUM_M * 3.6;
  }

  // ---------------- 保护判定（镜像 hal/protection.h） ----------------
  const PROT = {
    LOW_VOLTAGE: 1, OVERCURRENT: 2, OVERTEMP: 4, SENSOR_FAULT: 8, WHEEL_FAULT: 16, UPLINK_DROP: 32,
    POWER_CUT_MASK: 1 | 2 | 4 | 8,
    V_CUT: 210, I_CUT: 280, T_CUT: 75, V_REC: 220, I_REC: 250, T_REC: 70, CONFIRM_MS: 30,
  };
  function protNewState() { return { latched: 0, pending: 0, first: [0, 0, 0, 0] }; }
  function protEvaluate(st, now, v10, i10, t, sensorOk) {
    let trip = 0;
    if (st.pending & 1) { if (v10 > 0 && v10 < PROT.V_REC) trip |= 1; } else if (v10 > 0 && v10 < PROT.V_CUT) trip |= 1;
    if (st.pending & 2) { if (i10 >= PROT.I_REC) trip |= 2; } else if (i10 >= PROT.I_CUT) trip |= 2;
    if (st.pending & 4) { if (t >= PROT.T_REC) trip |= 4; } else if (t >= PROT.T_CUT) trip |= 4;
    if (!sensorOk) trip |= 8;
    const bits = [1, 2, 4, 8];
    for (let i = 0; i < 4; i++) {
      const b = bits[i];
      if (trip & b) {
        if (!(st.pending & b)) { st.pending |= b; st.first[i] = now; }
        else if (now - st.first[i] >= PROT.CONFIRM_MS) st.latched |= b;
      } else { st.pending &= ~b; st.first[i] = 0; }
    }
    return st.latched;
  }

  // ---------------- 档位常量（main.cpp） ----------------
  const GEAR_SPEED_MAX = { '-1': 3, '1': 4, '2': 6, '3': 9, '4': 12 };
  const PWM_FULL_SPEED_KPH = 12;
  const BRAKE_PEDAL_DEADZONE_PCT = 5;
  const THROTTLE_ZERO_DEADZONE_PCT = 5;
  const HEARTBEAT_TIMEOUT_MS = 3000;
  const SEAT_ADC_THRESHOLD = 400;
  const SEAT_DEBOUNCE_MS = 300;
  const WHEEL_FAULT_THROTTLE_PCT = 20;
  const WHEEL_FAULT_MS = 1000;
  const STAT_INTERVAL_MS = 100;
  const WATCHDOG_MS = 250;
  const FRAME_TIMEOUT_MS = 200;

  // ---------------- 纯函数（main.cpp） ----------------
  function failsafeActive(linkOk, now, lastCmdMs) {
    return !linkOk || (now - lastCmdMs > HEARTBEAT_TIMEOUT_MS);
  }
  function computeMotorPwm(throttlePct, brakePct, gear, wheelKphV, brakeCmd, ebrk, failsafe) {
    if (failsafe || ebrk || brakeCmd || brakePct > BRAKE_PEDAL_DEADZONE_PCT) return 0;
    if (gear < -1 || gear === 0 || gear > 4) return 0;
    const limit = GEAR_SPEED_MAX[String(gear)] || 0;
    if (limit <= 0) return 0;
    let capped = Math.trunc(throttlePct * limit / PWM_FULL_SPEED_KPH);
    if (capped > 100) capped = 100;
    if (wheelKphV > 0) {
      const margin = (limit - wheelKphV) / limit;
      if (margin <= 0.0) capped = 0;
      else if (margin < 0.5) { capped = Math.trunc(capped * (margin * 2.0)); if (capped < 0) capped = 0; }
    }
    if (gear === -1) capped = -capped;
    return capped;
  }
  function updateAwaitZero(latch, ebrk, failsafe, throttlePct) {
    if (ebrk || failsafe) return true;
    if (latch && throttlePct <= THROTTLE_ZERO_DEADZONE_PCT) return false;
    return latch;
  }
  function drivePwm(faults, throttlePct, brakePct, gear, wheelKphV, brakeCmd, ebrk, failsafe, awaitZero) {
    if (faults) return 0;
    if (awaitZero && throttlePct > THROTTLE_ZERO_DEADZONE_PCT) return 0;
    return computeMotorPwm(throttlePct, brakePct, gear, wheelKphV, brakeCmd, ebrk, failsafe);
  }
  function parseIntStrict(s) {
    if (!s) return null;
    if (!/^[+-]?[0-9]+$/.test(s)) return null;
    const v = parseInt(s, 10);
    if (v < -1000 || v > 1000) return null;
    return v;
  }
  function parseSeqStrict(s) {
    if (!s || !/^[0-9]+$/.test(s)) return null;
    const v = parseInt(s, 10);
    if (v < 0 || v > 65535) return null;
    return v;
  }
  function parseStripParams(p) {
    if (!p) return null;
    const parts = p.split(',');
    if (parts.length !== 1 && parts.length !== 3) return null;
    const mode = parseIntStrict(parts[0]);
    if (mode === null) return null;
    const out = { mode, color: 0xFFFFFF, brightness: 100 };
    if (parts.length === 3) {
      if (!/^[0-9a-fA-F]+$/.test(parts[1])) return null;
      const color = parseInt(parts[1], 16);
      const brightness = parseIntStrict(parts[2]);
      if (brightness === null) return null;
      out.color = color; out.brightness = brightness;
    }
    return out;
  }
  function formatStat(speed, throttle, gear, voltX10, temp, currentX10, brake, faults) {
    const v = Math.floor(voltX10 / 10) + '.' + (voltX10 % 10 + 10) % 10;
    const i = Math.floor(currentX10 / 10) + '.' + (currentX10 % 10 + 10) % 10;
    return [speed, throttle, gear, v, temp, i, brake, faults].join(',');
  }

  // ============================================================================
  // 链路（UART 115200 字节队列，带延迟）
  // ============================================================================
  class Link {
    constructor() {
      this.b2c = []; this.c2b = []; this.now = 0; this.latency = 3;
      this.cutDown = false;       // 链路断开（物理断线：双向都到不了）
      this.muteCerebellum = false; // 小脑不回包（只吞掉 小脑→大脑）
      this.stats = { b2cBytes: 0, c2bBytes: 0 };
    }
    sendB2C(str) {
      for (let i = 0; i < str.length; i++) this.b2c.push({ ch: str[i], at: this.now + this.latency });
      this.stats.b2cBytes += str.length;
    }
    sendC2B(str) {
      for (let i = 0; i < str.length; i++) this.c2b.push({ ch: str[i], at: this.now + this.latency });
      this.stats.c2bBytes += str.length;
    }
    drain(now, onB2C, onC2B) {
      while (this.b2c.length && this.b2c[0].at <= now) {
        const b = this.b2c.shift();
        if (!this.cutDown) onB2C(b.ch);
      }
      while (this.c2b.length && this.c2b[0].at <= now) {
        const b = this.c2b.shift();
        if (!this.cutDown && !this.muteCerebellum) onC2B(b.ch);
      }
    }
  }

  // ============================================================================
  // 被控对象（车 + 电池 + 传感器）—— 简化物理
  // ============================================================================
  class Plant {
    constructor(engine) { this.engine = engine; this.reset(); }
    reset() {
      this.speed = 0;            // km/h，有符号（前进 +）
      this.x = 0; this.y = 0;    // m（世界坐标，x 向右，y 向下为屏幕坐标）
      this.heading = -Math.PI / 2; // 朝向（-90° = 向上）
      this.odometer = 0;         // m
      this.wheelRot = 0;         // 轮子累计转角 rad（画辐条用）
      this.soc = 100;            // %
      this.temp = 30;            // ℃
      this.current = 0.8;        // A
      this.voltage = 25.2;       // V
      this.hallCount = 0;        // 累计霍尔脉冲（整数）
      this.hallAcc = 0;
      this.ticksPerRev = 8;      // 轮速标定：固件默认 4（占位估算）；8 为推荐起步标定值
      this.seatKg = 0;           // 乘员体重（0 = 无人）
      // 故障注入
      this.slopePct = 0;         // 下坡坡度 %（>0 顺坡方向推）
      this.vForce = null; this.iForce = null; this.tForce = null;
      this.ntcOpen = false; this.hallDead = false;
      // ADC 读数（由 step 计算）
      this.adc = { throttle: 0, brake: 0, seat: 80, volt: 665, ntc: 512, current: 512 };
    }
    step(dtMs, cer, driver) {
      const dt = dtMs / 1000.0;
      const pwm = (cer.motor || 0) / 100.0;
      const v = this.speed;
      // ---- 纵向动力学（km/h / s）----
      let a = pwm * 9.5;                                   // 电调驱动（≈0.9 m/s² @ D1 33% 油门）
      a -= (0.15 + 0.045 * Math.abs(v) + 0.010 * v * v) * Math.sign(v);   // 滚阻 + 风阻（含二次项）
      if (cer.ebrk) a -= 22.0 * Math.sign(v);              // 急刹
      else if (cer.brake) a -= 14.0 * Math.sign(v);        // BRAKE 命令
      if (driver.brake > 0) a -= (driver.brake / 100) * 14.0 * Math.sign(v); // 物理刹车
      if (this.slopePct > 0) a += 0.353 * this.slopePct;   // 下坡重力分量
      let nv = v + a * dt;
      if (v !== 0 && Math.sign(nv) !== Math.sign(v) && !(pwm !== 0 && Math.abs(pwm * 7.5) > 1.5)) nv = 0;
      if (Math.abs(nv) < 0.03 && Math.abs(pwm) < 0.02) nv = 0;
      this.speed = nv;
      // ---- 转向 / 位置 ----
      const steerPos = this.engine.driver.steer;  // -1..1（机械转向，直接生效）
      if (Math.abs(v) > 0.05) {
        const yawRate = (v / 3.6) * Math.tan(steerPos * 25 * Math.PI / 180) / 1.0; // rad/s（轴距 1.0m）
        this.heading += yawRate * dt;
        const ds = (v / 3.6) * dt;
        this.x += Math.cos(this.heading) * ds;
        this.y += Math.sin(this.heading) * ds;
        this.odometer += Math.abs(ds);
        this.wheelRot += ds / 0.178;
      }
      // ---- 轮速霍尔脉冲（4 脉冲/圈，1.118m/圈）----
      if (!this.hallDead) {
        this.hallAcc += Math.abs(v / 3.6) / WHEEL.CIRCUM_M * this.ticksPerRev * dt;
        while (this.hallAcc >= 1) { this.hallAcc -= 1; this.hallCount++; }
      }
      // ---- 电池 / 电流 / 温度（物理模型）----
      const idle = 0.8;
      this.current = idle + Math.abs(pwm) * 24.0;
      const ocv = 21.6 + 0.036 * this.soc;
      this.voltage = Math.max(12, ocv - this.current * 0.08);
      this.temp = Math.max(30, this.temp + (0.00045 * this.current * this.current - 0.012 * (this.temp - 30)) * dt);
      this.soc = Math.max(0, this.soc - (this.current * dt / 3600) / 10 * 100);
      // ---- 传感器读数（故障注入只覆盖读数，不污染物理模型）----
      const curS = (this.iForce !== null) ? this.iForce : this.current;
      const voltS = (this.vForce !== null) ? this.vForce : this.voltage;
      const tempS = (this.tForce !== null) ? this.tForce : this.temp;
      this.adc.throttle = Math.max(0, Math.min(1023, Math.round(driver.throttle * 1023 / 100)));
      this.adc.brake = Math.max(0, Math.min(1023, Math.round(driver.brake * 1023 / 100)));
      this.adc.seat = this.seatKg <= 0 ? 80 : (this.seatKg <= 15 ? 700 : 950);
      this.adc.volt = adcFromVolt(voltS);
      this.adc.ntc = this.ntcOpen ? 0 : adcFromTemp(tempS);
      this.adc.current = adcFromCurrent(curS);
    }
  }

  // ============================================================================
  // 小脑（Arduino Mega 2560 固件镜像）
  // ============================================================================
  class Cerebellum {
    constructor(engine) { this.engine = engine; this.eepromGear = 1; this.wdLast = 0; this.reboot(0, true); }
    reboot(now, first) {
      this.gear = this.eepromGear;
      this.light = false; this.mute = 0; this.steer = 90;
      this.stripMode = 0; this.stripColor = 0xFFFFFF; this.stripBright = 100;
      this.brake = false; this.ebrk = false; this.horn = false;
      this.lastCmdMs = 0; this.linkOk = false; this.awaitZero = false;
      this.seat = false; this.seatChangedMs = 0;
      this.prot = protNewState();
      this.wheel = { counting: false, since: 0, fault: false };
      this.txDrops = 0;
      this.seqSeen = false; this.lastSeq = 0;
      this.lineBuf = ''; this.lineStart = 0;
      this.lastStat = now;
      this.wheelWinStart = now; this.wheelWinTicks = 0; this.wheelKph = 0;
      this.btn = { light: false, mute: false, strip: false, horn: false, ebrk: false, talk: false };
      this.ebrkBtnHeld = false;
      this.motor = 0; this.brakeLight = 0; this.faults = 0;
      this.failsafe = false;
      this.haltedUntil = 0;
      this.lastAck = '';
      this.wdLast = now;
      if (!first) {
        this.engine.log('cere', '小脑重启（setup）：档位从 EEPROM 恢复 = ' + this.gear);
        this.send(C.READY, PROTO_VERSION, now);
      }
    }
    // 传感器读取（HAL）
    analog(k) { return this.engine.plant.adc[k]; }
    throttlePct() { return adcPct(this.analog('throttle')); }
    brakePct() { return adcPct(this.analog('brake')); }
    voltageX10() { return voltageX10(this.analog('volt')); }
    tempC() { return tempC(this.analog('ntc')); }
    currentX10() { return currentX10(this.analog('current')); }
    sensorsOk() { return !voltFault(this.analog('volt')) && !ntcFault(this.analog('ntc')) && !currentFault(this.analog('current')); }

    send(cmd, params, now) {
      const frame = frameEncode(cmd, params);
      this.engine.link.sendC2B(frame);
      this.engine.onFrame('up', frame, { cmd, params });
    }
    ackOk(now) { this.lastAck = 'OK'; this.send(C.ACK, 'OK', now); }
    ackErr(reason, now) { this.lastAck = 'ERR:' + reason; this.send(C.ACK, 'ERR:' + reason, now); }

    // ---- 串口帧接收（字节状态机，main.cpp feed_serial_byte_at） ----
    feedByte(c, now) {
      if (this.lineBuf.length === 0) {
        if (c !== '#') return;
        this.lineStart = now;
      } else if (c === '#') {
        this.lineBuf = ''; this.lineStart = now;
      }
      if (this.lineBuf.length >= 128) { this.lineBuf = ''; return; }
      this.lineBuf += c;
      if (c === '\n') {
        const line = this.lineBuf; this.lineBuf = '';
        const fr = frameDecode(line);
        if (fr) this.handleCommand(fr.cmd, fr.params, now);
        else this.engine.onFrame('up', line, null, '帧校验失败/噪声，已丢弃');
      } else if (now - this.lineStart > FRAME_TIMEOUT_MS) {
        this.lineBuf = '';
      }
    }

    linkRefresh(now) { this.lastCmdMs = now; this.linkOk = true; }
    seqAccept(seq, now) {
      if (seq < 0 || seq > 65535) return false;
      const linkWasDown = this.linkOk && (now - this.lastCmdMs > HEARTBEAT_TIMEOUT_MS);
      if (!this.seqSeen || linkWasDown) { this.seqSeen = true; this.lastSeq = seq; return true; }
      const diff = (seq - this.lastSeq) & 0xFFFF;
      if (diff === 0 || diff > 32768) return false;
      this.lastSeq = seq;
      return true;
    }
    engageEbrake() { this.ebrk = true; this.brake = true; this.motor = 0; this.brakeLight = 255; }

    handleCommand(c, p, now) {
      const self = this;
      if (c === C.PING) {
        const seq = parseSeqStrict(p);
        if (seq === null || !this.seqAccept(seq, now)) { this.ackErr('REPLAY', now); return; }
        this.linkRefresh(now);
        this.send(C.PONG, '', now);
        return;
      }
      if (c === C.GEAR) {
        const i = p.lastIndexOf(':');
        const val = i >= 0 ? p.slice(0, i) : null;
        const seq = i >= 0 ? parseSeqStrict(p.slice(i + 1)) : null;
        const v = val !== null ? parseIntStrict(val) : null;
        if (seq === null || v === null || !(v === -1 || (v >= 1 && v <= 4))) { this.ackErr('INVALID_ARG', now); return; }
        if (!this.seqAccept(seq, now)) { this.ackErr('REPLAY', now); return; }
        if (this.wheelKph > 0) { this.ackErr('MOVING', now); return; }
        if (this.wheel.fault) { this.ackErr('WHEEL_FAULT', now); return; }
        this.gear = v; this.eepromGear = v;
        this.linkRefresh(now);
        this.ackOk(now);
        this.engine.log('cere', '档位 → ' + (v === -1 ? 'R' : 'D' + v) + '（EEPROM 掉电保持）');
        return;
      }
      if (c === C.LIGHT) {
        if (p === 'ON') this.light = true; else if (p === 'OFF') this.light = false;
        else { this.ackErr('INVALID_ARG', now); return; }
        this.ackOk(now); return;
      }
      if (c === C.STRIP) {
        const sp = parseStripParams(p);
        if (sp && sp.mode >= 0 && sp.brightness >= 0 && sp.brightness <= 255) {
          this.stripMode = sp.mode; this.stripColor = sp.color; this.stripBright = sp.brightness;
          this.ackOk(now);
        } else this.ackErr('INVALID_ARG', now);
        return;
      }
      if (c === C.TURN) {
        if (p === 'L' || p === 'R' || p === 'OFF') { this.turn = p; this.ackOk(now); }
        else this.ackErr('INVALID_ARG', now);
        return;
      }
      if (c === C.STEER) {
        const a = parseIntStrict(p);
        if (a === null || a < 0 || a > 180) { this.ackErr('INVALID_ARG', now); return; }
        this.steer = a; this.ackOk(now); return;
      }
      if (c === C.MUTE) {
        if (p === 'ON') this.mute = 1; else if (p === 'OFF') this.mute = 0;
        else { this.ackErr('INVALID_ARG', now); return; }
        this.ackOk(now); return;
      }
      if (c === C.HORN) {
        if (p === 'ON') this.horn = true; else if (p === 'OFF') this.horn = false;
        else { this.ackErr('INVALID_ARG', now); return; }
        this.ackOk(now); return;
      }
      if (c === C.BRAKE) {
        if (p === 'ON') { this.brake = true; this.brakeLight = 255; this.ackOk(now); }
        else if (p === 'OFF') { this.brake = false; if (!this.ebrk) this.brakeLight = 0; this.ackOk(now); }
        else this.ackErr('INVALID_ARG', now);
        return;
      }
      if (c === C.EBRK) {
        const i = p.lastIndexOf(':');
        const val = i >= 0 ? p.slice(0, i) : null;
        const seq = i >= 0 ? parseSeqStrict(p.slice(i + 1)) : null;
        if (val === null || seq === null) { this.engageEbrake(); this.ackErr('INVALID_ARG', now); return; }
        if (!this.seqAccept(seq, now)) { this.engageEbrake(); this.ackErr('REPLAY', now); return; }
        this.linkRefresh(now);
        if (val === 'OFF') {
          if (this.ebrkBtnHeld) { this.ackErr('EBRK_BTN_HELD', now); return; }
          this.ebrk = false; this.motor = 0;
          if (!this.brake) this.brakeLight = 0;
          this.ackOk(now);
          this.engine.log('cere', '急刹解除（等油门回零后恢复动力）');
        } else if (val === 'ON') {
          this.engageEbrake(); this.ackOk(now);
          this.engine.log('cere', '急刹 ON');
        } else {
          this.engageEbrake(); this.ackErr('INVALID_ARG', now);
        }
        return;
      }
      if (c === C.STATUS) {
        const seq = parseSeqStrict(p);
        if (seq === null || !this.seqAccept(seq, now)) { this.ackErr('REPLAY', now); return; }
        this.linkRefresh(now);
        this.reportStatus(now);
        return;
      }
      this.ackErr('UNKNOWN', now);
    }

    reportStatus(now) {
      const dir = this.gear === -1 ? -1 : 1;
      const speed = this.wheelKph * dir;
      const params = formatStat(speed, this.throttlePct(), this.gear, this.voltageX10(),
        this.tempC(), this.currentX10(), this.brakePct(), this.faults);
      this.send(C.STAT, params, now);
    }

    pollSeat(now) {
      const raw = this.analog('seat') > SEAT_ADC_THRESHOLD;
      if (raw !== this.seat && now - this.seatChangedMs >= SEAT_DEBOUNCE_MS) {
        this.seat = raw; this.seatChangedMs = now;
        this.send(C.SEAT, raw ? 'ON' : 'OFF', now);
        this.engine.log('cere', '坐姿 ' + (raw ? '就座 ON' : '离座 OFF') + '（A2 稳定 300ms）');
      }
    }
    pollButtons(now) {
      const names = { light: C.LIGHT_BTN, mute: C.MUTE_BTN, strip: C.STRIP_BTN, horn: C.HORN_BTN, ebrk: C.EBRK_BTN, talk: C.TALK_BTN };
      if (!this._btnLast) this._btnLast = {};
      if (!this._btnChange) this._btnChange = {};
      for (const k in names) {
        const cur = !!this.btn[k];
        if (cur !== (this._btnLast[k] || false) && now - (this._btnChange[k] || 0) >= 30) {
          this._btnLast[k] = cur; this._btnChange[k] = now;
          this.send(C.BTN, names[k] + ',' + (cur ? 'PRESS' : 'RELEASE'), now);
        }
      }
    }

    // ---- 主循环（20ms 一拍，main.cpp loop） ----
    loop(now) {
      if (now < this.haltedUntil) return;      // 注入"主循环卡死"
      this.wdLast = now;                        // hal_watchdog_reset()
      this.pollButtons(now);
      this.pollSeat(now);
      this.ebrkBtnHeld = !!this.btn.ebrk;
      if (this.btn.ebrk && !this.ebrk) {
        this.ebrk = true; this.motor = 0; this.brakeLight = 255;
        this.send(C.EBRK, 'ON', now);           // 本地兜底急刹，通知大脑
        this.engine.log('cere', '本地急停按钮按下 → 急刹（不依赖大脑）');
      }
      this.driveMotor(now);
      if (now - this.lastStat >= STAT_INTERVAL_MS) { this.lastStat = now; this.reportStatus(now); }
    }

    // 轮速采样（500ms 窗口）
    sampleWheel(now) {
      if (now - this.wheelWinStart >= WHEEL.SAMPLE_MS) {
        const plant = this.engine.plant;
        const ticks = Math.max(0, plant.hallCount - this.wheelWinTicks);
        const dt = now - this.wheelWinStart;
        this.wheelWinTicks = plant.hallCount;
        this.wheelWinStart = now;
        this.wheelKph = Math.round(wheelKph(ticks, dt, plant.ticksPerRev));
        this.wheelTicksLast = ticks;
      }
    }
    wheelFaultStep(throttle, wheel, driveRequested, now) {
      const w = this.wheel;
      if (wheel > 0) { w.counting = false; w.fault = false; return; }
      if (driveRequested && throttle > WHEEL_FAULT_THROTTLE_PCT && wheel === 0) {
        if (!w.counting) { w.counting = true; w.since = now; }
        else if (now - w.since >= WHEEL_FAULT_MS && !w.fault) {
          w.fault = true;
          this.engine.log('cere', '轮速传感器失效：油门 ' + throttle + '% 连续 1s 零脉冲 → 强制最低档', 'warn');
        }
      } else w.counting = false;
    }
    driveMotor(now) {
      const throttle = this.throttlePct();
      const brake = this.brakePct();
      const failsafe = failsafeActive(this.linkOk, now, this.lastCmdMs);
      this.failsafe = failsafe;
      const wheel = this.wheelKph;
      const prot = protEvaluate(this.prot, now, this.voltageX10(), this.currentX10(), this.tempC(), this.sensorsOk());
      const driveRequested = !(failsafe || this.ebrk || this.brake || brake > BRAKE_PEDAL_DEADZONE_PCT ||
        this.awaitZero || (prot & PROT.POWER_CUT_MASK));
      this.wheelFaultStep(throttle, wheel, driveRequested, now);
      if (this.wheel.fault) this.gear = 1;       // 闭环失效 → 降最低档（不写 EEPROM）
      this.faults = (prot & 0x0F) | (this.wheel.fault ? PROT.WHEEL_FAULT : 0) | (this.txDrops > 0 ? PROT.UPLINK_DROP : 0);
      this.awaitZero = updateAwaitZero(this.awaitZero, this.ebrk, failsafe, throttle);
      const pwm = drivePwm(this.faults & PROT.POWER_CUT_MASK, throttle, brake, this.gear, wheel,
        this.brake, this.ebrk, failsafe, this.awaitZero);
      if (pwm !== this.motor) {
        if (pwm !== 0 && this.motor === 0 && this._wasCutByFault === undefined) { /* noop */ }
      }
      this.motor = pwm;
      // 刹车灯：物理踏板深度优先；缓刹/急刹最亮
      let light = 0;
      if (this.ebrk || this.brake) light = 255;
      else if (brake > BRAKE_PEDAL_DEADZONE_PCT) light = Math.trunc(brake * 255 / 100);
      this.brakeLight = light;
      // 保护锁存日志（只在首次锁存时记）
      if (prot & ~this._protLogged) {
        const names = { 1: '低压 <21.0V', 2: '过流 ≥28A', 4: '过温 ≥75℃', 8: '传感器越界' };
        for (const b of [1, 2, 4, 8]) if ((prot & b) && !(this._protLogged & b)) this.engine.log('cere', '保护锁存：' + names[b] + ' → 断动力', 'err');
        this._protLogged = prot;
      }
      if (!prot) this._protLogged = 0;
    }
    get stepInfo() {
      return {
        throttle: this.throttlePct(), brake: this.brakePct(), gear: this.gear, wheel: this.wheelKph,
        brakeCmd: this.brake, ebrk: this.ebrk, failsafe: this.failsafe,
        awaitZero: this.awaitZero, faults: this.faults, motor: this.motor,
        limit: GEAR_SPEED_MAX[String(this.gear)] || 0,
      };
    }
  }

  // ============================================================================
  // 大脑（树莓派 Brain 镜像）
  // ============================================================================
  class Brain {
    constructor(engine) { this.engine = engine; this.reset(0); }
    reset(now) {
      this.gear = 1; this.light = false; this.strip = false; this.mute = false;
      this.seat = false; this.ebrk = false; this.online = false;
      this.lastRx = now; this.seq = 0; this.reliable = {};
      this.pendingCmd = null; this.lastAckAt = 0;
      this.nextPing = now + 50;
      this.rxBuf = '';
      this.heartbeatInterval = 1000;
      this.status = null;   // 最近 STAT 解析
      this.lastAckParam = '';
    }
    send(cmd, params, now) {
      const frame = frameEncode(cmd, params);
      this.engine.link.sendB2C(frame);
      this.engine.onFrame('down', frame, { cmd, params });
      if (cmd !== C.PING) this.pendingCmd = cmd;
    }
    sendLink(cmd, value, now) {
      this.seq = (this.seq + 1) % 65536;
      const params = value ? (value + ':' + this.seq) : String(this.seq);
      this.send(cmd, params, now);
      return this.seq;
    }
    sendReliable(cmd, value, now, interval, timeout) {
      this.reliable[cmd] = { value, interval, next: now + interval, start: now, deadline: now + timeout };
      this.sendLink(cmd, value, now);
    }
    setGear(g, now) { if (g === -1 || (g >= 1 && g <= 4)) { this.gear = g; this.sendReliable(C.GEAR, String(g), now, 250, 1000); } }
    setLight(on, now) { this.light = !!on; this.send(C.LIGHT, on ? 'ON' : 'OFF', now); }
    setMute(on, now) { this.mute = !!on; this.send(C.MUTE, on ? 'ON' : 'OFF', now); }
    setStrip(mode, color, bright, now) { this.strip = mode > 0; this.send(C.STRIP, mode + ',' + (color >>> 0).toString(16).toUpperCase().padStart(6, '0') + ',' + bright, now); }
    setTurn(dir, now) { this.send(C.TURN, (dir === 'L' || dir === 'R') ? dir : 'OFF', now); }
    setSteer(angle, now) { this.send(C.STEER, String(Math.max(0, Math.min(180, Math.round(angle)))), now); }
    setHorn(on, now) { this.send(C.HORN, on ? 'ON' : 'OFF', now); }
    remoteEbrake(now) { this.ebrk = true; this.sendReliable(C.EBRK, 'ON', now, 100, 2000); }
    releaseEbrake(now) { this.ebrk = false; this.sendReliable(C.EBRK, 'OFF', now, 100, 2000); }

    feedBytes(str, now) {
      this.rxBuf += str;
      let i;
      while ((i = this.rxBuf.indexOf('\n')) >= 0) {
        const line = this.rxBuf.slice(0, i + 1);
        this.rxBuf = this.rxBuf.slice(i + 1);
        const fr = frameDecode(line);
        if (!fr) { this.engine.onFrame('down', line, null, '帧校验失败/噪声，已丢弃'); continue; }
        this.engine.onFrame('down', line, fr);
        this.handleFrame(fr.cmd, fr.params, now);
      }
      if (this.rxBuf.length > 4096) this.rxBuf = '';   // 4KB 缓冲上限
    }
    handleFrame(cmd, params, now) {
      this.lastRx = now;
      if (!this.online) { this.online = true; this.engine.log('brain', '小脑上线（收到有效帧）'); }
      if (cmd === C.READY) {
        this.engine.log('brain', '小脑就绪 READY:' + params + ' → 握手同步 LIGHT/MUTE（不同步档位，档位由小脑 EEPROM 保持）');
        this.send(C.LIGHT, this.light ? 'ON' : 'OFF', now);
        this.send(C.MUTE, this.mute ? 'ON' : 'OFF', now);
      } else if (cmd === C.PONG) {
        // 心跳响应
      } else if (cmd === C.ACK) {
        this.pendingCmd = null; this.lastAckAt = now; this.lastAckParam = params;
        if (params !== 'OK') this.engine.log('brain', '小脑拒绝命令：ACK ' + params, 'warn');
      } else if (cmd === C.BTN) {
        this.handleBtn(params, now);
      } else if (cmd === C.SEAT) {
        this.seat = (params === 'ON');
        this.engine.log('brain', '坐姿状态 → ' + (this.seat ? '就座' : '离座'));
      } else if (cmd === C.EBRK) {
        this.ebrk = true;
        this.engine.log('brain', '小脑上报 EBRK:ON（本地急停触发）', 'warn');
      } else if (cmd === C.STAT) {
        const p = params.split(',');
        if (p.length >= 8) {
          this.status = {
            speed: parseInt(p[0], 10), throttle: parseInt(p[1], 10), gear: parseInt(p[2], 10),
            volt: parseFloat(p[3]), temp: parseInt(p[4], 10), current: parseFloat(p[5]),
            brake: parseInt(p[6], 10), faults: parseInt(p[7], 10), at: now,
          };
        }
      }
    }
    handleBtn(params, now) {
      const [name, action] = params.split(',');
      if (action !== 'PRESS' && action !== 'RELEASE') return;
      const press = action === 'PRESS';
      if (name === C.LIGHT_BTN) { if (!press) return; this.light = !this.light; this.send(C.LIGHT, this.light ? 'ON' : 'OFF', now); }
      else if (name === C.MUTE_BTN) { if (!press) return; this.mute = !this.mute; this.send(C.MUTE, this.mute ? 'ON' : 'OFF', now); }
      else if (name === C.EBRK_BTN) { if (!press) return; this.ebrk = true; this.sendReliable(C.EBRK, 'ON', now, 100, 2000); this.engine.log('brain', '物理急停按钮 → EBRK:ON 可靠重发（100ms×2s）', 'warn'); }
      else if (name === C.STRIP_BTN) { if (!press) return; this.strip = !this.strip; this.send(C.STRIP, (this.strip ? 1 : 0) + ',FFFFFF,100', now); }
      else if (name === C.HORN_BTN) { this.engine.emit('horn', press); }
      else if (name === C.TALK_BTN) { this.engine.emit('talk', press); }
    }
    tick(now) {
      // 1) 心跳（带滚动序号）
      if (now >= this.nextPing) { this.sendLink(C.PING, null, now); this.nextPing = now + this.heartbeatInterval; }
      // 2) 可靠重发（EBRK 100ms/2s；GEAR 250ms/1s）
      for (const cmd of Object.keys(this.reliable)) {
        const r = this.reliable[cmd];
        if (now >= r.deadline) {
          delete this.reliable[cmd];
          if (this.lastAckAt < r.start) { this.engine.log('brain', '可靠重发超时：' + cmd + ' 未收到 ACK', 'warn'); this.engine.emit('ack_timeout', cmd); }
        } else if (now >= r.next) { this.sendLink(cmd, r.value, now); r.next = now + r.interval; }
      }
      // 3) 离线检测：3 个心跳周期无有效帧
      if (now - this.lastRx > this.heartbeatInterval * 3 && this.online) {
        this.online = false;
        this.engine.log('brain', '小脑离线（3 个心跳周期无有效帧）', 'err');
        this.engine.emit('offline');
      }
    }
  }

  // ============================================================================
  // 语音规则（镜像 car_brain/voice.py）
  // ============================================================================
  const VOICE = {
    RULES: [
      [['打开大灯', '开大灯', '打开车灯', '开灯', '亮灯'], ['light', 'on']],
      [['关闭大灯', '关大灯', '关灯', '关闭车灯', '把灯关掉'], ['light', 'off']],
      [['打开灯带', '开灯带', '灯带打开'], ['strip', 'on']],
      [['关闭灯带', '关灯带', '灯带关闭'], ['strip', 'off']],
      [['取消静音', '解除静音', '关闭静音', '恢复声音'], ['mute', 'off']],
      [['静音', '安静'], ['mute', 'on']],
      [['鸣笛', '按喇叭', '响喇叭'], ['horn', 'on']],
      [['停止鸣笛', '不鸣笛', '喇叭关'], ['horn', 'off']],
      [['左转', '左转向', '打左转向'], ['turn', 'L']],
      [['右转', '右转向', '打右转向'], ['turn', 'R']],
      [['关闭转向', '关转向', '转向灯关'], ['turn', 'off']],
      [['刹车', '急刹', '紧急刹车', '停车'], ['ebrk', null]],
    ],
    NEGATIONS: ['不要', '不用', '不能', '甭', '先别', '不要立刻', '别马上'],
    CLAUSE_SPLIT: '，。！？、,.!?',
    BIE_NOT_PREFIX: ['特', '分', '区', '级', '类', '差', '告', '性', '识', '辨', '离', '送'],
    BIE_NOT_NEXT: ['人', '的', '样', '处', '致', '名', '墅', '扭', '针', '着'],
    _hasNegation(seg) {
      for (const neg of this.NEGATIONS) {
        let pos = seg.indexOf(neg);
        while (pos >= 0) {
          if (neg === '不能' && pos > 0 && seg[pos - 1] === '能') { pos = seg.indexOf(neg, pos + 1); continue; }
          return true;
        }
      }
      let pos = seg.indexOf('别');
      while (pos >= 0) {
        const prev = pos > 0 ? seg[pos - 1] : '';
        const next = pos + 1 < seg.length ? seg[pos + 1] : '';
        if (!this.BIE_NOT_PREFIX.includes(prev) && !this.BIE_NOT_NEXT.includes(next)) return true;
        pos = seg.indexOf('别', pos + 1);
      }
      return false;
    },
    _negated(text, idx) {
      let start = idx;
      while (start > 0 && !this.CLAUSE_SPLIT.includes(text[start - 1])) start--;
      return this._hasNegation(text.slice(start, idx));
    },
    match(text) {
      const rules = [];
      for (const [kws, cmd] of this.RULES) for (const kw of kws) rules.push({ kw, cmd });
      rules.sort((a, b) => b.kw.length - a.kw.length);
      for (const r of rules) {
        let start = 0;
        while (true) {
          const idx = text.indexOf(r.kw, start);
          if (idx < 0) break;
          if (!this._negated(text, idx)) return { cmd: r.cmd[0], param: r.cmd[1], kw: r.kw };
          start = idx + 1;
        }
      }
      return null;
    },
  };

  // ============================================================================
  // 家长端登录限速（镜像 car_brain/login_guard.py）
  // ============================================================================
  class LoginGuard {
    constructor(limit = 10, windowMs = 60000) { this.limit = limit; this.windowMs = windowMs; this.fails = {}; }
    _record(ip, now) {
      let rec = this.fails[ip];
      if (rec && now - rec.first > this.windowMs) rec = null;
      if (!rec) { rec = { count: 0, first: now }; this.fails[ip] = rec; }
      return rec;
    }
    purge(now) { for (const k of Object.keys(this.fails)) if (now - this.fails[k].first > this.windowMs) delete this.fails[k]; }
    allowed(ip, now) { this.purge(now); return this._record(ip, now).count < this.limit; }
    recordFailure(ip, now) { this._record(ip, now).count++; }
    clear(ip) { delete this.fails[ip]; }
    count(ip, now) { return this._record(ip, now).count; }
  }

  // ============================================================================
  // 引擎：把 大脑 + 小脑 + 链路 + 车 串起来
  // ============================================================================
  class Engine {
    constructor() {
      this.now = 0;
      this.link = new Link();
      this.plant = new Plant(this);
      this.cerebellum = new Cerebellum(this);
      this.brain = new Brain(this);
      this.driver = { throttle: 0, brake: 0, steer: 0 };
      this.frames = [];      // 协议监视器
      this.events = [];      // 事件日志
      this.listeners = [];
      this.frameSeq = 0;
      this.eventSeq = 0;
      this.lastTick = 0;
      this.reset();
    }
    reset() {
      this.now = 0;
      this.link = new Link();
      this.plant = new Plant(this);
      this.cerebellum = new Cerebellum(this);
      this.brain = new Brain(this);
      this.driver = { throttle: 0, brake: 0, steer: 0 };
      this.frames = []; this.events = [];
      this.cerebellum.reboot(0, true);
      this.log('sys', '仿真启动：上电 → 小脑 READY:V0.6，等待大脑心跳');
    }
    on(fn) { this.listeners.push(fn); }
    emit(type, data) { for (const fn of this.listeners) fn(type, data); }
    log(src, text, level) {
      const ev = { id: ++this.eventSeq, t: this.now, src, text, level: level || 'info' };
      this.events.push(ev);
      if (this.events.length > 400) this.events.shift();
      this.emit('event', ev);
    }
    onFrame(dir, raw, fr, note) {
      const f = {
        id: ++this.frameSeq, t: this.now, dir, raw: raw.replace(/\n$/, ''), cmd: fr ? fr.cmd : '?',
        params: fr ? fr.params : '', note: note || '',
      };
      this.frames.push(f);
      if (this.frames.length > 600) this.frames.shift();
      this.emit('frame', f);
    }
    // 大脑→小脑 字节
    onB2CBytes(ch) { this.cerebellum.feedByte(ch, this.now); }
    onC2BBytes(ch) { this.brain.feedBytes(ch, this.now); }
    step(dtMs) {
      this.now += dtMs;
      this.link.now = this.now;
      this.link.drain(this.now, (ch) => this.onB2CBytes(ch), (ch) => this.onC2BBytes(ch));
      // 小脑主循环 20ms 一拍（仿真步长就是 20ms）
      this.cerebellum.sampleWheel(this.now);
      this.cerebellum.loop(this.now);
      // 看门狗：250ms 未喂 → 复位 MCU
      if (this.now - this.cerebellum.wdLast > WATCHDOG_MS) {
        this.log('cere', '硬件看门狗超时（250ms 未喂）→ MCU 复位', 'err');
        this.cerebellum.reboot(this.now);
      }
      this.brain.tick(this.now);
      this.plant.step(dtMs, this.cerebellum, this.driver);
    }
    // ---- 故障注入 ----
    sendRawFromBrain(body) {
      // 手动发帧：body 形如 "LIGHT:ON"（自动补 CRC）或完整帧 "#LIGHT:ON;CK:B7"
      let frame;
      const nl = String.fromCharCode(10);
      if (body.charAt(0) === '#') frame = body.endsWith(nl) ? body : body + nl;
      else { const i = body.indexOf(':'); frame = frameEncode(i < 0 ? body : body.slice(0, i), i < 0 ? '' : body.slice(i + 1)); }
      const fr = frameDecode(frame);
      this.link.sendB2C(frame);
      this.onFrame('down', frame, fr || null, fr ? '手动发帧' : '手动发帧：CRC 不匹配，将被小脑丢弃');
      this.log('sys', '手动发帧：' + frame.trim(), fr ? 'info' : 'warn');
      return frame;
    }
    injectBadFrame() {
      const good = frameEncode(C.LIGHT, 'ON');
      const bad = good.replace(/CK:../, 'CK:00');
      this.link.sendB2C(bad);
      this.onFrame('down', bad, null, '注入：CRC 错误帧 → 小脑应丢弃（无 ACK）');
      this.log('sys', '注入坏帧：' + bad.trim() + '（CRC 错）', 'warn');
    }
    injectReplay() {
      const stale = Math.max(1, this.brain.seq - 50);
      const f = frameEncode(C.PING, String(stale));
      this.link.sendB2C(f);
      this.onFrame('down', f, { cmd: C.PING, params: String(stale) }, '注入：重放旧序号 PING → 预期 ACK:ERR:REPLAY，不喂狗');
      this.log('sys', '注入重放攻击：PING:' + stale + '（旧序号）', 'warn');
    }
    injectStaleEbrk() {
      const stale = Math.max(1, this.brain.seq - 40);
      const f = frameEncode(C.EBRK, 'OFF:' + stale);
      this.link.sendB2C(f);
      this.onFrame('down', f, { cmd: C.EBRK, params: 'OFF:' + stale }, '注入：重放 EBRK:OFF → 安全方向：仍然急刹 + ERR:REPLAY');
      this.log('sys', '注入重放 EBRK:OFF:' + stale + '（旧序号）→ 按安全方向处理', 'warn');
    }
    haltMcu(ms) { this.cerebellum.haltedUntil = this.now + ms; this.log('sys', '注入：MCU 主循环卡死 ' + ms + 'ms → 看门狗将在 250ms 复位', 'err'); }
    powerCycleCerebellum() {
      this.log('sys', '手动断电重启小脑（清除锁存故障 / 重读 EEPROM 档位）');
      this.cerebellum._protLogged = 0;
      this.cerebellum.reboot(this.now);
    }
  }

  root.GB = {
    crc8, frameEncode, frameDecode, C, PROTO_VERSION,
    CAL, adcPct, voltageX10, voltFault, ntcFault, currentFault, tempC, currentX10,
    adcFromVolt, adcFromTemp, adcFromCurrent,
    WHEEL, wheelKph, PROT, protNewState, protEvaluate,
    GEAR_SPEED_MAX, PWM_FULL_SPEED_KPH, BRAKE_PEDAL_DEADZONE_PCT, THROTTLE_ZERO_DEADZONE_PCT,
    HEARTBEAT_TIMEOUT_MS, SEAT_ADC_THRESHOLD, SEAT_DEBOUNCE_MS, WHEEL_FAULT_THROTTLE_PCT,
    WHEEL_FAULT_MS, STAT_INTERVAL_MS, WATCHDOG_MS,
    failsafeActive, computeMotorPwm, updateAwaitZero, drivePwm,
    parseIntStrict, parseSeqStrict, parseStripParams, formatStat,
    VOICE, LoginGuard, Engine, Link, Plant, Cerebellum, Brain,
  };
})(typeof window !== 'undefined' ? window : globalThis);
