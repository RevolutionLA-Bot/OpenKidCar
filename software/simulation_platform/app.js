/* 干杯一号 · 仿真平台 UI 层（渲染 + 交互） */
(function () {
  'use strict';
  const G = window.GB;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const fmtT = (ms) => (ms / 1000).toFixed(2);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  const engine = new G.Engine();
  window.__sim = engine;   // 调试/自动化用

  // ============================ 状态 ============================
  const ui = {
    keys: { w: false, s: false, a: false, d: false },
    hold: { throttle: false, brake: false, horn: false, ebrk: false },
    steerTarget: 0, steerPos: 0,
    autoTurn: 'OFF',
    protoPaused: false, protoFilter: 'all',
    loggedIn: false,
    guard: new G.LoginGuard(10, 60000),
    voiceAwake: false, voiceAwakeUntil: 0,
    phPowerOn: false,
    talkOn: false,
    sound: false,
    trail: [], trailAt: 0,
    protoCount: { down: 0, up: 0, bad: 0 },
    lastFrameAt: 0,
  };

  // ============================ 音频（合成引擎声/喇叭） ============================
  const sfx = {
    ctx: null, engOsc: null, engGain: null, engFilter: null, hornOsc: null, hornGain: null,
    ensure() {
      if (this.ctx) return;
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      this.ctx = new AC();
      this.engOsc = this.ctx.createOscillator(); this.engOsc.type = 'sawtooth';
      this.engFilter = this.ctx.createBiquadFilter(); this.engFilter.type = 'lowpass'; this.engFilter.frequency.value = 320;
      this.engGain = this.ctx.createGain(); this.engGain.gain.value = 0;
      this.engOsc.connect(this.engFilter); this.engFilter.connect(this.engGain); this.engGain.connect(this.ctx.destination);
      this.engOsc.start();
      this.hornOsc = this.ctx.createOscillator(); this.hornOsc.type = 'square'; this.hornOsc.frequency.value = 470;
      this.hornGain = this.ctx.createGain(); this.hornGain.gain.value = 0;
      this.hornOsc.connect(this.hornGain); this.hornGain.connect(this.ctx.destination);
      this.hornOsc.start();
    },
    update(s) {
      if (!this.ctx || !ui.sound) return;
      const t = this.ctx.currentTime;
      const mute = s.mute || s.ebrk && false;
      const f = 44 + Math.abs(s.speed) * 13 + s.throttle * 0.35;
      this.engOsc.frequency.setTargetAtTime(f, t, 0.05);
      this.engFilter.frequency.setTargetAtTime(260 + s.throttle * 9 + Math.abs(s.speed) * 30, t, 0.05);
      const g = s.mute ? 0 : (0.012 + (s.throttle / 100) * 0.05 + Math.min(0.03, Math.abs(s.speed) * 0.004));
      this.engGain.gain.setTargetAtTime(g, t, 0.06);
      this.hornGain.gain.setTargetAtTime((s.horn && !s.mute) ? 0.06 : 0, t, 0.02);
    },
  };
  $('#btnSound').addEventListener('click', () => {
    ui.sound = !ui.sound;
    if (ui.sound) sfx.ensure();
    $('#btnSound').textContent = ui.sound ? '🔊 声音开' : '🔇 声音关';
    if (ui.sound && sfx.ctx && sfx.ctx.state === 'suspended') sfx.ctx.resume();
  });

  // ============================ 事件订阅 ============================
  engine.on((type, data) => {
    if (type === 'frame') onFrame(data);
    else if (type === 'event') onEvent(data);
    else if (type === 'horn') { /* 鸣笛由 BTN 驱动 */ }
    else if (type === 'talk') { ui.talkOn = !!data; $('#phTalkState').textContent = ui.talkOn ? '对讲中…（小车端 TALK_BTN）' : '对讲空闲'; $('#phTalkState').classList.toggle('on', ui.talkOn); }
    else if (type === 'offline') { phLog('⚠ 小脑离线（3 个心跳周期无有效帧）'); }
    else if (type === 'ack_timeout') { phLog('⚠ 可靠重发超时：' + data); }
  });

  // ============================ 协议监视器 ============================
  const protoList = $('#protoList');
  function frameTag(f) {
    const c = f.cmd, p = f.params;
    if (!f.cmd || f.cmd === '?') return '';
    if (c === 'STAT') {
      const a = p.split(',');
      if (a.length >= 8) return '速度' + a[0] + ' 油门' + a[1] + '% 档' + a[2] + ' ' + a[3] + 'V ' + a[4] + '℃ ' + a[5] + 'A 刹车' + a[6] + '% 故障0x' + Number(a[7]).toString(16).toUpperCase().padStart(2, '0');
    }
    if (c === 'PING') return '心跳 seq=' + p;
    if (c === 'PONG') return '心跳应答';
    if (c === 'ACK') return p === 'OK' ? 'OK' : '拒绝 ' + p;
    if (c === 'READY') return '上电就绪 协议 ' + p;
    if (c === 'GEAR') return '档位 ' + p.split(':')[0] + ' seq=' + p.split(':')[1];
    if (c === 'EBRK') return '急刹 ' + p;
    if (c === 'STATUS') return '请求状态 seq=' + p;
    if (c === 'SEAT') return '坐姿 ' + p;
    if (c === 'BTN') return '按钮 ' + p;
    if (c === 'LIGHT') return '大灯 ' + p;
    if (c === 'STRIP') return '灯带 ' + p;
    if (c === 'TURN') return '转向灯 ' + p;
    if (c === 'STEER') return '转向 ' + p + '°';
    if (c === 'MUTE') return '静音 ' + p;
    if (c === 'HORN') return '喇叭 ' + p;
    if (c === 'BRAKE') return '缓刹 ' + p;
    return '';
  }
  function onFrame(f) {
    if (f.dir === 'down') ui.protoCount.down++; else ui.protoCount.up++;
    if (f.note) ui.protoCount.bad++;
    if (ui.protoPaused) return;
    if (ui.protoFilter !== 'all' && f.dir !== ui.protoFilter) return;
    appendProtoRow(f);
  }
  function appendProtoRow(f) {
    const nearBottom = protoList.scrollHeight - protoList.scrollTop - protoList.clientHeight < 40;
    const row = document.createElement('div');
    row.className = 'proto-row ' + f.dir;
    const arrow = f.dir === 'down' ? '→ 脑→小' : '← 小→脑';
    const bad = !f.cmd || f.cmd === '?';
    row.innerHTML = '<span class="t">' + fmtT(f.t) + '</span><span class="dir">' + arrow + '</span>' +
      '<span class="raw' + (bad ? ' err' : '') + '"></span><span class="tag"></span>' +
      (f.note ? '<span class="note"></span>' : '');
    row.querySelector('.raw').textContent = f.raw;
    row.querySelector('.tag').textContent = bad ? '' : frameTag(f);
    if (f.note) row.querySelector('.note').textContent = '· ' + f.note;
    protoList.appendChild(row);
    while (protoList.children.length > 260) protoList.removeChild(protoList.firstChild);
    if (nearBottom) protoList.scrollTop = protoList.scrollHeight;
  }
  $$('.pf-btn').forEach((b) => b.addEventListener('click', () => {
    ui.protoFilter = b.dataset.f;
    $$('.pf-btn').forEach((x) => x.classList.toggle('active', x === b));
  }));
  $('#btnProtoPause').addEventListener('click', (e) => {
    ui.protoPaused = !ui.protoPaused;
    e.target.textContent = ui.protoPaused ? '▶ 继续' : '⏸ 暂停';
  });
  $('#btnProtoClear').addEventListener('click', () => { protoList.innerHTML = ''; });

  // ============================ 事件日志 ============================
  const eventList = $('#eventList');
  function onEvent(ev) {
    const nearBottom = eventList.scrollHeight - eventList.scrollTop - eventList.clientHeight < 40;
    const row = document.createElement('div');
    row.className = 'log-row ' + (ev.level || 'info');
    row.innerHTML = '<span class="t">' + fmtT(ev.t) + '</span><span class="src ' + ev.src + '">' +
      ({ brain: '大脑', cere: '小脑', sys: '系统' }[ev.src] || ev.src) + '</span><span class="txt"></span>';
    row.querySelector('.txt').textContent = ev.text;
    eventList.appendChild(row);
    while (eventList.children.length > 220) eventList.removeChild(eventList.firstChild);
    if (nearBottom) eventList.scrollTop = eventList.scrollHeight;
    // 手机小日志
    if (ev.src !== 'sys' || ev.level !== 'info') phLog(ev.text);
  }
  const phLogEl = $('#phLog');
  function phLog(text) {
    const d = document.createElement('div');
    d.textContent = '[' + fmtT(engine.now) + '] ' + text;
    phLogEl.appendChild(d);
    while (phLogEl.children.length > 40) phLogEl.removeChild(phLogEl.firstChild);
    phLogEl.scrollTop = phLogEl.scrollHeight;
  }

  // ============================ 驾驶控制 ============================
  const gearLabel = (g) => (g === -1 ? 'R' : 'D' + g);
  $$('#gearRow .gear-btn').forEach((b) => b.addEventListener('click', () => {
    engine.brain.setGear(parseInt(b.dataset.gear, 10), engine.now);
  }));
  $$('.ph-gear').forEach((b) => b.addEventListener('click', () => {
    engine.brain.setGear(parseInt(b.dataset.gear, 10), engine.now);
  }));

  // 踏板（按住）+ 键盘
  function bindHold(el, key) {
    const down = (e) => { e.preventDefault(); ui.hold[key] = true; el.classList.add('pressed'); };
    const up = () => { ui.hold[key] = false; el.classList.remove('pressed'); };
    el.addEventListener('pointerdown', down);
    el.addEventListener('pointerup', up);
    el.addEventListener('pointerleave', up);
    el.addEventListener('pointercancel', up);
  }
  bindHold($('#pedalThrottle'), 'throttle');
  bindHold($('#pedalBrake'), 'brake');
  bindHold($('#btnHorn'), 'horn');
  // 物理急停按钮 D22（按住 → 小脑按钮轮询 → BTN:EBRK_BTN → 大脑 + 本地急刹）
  const btnEbrk = $('#btnEbrk');
  btnEbrk.addEventListener('pointerdown', (e) => { e.preventDefault(); engine.cerebellum.btn.ebrk = true; btnEbrk.classList.add('on'); });
  const ebrkUp = () => { engine.cerebellum.btn.ebrk = false; btnEbrk.classList.remove('on'); };
  btnEbrk.addEventListener('pointerup', ebrkUp);
  btnEbrk.addEventListener('pointerleave', ebrkUp);
  btnEbrk.addEventListener('pointercancel', ebrkUp);

  // 转向
  const steerRange = $('#steerRange');
  steerRange.addEventListener('input', () => { ui.steerTarget = parseInt(steerRange.value, 10) / 100; });
  $('#btnSteerCenter').addEventListener('click', () => { ui.steerTarget = 0; steerRange.value = 0; });

  // 开关按钮
  $('#btnLight').addEventListener('click', () => engine.brain.setLight(!engine.brain.light, engine.now));
  $('#btnStrip').addEventListener('click', () => {
    const b = engine.brain;
    if (b.strip) b.setStrip(0, 0xFFFFFF, 100, engine.now);
    else b.setStrip(1, 0xFF3020, 100, engine.now);
  });
  $('#btnMute').addEventListener('click', () => engine.brain.setMute(!engine.brain.mute, engine.now));

  // 坐垫
  $$('.seat-btn').forEach((b) => b.addEventListener('click', () => {
    engine.plant.seatKg = parseInt(b.dataset.kg, 10);
    $$('.seat-btn').forEach((x) => x.classList.toggle('active', x === b));
    const w = $('#seatWarn');
    if (engine.plant.seatKg > 15) { w.classList.add('over'); w.textContent = '⚠ 超载：SSF(30kg)=1.00 < 1.1 → 禁止载人（仅演示保护/稳定性提示）'; }
    else { w.classList.remove('over'); w.textContent = 'SSF(15kg)=1.23 ✓ · 禁载 >15kg（SSF 30kg=1.00 < 1.1）'; }
  }));

  // 键盘
  window.addEventListener('keydown', (e) => {
    if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return;
    const k = e.key.toLowerCase();
    if (k === 'w' || e.key === 'ArrowUp') { ui.keys.w = true; e.preventDefault(); }
    else if (k === 's' || e.key === 'ArrowDown') { ui.keys.s = true; e.preventDefault(); }
    else if (k === 'a' || e.key === 'ArrowLeft') { ui.keys.a = true; e.preventDefault(); }
    else if (k === 'd' || e.key === 'ArrowRight') { ui.keys.d = true; e.preventDefault(); }
    else if (e.key === ' ') { e.preventDefault(); if (!e.repeat) { if (engine.brain.ebrk) engine.brain.releaseEbrake(engine.now); else engine.brain.remoteEbrake(engine.now); } }
    else if (k === 'l') { engine.brain.setLight(!engine.brain.light, engine.now); }
    else if (k === 'm') { engine.brain.setMute(!engine.brain.mute, engine.now); }
  });
  window.addEventListener('keyup', (e) => {
    const k = e.key.toLowerCase();
    if (k === 'w' || e.key === 'ArrowUp') ui.keys.w = false;
    else if (k === 's' || e.key === 'ArrowDown') ui.keys.s = false;
    else if (k === 'a' || e.key === 'ArrowLeft') ui.keys.a = false;
    else if (k === 'd' || e.key === 'ArrowRight') ui.keys.d = false;
  });

  // ============================ 语音 ============================
  const voiceInput = $('#voiceInput');
  const voiceTrace = $('#voiceTrace');
  function voiceLine(cls, html) {
    const d = document.createElement('div');
    d.className = 'step ' + cls;
    d.innerHTML = html;
    voiceTrace.appendChild(d);
    while (voiceTrace.children.length > 9) voiceTrace.removeChild(voiceTrace.firstChild);
    voiceTrace.scrollTop = voiceTrace.scrollHeight;
  }
  function voiceUtter(raw) {
    const text = raw.replace(/[ 　]/g, '');
    voiceTrace.innerHTML = '';
    if (!text) return;
    voiceLine('', '识别原文：<b>' + escapeHtml(raw) + '</b>');
    const now = engine.now;
    let hit = null;
    if (!ui.voiceAwake) {
      if (text.indexOf('干杯') >= 0) {
        ui.voiceAwake = true; ui.voiceAwakeUntil = now + 3000;
        const m = G.VOICE.match(text);
        if (m) { hit = m; ui.voiceAwake = false; voiceLine('hit', '命中唤醒词「干杯」→ 一句话连说：指令 + 唤醒同时成立'); }
        else voiceLine('hit', '命中唤醒词「干杯」→ 已唤醒，窗口 3.0s（再说指令）');
      } else {
        voiceLine('rej', '未命中唤醒词「干杯」→ 忽略（需先说：干杯出来）');
        updateVoiceState();
        return;
      }
    } else if (now > ui.voiceAwakeUntil) {
      ui.voiceAwake = false;
      voiceLine('rej', '唤醒窗口已过（3.0s）→ 忽略，请重新唤醒');
      updateVoiceState();
      return;
    } else {
      hit = G.VOICE.match(text);
      ui.voiceAwake = false;
    }
    if (hit) {
      voiceLine('hit', '规则命中：关键词「' + hit.kw + '」→ 指令 <b>' + hit.cmd + (hit.param ? ' ' + hit.param : '') + '</b>（否定过滤通过）');
      execVoice(hit);
    } else if (text.indexOf('干杯') >= 0) {
      // 已处理
    } else {
      voiceLine('miss', '未命中任何指令规则（或关键词前有否定词，如「别停车」「不要开灯」）');
    }
    updateVoiceState();
  }
  function execVoice(hit) {
    const b = engine.brain, now = engine.now;
    if (hit.cmd === 'light') b.setLight(hit.param === 'on', now);
    else if (hit.cmd === 'strip') b.setStrip(hit.param === 'on' ? 1 : 0, 0xFF3020, 100, now);
    else if (hit.cmd === 'mute') b.setMute(hit.param === 'on', now);
    else if (hit.cmd === 'horn') b.setHorn(hit.param === 'on', now);
    else if (hit.cmd === 'turn') b.setTurn(hit.param === 'L' || hit.param === 'R' ? hit.param : 'OFF', now);
    else if (hit.cmd === 'ebrk') b.remoteEbrake(now);
    voiceLine('', '→ 大脑下发协议帧（见串口监视器）');
    engine.log('brain', '语音指令 ' + hit.cmd + ' ' + (hit.param || ''));
  }
  function updateVoiceState() {
    const dot = $('#voiceDot'), txt = $('#voiceAwakeTxt');
    if (ui.voiceAwake && engine.now <= ui.voiceAwakeUntil) {
      dot.className = 'dot ok'; txt.textContent = '已唤醒 · 剩余 ' + ((ui.voiceAwakeUntil - engine.now) / 1000).toFixed(1) + 's';
    } else { ui.voiceAwake = false; dot.className = 'dot'; txt.textContent = '未唤醒'; }
  }
  $('#voiceSend').addEventListener('click', () => { voiceUtter(voiceInput.value); voiceInput.value = ''; });
  voiceInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') { voiceUtter(voiceInput.value); voiceInput.value = ''; } });
  $$('#voiceChips .chip').forEach((c) => c.addEventListener('click', () => voiceUtter(c.textContent)));
  function escapeHtml(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

  // ============================ 家长端手机 ============================
  const PASS = 'ganbei2026';
  $('#phLoginBtn').addEventListener('click', phLogin);
  $('#phPass').addEventListener('keydown', (e) => { if (e.key === 'Enter') phLogin(); });
  function phLogin() {
    const msg = $('#phLoginMsg');
    const now = engine.now;
    if (!ui.guard.allowed('lan', now)) {
      msg.className = 'ph-msg bad';
      msg.textContent = '429 尝试过于频繁，已限速（1 分钟窗口后自动解开）';
      return;
    }
    const v = $('#phPass').value;
    if (v === PASS) {
      ui.guard.clear('lan'); ui.loggedIn = true;
      $('#phoneLogin').style.display = 'none';
      $('#phoneApp').style.display = 'flex';
      engine.log('sys', '家长端登录成功（session cookie 8h）');
      phLog('登录成功');
    } else {
      ui.guard.recordFailure('lan', now);
      const n = ui.guard.count('lan', now);
      msg.className = 'ph-msg bad';
      msg.textContent = n >= 10 ? '密码错误 ' + n + ' 次 → 429 已限速，请等待 60s' : '密码错误（' + n + '/10）';
      engine.log('sys', '家长端登录失败 ' + n + '/10', 'warn');
    }
  }
  $('#phLogout').addEventListener('click', () => {
    ui.loggedIn = false;
    $('#phoneApp').style.display = 'none';
    $('#phoneLogin').style.display = 'flex';
    $('#phPass').value = '';
    $('#phLoginMsg').className = 'ph-msg';
    $('#phLoginMsg').innerHTML = '演示密码：<b>ganbei2026</b>';
  });
  $('#phEbrk').addEventListener('click', () => {
    if (!engine.brain.ebrk) engine.brain.remoteEbrake(engine.now);
    else engine.brain.releaseEbrake(engine.now);
  });
  $('#phPower').addEventListener('click', () => {
    ui.phPowerOn = !ui.phPowerOn;
    $('#phPower').textContent = ui.phPowerOn ? '远程上电（占位）' : '远程下电（占位）';
    engine.log('sys', '远程上下电：硬件继电器管理未实现（占位演示）', 'warn');
  });
  const phTalk = $('#phTalk');
  phTalk.addEventListener('pointerdown', (e) => { e.preventDefault(); phTalk.classList.add('on'); $('#phTalkState').textContent = '对讲中…（按住说话）'; $('#phTalkState').classList.add('on'); });
  const talkUp = () => { phTalk.classList.remove('on'); $('#phTalkState').textContent = '对讲空闲'; $('#phTalkState').classList.remove('on'); };
  phTalk.addEventListener('pointerup', talkUp);
  phTalk.addEventListener('pointerleave', talkUp);

  // ============================ 画布 ============================
  function fitCanvas(cv, cssW, cssH) {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.round(cssW * dpr), h = Math.round(cssH * dpr);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w: cssW, h: cssH };
  }

  // ---- 顶视图 ----
  function drawTopView() {
    const cv = $('#topView');
    const rect = cv.getBoundingClientRect();
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    const p = engine.plant, c = engine.cerebellum, b = engine.brain;
    const SCALE = 58; // px / m
    const cx = w / 2, cy = h * 0.56;
    // 背景
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    bg.addColorStop(0, '#0d1118'); bg.addColorStop(1, '#080b10');
    ctx.fillStyle = bg; ctx.fillRect(0, 0, w, h);
    // 世界（随车旋转：车头朝上）
    const a = -Math.PI / 2 - p.heading;
    ctx.save();
    ctx.translate(cx, cy); ctx.rotate(a); ctx.scale(SCALE, SCALE); ctx.translate(-p.x, -p.y);
    // 网格（每 2m）
    const x0 = Math.floor((p.x - 14) / 2) * 2, x1 = p.x + 14;
    const y0 = Math.floor((p.y - 14) / 2) * 2, y1 = p.y + 14;
    ctx.lineWidth = 1 / SCALE; ctx.strokeStyle = 'rgba(120,150,200,.08)';
    ctx.beginPath();
    for (let gx = x0; gx <= x1; gx += 2) { ctx.moveTo(gx, y0); ctx.lineTo(gx, y1); }
    for (let gy = y0; gy <= y1; gy += 2) { ctx.moveTo(x0, gy); ctx.lineTo(x1, gy); }
    ctx.stroke();
    // 起点圈 + 起跑线
    ctx.strokeStyle = 'rgba(232,181,74,.28)'; ctx.lineWidth = 0.06;
    ctx.beginPath(); ctx.arc(0, 0, 2.6, 0, Math.PI * 2); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-2.2, 0); ctx.lineTo(2.2, 0); ctx.stroke();
    // 锥桶
    for (const [ox, oy] of [[6, 4], [-6, 4], [6, -4], [-6, -4], [0, 9], [0, -9], [11, 0], [-11, 0]]) {
      ctx.fillStyle = '#ff8a1e';
      ctx.beginPath(); ctx.arc(ox, oy, 0.16, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,.75)';
      ctx.beginPath(); ctx.arc(ox, oy, 0.06, 0, Math.PI * 2); ctx.fill();
    }
    // 轨迹
    if (ui.trail.length > 1) {
      ctx.strokeStyle = 'rgba(232,181,74,.55)'; ctx.lineWidth = 0.07; ctx.lineJoin = 'round'; ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(ui.trail[0][0], ui.trail[0][1]);
      for (let i = 1; i < ui.trail.length; i++) ctx.lineTo(ui.trail[i][0], ui.trail[i][1]);
      ctx.stroke();
    }
    ctx.restore();

    // ---- 车（始终车头朝上，x 右 = 车右，y 下 = 车后）----
    const s = SCALE; // px/m
    ctx.save();
    ctx.translate(cx, cy);
    // 速度感（细线）
    if (Math.abs(p.speed) > 6) {
      ctx.strokeStyle = 'rgba(255,255,255,.10)'; ctx.lineWidth = 1.2;
      for (let i = 0; i < 6; i++) {
        const lx = ((i * 53 + (engine.now * 0.2) % 53) % (w * 0.6)) - w * 0.3;
        ctx.beginPath(); ctx.moveTo(lx, h * 0.42 + (i % 3) * 14); ctx.lineTo(lx, h * 0.42 + 22 + (i % 3) * 14); ctx.stroke();
      }
    }
    // 灯带光晕
    if (c.stripMode > 0) {
      const col = '#' + (c.stripColor >>> 0).toString(16).padStart(6, '0');
      ctx.save();
      ctx.shadowColor = col; ctx.shadowBlur = 22;
      ctx.strokeStyle = col; ctx.lineWidth = 3; ctx.globalAlpha = 0.9;
      roundedRect(ctx, -0.42 * s, -0.58 * s, 0.84 * s, 1.06 * s, 10); ctx.stroke();
      ctx.restore();
    }
    // 前大灯光束
    if (c.light) {
      for (const sd of [-1, 1]) {
        const g = ctx.createLinearGradient(0, -0.68 * s, 0, -2.6 * s);
        g.addColorStop(0, 'rgba(255,246,200,.34)'); g.addColorStop(1, 'rgba(255,246,200,0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.moveTo(sd * 0.16 * s, -0.62 * s);
        ctx.lineTo(sd * 0.16 * s + sd * 0.12 * s, -0.62 * s);
        ctx.lineTo(sd * 0.55 * s + sd * 0.16 * s, -2.5 * s);
        ctx.lineTo(sd * 0.55 * s - sd * 0.2 * s, -2.5 * s);
        ctx.closePath(); ctx.fill();
      }
    }
    // 刹车灯光晕
    if (c.brakeLight > 0) {
      const alpha = 0.25 + 0.6 * (c.brakeLight / 255);
      const g = ctx.createRadialGradient(0, 0.66 * s, 2, 0, 0.66 * s, 0.6 * s);
      g.addColorStop(0, 'rgba(255,50,60,' + alpha + ')'); g.addColorStop(1, 'rgba(255,50,60,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0.66 * s, 0.6 * s, 0, Math.PI * 2); ctx.fill();
    }
    // 双喷口蓝光
    if (Math.abs(c.motor) > 1) {
      const k = Math.abs(c.motor) / 100;
      for (const sd of [-1, 1]) {
        const g = ctx.createRadialGradient(sd * 0.135 * s, 0.86 * s, 1, sd * 0.135 * s, 0.86 * s, 0.22 * s);
        g.addColorStop(0, 'rgba(90,190,255,' + (0.35 + 0.5 * k) + ')'); g.addColorStop(1, 'rgba(90,190,255,0)');
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(sd * 0.135 * s, 0.86 * s, 0.22 * s, 0, Math.PI * 2); ctx.fill();
      }
    }
    // 轮胎（4 个）：胎宽夸大一点便于观察；辐条随 wheelRot 旋转
    const tireL = 0.356 * s, tireW = 0.14 * s;
    const wheels = [
      { x: -0.45 * s, y: -0.5 * s, steer: ui.steerPos }, { x: 0.45 * s, y: -0.5 * s, steer: ui.steerPos },
      { x: -0.45 * s, y: 0.5 * s, steer: 0 }, { x: 0.45 * s, y: 0.5 * s, steer: 0 },
    ];
    for (const wd of wheels) {
      ctx.save(); ctx.translate(wd.x, wd.y); ctx.rotate(wd.steer * 25 * Math.PI / 180);
      ctx.fillStyle = '#0c0d10'; roundedRect(ctx, -tireW / 2, -tireL / 2, tireW, tireL, 3); ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,.10)'; ctx.lineWidth = 1; roundedRect(ctx, -tireW / 2, -tireL / 2, tireW, tireL, 3); ctx.stroke();
      // 金辐条（俯视只能看到顶面的一条，用 5 辐旋转示意）
      ctx.save(); ctx.rotate(p.wheelRot);
      ctx.strokeStyle = '#e8b54a'; ctx.lineWidth = 1.4;
      for (let i = 0; i < 5; i++) { const ang = i * Math.PI * 2 / 5; ctx.beginPath(); ctx.moveTo(Math.cos(ang) * 2, Math.sin(ang) * 2); ctx.lineTo(Math.cos(ang) * tireL * 0.32, Math.sin(ang) * tireL * 0.32); ctx.stroke(); }
      ctx.restore();
      ctx.restore();
    }
    // 车身（红/金）
    const body = () => {
      // 鼻锥（尖朝前 -y）
      ctx.fillStyle = '#c2141f';
      ctx.beginPath();
      ctx.moveTo(0, -0.74 * s); ctx.lineTo(0.17 * s, -0.44 * s); ctx.lineTo(0.18 * s, -0.2 * s);
      ctx.lineTo(-0.18 * s, -0.2 * s); ctx.lineTo(-0.17 * s, -0.44 * s); ctx.closePath(); ctx.fill();
      // 侧箱
      for (const sd of [-1, 1]) {
        ctx.fillStyle = '#b0121c';
        ctx.beginPath();
        ctx.moveTo(sd * 0.2 * s, -0.16 * s); ctx.lineTo(sd * 0.36 * s, -0.1 * s); ctx.lineTo(sd * 0.36 * s, 0.36 * s);
        ctx.lineTo(sd * 0.25 * s, 0.44 * s); ctx.lineTo(sd * 0.2 * s, 0.44 * s); ctx.closePath(); ctx.fill();
      }
      // 中舱
      ctx.fillStyle = '#8f0f18';
      roundedRect(ctx, -0.2 * s, -0.24 * s, 0.4 * s, 0.56 * s, 4); ctx.fill();
      // 后甲板（八边形 + H）
      ctx.fillStyle = '#c2141f';
      ctx.beginPath();
      ctx.moveTo(-0.13 * s, 0.3 * s); ctx.lineTo(0.13 * s, 0.3 * s); ctx.lineTo(0.16 * s, 0.42 * s); ctx.lineTo(0.1 * s, 0.66 * s);
      ctx.lineTo(-0.1 * s, 0.66 * s); ctx.lineTo(-0.16 * s, 0.42 * s); ctx.closePath(); ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,.9)'; ctx.font = 'bold ' + Math.round(0.17 * s) + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText('H', 0, 0.48 * s);
      // 双垂尾
      ctx.fillStyle = '#d61f30';
      for (const sd of [-1, 1]) {
        ctx.beginPath(); ctx.moveTo(sd * 0.15 * s, 0.42 * s); ctx.lineTo(sd * 0.25 * s, 0.4 * s); ctx.lineTo(sd * 0.21 * s, 0.72 * s); ctx.lineTo(sd * 0.12 * s, 0.66 * s); ctx.closePath(); ctx.fill();
      }
      // 防滚架整流罩（金顶）
      ctx.fillStyle = '#e8b54a';
      roundedRect(ctx, -0.11 * s, 0.02 * s, 0.22 * s, 0.1 * s, 3); ctx.fill();
      // 车头金 V 饰条
      ctx.strokeStyle = '#e8b54a'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(0, -0.72 * s); ctx.lineTo(0, -0.26 * s); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, -0.72 * s); ctx.lineTo(0.11 * s, -0.44 * s); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, -0.72 * s); ctx.lineTo(-0.11 * s, -0.44 * s); ctx.stroke();
      // 转向灯（闪烁）
      const blink = Math.floor(engine.now / 200) % 2 === 0;
      const turn = c.turn || 'OFF';
      if (turn === 'L' && blink) { ctx.fillStyle = '#ffb020'; ctx.beginPath(); ctx.arc(-0.36 * s, -0.06 * s, 3.4, 0, Math.PI * 2); ctx.fill(); }
      if (turn === 'R' && blink) { ctx.fillStyle = '#ffb020'; ctx.beginPath(); ctx.arc(0.36 * s, -0.06 * s, 3.4, 0, Math.PI * 2); ctx.fill(); }
      // 刹车灯条
      if (c.brakeLight > 0) {
        ctx.fillStyle = 'rgba(255,70,80,' + (0.4 + 0.6 * c.brakeLight / 255) + ')';
        ctx.fillRect(-0.1 * s, 0.67 * s, 0.2 * s, 2.6);
      }
    };
    body();
    // 驾驶员（头盔）
    if (engine.plant.seatKg > 0) {
      ctx.fillStyle = '#e8b54a'; ctx.beginPath(); ctx.arc(0, 0.1 * s, 0.115 * s, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#1b2230'; ctx.beginPath(); ctx.arc(0, 0.065 * s, 0.07 * s, Math.PI, 0); ctx.fill();
    }
    ctx.restore();

    // 图例文字
    ctx.fillStyle = 'rgba(160,175,200,.55)'; ctx.font = '11px "Segoe UI", sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
    ctx.fillText('世界坐标 1 格 = 2 m · 摄像机随车旋转', 12, h - 10);
    ctx.textAlign = 'right';
    ctx.fillText('x=' + p.x.toFixed(1) + 'm  y=' + p.y.toFixed(1) + 'm  朝向 ' + Math.round(((p.heading * 180 / Math.PI) % 360 + 360) % 360) + '°', w - 12, h - 10);
  }
  function roundedRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y); ctx.closePath();
  }

  // ---- 侧视图 ----
  function drawSideView() {
    const cv = $('#sideView');
    const rect = cv.getBoundingClientRect();
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    const p = engine.plant, c = engine.cerebellum;
    const S = 105;           // px/m
    const gx = w * 0.5 - 0.5 * S, gy = h - 18;   // 后轴地面点
    const X = (m) => gx + m * S, Z = (m) => gy - m * S;
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    bg.addColorStop(0, '#0d1118'); bg.addColorStop(1, '#080b10');
    ctx.fillStyle = bg; ctx.fillRect(0, 0, w, h);
    // 地面
    ctx.strokeStyle = 'rgba(120,150,200,.25)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(w, gy); ctx.stroke();
    // 车轮
    for (const wx of [0, 1.0]) {
      const cx = X(wx), cy = Z(0.178), r = 0.178 * S;
      ctx.fillStyle = '#0c0d10'; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,.12)'; ctx.stroke();
      ctx.save(); ctx.translate(cx, cy); ctx.rotate(p.wheelRot);
      ctx.strokeStyle = '#e8b54a'; ctx.lineWidth = 2.2;
      for (let i = 0; i < 5; i++) { const a = i * Math.PI * 2 / 5; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(a) * r * 0.72, Math.sin(a) * r * 0.72); ctx.stroke(); }
      ctx.fillStyle = '#e8b54a'; ctx.beginPath(); ctx.arc(0, 0, 3, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }
    // 车身轮廓（侧视：x 向前 = 右）
    const poly = (pts, fill, stroke) => {
      ctx.beginPath(); ctx.moveTo(X(pts[0][0]), Z(pts[0][1]));
      for (let i = 1; i < pts.length; i++) ctx.lineTo(X(pts[i][0]), Z(pts[i][1]));
      ctx.closePath(); if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1; ctx.stroke(); }
    };
    poly([[0.8, 0.17], [1.25, 0.17], [1.1, 0.4], [0.8, 0.47]], '#c2141f');          // 鼻锥
    poly([[0.3, 0.16], [0.85, 0.16], [0.85, 0.34], [0.6, 0.34], [0.3, 0.28]], '#b0121c'); // 侧箱
    poly([[-0.12, 0.4], [0.19, 0.4], [0.19, 0.64], [-0.07, 0.64]], '#c2141f');     // 头盔仓
    poly([[0.17, 0.7], [0.24, 0.7], [0.24, 0.99], [0.15, 0.99]], '#d61f30');       // 整流罩
    poly([[-0.165, 0.64], [0.075, 0.64], [-0.095, 1.0], [-0.17, 0.88]], '#a8121c'); // 垂尾
    poly([[0.245, 0.35], [0.285, 0.35], [0.285, 0.76], [0.245, 0.76]], '#7a2a2e'); // 靠背
    poly([[0.24, 0.76], [0.29, 0.76], [0.288, 0.826], [0.248, 0.826]], '#8a3034'); // 头枕
    poly([[0.27, 0.35], [0.58, 0.35], [0.58, 0.39], [0.27, 0.39]], '#7a2a2e');     // 座垫
    // 前大灯 / 刹车灯
    if (c.light) { ctx.fillStyle = 'rgba(255,246,200,.95)'; ctx.beginPath(); ctx.arc(X(1.16), Z(0.24), 3.2, 0, Math.PI * 2); ctx.fill(); }
    if (c.brakeLight > 0) { ctx.fillStyle = 'rgba(255,70,80,' + (0.4 + 0.6 * c.brakeLight / 255) + ')'; ctx.fillRect(X(-0.12), Z(0.56), 3, 8); }
    // 喷口蓝光
    if (Math.abs(c.motor) > 1) { ctx.fillStyle = 'rgba(90,190,255,.85)'; ctx.beginPath(); ctx.arc(X(-0.19), Z(0.3), 4 + Math.abs(c.motor) / 25, 0, Math.PI * 2); ctx.fill(); }
    // 驾驶员（头盔 + 身体）
    if (p.seatKg > 0) {
      poly([[0.3, 0.39], [0.42, 0.39], [0.44, 0.72], [0.33, 0.74]], '#3a465c');     // 身体
      ctx.fillStyle = '#e8b54a'; ctx.beginPath(); ctx.arc(X(0.36), Z(0.82), 0.105 * S, 0, Math.PI * 2); ctx.fill(); // 头盔
      ctx.fillStyle = '#1b2230'; ctx.fillRect(X(0.38), Z(0.86), 0.06 * S, 0.05 * S);
    }
    // 顶杆下缘参考线
    ctx.setLineDash([4, 4]); ctx.strokeStyle = 'rgba(232,181,74,.55)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(X(-0.2), Z(0.968)); ctx.lineTo(X(1.3), Z(0.968)); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = 'rgba(232,181,74,.8)'; ctx.font = '10px "Segoe UI", sans-serif'; ctx.textAlign = 'left';
    ctx.fillText('顶杆下缘 968 mm', X(0.98), Z(0.968) - 4);
    if (p.seatKg > 0) {
      ctx.fillStyle = 'rgba(160,175,200,.85)';
      ctx.fillText('头顶 ≈ 925 mm', X(0.52), Z(0.86));
    }
  }

  // ---- 家长端地图 ----
  function drawPhoneMap() {
    const cv = $('#phMap');
    const rect = cv.getBoundingClientRect();
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    const p = engine.plant;
    const S = 7;   // px/m
    ctx.fillStyle = '#0a1018'; ctx.fillRect(0, 0, w, h);
    ctx.save();
    ctx.translate(w / 2, h / 2);
    ctx.strokeStyle = 'rgba(90,130,180,.15)'; ctx.lineWidth = 1;
    for (let i = -20; i <= 20; i++) { ctx.beginPath(); ctx.moveTo(i * 2 * S, -h); ctx.lineTo(i * 2 * S, h); ctx.stroke(); ctx.beginPath(); ctx.moveTo(-w, i * 2 * S); ctx.lineTo(w, i * 2 * S); ctx.stroke(); }
    // 轨迹（世界坐标相对车）
    if (ui.trail.length > 1) {
      ctx.strokeStyle = 'rgba(61,220,132,.85)'; ctx.lineWidth = 2; ctx.lineJoin = 'round';
      ctx.beginPath();
      for (let i = 0; i < ui.trail.length; i++) {
        const tx = (ui.trail[i][0] - p.x) * S, ty = (ui.trail[i][1] - p.y) * S;
        if (i === 0) ctx.moveTo(tx, ty); else ctx.lineTo(tx, ty);
      }
      ctx.stroke();
    }
    // 车
    ctx.save(); ctx.rotate(p.heading + Math.PI / 2);
    ctx.fillStyle = '#ff4d5e';
    ctx.beginPath(); ctx.moveTo(0, -9); ctx.lineTo(6, 6); ctx.lineTo(0, 3); ctx.lineTo(-6, 6); ctx.closePath(); ctx.fill();
    ctx.restore();
    ctx.restore();
  }

  // ---- 视频占位 ----
  function drawPhoneVideo() {
    const cv = $('#phVideo');
    const rect = cv.getBoundingClientRect();
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    ctx.fillStyle = '#06090d'; ctx.fillRect(0, 0, w, h);
    const t = engine.now / 1000;
    const g = ctx.createRadialGradient(w * (0.5 + 0.3 * Math.sin(t * 0.7)), h * 0.5, 4, w * 0.5, h * 0.5, w * 0.7);
    g.addColorStop(0, 'rgba(40,70,110,.5)'); g.addColorStop(1, 'rgba(6,9,13,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(160,175,200,.55)'; ctx.font = '11px "Segoe UI", sans-serif'; ctx.textAlign = 'center';
    ctx.fillText('摄像头未接入 · 视频占位（CSI / 4G 待实车）', w / 2, h / 2 + 4);
    ctx.textAlign = 'left'; ctx.fillStyle = 'rgba(255,80,90,.9)';
    if (Math.floor(t) % 2 === 0) { ctx.beginPath(); ctx.arc(10, 11, 3.5, 0, Math.PI * 2); ctx.fill(); }
    ctx.fillStyle = 'rgba(200,210,225,.8)'; ctx.font = '10px monospace';
    ctx.fillText('REC ' + fmtT(engine.now), 19, 14);
  }

  // ============================ 仪表 ============================
  const GAUGE = { cx: 110, cy: 100, r: 82, a0: 152.7, sweep: 234.6, max: 15 };
  function initGauge() {
    const arc = $('#gaugeArc');
    const rad = (d) => d * Math.PI / 180;
    const p0 = [GAUGE.cx + GAUGE.r * Math.cos(rad(GAUGE.a0)), GAUGE.cy + GAUGE.r * Math.sin(rad(GAUGE.a0))];
    const p1 = [GAUGE.cx + GAUGE.r * Math.cos(rad(GAUGE.a0 + GAUGE.sweep)), GAUGE.cy + GAUGE.r * Math.sin(rad(GAUGE.a0 + GAUGE.sweep))];
    const d = 'M ' + p0[0].toFixed(1) + ' ' + p0[1].toFixed(1) + ' A ' + GAUGE.r + ' ' + GAUGE.r + ' 0 1 1 ' + p1[0].toFixed(1) + ' ' + p1[1].toFixed(1);
    $('#gauge path').setAttribute('d', d);
    arc.setAttribute('d', d);
    const len = GAUGE.r * rad(GAUGE.sweep);
    arc.setAttribute('stroke-dasharray', len.toFixed(1));
    arc.setAttribute('stroke-dashoffset', len.toFixed(1));
    GAUGE.len = len;
    const ticks = $('#gaugeTicks');
    let html = '';
    for (let k = 0; k <= 15; k++) {
      const ang = rad(GAUGE.a0 + GAUGE.sweep * k / 15);
      const r1 = GAUGE.r - 8, r2 = GAUGE.r - (k % 5 === 0 ? 15 : 12);
      html += '<line x1="' + (GAUGE.cx + r1 * Math.cos(ang)).toFixed(1) + '" y1="' + (GAUGE.cy + r1 * Math.sin(ang)).toFixed(1) +
        '" x2="' + (GAUGE.cx + r2 * Math.cos(ang)).toFixed(1) + '" y2="' + (GAUGE.cy + r2 * Math.sin(ang)).toFixed(1) +
        '" stroke="rgba(160,175,200,.4)" stroke-width="' + (k % 5 === 0 ? 2 : 1) + '"/>';
    }
    ticks.innerHTML = html;
    const needle = $('#gaugeNeedle');
    needle.setAttribute('x1', GAUGE.cx); needle.setAttribute('y1', GAUGE.cy);
    needle.setAttribute('x2', GAUGE.cx); needle.setAttribute('y2', GAUGE.cy - 66);
    needle.setAttribute('transform', 'rotate(' + (GAUGE.a0 + 90) + ' ' + GAUGE.cx + ' ' + GAUGE.cy + ')');
  }

  // ============================ 小脑 I/O 面板 ============================
  const IO = {};
  function initIO() {
    const analog = $('#ioAnalog');
    const rows = [
      ['A0', '油门踏板', 'thr'], ['A1', '刹车踏板', 'brk'], ['A2', '坐垫压力', 'seat'],
      ['A3', '电池电压 30K:4.7K', 'volt'], ['A4', 'NTC 温度', 'ntc'], ['A5', '电流 ACS712', 'curr'],
    ];
    IO.analog = {};
    for (const [pin, name, key] of rows) {
      const d = document.createElement('div');
      d.className = 'io-row';
      d.innerHTML = '<span class="pin">' + pin + '</span><span class="nm">' + name + '</span><span class="bar"><i></i></span><span class="val">—</span>';
      analog.appendChild(d);
      IO.analog[key] = { row: d, bar: d.querySelector('.bar i'), val: d.querySelector('.val') };
    }
    const outs = $('#ioOutputs');
    const orows = [
      ['D9', 'ESC 油门（50Hz）', 'esc'], ['D10', '转向舵机（台架）', 'servo'], ['D2', '前大灯', 'light'],
      ['D3', '刹车灯 PWM', 'brakel'], ['D4/D5', '转向灯 L/R', 'turn'], ['D11', 'WS2812B 灯带', 'strip'],
      ['D21', '轮速霍尔 INT2', 'wheel'], ['D22–D27', '按钮 L/M/S/H/E/T', 'btn'], ['D18/D19', 'UART 字节', 'uart'],
    ];
    IO.outs = {};
    for (const [pin, name, key] of orows) {
      const d = document.createElement('div');
      d.className = 'io-row';
      d.innerHTML = '<span class="pin">' + pin + '</span><span class="nm">' + name + '</span><span class="bar"><i></i></span><span class="val">—</span>';
      outs.appendChild(d);
      IO.outs[key] = { row: d, bar: d.querySelector('.bar i'), val: d.querySelector('.val') };
    }
    const prot = $('#ioProt');
    prot.innerHTML =
      '<div class="bitrow" id="ioBits"></div>' +
      '<div id="ioProtLines"></div>';
    IO.bits = {};
    const bitDefs = [['1', '低压', ''], ['2', '过流', ''], ['4', '过温', ''], ['8', '传感器', ''], ['16', '轮速', 'warn'], ['32', '丢帧', 'warn']];
    const bitsEl = $('#ioBits');
    for (const [b, name, cls] of bitDefs) {
      const s = document.createElement('span');
      s.className = 'bit ' + cls; s.dataset.bit = b; s.textContent = 'b' + b + ' ' + name;
      bitsEl.appendChild(s); IO.bits[b] = s;
    }
    IO.protLines = $('#ioProtLines');
  }
  function updateIO() {
    const p = engine.plant, c = engine.cerebellum, b = engine.brain, adc = p.adc;
    const set = (o, pct, txt, hot) => {
      o.bar.style.width = clamp(pct, 0, 100) + '%';
      o.val.textContent = txt;
      o.row.classList.toggle('hot', !!hot);
    };
    set(IO.analog.thr, adc.throttle / 1023 * 100, adc.throttle + ' · ' + G.adcPct(adc.throttle) + '%');
    set(IO.analog.brk, adc.brake / 1023 * 100, adc.brake + ' · ' + G.adcPct(adc.brake) + '%');
    set(IO.analog.seat, adc.seat / 1023 * 100, adc.seat + ' · ' + (adc.seat > G.SEAT_ADC_THRESHOLD ? 'ON' : 'OFF'));
    set(IO.analog.volt, adc.volt / 1023 * 100, adc.volt + ' → ' + (G.voltageX10(adc.volt) / 10).toFixed(1) + 'V', G.voltFault(adc.volt));
    set(IO.analog.ntc, adc.ntc / 1023 * 100, adc.ntc + ' → ' + G.tempC(adc.ntc) + '℃', G.ntcFault(adc.ntc));
    set(IO.analog.curr, adc.current / 1023 * 100, adc.current + ' → ' + (G.currentX10(adc.current) / 10).toFixed(1) + 'A', G.currentFault(adc.current));

    const escUs = 1500 + c.motor * 5;
    set(IO.outs.esc, Math.abs(c.motor), (c.motor >= 0 ? '+' : '') + c.motor + '% · ' + escUs + 'µs', Math.abs(c.motor) > 0);
    set(IO.outs.servo, 50, c.steer + '°（机械转向不接）');
    set(IO.outs.light, c.light ? 100 : 0, c.light ? 'ON' : 'OFF', c.light);
    set(IO.outs.brakel, c.brakeLight / 255 * 100, c.brakeLight + '/255', c.brakeLight > 0);
    set(IO.outs.turn, c.turn && c.turn !== 'OFF' ? 100 : 0, c.turn || 'OFF');
    set(IO.outs.strip, c.stripMode > 0 ? 100 : 0, 'mode ' + c.stripMode + ' #' + (c.stripColor >>> 0).toString(16).toUpperCase().padStart(6, '0') + ' b' + c.stripBright, c.stripMode > 0);
    set(IO.outs.wheel, clamp(c.wheelKph / 15 * 100, 0, 100), (c.wheelTicksLast || 0) + '脉冲 · ' + c.wheelKph + 'km/h');
    const btnTxt = ['light', 'mute', 'strip', 'horn', 'ebrk', 'talk'].map((k) => (c.btn[k] ? k.toUpperCase() : '·')).join(' ');
    set(IO.outs.btn, 0, btnTxt);
    set(IO.outs.uart, 0, '↓' + engine.link.stats.b2cBytes + ' ↑' + engine.link.stats.c2bBytes + ' B');

    for (const bbit of [1, 2, 4, 8, 16, 32]) IO.bits[bbit].classList.toggle('on', !!(c.faults & bbit));

    const failsafe = G.failsafeActive(c.linkOk, engine.now, c.lastCmdMs);
    const age = c.linkOk ? Math.round(engine.now - c.lastCmdMs) : -1;
    const prot = c.prot;
    const lines = [
      ['故障位（STAT 第 8 位）', '0x' + c.faults.toString(16).toUpperCase().padStart(2, '0') + ' · ' + c.faults, c.faults ? 'bad' : 'good'],
      ['pending / latched', '0x' + prot.pending.toString(16).toUpperCase() + ' / 0x' + prot.latched.toString(16).toUpperCase(), prot.latched ? 'bad' : ''],
      ['失效安全 failsafe', failsafe ? 'TRUE（断动力）' : 'false', failsafe ? 'bad' : 'good'],
      ['链路 link_ok / 末次命令', (c.linkOk ? 'true' : 'false') + ' / ' + (age < 0 ? '从未' : age + ' ms 前'), failsafe ? 'bad' : ''],
      ['等油门回零 await_zero', c.awaitZero ? 'TRUE' : 'false', c.awaitZero ? 'bad' : ''],
      ['急停按钮按住 ebrk_btn_held', c.ebrkBtnHeld ? 'TRUE' : 'false', c.ebrkBtnHeld ? 'bad' : ''],
      ['小脑档位 gear / EEPROM', gearLabel(c.gear) + ' / ' + gearLabel(c.eepromGear), ''],
      ['序号 last_seq / seq_seen', c.lastSeq + ' / ' + c.seqSeen, ''],
      ['看门狗距上次喂狗', Math.round(engine.now - c.wdLast) + ' ms（250ms 超时）', (engine.now - c.wdLast) > 180 ? 'bad' : ''],
    ];
    IO.protLines.innerHTML = lines.map((l) => '<div class="kvline"><span>' + l[0] + '</span><b class="' + (l[2] || '') + '">' + l[1] + '</b></div>').join('');

    // PWM 拆解
    const si = c.stepInfo;
    const failsafeTxt = si.failsafe ? '<span class="cut">true</span>' : 'false';
    let out;
    const reasons = [];
    if (si.failsafe) reasons.push('失效安全');
    if (si.ebrk) reasons.push('急刹 EBRK');
    if (si.brakeCmd) reasons.push('BRAKE 命令');
    if (si.brake > G.BRAKE_PEDAL_DEADZONE_PCT) reasons.push('物理刹车 ' + si.brake + '%');
    if (si.faults & G.PROT.POWER_CUT_MASK) reasons.push('保护故障 0x' + (si.faults & 15).toString(16).toUpperCase());
    if (!(si.faults & G.PROT.POWER_CUT_MASK) && !reasons.length && si.awaitZero && si.throttle > G.THROTTLE_ZERO_DEADZONE_PCT) reasons.push('等油门回零');
    if (!reasons.length) {
      const limit = si.limit;
      let capped = Math.trunc(si.throttle * limit / G.PWM_FULL_SPEED_KPH);
      if (capped > 100) capped = 100;
      const margin = limit > 0 ? (limit - si.wheel) / limit : 0;
      out = '<span class="out">' + si.motor + '%</span>';
      $('#ioPwm').innerHTML =
        '<div class="pwm-steps">' +
        '输入: 油门 <span class="hl">' + si.throttle + '%</span> · 档位 ' + gearLabel(si.gear) + ' · 上限 ' + limit + ' km/h · 轮速 ' + si.wheel + ' km/h<br>' +
        '安全门: failsafe=' + failsafeTxt + ' ebrk=' + si.ebrk + ' brake_cmd=' + si.brakeCmd + ' 物理刹车=' + si.brake + '% 故障=0x' + si.faults.toString(16).toUpperCase() + '<br>' +
        '① capped = trunc(' + si.throttle + ' × ' + limit + ' / 12) = ' + capped + '%<br>' +
        '② 轮速闭环 margin = (' + limit + ' − ' + si.wheel + ') / ' + limit + ' = ' + margin.toFixed(2) +
        (margin <= 0 ? ' → <span class="cut">超速断油</span>' : margin < 0.5 ? ' (<0.5 线性收油 ×' + (margin * 2).toFixed(2) + ')' : ' (≥0.5 不收油)') + '<br>' +
        (si.gear === -1 ? '③ R 档取负 ' : '') +
        '→ 输出 PWM = ' + out + '（ESC 脉宽 ' + (1500 + si.motor * 5) + 'µs）</div>';
    } else {
      $('#ioPwm').innerHTML =
        '<div class="pwm-steps">输入: 油门 <span class="hl">' + si.throttle + '%</span> · 刹车 ' + si.brake + '% · 档位 ' + gearLabel(si.gear) + ' · 轮速 ' + si.wheel + ' km/h<br>' +
        '安全门: failsafe=' + failsafeTxt + ' ebrk=' + si.ebrk + ' brake_cmd=' + si.brakeCmd + ' 故障=0x' + si.faults.toString(16).toUpperCase() + ' await_zero=' + si.awaitZero + '<br>' +
        '<span class="cut">→ 输出 PWM = 0（' + reasons.join(' / ') + '）</span></div>';
    }
  }

  // ============================ 故障注入 ============================
  const fj = {
    linkDown: $('#fjLinkDown'), muteCere: $('#fjMuteCere'), lowV: $('#fjLowV'), overI: $('#fjOverI'),
    overT: $('#fjOverT'), ntcOpen: $('#fjNtcOpen'), hallDead: $('#fjHallDead'), slope: $('#fjSlope'),
  };
  function applyFaults() {
    engine.link.cutDown = fj.linkDown.checked;
    engine.link.muteCerebellum = fj.muteCere.checked;
    engine.plant.vForce = fj.lowV.checked ? 20.4 : null;
    engine.plant.iForce = fj.overI.checked ? 29.0 : null;
    engine.plant.tForce = fj.overT.checked ? 78 : null;
    engine.plant.ntcOpen = fj.ntcOpen.checked;
    engine.plant.hallDead = fj.hallDead.checked;
    engine.plant.slopePct = parseInt(fj.slope.value, 10);
    engine.plant.ticksPerRev = parseInt($('#fjTicks').value, 10) || 8;
    $('#fjSlopeVal').textContent = fj.slope.value + '%';
    for (const k of ['linkDown', 'muteCere', 'lowV', 'overI', 'overT', 'ntcOpen', 'hallDead']) {
      fj[k].closest('.fj-card').classList.toggle('active', fj[k].checked);
    }
    fj.slope.closest('.fj-card').classList.toggle('active', engine.plant.slopePct > 0);
  }
  Object.values(fj).forEach((el) => el.addEventListener('input', applyFaults));
  $('#fjBadFrame').addEventListener('click', () => engine.injectBadFrame());
  $('#fjReplay').addEventListener('click', () => engine.injectReplay());
  $('#fjStaleEbrk').addEventListener('click', () => engine.injectStaleEbrk());
  $('#fjHalt').addEventListener('click', () => engine.haltMcu(400));
  $('#btnPowerCycle').addEventListener('click', () => { engine.powerCycleCerebellum(); applyFaults(); });
  $('#fjResetAll').addEventListener('click', () => {
    for (const k of ['linkDown', 'muteCere', 'lowV', 'overI', 'overT', 'ntcOpen', 'hallDead']) fj[k].checked = false;
    fj.slope.value = 0; applyFaults();
    engine.powerCycleCerebellum();
    engine.log('sys', '已重置全部故障注入');
  });
  $('#btnResetSim').addEventListener('click', () => {
    engine.reset();
    ui.trail = []; ui.steerTarget = 0; ui.steerPos = 0; ui.keys = { w: false, s: false, a: false, d: false };
    ui.hold = { throttle: false, brake: false, horn: false, ebrk: false };
    ui.voiceAwake = false;
    steerRange.value = 0;
    for (const k of ['linkDown', 'muteCere', 'lowV', 'overI', 'overT', 'ntcOpen', 'hallDead']) fj[k].checked = false;
    fj.slope.value = 0; applyFaults();
    $$('.seat-btn').forEach((x) => x.classList.toggle('active', x.dataset.kg === '0'));
    $('#fjTicks').value = '8';
    $('#seatWarn').classList.remove('over');
    $('#seatWarn').textContent = 'SSF(15kg)=1.23 ✓ · 禁载 >15kg（SSF 30kg=1.00 < 1.1）';
    protoList.innerHTML = ''; eventList.innerHTML = '';
    engine.log('sys', '仿真已重置');
  });

  // ============================ 标签页 ============================
  $$('.tab-btn').forEach((b) => b.addEventListener('click', () => {
    $$('.tab-btn').forEach((x) => x.classList.toggle('active', x === b));
    $$('.tab-pane').forEach((p) => p.classList.toggle('active', p.id === 'pane-' + b.dataset.tab));
  }));

  // ============================ 周期刷新 ============================
  let lastDom = 0, lastTrail = 0;
  function refreshDom() {
    const c = engine.cerebellum, b = engine.brain, p = engine.plant, now = engine.now;
    const speed = Math.abs(p.speed);
    const failsafe = G.failsafeActive(c.linkOk, now, c.lastCmdMs);

    // ---- 顶栏 ----
    const setPill = (id, ok, txt, cls) => {
      const el = $(id);
      el.className = 'pill' + (cls ? ' ' + cls : '');
      const dot = el.querySelector('.dot');
      if (dot) dot.className = 'dot ' + (ok === true ? 'ok' : ok === false ? 'bad' : ok === 'warn' ? 'warn' : '');
      if (txt !== undefined) { const bEl = el.querySelector('b'); if (bEl) bEl.textContent = txt; }
    };
    setPill('#pillBrain', b.online, b.online ? '在线' : '离线');
    setPill('#pillCere', b.online && !failsafe, b.online ? (failsafe ? '失联' : '在线') : '离线');
    const hbAge = c.linkOk ? Math.round(now - c.lastCmdMs) : null;
    setPill('#pillHb', hbAge !== null && hbAge < 3000 ? true : 'warn', hbAge === null ? '未建立' : (hbAge + ' ms'), hbAge !== null && hbAge > 3000 ? 'err' : (hbAge === null ? 'warn' : ''));
    const wdAge = Math.round(now - c.wdLast);
    setPill('#pillWd', wdAge < 200 ? true : 'warn', wdAge < 200 ? '✓' : wdAge + 'ms');
    setPill('#pillGear', null, gearLabel(c.gear));

    // ---- 横幅 ----
    const banner = $('#vehBanner');
    let btxt = '', bcls = '';
    const faults = c.faults;
    if (faults & G.PROT.POWER_CUT_MASK) {
      const nm = [];
      if (faults & 1) nm.push('低压'); if (faults & 2) nm.push('过流'); if (faults & 4) nm.push('过温'); if (faults & 8) nm.push('传感器');
      btxt = '⛔ 保护断电：' + nm.join('/') + ' 已锁存（0x' + faults.toString(16).toUpperCase().padStart(2, '0') + '）→ 断电重启小脑恢复';
    } else if (c.ebrk) btxt = '🛑 急刹中（EBRK）· 解除需家长端 EBRK:OFF，且油门回零后才恢复动力';
    else if (failsafe && c.linkOk) btxt = '⚠ 失效安全：心跳超时 3s（无有效链路命令）→ 动力已切断';
    else if (!c.linkOk) btxt = '… 等待大脑心跳（链路未建立，动力锁定）';
    else if (c.awaitZero && c.throttlePct() > G.THROTTLE_ZERO_DEADZONE_PCT) { btxt = '⏳ 等油门回零（防解除后突然窜出）'; bcls = ' warn'; }
    else if (c.wheel.fault) { btxt = '⚠ 轮速传感器失效 → 已强制最低档（故障位 16）'; bcls = ' warn'; }
    else if (p.slopePct > 0 && speed > (G.GEAR_SPEED_MAX[String(c.gear)] || 12) + 0.3) { btxt = '⛰ 下坡超速 → 轮速闭环断油'; bcls = ' info'; }
    else if (p.seatKg > 15) { btxt = '⚠ 超载 30kg：SSF=1.00 < 1.1 → 禁止载人'; bcls = ' warn'; }
    if (btxt) { banner.textContent = btxt; banner.className = 'veh-banner show' + bcls; } else { banner.className = 'veh-banner'; banner.textContent = ''; }

    // ---- 车辆 overlay chips ----
    $('#chipSpeed').textContent = speed.toFixed(1);
    $('#chipGear').textContent = gearLabel(c.gear);
    $('#chipPwm').textContent = (c.motor > 0 ? '+' : '') + c.motor + '%';
    $('#chipThr').textContent = c.throttlePct() + '%';
    $('#chipBrk').textContent = c.brakePct() + '%';
    $('#chipFault').textContent = '0x' + faults.toString(16).toUpperCase().padStart(2, '0');

    // ---- 踏板/转向/按钮状态 ----
    const thrPct = Math.round(engine.driver.throttle), brkPct = Math.round(engine.driver.brake);
    const pT = $('#pedalThrottle'), pB = $('#pedalBrake');
    pT.querySelector('.pedal-fill').style.height = thrPct + '%';
    pT.querySelector('.pedal-pct').textContent = thrPct + '%';
    pB.querySelector('.pedal-fill').style.height = brkPct + '%';
    pB.querySelector('.pedal-pct').textContent = brkPct + '%';
    $('#steerVal').textContent = Math.round(ui.steerPos * 25) + '°';
    $$('#gearRow .gear-btn').forEach((el) => el.classList.toggle('active', parseInt(el.dataset.gear, 10) === c.gear));
    $$('.ph-gear').forEach((el) => el.classList.toggle('active', parseInt(el.dataset.gear, 10) === c.gear));
    $('#gearNow').textContent = gearLabel(c.gear);
    $('#btnLight').classList.toggle('on', c.light);
    $('#btnStrip').classList.toggle('on', c.stripMode > 0);
    $('#btnMute').classList.toggle('on', c.mute === 1);
    $('#btnHorn').classList.toggle('on', c.horn);

    // ---- 灯带状态条 ----
    $('#stHead').classList.toggle('on', c.light);
    $('#stTurnL').classList.toggle('on', c.turn === 'L' && Math.floor(now / 300) % 2 === 0);
    $('#stTurnR').classList.toggle('on', c.turn === 'R' && Math.floor(now / 300) % 2 === 0);
    const stStrip = $('#stStrip');
    stStrip.classList.toggle('on', c.stripMode > 0);
    stStrip.querySelector('.swatch').style.background = c.stripMode > 0 ? '#' + (c.stripColor >>> 0).toString(16).padStart(6, '0') : '#333';
    $('#stHorn').classList.toggle('on', c.horn);
    const stBrake = $('#stBrake');
    stBrake.classList.toggle('red-on', c.brakeLight > 0);
    stBrake.querySelector('.barfill').style.width = Math.round(c.brakeLight / 255 * 100) + '%';

    // ---- 仪表 ----
    const kmh = speed;
    const frac = clamp(kmh / GAUGE.max, 0, 1);
    $('#gaugeArc').setAttribute('stroke-dashoffset', (GAUGE.len * (1 - frac)).toFixed(1));
    $('#gaugeNeedle').setAttribute('transform', 'rotate(' + (GAUGE.a0 + 90 + GAUGE.sweep * frac).toFixed(1) + ' ' + GAUGE.cx + ' ' + GAUGE.cy + ')');
    $('#gaugeSpeed').textContent = kmh.toFixed(1);
    $('#gaugeGear').textContent = gearLabel(c.gear);
    const st = b.status;
    const soc = Math.round(p.soc);
    $('#tSoc').textContent = soc;
    $('#tSocBar').style.width = soc + '%';
    $('#tVolt').textContent = (G.voltageX10(p.adc.volt) / 10).toFixed(1);
    $('#tVoltSub').textContent = 'ADC ' + p.adc.volt + ' · 30K:4.7K';
    $('#tCurr').textContent = (G.currentX10(p.adc.current) / 10).toFixed(1);
    $('#tCurrSub').textContent = 'ADC ' + p.adc.current + ' · ACS712';
    $('#tTemp').textContent = G.tempC(p.adc.ntc);
    $('#tWheel').textContent = c.wheelKph;
    $('#tOdo').textContent = p.odometer.toFixed(0);
    $('#tLoad').textContent = '乘员 ' + p.seatKg + 'kg · ' + (p.seatKg > 15 ? '超载 ⚠' : 'SSF ' + (p.seatKg === 0 ? '—' : '1.23 ✓'));
    $('#tTemp').parentElement.classList.toggle('err', G.tempC(p.adc.ntc) >= 75);
    $('#tVolt').parentElement.classList.toggle('err', G.voltageX10(p.adc.volt) < 210);
    $('#tCurr').parentElement.classList.toggle('err', G.currentX10(p.adc.current) >= 280);
    $('#tSoc').parentElement.classList.toggle('warn', soc <= 20);

    // ---- 手机 ----
    const phOn = $('#phOnlineDot'), phTxt = $('#phOnline');
    phOn.className = 'dot ' + (b.online ? 'ok' : 'bad');
    phTxt.textContent = b.online ? '在线' : '离线';
    $('#phSpeed').textContent = speed.toFixed(1);
    $('#phGear').textContent = gearLabel(c.gear);
    $('#phSoc').textContent = soc;
    $('#phVolt').textContent = (G.voltageX10(p.adc.volt) / 10).toFixed(1);
    const pe = $('#phEbrk');
    if (b.ebrk || c.ebrk) { pe.textContent = '🔓 解除急刹（家长）'; pe.classList.add('releasing'); }
    else { pe.textContent = '🛑 远程急刹'; pe.classList.remove('releasing'); }
    const pes = $('#phEbrkState');
    pes.textContent = c.ebrk ? '急刹中 · 小脑已断动力（EBRK:ON）' : (b.ebrk ? '大脑已发出急刹，等待小脑确认…' : '急刹未触发');
    pes.classList.toggle('on', c.ebrk || b.ebrk);
    $('#phAck').textContent = 'ACK：' + (b.lastAckParam || '—') + (b.lastAckAt ? ' @' + fmtT(b.lastAckAt) : '');
    $('#phAck').style.color = (b.lastAckParam && b.lastAckParam !== 'OK') ? 'var(--red2)' : '';

    // ---- 语音状态 ----
    updateVoiceState();
    // ---- 协议统计 ----
    $('#protoStats').textContent = '↓' + ui.protoCount.down + ' ↑' + ui.protoCount.up + ' ✗' + ui.protoCount.bad + ' · 帧缓冲 ' + engine.frames.length;
    // ---- 小脑 I/O ----
    updateIO();
    // ---- 音频 ----
    sfx.update({ speed: speed, throttle: c.throttlePct(), mute: c.mute === 1, horn: c.horn, ebrk: c.ebrk });
  }

  // ============================ 主循环 ============================
  let acc = 0, lastTs = 0;
  function loop(ts) {
    if (!lastTs) lastTs = ts;
    let dt = ts - lastTs; lastTs = ts;
    if (dt > 200) dt = 200;
    acc += dt;
    while (acc >= 20) {
      // 驾驶员输入斜坡
      const thrTarget = (ui.hold.throttle || ui.keys.w) ? 100 : 0;
      const brkTarget = (ui.hold.brake || ui.keys.s) ? 100 : 0;
      engine.driver.throttle = ui.hold.throttle || ui.keys.w ? Math.min(100, engine.driver.throttle + 100 * 0.02 / 0.33) : Math.max(0, engine.driver.throttle - 100 * 0.02 / 0.25);
      engine.driver.brake = ui.hold.brake || ui.keys.s ? Math.min(100, engine.driver.brake + 100 * 0.02 / 0.33) : Math.max(0, engine.driver.brake - 100 * 0.02 / 0.25);
      // 转向：键盘时目标 ±1 / 松手回正；滑块保持
      let st = ui.steerTarget;
      if (ui.keys.a) st = -1; else if (ui.keys.d) st = 1;
      else if (!ui._sliderActive) { /* 键盘回正 */ if (ui.keys.a === false && ui.keys.d === false && !ui._steerHeldByPointer) st = ui.steerTarget; }
      const diff = st - ui.steerPos;
      const rate = 0.02 * 3.2;
      ui.steerPos += clamp(diff, -rate, rate);
      engine.driver.steer = ui.steerPos;
      // 转向灯自动联动（与仿真小脑 set_steer 同口径：|steer|>0.25）
      const wantTurn = ui.steerPos > 0.25 ? 'R' : ui.steerPos < -0.25 ? 'L' : 'OFF';
      if (wantTurn !== ui.autoTurn) {
        ui.autoTurn = wantTurn;
        if (!ui.voiceTurnLock) engine.brain.setTurn(wantTurn, engine.now);
      }
      engine.step(20);
      acc -= 20;
      // 轨迹采样
      if (engine.now - ui.trailAt >= 120) {
        ui.trailAt = engine.now;
        const p = engine.plant;
        const last = ui.trail[ui.trail.length - 1];
        if (!last || Math.hypot(p.x - last[0], p.y - last[1]) > 0.02) ui.trail.push([p.x, p.y]);
        if (ui.trail.length > 900) ui.trail.shift();
      }
    }
    drawTopView(); drawSideView(); drawPhoneMap(); drawPhoneVideo();
    if (ts - lastDom > 90) { lastDom = ts; refreshDom(); }
    requestAnimationFrame(loop);
  }

  // 转向滑块：pointer 期间保持目标；键盘松开回正由 keyup 清 target
  const steerEl = $('#steerRange');
  steerEl.addEventListener('pointerdown', () => { ui._steerHeldByPointer = true; });
  window.addEventListener('pointerup', () => { ui._steerHeldByPointer = false; });
  window.addEventListener('keyup', (e) => {
    const k = e.key.toLowerCase();
    if ((k === 'a' || k === 'd' || e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !ui._steerHeldByPointer) {
      ui.steerTarget = 0; steerRange.value = 0;
    }
  });
  // 修正：键盘按下 A/D 时目标 ±1，松开回 0（在上面 keyup 处理）
  window.addEventListener('keydown', (e) => {
    const k = e.key.toLowerCase();
    if (k === 'a' || e.key === 'ArrowLeft') { ui.steerTarget = -1; steerRange.value = -100; }
    if (k === 'd' || e.key === 'ArrowRight') { ui.steerTarget = 1; steerRange.value = 100; }
  });

  // ============================ 启动 ============================
  initGauge();
  initIO();
  applyFaults();
  engine.log('sys', '仿真平台就绪：小车端 + 家长端 + 协议监视器 + 故障注入');
  requestAnimationFrame(loop);
})();
