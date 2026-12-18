/* 干杯一号 · 整车仿真台 —— UI 层（渲染 + 交互） */
(function () {
  'use strict';
  const G = window.GB;
  const D = window.GB_DATA || null;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const fmtT = (ms) => (ms / 1000).toFixed(2);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  const engine = new G.Engine();
  window.__sim = engine;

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
    pjTab: 'overview', featFilter: 'all',
  };

  // ============================ 音频（合成引擎声 / 喇叭） ============================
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
    $('#btnSound').textContent = ui.sound ? '声音：开' : '声音：关';
    if (ui.sound && sfx.ctx && sfx.ctx.state === 'suspended') sfx.ctx.resume();
  });

  // ============================ 事件订阅 ============================
  engine.on((type, data) => {
    if (type === 'frame') onFrame(data);
    else if (type === 'event') onEvent(data);
    else if (type === 'talk') { ui.talkOn = !!data; $('#phTalkState').textContent = ui.talkOn ? '对讲中…（小车端 TALK_BTN）' : '对讲空闲'; $('#phTalkState').classList.toggle('on', ui.talkOn); }
    else if (type === 'offline') phLog('小脑离线（3 个心跳周期无有效帧）');
    else if (type === 'ack_timeout') phLog('可靠重发超时：' + data);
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
    const arrow = f.dir === 'down' ? '脑→小' : '小→脑';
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
    if (!b.dataset.f) return;
    ui.protoFilter = b.dataset.f;
    $$('.pf-btn').forEach((x) => { if (x.dataset.f) x.classList.toggle('active', x === b); });
  }));
  $('#btnProtoPause').addEventListener('click', (e) => {
    ui.protoPaused = !ui.protoPaused;
    e.target.textContent = ui.protoPaused ? '继续' : '暂停';
  });
  $('#btnProtoClear').addEventListener('click', () => { protoList.innerHTML = ''; });

  // 手动发帧
  const rawInput = $('#rawFrame');
  function sendRaw() {
    const v = rawInput.value.trim();
    if (!v) return;
    engine.sendRawFromBrain(v);
    rawInput.value = '';
  }
  $('#btnRawSend').addEventListener('click', sendRaw);
  rawInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') sendRaw(); });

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
  const btnEbrk = $('#btnEbrk');
  btnEbrk.addEventListener('pointerdown', (e) => { e.preventDefault(); engine.cerebellum.btn.ebrk = true; btnEbrk.classList.add('on'); });
  const ebrkUp = () => { engine.cerebellum.btn.ebrk = false; btnEbrk.classList.remove('on'); };
  btnEbrk.addEventListener('pointerup', ebrkUp);
  btnEbrk.addEventListener('pointerleave', ebrkUp);
  btnEbrk.addEventListener('pointercancel', ebrkUp);

  const steerRange = $('#steerRange');
  steerRange.addEventListener('input', () => { ui.steerTarget = parseInt(steerRange.value, 10) / 100; });
  $('#btnSteerCenter').addEventListener('click', () => { ui.steerTarget = 0; steerRange.value = 0; });

  $('#btnLight').addEventListener('click', () => engine.brain.setLight(!engine.brain.light, engine.now));
  $('#btnStrip').addEventListener('click', () => {
    const b = engine.brain;
    if (b.strip) b.setStrip(0, 0xFFFFFF, 100, engine.now);
    else b.setStrip(1, 0xFF3020, 100, engine.now);
  });
  $('#btnMute').addEventListener('click', () => engine.brain.setMute(!engine.brain.mute, engine.now));

  $$('.seat-btn').forEach((b) => b.addEventListener('click', () => {
    engine.plant.seatKg = parseInt(b.dataset.kg, 10);
    $$('.seat-btn').forEach((x) => x.classList.toggle('active', x === b));
    const w = $('#seatWarn');
    if (engine.plant.seatKg > 15) { w.classList.add('over'); w.textContent = '超载：SSF(30kg)=1.00 < 1.1 → 禁止载人（仅演示保护/稳定性提示）'; }
    else { w.classList.remove('over'); w.textContent = 'SSF(15kg)=1.23 · 禁载 >15kg（SSF 30kg=1.00 < 1.1）'; }
  }));

  window.addEventListener('keydown', (e) => {
    if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT')) return;
    const k = e.key.toLowerCase();
    if (k === 'w' || e.key === 'ArrowUp') { ui.keys.w = true; e.preventDefault(); }
    else if (k === 's' || e.key === 'ArrowDown') { ui.keys.s = true; e.preventDefault(); }
    else if (k === 'a' || e.key === 'ArrowLeft') { ui.keys.a = true; ui.steerTarget = -1; steerRange.value = -100; e.preventDefault(); }
    else if (k === 'd' || e.key === 'ArrowRight') { ui.keys.d = true; ui.steerTarget = 1; steerRange.value = 100; e.preventDefault(); }
    else if (e.key === ' ') { e.preventDefault(); if (!e.repeat) { if (engine.brain.ebrk) engine.brain.releaseEbrake(engine.now); else engine.brain.remoteEbrake(engine.now); } }
    else if (k === 'l') { engine.brain.setLight(!engine.brain.light, engine.now); }
    else if (k === 'm') { engine.brain.setMute(!engine.brain.mute, engine.now); }
  });
  window.addEventListener('keyup', (e) => {
    const k = e.key.toLowerCase();
    if (k === 'w' || e.key === 'ArrowUp') ui.keys.w = false;
    else if (k === 's' || e.key === 'ArrowDown') ui.keys.s = false;
    else if (k === 'a' || e.key === 'ArrowLeft') { ui.keys.a = false; if (!ui.keys.d && !ui._steerHeldByPointer) { ui.steerTarget = 0; steerRange.value = 0; } }
    else if (k === 'd' || e.key === 'ArrowRight') { ui.keys.d = false; if (!ui.keys.a && !ui._steerHeldByPointer) { ui.steerTarget = 0; steerRange.value = 0; } }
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
    voiceLine('', '识别原文：<b>' + esc(raw) + '</b>');
    const now = engine.now;
    let hit = null;
    if (!ui.voiceAwake) {
      if (text.indexOf('干杯') >= 0) {
        ui.voiceAwake = true; ui.voiceAwakeUntil = now + 3000;
        const m = G.VOICE.match(text);
        if (m) { hit = m; ui.voiceAwake = false; voiceLine('hit', '命中唤醒词「干杯」→ 一句话连说：唤醒与指令同时成立'); }
        else voiceLine('hit', '命中唤醒词「干杯」→ 已唤醒，窗口 3.0s');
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
      voiceLine('hit', '规则命中：关键词「' + esc(hit.kw) + '」→ 指令 <b>' + hit.cmd + (hit.param ? ' ' + hit.param : '') + '</b>（否定过滤通过）');
      execVoice(hit);
    } else if (text.indexOf('干杯') >= 0) {
      /* 唤醒成功，等待指令 */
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
    voiceLine('', '→ 大脑下发协议帧（见串口协议监视器）');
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
  function roundedRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y); ctx.closePath();
  }

  // ---- 顶视图 ----
  function drawTopView() {
    const cv = $('#topView');
    const rect = cv.getBoundingClientRect();
    if (!rect.width) return;
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    const p = engine.plant, c = engine.cerebellum;
    const SCALE = 64;
    const cx = w / 2, cy = h * 0.56;
    ctx.fillStyle = '#0b0d10'; ctx.fillRect(0, 0, w, h);
    const a = -Math.PI / 2 - p.heading;
    ctx.save();
    ctx.translate(cx, cy); ctx.rotate(a); ctx.scale(SCALE, SCALE); ctx.translate(-p.x, -p.y);
    const x0 = Math.floor((p.x - 14) / 2) * 2, x1 = p.x + 14;
    const y0 = Math.floor((p.y - 14) / 2) * 2, y1 = p.y + 14;
    ctx.lineWidth = 1 / SCALE; ctx.strokeStyle = 'rgba(120,140,170,.08)';
    ctx.beginPath();
    for (let gx = x0; gx <= x1; gx += 2) { ctx.moveTo(gx, y0); ctx.lineTo(gx, y1); }
    for (let gy = y0; gy <= y1; gy += 2) { ctx.moveTo(x0, gy); ctx.lineTo(x1, gy); }
    ctx.stroke();
    ctx.strokeStyle = 'rgba(199,154,62,.22)'; ctx.lineWidth = 0.06;
    ctx.beginPath(); ctx.arc(0, 0, 2.6, 0, Math.PI * 2); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-2.2, 0); ctx.lineTo(2.2, 0); ctx.stroke();
    for (const [ox, oy] of [[6, 4], [-6, 4], [6, -4], [-6, -4], [0, 9], [0, -9], [11, 0], [-11, 0]]) {
      ctx.fillStyle = '#c9781e';
      ctx.beginPath(); ctx.arc(ox, oy, 0.16, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,.6)';
      ctx.beginPath(); ctx.arc(ox, oy, 0.055, 0, Math.PI * 2); ctx.fill();
    }
    if (ui.trail.length > 1) {
      ctx.strokeStyle = 'rgba(199,154,62,.5)'; ctx.lineWidth = 0.07; ctx.lineJoin = 'round'; ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(ui.trail[0][0], ui.trail[0][1]);
      for (let i = 1; i < ui.trail.length; i++) ctx.lineTo(ui.trail[i][0], ui.trail[i][1]);
      ctx.stroke();
    }
    ctx.restore();

    // 车（车头朝上）
    const s = SCALE;
    ctx.save();
    ctx.translate(cx, cy);
    if (Math.abs(p.speed) > 6) {
      ctx.strokeStyle = 'rgba(255,255,255,.08)'; ctx.lineWidth = 1.2;
      for (let i = 0; i < 6; i++) {
        const lx = ((i * 53 + (engine.now * 0.2) % 53) % (w * 0.6)) - w * 0.3;
        ctx.beginPath(); ctx.moveTo(lx, h * 0.42 + (i % 3) * 14); ctx.lineTo(lx, h * 0.42 + 22 + (i % 3) * 14); ctx.stroke();
      }
    }
    if (c.stripMode > 0) {
      const col = '#' + (c.stripColor >>> 0).toString(16).padStart(6, '0');
      ctx.save();
      ctx.strokeStyle = col; ctx.globalAlpha = 0.75; ctx.lineWidth = 2.4;
      roundedRect(ctx, -0.42 * s, -0.58 * s, 0.84 * s, 1.06 * s, 10); ctx.stroke();
      ctx.restore();
    }
    if (c.light) {
      for (const sd of [-1, 1]) {
        const g = ctx.createLinearGradient(0, -0.68 * s, 0, -2.6 * s);
        g.addColorStop(0, 'rgba(240,230,190,.30)'); g.addColorStop(1, 'rgba(240,230,190,0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.moveTo(sd * 0.16 * s, -0.62 * s);
        ctx.lineTo(sd * 0.16 * s + sd * 0.12 * s, -0.62 * s);
        ctx.lineTo(sd * 0.55 * s + sd * 0.16 * s, -2.5 * s);
        ctx.lineTo(sd * 0.55 * s - sd * 0.2 * s, -2.5 * s);
        ctx.closePath(); ctx.fill();
      }
    }
    if (c.brakeLight > 0) {
      const alpha = 0.22 + 0.55 * (c.brakeLight / 255);
      const g = ctx.createRadialGradient(0, 0.66 * s, 2, 0, 0.66 * s, 0.6 * s);
      g.addColorStop(0, 'rgba(230,60,70,' + alpha + ')'); g.addColorStop(1, 'rgba(230,60,70,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0.66 * s, 0.6 * s, 0, Math.PI * 2); ctx.fill();
    }
    if (Math.abs(c.motor) > 1) {
      const k = Math.abs(c.motor) / 100;
      for (const sd of [-1, 1]) {
        const g = ctx.createRadialGradient(sd * 0.135 * s, 0.86 * s, 1, sd * 0.135 * s, 0.86 * s, 0.22 * s);
        g.addColorStop(0, 'rgba(100,170,235,' + (0.3 + 0.45 * k) + ')'); g.addColorStop(1, 'rgba(100,170,235,0)');
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(sd * 0.135 * s, 0.86 * s, 0.22 * s, 0, Math.PI * 2); ctx.fill();
      }
    }
    const tireL = 0.356 * s, tireW = 0.14 * s;
    const wheels = [
      { x: -0.45 * s, y: -0.5 * s, steer: ui.steerPos }, { x: 0.45 * s, y: -0.5 * s, steer: ui.steerPos },
      { x: -0.45 * s, y: 0.5 * s, steer: 0 }, { x: 0.45 * s, y: 0.5 * s, steer: 0 },
    ];
    for (const wd of wheels) {
      ctx.save(); ctx.translate(wd.x, wd.y); ctx.rotate(wd.steer * 25 * Math.PI / 180);
      ctx.fillStyle = '#0b0c0f'; roundedRect(ctx, -tireW / 2, -tireL / 2, tireW, tireL, 3); ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,.10)'; ctx.lineWidth = 1; roundedRect(ctx, -tireW / 2, -tireL / 2, tireW, tireL, 3); ctx.stroke();
      ctx.save(); ctx.rotate(p.wheelRot);
      ctx.strokeStyle = '#c79a3e'; ctx.lineWidth = 1.3;
      for (let i = 0; i < 5; i++) { const ang = i * Math.PI * 2 / 5; ctx.beginPath(); ctx.moveTo(Math.cos(ang) * 2, Math.sin(ang) * 2); ctx.lineTo(Math.cos(ang) * tireL * 0.32, Math.sin(ang) * tireL * 0.32); ctx.stroke(); }
      ctx.restore();
      ctx.restore();
    }
    // 车身
    ctx.fillStyle = '#b31722';
    ctx.beginPath();
    ctx.moveTo(0, -0.74 * s); ctx.lineTo(0.17 * s, -0.44 * s); ctx.lineTo(0.18 * s, -0.2 * s);
    ctx.lineTo(-0.18 * s, -0.2 * s); ctx.lineTo(-0.17 * s, -0.44 * s); ctx.closePath(); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,.07)';
    ctx.beginPath(); ctx.moveTo(0, -0.74 * s); ctx.lineTo(0.17 * s, -0.44 * s); ctx.lineTo(0, -0.44 * s); ctx.closePath(); ctx.fill();
    for (const sd of [-1, 1]) {
      ctx.fillStyle = '#9c131d';
      ctx.beginPath();
      ctx.moveTo(sd * 0.2 * s, -0.16 * s); ctx.lineTo(sd * 0.36 * s, -0.1 * s); ctx.lineTo(sd * 0.36 * s, 0.36 * s);
      ctx.lineTo(sd * 0.25 * s, 0.44 * s); ctx.lineTo(sd * 0.2 * s, 0.44 * s); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = 'rgba(91,155,216,.75)'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(sd * 0.33 * s, 0.02 * s); ctx.lineTo(sd * 0.33 * s, 0.26 * s); ctx.stroke();
    }
    ctx.fillStyle = '#7c0f18';
    roundedRect(ctx, -0.2 * s, -0.24 * s, 0.4 * s, 0.56 * s, 4); ctx.fill();
    ctx.fillStyle = '#b31722';
    ctx.beginPath();
    ctx.moveTo(-0.13 * s, 0.3 * s); ctx.lineTo(0.13 * s, 0.3 * s); ctx.lineTo(0.16 * s, 0.42 * s); ctx.lineTo(0.1 * s, 0.66 * s);
    ctx.lineTo(-0.1 * s, 0.66 * s); ctx.lineTo(-0.16 * s, 0.42 * s); ctx.closePath(); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.font = 'bold ' + Math.round(0.17 * s) + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText('H', 0, 0.48 * s);
    ctx.fillStyle = '#c41c27';
    for (const sd of [-1, 1]) {
      ctx.beginPath(); ctx.moveTo(sd * 0.15 * s, 0.42 * s); ctx.lineTo(sd * 0.25 * s, 0.4 * s); ctx.lineTo(sd * 0.21 * s, 0.72 * s); ctx.lineTo(sd * 0.12 * s, 0.66 * s); ctx.closePath(); ctx.fill();
    }
    ctx.fillStyle = '#c79a3e';
    roundedRect(ctx, -0.11 * s, 0.02 * s, 0.22 * s, 0.1 * s, 3); ctx.fill();
    ctx.strokeStyle = '#c79a3e'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(0, -0.72 * s); ctx.lineTo(0, -0.26 * s); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, -0.72 * s); ctx.lineTo(0.11 * s, -0.44 * s); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, -0.72 * s); ctx.lineTo(-0.11 * s, -0.44 * s); ctx.stroke();
    const blink = Math.floor(engine.now / 200) % 2 === 0;
    const turn = c.turn || 'OFF';
    if (turn === 'L' && blink) { ctx.fillStyle = '#e0a43a'; ctx.beginPath(); ctx.arc(-0.36 * s, -0.06 * s, 3.2, 0, Math.PI * 2); ctx.fill(); }
    if (turn === 'R' && blink) { ctx.fillStyle = '#e0a43a'; ctx.beginPath(); ctx.arc(0.36 * s, -0.06 * s, 3.2, 0, Math.PI * 2); ctx.fill(); }
    if (c.brakeLight > 0) {
      ctx.fillStyle = 'rgba(240,80,90,' + (0.4 + 0.6 * c.brakeLight / 255) + ')';
      ctx.fillRect(-0.1 * s, 0.67 * s, 0.2 * s, 2.4);
    }
    if (engine.plant.seatKg > 0) {
      ctx.fillStyle = '#c79a3e'; ctx.beginPath(); ctx.arc(0, 0.1 * s, 0.115 * s, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#1b2230'; ctx.beginPath(); ctx.arc(0, 0.065 * s, 0.07 * s, Math.PI, 0); ctx.fill();
    }
    ctx.restore();

    ctx.fillStyle = 'rgba(140,155,175,.55)'; ctx.font = '11px "Segoe UI", sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
    ctx.fillText('世界坐标 1 格 = 2 m · 摄像机随车旋转', 12, h - 10);
    ctx.textAlign = 'right';
    ctx.fillText('x=' + p.x.toFixed(1) + 'm  y=' + p.y.toFixed(1) + 'm  朝向 ' + Math.round(((p.heading * 180 / Math.PI) % 360 + 360) % 360) + '°', w - 12, h - 10);
  }

  // ---- 侧视图 ----
  function drawSideView() {
    const cv = $('#sideView');
    const rect = cv.getBoundingClientRect();
    if (!rect.width) return;
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    const p = engine.plant, c = engine.cerebellum;
    const S = 105;
    const gx = w * 0.5 - 0.5 * S, gy = h - 16;
    const X = (m) => gx + m * S, Z = (m) => gy - m * S;
    ctx.fillStyle = '#0b0d10'; ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = 'rgba(120,140,170,.22)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(w, gy); ctx.stroke();
    for (const wx of [0, 1.0]) {
      const cx = X(wx), cy = Z(0.178), r = 0.178 * S;
      ctx.fillStyle = '#0b0c0f'; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,.12)'; ctx.stroke();
      ctx.save(); ctx.translate(cx, cy); ctx.rotate(p.wheelRot);
      ctx.strokeStyle = '#c79a3e'; ctx.lineWidth = 2;
      for (let i = 0; i < 5; i++) { const a = i * Math.PI * 2 / 5; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(a) * r * 0.72, Math.sin(a) * r * 0.72); ctx.stroke(); }
      ctx.fillStyle = '#c79a3e'; ctx.beginPath(); ctx.arc(0, 0, 2.6, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }
    const poly = (pts, fill) => {
      ctx.beginPath(); ctx.moveTo(X(pts[0][0]), Z(pts[0][1]));
      for (let i = 1; i < pts.length; i++) ctx.lineTo(X(pts[i][0]), Z(pts[i][1]));
      ctx.closePath(); ctx.fillStyle = fill; ctx.fill();
    };
    poly([[0.8, 0.17], [1.25, 0.17], [1.1, 0.4], [0.8, 0.47]], '#b31722');
    poly([[0.3, 0.16], [0.85, 0.16], [0.85, 0.34], [0.6, 0.34], [0.3, 0.28]], '#9c131d');
    poly([[-0.12, 0.4], [0.19, 0.4], [0.19, 0.64], [-0.07, 0.64]], '#b31722');
    poly([[0.17, 0.7], [0.24, 0.7], [0.24, 0.99], [0.15, 0.99]], '#c41c27');
    poly([[-0.165, 0.64], [0.075, 0.64], [-0.095, 1.0], [-0.17, 0.88]], '#8f1019');
    poly([[0.245, 0.35], [0.285, 0.35], [0.285, 0.76], [0.245, 0.76]], '#6d262a');
    poly([[0.24, 0.76], [0.29, 0.76], [0.288, 0.826], [0.248, 0.826]], '#7a2c30');
    poly([[0.27, 0.35], [0.58, 0.35], [0.58, 0.39], [0.27, 0.39]], '#6d262a');
    if (c.light) { ctx.fillStyle = 'rgba(240,230,190,.95)'; ctx.beginPath(); ctx.arc(X(1.16), Z(0.24), 3, 0, Math.PI * 2); ctx.fill(); }
    if (c.brakeLight > 0) { ctx.fillStyle = 'rgba(240,80,90,' + (0.4 + 0.6 * c.brakeLight / 255) + ')'; ctx.fillRect(X(-0.12), Z(0.56), 2.6, 7); }
    if (Math.abs(c.motor) > 1) { ctx.fillStyle = 'rgba(100,170,235,.85)'; ctx.beginPath(); ctx.arc(X(-0.19), Z(0.3), 3.6 + Math.abs(c.motor) / 26, 0, Math.PI * 2); ctx.fill(); }
    if (p.seatKg > 0) {
      poly([[0.3, 0.39], [0.42, 0.39], [0.44, 0.72], [0.33, 0.74]], '#3a465c');
      ctx.fillStyle = '#c79a3e'; ctx.beginPath(); ctx.arc(X(0.36), Z(0.82), 0.105 * S, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#1b2230'; ctx.fillRect(X(0.38), Z(0.86), 0.06 * S, 0.05 * S);
    }
    ctx.setLineDash([4, 4]); ctx.strokeStyle = 'rgba(199,154,62,.55)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(X(-0.2), Z(0.968)); ctx.lineTo(X(1.3), Z(0.968)); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = 'rgba(199,154,62,.85)'; ctx.font = '10px "Segoe UI", sans-serif'; ctx.textAlign = 'left';
    ctx.fillText('顶杆下缘 968 mm', X(0.96), Z(0.968) - 4);
    if (p.seatKg > 0) { ctx.fillStyle = 'rgba(150,165,185,.9)'; ctx.fillText('头顶 ≈ 925 mm', X(0.52), Z(0.86)); }
  }

  // ---- 家长端地图 ----
  function drawPhoneMap() {
    const cv = $('#phMap');
    const rect = cv.getBoundingClientRect();
    if (!rect.width) return;
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    const p = engine.plant;
    const S = 7;
    ctx.fillStyle = '#0a1018'; ctx.fillRect(0, 0, w, h);
    ctx.save();
    ctx.translate(w / 2, h / 2);
    ctx.strokeStyle = 'rgba(90,130,180,.14)'; ctx.lineWidth = 1;
    for (let i = -20; i <= 20; i++) { ctx.beginPath(); ctx.moveTo(i * 2 * S, -h); ctx.lineTo(i * 2 * S, h); ctx.stroke(); ctx.beginPath(); ctx.moveTo(-w, i * 2 * S); ctx.lineTo(w, i * 2 * S); ctx.stroke(); }
    if (ui.trail.length > 1) {
      ctx.strokeStyle = 'rgba(70,168,115,.85)'; ctx.lineWidth = 2; ctx.lineJoin = 'round';
      ctx.beginPath();
      for (let i = 0; i < ui.trail.length; i++) {
        const tx = (ui.trail[i][0] - p.x) * S, ty = (ui.trail[i][1] - p.y) * S;
        if (i === 0) ctx.moveTo(tx, ty); else ctx.lineTo(tx, ty);
      }
      ctx.stroke();
    }
    ctx.save(); ctx.rotate(p.heading + Math.PI / 2);
    ctx.fillStyle = '#e54856';
    ctx.beginPath(); ctx.moveTo(0, -8); ctx.lineTo(5.5, 6); ctx.lineTo(0, 3); ctx.lineTo(-5.5, 6); ctx.closePath(); ctx.fill();
    ctx.restore();
    ctx.restore();
  }

  // ---- 视频占位 ----
  function drawPhoneVideo() {
    const cv = $('#phVideo');
    const rect = cv.getBoundingClientRect();
    if (!rect.width) return;
    const { ctx, w, h } = fitCanvas(cv, rect.width, rect.height);
    ctx.fillStyle = '#090b0e'; ctx.fillRect(0, 0, w, h);
    const t = engine.now / 1000;
    const g = ctx.createRadialGradient(w * (0.5 + 0.3 * Math.sin(t * 0.7)), h * 0.5, 4, w * 0.5, h * 0.5, w * 0.7);
    g.addColorStop(0, 'rgba(40,66,96,.45)'); g.addColorStop(1, 'rgba(9,11,14,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(150,165,185,.6)'; ctx.font = '11px "Segoe UI", sans-serif'; ctx.textAlign = 'center';
    ctx.fillText('摄像头未接入 · 视频占位（CSI / 4G 待实车）', w / 2, h / 2 + 4);
    ctx.textAlign = 'left'; ctx.fillStyle = 'rgba(229,72,86,.9)';
    if (Math.floor(t) % 2 === 0) { ctx.beginPath(); ctx.arc(9, 10, 3, 0, Math.PI * 2); ctx.fill(); }
    ctx.fillStyle = 'rgba(190,200,215,.8)'; ctx.font = '10px monospace';
    ctx.fillText('REC ' + fmtT(engine.now), 17, 13);
  }

  // ============================ 仪表 ============================
  const GAUGE = { cx: 110, cy: 100, r: 82, a0: 152.7, sweep: 234.6, max: 15 };
  function initGauge() {
    const rad = (d) => d * Math.PI / 180;
    const p0 = [GAUGE.cx + GAUGE.r * Math.cos(rad(GAUGE.a0)), GAUGE.cy + GAUGE.r * Math.sin(rad(GAUGE.a0))];
    const p1 = [GAUGE.cx + GAUGE.r * Math.cos(rad(GAUGE.a0 + GAUGE.sweep)), GAUGE.cy + GAUGE.r * Math.sin(rad(GAUGE.a0 + GAUGE.sweep))];
    const d = 'M ' + p0[0].toFixed(1) + ' ' + p0[1].toFixed(1) + ' A ' + GAUGE.r + ' ' + GAUGE.r + ' 0 1 1 ' + p1[0].toFixed(1) + ' ' + p1[1].toFixed(1);
    $('#gaugeBg').setAttribute('d', d);
    const arc = $('#gaugeArc');
    arc.setAttribute('d', d);
    GAUGE.len = GAUGE.r * rad(GAUGE.sweep);
    arc.setAttribute('stroke-dasharray', GAUGE.len.toFixed(1));
    arc.setAttribute('stroke-dashoffset', GAUGE.len.toFixed(1));
    let html = '';
    for (let k = 0; k <= 15; k++) {
      const ang = rad(GAUGE.a0 + GAUGE.sweep * k / 15);
      const r1 = GAUGE.r - 9, r2 = GAUGE.r - (k % 5 === 0 ? 16 : 13);
      html += '<line x1="' + (GAUGE.cx + r1 * Math.cos(ang)).toFixed(1) + '" y1="' + (GAUGE.cy + r1 * Math.sin(ang)).toFixed(1) +
        '" x2="' + (GAUGE.cx + r2 * Math.cos(ang)).toFixed(1) + '" y2="' + (GAUGE.cy + r2 * Math.sin(ang)).toFixed(1) +
        '" stroke="rgba(150,165,185,.4)" stroke-width="' + (k % 5 === 0 ? 1.6 : 1) + '"/>';
    }
    $('#gaugeTicks').innerHTML = html;
    const needle = $('#gaugeNeedle');
    needle.setAttribute('x1', GAUGE.cx); needle.setAttribute('y1', GAUGE.cy);
    needle.setAttribute('x2', GAUGE.cx); needle.setAttribute('y2', GAUGE.cy - 64);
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
    prot.innerHTML = '<div class="bitrow" id="ioBits"></div><div id="ioProtLines"></div>';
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
    const p = engine.plant, c = engine.cerebellum, adc = p.adc;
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

    const si = c.stepInfo;
    const reasons = [];
    if (si.failsafe) reasons.push('失效安全');
    if (si.ebrk) reasons.push('急刹 EBRK');
    if (si.brakeCmd) reasons.push('BRAKE 命令');
    if (si.brake > G.BRAKE_PEDAL_DEADZONE_PCT) reasons.push('物理刹车 ' + si.brake + '%');
    if (si.faults & G.PROT.POWER_CUT_MASK) reasons.push('保护故障 0x' + (si.faults & 15).toString(16).toUpperCase());
    if (!(si.faults & G.PROT.POWER_CUT_MASK) && !reasons.length && si.awaitZero && si.throttle > G.THROTTLE_ZERO_DEADZONE_PCT) reasons.push('等油门回零');
    const head = '输入: 油门 <span class="hl">' + si.throttle + '%</span> · 刹车 ' + si.brake + '% · 档位 ' + gearLabel(si.gear) + ' · 轮速 ' + si.wheel + ' km/h<br>' +
      '安全门: failsafe=' + si.failsafe + ' ebrk=' + si.ebrk + ' brake_cmd=' + si.brakeCmd + ' 故障=0x' + si.faults.toString(16).toUpperCase() + ' await_zero=' + si.awaitZero + '<br>';
    if (reasons.length) {
      $('#ioPwm').innerHTML = '<div class="pwm-steps">' + head + '<span class="cut">→ 输出 PWM = 0（' + reasons.join(' / ') + '）</span></div>';
    } else {
      const limit = si.limit;
      let capped = Math.trunc(si.throttle * limit / G.PWM_FULL_SPEED_KPH);
      if (capped > 100) capped = 100;
      const margin = limit > 0 ? (limit - si.wheel) / limit : 0;
      $('#ioPwm').innerHTML = '<div class="pwm-steps">' + head +
        '① capped = trunc(' + si.throttle + ' × ' + limit + ' / 12) = ' + capped + '%<br>' +
        '② 轮速闭环 margin = (' + limit + ' − ' + si.wheel + ') / ' + limit + ' = ' + margin.toFixed(2) +
        (margin <= 0 ? ' → <span class="cut">超速断油</span>' : margin < 0.5 ? ' (&lt;0.5 线性收油 ×' + (margin * 2).toFixed(2) + ')' : ' (≥0.5 不收油)') + '<br>' +
        (si.gear === -1 ? '③ R 档取负 ' : '') +
        '→ 输出 PWM = <span class="out">' + si.motor + '%</span>（ESC 脉宽 ' + (1500 + si.motor * 5) + 'µs）</div>';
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
  $('#fjTicks').addEventListener('change', applyFaults);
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
    fj.slope.value = 0; $('#fjTicks').value = '8'; applyFaults();
    $$('.seat-btn').forEach((x) => x.classList.toggle('active', x.dataset.kg === '0'));
    $('#seatWarn').classList.remove('over');
    $('#seatWarn').textContent = 'SSF(15kg)=1.23 · 禁载 >15kg（SSF 30kg=1.00 < 1.1）';
    protoList.innerHTML = ''; eventList.innerHTML = '';
    engine.log('sys', '仿真已重置');
  });

  // ============================ 标签页 ============================
  $$('.tab-btn').forEach((b) => b.addEventListener('click', () => {
    $$('.tab-btn').forEach((x) => x.classList.toggle('active', x === b));
    $$('.tab-pane').forEach((p) => p.classList.toggle('active', p.id === 'pane-' + b.dataset.tab));
    if (b.dataset.tab === 'project') renderProject();
  }));

  // ============================ 项目资料（数据来自 project_data.js） ============================
  function tb(head, rows) {
    let h = '<table class="tb"><thead><tr>' + head.map((c) => '<th>' + c + '</th>').join('') + '</tr></thead><tbody>';
    for (const r of rows) h += '<tr>' + r.map((c) => '<td>' + c + '</td>').join('') + '</tr>';
    return h + '</tbody></table>';
  }
  function featClass(sim) {
    const p = sim.split(' ')[0];
    return p === '仿真' ? 'sim' : p === '部分' ? 'part' : p === '占位' ? 'ph' : p === '未实现' ? 'no' : 'doc';
  }
  const FEAT_TAG = { sim: '已仿真', part: '部分', ph: '占位', no: '未实现', doc: '结构/文档' };
  const PJ = {};
  function buildProject() {
    if (!D) return;
    // ---------- 总览 ----------
    PJ.overview = `
      <div class="kpis">
        <div class="kpi"><label>整车结构 CAD</label><b>v0.3</b><small>238 实体 / 17 组</small></div>
        <div class="kpi"><label>整包络 mm</label><b>1481×988×1006</b><small>离地 100</small></div>
        <div class="kpi"><label>整备质量 kg</label><b>33.2</b><small>不含电池/外观壳 ✓ · 含壳 35.3</small></div>
        <div class="kpi"><label>测试</label><b>72 + 71</b><small>Python / 固件 native</small></div>
      </div>
      <div class="pj-grid">
        <div class="pj-box">
          <div class="pj-h">系统架构（真实信号链路）</div>
          <div class="arch">
            <div class="arch-box app"><b>应用层</b><span>小车端仪表 / 家长端（密码门 + session cookie）</span></div>
            <div class="arch-arrow">WebSocket ▼</div>
            <div class="arch-box brain"><b>大脑 · 树莓派 4B（twin_server.py / brain.py）</b><span>Brain 决策状态机 · 语音（干杯助手 MCP / vosk 规则）· 心跳 1s · 离线检测 3× · EBRK 100ms×2s / GEAR 250ms×1s 可靠重发 · 滚动序号防重放 · 登录限速 10 次/60s</span></div>
            <div class="arch-arrow">UART 115200 ▼ 帧 <code>#CMD:参数;CK:CRC8</code></div>
            <div class="arch-box cere"><b>小脑 · Arduino Mega 2560（main.cpp）</b><span>协议解析 · compute_motor_pwm（物理刹车 &gt; 急刹 &gt; 失效安全 &gt; 档位限速 &gt; 轮速闭环）· 保护判定（30ms 确认 / 迟滞 / 锁存）· 硬件看门狗 250ms · STAT 10Hz · 序号防重放</span></div>
            <div class="arch-arrow">HAL ▼（hal_mega.cpp / hal_sim.cpp）</div>
            <div class="arch-box"><b>执行层</b><span>D9 ESC（50Hz 1000–2000µs）· D2 大灯 · D3 刹车灯 PWM · D4/D5 转向灯 · D11 WS2812B · D21 轮速霍尔 · D22 急停回读 · D23–D27 按钮 · A0–A5 传感器（经传感器保护板）</span></div>
          </div>
        </div>
        <div class="pj-box">
          <div class="pj-h">车体结构 CAD v0.3（check 全部通过）</div>
          ${tb(['项', '值'], [
            ['整包络', '1481 × 988 × 1006 mm（长 × 宽 × 高）'],
            ['轴距 / 轮距', '1000 / 900 mm（由四轮圆心实测）'],
            ['最小离地', '100 mm（电池仓底面最低）'],
            ['车轮', '14 寸充气轮 Ø356×80，5 金辐条'],
            ['车架', '6061-T6 方管 30×30×2.0；纵梁 80kg 弯曲 σ=50.0 ≤ 80 MPa'],
            ['质量', '整车 40.3 kg；不含电池不含外观壳 33.2 ✓；含可拆外观壳 35.3（超 0.3 WARN）'],
            ['稳定性 SSF', '15kg → 1.23 ✓；30kg → 1.00 ✗ → 禁载 &gt;15kg'],
            ['防滚架', '立柱 Ø25×1.5 @ x=205 y±175 z 160–980；顶杆上缘 992；斜撑落 x=−85'],
            ['核对', '跨组干涉 0（23 对白名单设计接触）；转向 ±25° 无碰撞'],
          ])}
          <div class="pj-imgs">
            <img src="../../media/images/vehicle_structure/hero_rr.png" alt="CAD v0.3 后右" onerror="this.style.display='none'">
            <img src="../../media/images/vehicle_structure/hero_side.png" alt="CAD v0.3 侧视" onerror="this.style.display='none'">
          </div>
        </div>
      </div>
      <p class="pj-note">本页仿真内核镜像自仓库真实代码（常量与判定顺序一致）；物理量为简化模型（单质点纵向 + 自行车转向），用于验证逻辑，不构成安全认证。真车零真机验证。</p>`;

    // ---------- 功能矩阵（函数：随筛选条件重建） ----------
    PJ.features = () => {
    const feats = D.features.map((f) => ({ ...f, cls: featClass(f.sim) }));
    const cnt = { all: feats.length, sim: 0, part: 0, ph: 0, no: 0, doc: 0 };
    feats.forEach((f) => cnt[f.cls]++);
    const frows = feats.filter((f) => ui.featFilter === 'all' || f.cls === ui.featFilter).map((f) =>
      '<tr><td class="mono">' + esc(f.code) + '</td><td>' + esc(f.name) + '</td><td>' + esc(f.pri) + '</td><td>' + esc(f.desc) + '</td><td><span class="tag ' + f.cls + '">' + FEAT_TAG[f.cls] + '</span> ' + esc(f.sim.replace(/^[^·]*·\s*/, '')) + '</td></tr>');
    const ffBtn = (k, label) => '<button class="pf-btn' + (ui.featFilter === k ? ' active' : '') + '" data-ff="' + k + '">' + label + ' ' + cnt[k] + '</button>';
    return `
      <div class="feat-filter" id="featFilter">${ffBtn('all', '全部')}${ffBtn('sim', '已仿真')}${ffBtn('part', '部分')}${ffBtn('ph', '占位')}${ffBtn('no', '未实现')}${ffBtn('doc', '结构/文档')}</div>
      <table class="tb"><thead><tr><th>编号</th><th>功能</th><th>优先级</th><th>PRD 描述</th><th>在本页的呈现</th></tr></thead><tbody>${frows.join('')}</tbody></table>
      <p class="pj-note">数据来自 docs/product_requirements.md（${feats.length} 条）。「已仿真」= 本页可交互验证；「部分」= 仅上报/部分逻辑；「占位」= 界面占位无真实链路；「未实现」= 项目尚未做；「结构/文档」= 设计/计算/结构定义，见对应分页。</p>`;
    };

    // ---------- 协议 ----------
    const P = D.proto;
    PJ.protocol = `
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">下行命令（大脑 → 小脑）</div>${tb(['命令', '参数', '含义', '应答 / 重发'], P.down.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', '<span class="mono">' + esc(r[1]) + '</span>', esc(r[2]), esc(r[3])]))}</div>
        <div class="pj-box"><div class="pj-h">上行命令（小脑 → 大脑）</div>${tb(['命令', '参数', '含义', '示例'], P.up.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', '<span class="mono">' + esc(r[1]) + '</span>', esc(r[2]), '<span class="mono">' + esc(r[3]) + '</span>']))}</div>
        <div class="pj-box"><div class="pj-h">STAT 字段（顺序固定）</div>${tb(['字段', '单位', '来源'], P.stat.map((r) => [esc(r[0]), esc(r[1]), esc(r[2])]))}</div>
        <div class="pj-box"><div class="pj-h">保护故障位（protection.h）</div>${tb(['位', '名称', '条件', '动作', '恢复/备注'], P.faults.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', esc(r[1]), esc(r[2]), esc(r[3]), esc(r[4])]))}
          <div class="pj-note">确认窗 30ms；迟滞恢复；锁存后只能断电重启清除。BMS/硬件保护是主保护，固件是第二道防线。</div></div>
      </div>
      <div class="pj-h2">错误应答与静默丢弃</div>
      ${tb(['应答', '触发条件'], P.errors.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', esc(r[1])]))}
      <div class="pj-h2">规则摘要</div>
      <div class="pj-box">${P.rules.map((r) => '<div class="kvline"><span>' + esc(r) + '</span></div>').join('')}</div>
      <p class="pj-note">来源：docs/communication_protocol.md（V0.6）。可在「串口协议」页签用「手动发帧」直接验证任意命令与 CRC。</p>`;

    // ---------- 引脚 ----------
    const io = D.io;
    PJ.pins = `
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">大脑 · 树莓派 4B GPIO</div>${tb(['GPIO', '功能', '方向', '电平', '说明'], io.brain.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', esc(r[1] || ''), esc(r[2] || ''), esc(r[3] || ''), esc(r[4] || '')]))}</div>
        <div class="pj-box"><div class="pj-h">小脑 · Mega 输入（传感器 + 按钮）</div>${tb(['引脚', '信号', '类型', '说明', 'PRD'], io.megaIn.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', esc(r[1]), esc(r[2]), esc(r[3]), esc(r[4] || '')]))}</div>
        <div class="pj-box"><div class="pj-h">小脑 · Mega 输出（执行器 + 灯）</div>${tb(['引脚', '信号', '类型', '说明', 'PRD'], io.megaOut.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', esc(r[1]), esc(r[2]), esc(r[3]), esc(r[4] || '')]))}</div>
        <div class="pj-box"><div class="pj-h">小脑 · 通信与预留</div>${tb(['引脚', '信号', '说明'], io.megaComm.map((r) => ['<span class="mono">' + esc(r[0]) + '</span>', esc(r[1]), esc(r[2])]))}
          <div class="pj-h2">模拟输入保护（传感器保护板）</div>${tb(['信号', '保护', '说明'], (io.megaInProt || []).map((r) => [esc(r[0]), esc(r[1]), esc(r[2])]))}</div>
      </div>
      <p class="pj-note">来源：docs/hardware_io_map.md（接口契约 V0.2）。电平：树莓派 RX 必须经 UART 电平转换板（TXS0102DCT）；所有模拟地单点回 Arduino GND。</p>`;

    // ---------- 车体与质量 ----------
    const massRows = D.mass.map((r) => [esc(r[0]), '<span class="mono">' + r[1].toFixed(2) + '</span>', '<span class="mono">' + r[2].toFixed(0) + '</span>', '<span class="mono">' + r[3].toFixed(0) + '</span>']);
    const totalMass = D.mass.reduce((s, r) => s + r[1], 0);
    PJ.body = `
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">车体参数（CAD v0.3 · docs/chassis_design.md §6.1）</div>
          ${tb(['项', '值'], [
            ['包络', '1481 × 988 × 1006 mm'],
            ['轴距 / 轮距', '1000 / 900 mm'],
            ['离地', '100 mm（电池仓底面；前铲 148 / 侧箱 160 / 鼻锥 172）'],
            ['座垫安装面 / 座面', '350 / 390 mm；头枕顶 826'],
            ['防滚架', '立柱 x=205 y±175 z 160–980；顶杆上缘 992；下缘 968'],
            ['速度档位', 'D1–D4 = 4 / 6 / 9 / 12 km/h；R = 3 km/h（GB 6675.2-2025 3–6 岁档）'],
            ['制动', '机械线拉碟刹（140mm）为主制动；A1 物理刹车断动力；EBRK 最高优先级'],
            ['急停双通道', 'D22 软件急刹 + 自锁急停 / 30A 接触器硬件断电（安全继电器模块待选型）'],
            ['保护阈值', '低压 &lt;21.0V · 过流 ≥28A · 过温 ≥75℃ · 传感器越界 → 断动力（恢复 22.0/25.0/70）'],
            ['失效安全', '3s 无有效链路命令断动力；恢复需油门回零（≤5%）'],
            ['看门狗', '硬件 250ms 复位 MCU'],
            ['人机工程缺口', '140mm 碟刹拉线张力 117–175 N，3 岁儿童踩不动 → 校核完成前不得载人'],
          ])}
        </div>
        <div class="pj-box"><div class="pj-h">质量表（vehicle_layout.MASS_TABLE · 估算）</div>
          ${tb(['部件', 'kg', 'cx', 'cz'], massRows)}
          <div class="kvline"><span>合计（含电池 + 外观壳）</span><b>${totalMass.toFixed(2)} kg</b></div>
          <div class="kvline"><span>不含电池不含外观壳</span><b class="good">${(totalMass - 5.0 - 2.1).toFixed(1)} kg ≤ 35 ✓</b></div>
          <div class="kvline"><span>含可拆外观壳（不含电池）</span><b class="bad">35.3 kg（+0.3 WARN）</b></div>
          <div class="pj-note">SSF = 轮距 / (2 × 重心高)：15kg → 1.23 ✓；30kg → 1.00 ✗（禁载 &gt;15kg）。头盔 1.2kg 属护具/货物，不计整备质量。</div>
        </div>
      </div>
      <div class="pj-h2">安全件与试车检查单（docs/chassis_design.md §4 / powertrain_sizing §10）</div>
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">安全件清单（缺一不可载人）</div>
          ${['4/5 点式安全带 + 肩部/裆部护垫 + 座椅侧翼（BOM 44）', '车轮全包或加挡泥板（BOM 46）', '前保险杠 / 后防撞梁 + 圆角（BOM 45）', '总电源开关 / 钥匙开关（BOM 38）', '机械刹车总成（主制动，BOM 42）', '安全继电器模块（带复位联锁 + 镜像触点，待选型）', '电池 30A 慢断保险 + 10AWG 主线（BOM 32）', '轮速传感器（BOM 43）'].map((t) => '<label class="chk"><input type="checkbox"> ' + esc(t) + '</label>').join('')}
        </div>
        <div class="pj-box"><div class="pj-h">分阶段试车 S1–S4</div>
          ${['S1 桌面静态验证：电机/电调/电池单独接好，Arduino 直连，不坐人（实测启动/堵转电流、ADC 标定、ESC 行程）', 'S2 无载试车：空车低速跑，验证传动与刹车、制动距离', 'S3 低速载人：一档试坐，逐步建立信心', 'S4 全档位：逐步开放 2/3/4 档'].map((t) => '<label class="chk"><input type="checkbox"> ' + esc(t) + '</label>').join('')}
          <div class="pj-note">制动距离设计值：10km/h ≈ 1.35 m（含 200ms 响应）；S1–S2 必须实测。不达标不得载人。</div>
        </div>
      </div>`;

    // ---------- 硬件与 BOM ----------
    const boards = D.boards.map((b) => [b.no, esc(b.name), esc(b.size), esc(b.holes), esc(b.act)]);
    const bomRows = D.bom.map((b) => ['<span class="mono">' + esc(b.no) + '</span>', esc(b.name), esc(b.qty), esc(b.price), esc(b.use), esc(b.note)]);
    PJ.hardware = `
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">自研 PCB（4 块；在产 3 块）</div>${tb(['编号', '板名', '尺寸', '安装孔距', '打样/采购'], boards)}
          <div class="pj-note">三块在产板：ERC 0 错 / DRC 0 error / gerbers + drill 齐备；SafetyBoard（8.4）已废弃不投产，急停改安全继电器模块（待选型）。</div></div>
        <div class="pj-box"><div class="pj-h">电源与线径</div>
          ${tb(['项', '规格'], [
            ['主回路', '24V ≥10Ah 锂电（BMS ≥30A）→ 30A 慢断保险 → 双向电调（≥15A 连续 / 25A 峰值）→ 250W 有刷电机'],
            ['减速比', '优先 21:1（11.8 km/h）；18:1 闭环失效时可达 13.8 km/h，须 S2 实测'],
            ['主线径', '10AWG 硅胶线（12AWG + 30A 成束降额后仅 15–18A，判不可下单）'],
            ['5V 预算', '24V→5V/10A：树莓派 5A / 灯带 5A / 外设 3A；峰值 ≈9.3A（Pi 4B + 4G + 音频 + 60 颗 WS2812B）'],
            ['模拟输入保护', '每路 1K 串阻 + 0.1µF + 5.1V 钳位（BZX55C5V1）；A3 分压 30K:4.7K'],
            ['通信', 'UART 115200，3.3V↔5V 电平转换（TXS0102DCT），共地、双绞、远离动力线'],
          ])}</div>
        <div class="pj-box"><div class="pj-h">接线要点（docs/wiring_guide.md）</div>
          ${tb(['回路', '接法'], [
            ['主回路', '电池 + → 30A 慢断保险 → 安全继电器 / 接触器主触点 → 双向电调 → 电机；主线 10AWG（红黑等长），电机线 14AWG，信号线 22–26AWG'],
            ['低压 5V', 'DC-DC 24V→5V/10A → 树莓派 5A / 灯带 5A / 外设 3A；树莓派只经 DC-DC 供电，不通过 USB 与 Arduino 互连供电'],
            ['采样', 'A3 ← 30K:4.7K 分压（24V→3.25V）；A4 ← NTC 10K 分压；A5 ← ACS712 输出；每路 1K 串阻 + 0.1µF + 5.1V 钳位，模拟地单点回 GND'],
            ['UART', 'Pi GPIO14 TXD → 电平转换 → Mega D19(RX1)；Mega D18(TX1) → 电平转换 → Pi GPIO15 RXD；共地、双绞、远离动力线'],
            ['急停回路', '自锁急停 → 安全继电器模块 → 30A 接触器线圈（线圈端并联续流二极管）；D22 读镜像触点（INPUT_PULLUP，按下 = LOW）；控制回路独立 2–3A 保险'],
            ['灯与按钮', 'D2 大灯经继电器/高边驱动；D3 刹车灯 PWM；D4/D5 转向灯；D11 → WS2812B（60 颗，独立 5V 供电共地）；D22–D27 按钮对地'],
            ['电机与测速', 'D9 → 电调信号（50Hz 1000–2000µs，1500 停）；D21 ← 轮速霍尔（外部中断 INT2，4 脉冲/圈标定）'],
          ])}</div>
      </div>
      <div class="pj-h2">硬件清单 BOM（docs/hardware_bom.md · ${D.bom.length} 项）</div>
      <div style="max-height:300px;overflow-y:auto;border:1px solid var(--line);border-radius:6px;padding:2px 9px;background:var(--inset)">
      ${tb(['#', '名称', '数量', '参考价', '用途', '备注'], bomRows)}
      </div>
      <p class="pj-note">安全关键件：机械刹车总成（42）、轮速传感器（43）、安全带/护具（44）、保险杠（45）、车轮全包罩（46）、安全继电器模块（41 待选型）。全部待采购。</p>`;

    // ---------- 进度与评审 ----------
    PJ.progress = `
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">验证状态（2026-12-18）</div>
          ${tb(['项', '结果'], [
            ['大脑 Python 测试', 'unittest 72/72 通过（协议、语音规则、登录限速、服务器门禁、MCP）'],
            ['固件 native 测试', '71/71 通过（需 w64devkit g++ 在 PATH）'],
            ['Mega2560 编译', '通过（RAM 10.2% / Flash 5.9%）'],
            ['硬件检查', '3 块在产板 BOM/MPN 核对 PASS；KiCad DRC 0 error；文档链接 61 条 OK'],
            ['CI', '6 个 job：python / firmware / docs / e2e / bom / kicad'],
            ['实车', '零真机：未采购、未打样、未装车、未标定'],
          ])}</div>
        <div class="pj-box"><div class="pj-h">路线图（docs/roadmap.md）</div>
          ${tb(['阶段', '主题', '状态'], [
            ['V0.1', '电子原型验证（数字孪生双端）', '完成'],
            ['V0.2', '核心驾控（动力 + 操控 + 安全固件）', '固件/电路/计算书就绪，待实车联调'],
            ['V0.3', '智能座舱（灯光 + 音响）', '未开始'],
            ['V0.4', '互联智能（家长 APP + 语音）', '未开始'],
            ['V0.5', '车体与防水集成', '未开始'],
            ['V1.0', '干杯一号整车交付', '目标'],
          ])}</div>
      </div>
      <div class="pj-h2">评审与修复轮</div>
      <div class="pj-grid">
        <div class="pj-box"><div class="pj-h">蓝军评审（docs/blue_team_review.md / recheck_1）</div>
          ${tb(['编号', '判定'], [
            ['P0-1 急刹解除', '通过（固件/大脑/家长端/测试全链路）'],
            ['P0-2 鉴权', '重做为家长密码门后通过（未设密码拒绝启动、session cookie、登录限速 10 次/60s）'],
            ['P0-3 上下电崩溃', '通过'],
            ['P1-2 失联失效安全', '通过（软件心跳 3s + 硬件看门狗 250ms）'],
            ['P1-1 真实 ADC 标定', '待真机'],
            ['P2-2 半帧断言', '通过'],
          ])}</div>
        <div class="pj-box"><div class="pj-h">issue #15–#28 修复轮（git 历史）</div>
          ${tb(['编号', '内容'], [
            ['#15', '硬件看门狗 250ms + 非阻塞串口'],
            ['#16', '机械刹车总成进入 BOM / CAD / 计算书'],
            ['#17', '最高速降到 12 km/h（GB 6675.2-2025）；主线 10AWG'],
            ['#18', '急停改安全继电器模块；SafetyBoard 废弃'],
            ['#19', '固件保护链加固、序号防重放、轮速误报修复'],
            ['#20', '家长端安全与数据诚实性；状态泵'],
            ['#21', '四板 DFM、GND 铺铜、控制回路保险、gerbers'],
            ['#22', 'BOM 覆盖/MPN、托盘孔位、接入 CI'],
            ['#23', '验证系统能失败、e2e 全链路、10AWG 口径'],
            ['#24', '文档漂移清理（CAD/托盘/README）'],
            ['#25', '语音否定分句级、3s 唤醒、实车形态与保护配合'],
            ['#27 / #28', '轮速故障误报/丢帧可见；共享状态锁、缺串口存活'],
          ])}</div>
      </div>
      <div class="pj-h2">已知缺口（如实记录）</div>
      <div class="pj-box">${[
        '零真机：ADC 标定（电压/电流/温度换算系数）、ESC 行程校准、踏板霍尔方向与行程、轮速脉冲数/轮径标定、真串口联调均待上板。',
        '人机工程：140mm 碟刹拉线张力 117–175 N，3 岁儿童踩不动 → 「孩子自己踩得住主制动」前提不成立，校核完成前不得载人。',
        '载重：SSF 15kg=1.23 ✓；30kg=1.00 ✗ → 禁载 >15kg；8 岁坐高超过防滚架顶杆。',
        '4G/GPS 为模拟值；坐垫自动上下电仅上报（继电器管理未做）；灯带仅常亮；安全继电器模块待选型；急停/接触器双通道硬件未做。',
        '车体 CAD 不是制造图：无安装孔/轴承座（3D 打印审计实测 0 个孔）；外观壳为实心包络非薄壳；悬挂仅前绞牙示意。',
        '质量未称重：含可拆外观壳 35.3 kg 超 35 kg 基线 0.3 kg，待减重或裁决。',
      ].map((t) => '<div class="kvline"><span>' + esc(t) + '</span></div>').join('')}</div>`;

    // ---------- 文档 ----------
    const docRows = D.docs.map((d) => ['<span class="mono">docs/' + esc(d.file) + '</span>', esc(d.title), esc(d.desc), '<span class="mono">' + d.lines + '</span>']);
    PJ.docs = `
      <div class="pj-h">文档（docs/ · ${D.docs.length} 篇）</div>
      ${tb(['文件', '标题', '说明', '行数'], docRows)}
      <div class="pj-h2">开发日志（logs/开发日记/）</div>
      ${tb(['日期', '主题'], [
        ['2026-08-04', 'Day 0 项目起源；Phase 0 工程化'],
        ['2026-08-06', 'Day 2 垂直切片 + HAL 分层'],
        ['2026-08-07', 'Day 3/4 数字孪生 v1（仪表盘 + 控制区 + 家长区）'],
        ['2026-08-08', 'Day 5 真实硬件适配三件套（串口模式/固件验证/BOM）'],
        ['2026-08-10', 'Day 6 宣传物料（效果图/三视图/爆炸图/宣传片）'],
        ['2026-08-16', 'Day 7 造车路线 + 动力选型计算书 + 接线指导 + 固件待办'],
        ['2026-12-16', 'Phase 1 安全闭环（物理刹车/500ms 轮速/24V/机械转向/EBRK 重发）'],
        ['2026-12-17', '整车结构 v0.1 / v0.2（FreeCAD 参数化总装 + 核对）'],
        ['2026-12-18', '整车结构 v0.3（棱面外观 + 3D 打印审计）；单页全车仿真平台'],
      ])}
      <div class="pj-h2">仓库结构</div>
      <div class="pj-box pwm-steps">docs/ · 需求/架构/协议/引脚/车体/动力/接线/部署/评审/审计<br>firmware/arduino/ · 小脑固件（main.cpp · hal/ · lib/protocol · test/）<br>software/raspberry_pi/ · 大脑（car_brain/ · digital_twin/ · tools/ · tests/）<br>software/simulation_platform/ · 本仿真平台（index.html + sim.js + app.js + project_data.js）<br>hardware/pcb/ · 4 块自研板 KiCad 工程 + manufacturing（gerbers/drill/drc）<br>hardware/circuit/ · 原理图 PDF/SVG + 分组 BOM + check_bom_mpn.py<br>cad/body_design/ · vehicle_structure v0.3（FCStd/STEP/STL + 核对脚本）· electronics_tray · dashboard_panel<br>media/images/ · 渲染图（vehicle_structure/ 14 张 + simulation_platform.png）<br>logs/开发日记/ · 开发过程记录</div>`;
  }
  function renderProject() {
    const body = $('#pjBody');
    if (!body) return;
    if (!PJ.overview) buildProject();
    const cur = PJ[ui.pjTab] || PJ.overview;
    body.innerHTML = (typeof cur === 'function') ? cur() : cur;
    if (ui.pjTab === 'features') {
      $$('#featFilter .pf-btn').forEach((b) => b.addEventListener('click', () => { ui.featFilter = b.dataset.ff; renderProject(); }));
    }
  }
  $$('.pj-tab').forEach((b) => b.addEventListener('click', () => {
    ui.pjTab = b.dataset.pj;
    $$('.pj-tab').forEach((x) => x.classList.toggle('active', x === b));
    renderProject();
  }));

  // ============================ 周期刷新 ============================
  let lastDom = 0;
  function refreshDom() {
    const c = engine.cerebellum, b = engine.brain, p = engine.plant, now = engine.now;
    const speed = Math.abs(p.speed);
    const failsafe = G.failsafeActive(c.linkOk, now, c.lastCmdMs);

    const setSt = (id, state, txt) => {
      const el = $(id);
      el.className = 'st' + (state === 'bad' ? ' err' : state === 'warn' ? ' warn' : '');
      const dot = el.querySelector('.dot');
      if (dot) dot.className = 'dot ' + (state === 'ok' ? 'ok' : state === 'bad' ? 'bad' : state === 'warn' ? 'warn' : '');
      if (txt !== undefined) { const bEl = el.querySelector('b'); if (bEl) bEl.textContent = txt; }
    };
    setSt('#pillBrain', b.online ? 'ok' : 'bad', b.online ? '在线' : '离线');
    setSt('#pillCere', b.online ? (failsafe ? 'warn' : 'ok') : 'bad', b.online ? (failsafe ? '失联' : '在线') : '离线');
    const hbAge = c.linkOk ? Math.round(now - c.lastCmdMs) : null;
    setSt('#pillHb', hbAge === null ? 'warn' : (hbAge > 3000 ? 'bad' : 'ok'), hbAge === null ? '未建立' : (hbAge + ' ms'));
    const wdAge = Math.round(now - c.wdLast);
    setSt('#pillWd', wdAge < 200 ? 'ok' : 'warn', wdAge < 200 ? '正常' : wdAge + 'ms');
    setSt('#pillGear', '', gearLabel(c.gear));

    const banner = $('#vehBanner');
    let btxt = '', bcls = '';
    const faults = c.faults;
    if (faults & G.PROT.POWER_CUT_MASK) {
      const nm = [];
      if (faults & 1) nm.push('低压'); if (faults & 2) nm.push('过流'); if (faults & 4) nm.push('过温'); if (faults & 8) nm.push('传感器');
      btxt = '保护断电：' + nm.join(' / ') + ' 已锁存（0x' + faults.toString(16).toUpperCase().padStart(2, '0') + '）— 断电重启小脑恢复';
    } else if (c.ebrk) btxt = '急刹中（EBRK）— 解除需家长端 EBRK:OFF，且油门回零后恢复动力';
    else if (failsafe && c.linkOk) btxt = '失效安全：心跳超时 3s（无有效链路命令）— 动力已切断';
    else if (!c.linkOk) btxt = '等待大脑心跳（链路未建立，动力锁定）';
    else if (c.awaitZero && c.throttlePct() > G.THROTTLE_ZERO_DEADZONE_PCT) { btxt = '等油门回零（防解除后突然窜出）'; bcls = ' warn'; }
    else if (c.wheel.fault) { btxt = '轮速传感器失效 — 已强制最低档（故障位 16）'; bcls = ' warn'; }
    else if (p.slopePct > 0 && speed > (G.GEAR_SPEED_MAX[String(c.gear)] || 12) + 0.3) { btxt = '下坡超速 — 轮速闭环断油'; bcls = ' info'; }
    else if (p.seatKg > 15) { btxt = '超载 30kg：SSF=1.00 < 1.1 — 禁止载人'; bcls = ' warn'; }
    if (btxt) { banner.textContent = btxt; banner.className = 'veh-banner show' + bcls; } else { banner.className = 'veh-banner'; banner.textContent = ''; }

    $('#chipSpeed').textContent = speed.toFixed(1);
    $('#chipGear').textContent = gearLabel(c.gear);
    $('#chipPwm').textContent = (c.motor > 0 ? '+' : '') + c.motor + '%';
    $('#chipThr').textContent = c.throttlePct() + '%';
    $('#chipBrk').textContent = c.brakePct() + '%';
    $('#chipFault').textContent = '0x' + faults.toString(16).toUpperCase().padStart(2, '0');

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

    const kmh = speed;
    const frac = clamp(kmh / GAUGE.max, 0, 1);
    $('#gaugeArc').setAttribute('stroke-dashoffset', (GAUGE.len * (1 - frac)).toFixed(1));
    $('#gaugeNeedle').setAttribute('transform', 'rotate(' + (GAUGE.a0 + 90 + GAUGE.sweep * frac).toFixed(1) + ' ' + GAUGE.cx + ' ' + GAUGE.cy + ')');
    $('#gaugeSpeed').textContent = kmh.toFixed(1);
    $('#gaugeGear').textContent = gearLabel(c.gear);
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
    $('#tLoad').textContent = '乘员 ' + p.seatKg + 'kg · ' + (p.seatKg > 15 ? '超载' : (p.seatKg === 0 ? 'SSF —' : 'SSF 1.23 ✓'));
    $('#tTemp').parentElement.classList.toggle('err', G.tempC(p.adc.ntc) >= 75);
    $('#tVolt').parentElement.classList.toggle('err', G.voltageX10(p.adc.volt) < 210);
    $('#tCurr').parentElement.classList.toggle('err', G.currentX10(p.adc.current) >= 280);
    $('#tSoc').parentElement.classList.toggle('warn', soc <= 20);

    const phOn = $('#phOnlineDot'), phTxt = $('#phOnline');
    phOn.className = 'dot ' + (b.online ? 'ok' : 'bad');
    phTxt.textContent = b.online ? '在线' : '离线';
    $('#phSpeed').textContent = speed.toFixed(1);
    $('#phGear').textContent = gearLabel(c.gear);
    $('#phSoc').textContent = soc;
    $('#phVolt').textContent = (G.voltageX10(p.adc.volt) / 10).toFixed(1);
    const pe = $('#phEbrk');
    if (b.ebrk || c.ebrk) { pe.textContent = '解除急刹（家长）'; pe.className = 'btn wide primary'; }
    else { pe.textContent = '远程急刹'; pe.className = 'btn danger wide'; }
    const pes = $('#phEbrkState');
    pes.textContent = c.ebrk ? '急刹中 · 小脑已断动力（EBRK:ON）' : (b.ebrk ? '大脑已发出急刹，等待小脑确认…' : '急刹未触发');
    pes.classList.toggle('on', c.ebrk || b.ebrk);
    $('#phAck').textContent = 'ACK：' + (b.lastAckParam || '—') + (b.lastAckAt ? ' @' + fmtT(b.lastAckAt) : '');
    $('#phAck').style.color = (b.lastAckParam && b.lastAckParam !== 'OK') ? 'var(--red2)' : '';

    updateVoiceState();
    $('#protoStats').textContent = '↓' + ui.protoCount.down + ' ↑' + ui.protoCount.up + ' ✗' + ui.protoCount.bad + ' · 缓冲 ' + engine.frames.length;
    updateIO();
    sfx.update({ speed: speed, throttle: c.throttlePct(), mute: c.mute === 1, horn: c.horn });
  }

  // ============================ 主循环 ============================
  let acc = 0, lastTs = 0;
  function loop(ts) {
    if (!lastTs) lastTs = ts;
    let dt = ts - lastTs; lastTs = ts;
    if (dt > 200) dt = 200;
    acc += dt;
    while (acc >= 20) {
      engine.driver.throttle = (ui.hold.throttle || ui.keys.w) ? Math.min(100, engine.driver.throttle + 100 * 0.02 / 0.33) : Math.max(0, engine.driver.throttle - 100 * 0.02 / 0.25);
      engine.driver.brake = (ui.hold.brake || ui.keys.s) ? Math.min(100, engine.driver.brake + 100 * 0.02 / 0.33) : Math.max(0, engine.driver.brake - 100 * 0.02 / 0.25);
      ui.steerPos += clamp(ui.steerTarget - ui.steerPos, -0.02 * 3.2, 0.02 * 3.2);
      engine.driver.steer = ui.steerPos;
      const wantTurn = ui.steerPos > 0.25 ? 'R' : ui.steerPos < -0.25 ? 'L' : 'OFF';
      if (wantTurn !== ui.autoTurn) { ui.autoTurn = wantTurn; engine.brain.setTurn(wantTurn, engine.now); }
      engine.step(20);
      acc -= 20;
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

  steerRange.addEventListener('pointerdown', () => { ui._steerHeldByPointer = true; });
  window.addEventListener('pointerup', () => { ui._steerHeldByPointer = false; });

  // ============================ 启动 ============================
  initGauge();
  initIO();
  applyFaults();
  engine.log('sys', '仿真台就绪：大脑 + 小脑 + 协议监视器 + 故障注入 + 项目资料');
  requestAnimationFrame(loop);
})();
