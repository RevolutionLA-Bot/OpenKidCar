# 干杯一号 · 全车数字孪生仿真平台（单页）

一个网页看全项目：大脑（树莓派）+ 小脑（Arduino Mega 2560）逻辑镜像、协议 V0.6 串口监视器（可手动发帧）、小脑 I/O 与保护判定、故障注入、家长端手机、语音规则，以及 8 个分页的「项目资料」（功能矩阵 / 协议 / 引脚 / 车体 / 硬件 BOM / 进度 / 文档索引）。

> 纯前端、零依赖、零网络请求：**双击 `index.html` 即可离线运行**（`index.html` + `style.css` + `sim.js` + `project_data.js` + `app.js`；`project_data.js` 由 docs 与 vehicle_layout.py 自动抽取生成）。

![仿真平台](../../media/images/simulation_platform.png)

## 打开方式

```bash
# 直接双击，或：
start software/simulation_platform/index.html          # Windows
xdg-open software/simulation_platform/index.html       # Linux
```

演示密码（家长端）：`ganbei2026`（真车为环境变量 `OPENKIDCAR_PASSWORD`，未设置拒绝启动；登录失败 10 次/60s → 429 限速）。

## 操作

| 操作 | 方式 |
|---|---|
| 油门 / 刹车 | 按住「油门」「刹车」踏板，或键盘 `W` / `S`（含 0.33s 踏板行程斜坡） |
| 转向 | 拖动滑块，或 `A` / `D`（松手回正）；机械转向，直接作用于前轮 |
| 档位 | 左栏或家长端 D1–D4 / R（**必须静止**，行进中下发会收到 `ACK:ERR:MOVING`） |
| 急停 | 按住「急停按钮 D22」（模拟物理自锁按钮 → `BTN:EBRK_BTN` + 本地急刹）；或空格 / 家长端远程急刹 |
| 功能键 | 大灯 / 灯带 / 静音（点击）；喇叭（按住）；`L` 大灯、`M` 静音 |
| 坐垫 | 无人 0kg / 3岁 15kg / 30kg 超载（A2 稳定 300ms 后上报 `SEAT:ON/OFF`；>15kg 显示禁载警示） |
| 语音 | 输入一句话或点快捷短语，按 `voice.py` 规则解析并显示命中过程 |

## 功能一览

- **车辆视图**：顶视图（摄像机随车旋转，网格 1 格 = 2m，轨迹/锥桶/前大灯光束/刹车灯/转向灯闪烁/灯带光晕/喷口蓝光/辐条随轮速转动/前轮随转向偏转/驾驶员头盔）+ 侧视图（车轮转动、防滚架顶杆 968mm 参考线、头顶高度）。
- **仪表**：速度表（0–15 km/h 弧表 + 指针）、SOC、电压（ADC→V）、电流（ADC→A）、温度（NTC β 公式）、轮速闭环、里程、乘员/SSF。
- **串口协议监视器**：每一帧真实编解码（CRC8 0x07，`#CMD:参数;CK:XX\n`），方向着色、解码标签、注入帧标注；可过滤/暂停/清空。
- **小脑 I/O · 保护 · PWM**：A0–A5 六路 ADC 实时读数与换算、D9 ESC 脉宽（1500±5µs/%）、D2/D3/D4/D5/D11/D21/D22–D27、故障位 b1–b32、pending/latched、failsafe、await_zero、序号、看门狗计时；`compute_motor_pwm` 逐步拆解（档位上限 → 轮速闭环 margin → 超速断油）。
- **故障注入**：链路断开、小脑不回包、低压 20.4V、过流 29A、过温 78℃、NTC 断线、轮速传感器失效、轮速标定 TICKS_PER_REV（4/8/12）、下坡坡度 0–15%、CRC 错帧、重放旧序号 PING、重放旧序号 EBRK:OFF、MCU 主循环卡死（看门狗 250ms 复位）、断电重启小脑、重置全部。
- **家长端手机**：密码门（10 次/60s 限速）、远程急刹/解除（100ms×2s 可靠重发，按钮按住时返回 `ERR:EBRK_BTN_HELD`）、设档位（250ms×1s 重发，`ERR:MOVING` / `ERR:WHEEL_FAULT`）、GPS 轨迹（标注模拟值）、对讲占位、视频占位、远程上下电占位、ACK 回执、小日志。
- **语音（干杯助手规则）**：唤醒词「干杯」、3s 唤醒窗口、一句话连说、按关键词长度降序匹配、分句级否定（「别停车」「不要开灯」不触发；「别停车，停车」触发）；档位不在语音规则内（控制权归家长端，issue #9）。
- **事件日志**。
- **项目资料**（8 个分页）：① 总览（架构图、CAD v0.3、渲染图）② 功能矩阵（PRD 51 条，逐项标注 已仿真/部分/占位/未实现/结构·文档，可筛选）③ 协议与阈值（下行 11 / 上行 7 命令、STAT 字段、故障位、错误应答、规则摘要）④ 引脚分配（树莓派 GPIO、Mega 输入/输出/通信/模拟保护）⑤ 车体与质量（参数、质量表 18 项、安全件与 S1–S4 检查单）⑥ 硬件与 BOM（自研板、电源线径、接线要点、BOM 51 项、安全关键件）⑦ 进度与评审（测试/CI/路线图/蓝军评审/#15–#28/已知缺口）⑧ 文档索引（docs 17 篇、开发日志、仓库结构）。

## 与真实代码的对应（镜像关系）

| 仿真模块（`sim.js`） | 镜像来源 | 说明 |
|---|---|---|
| `crc8` / `frameEncode` / `frameDecode` | `firmware/arduino/lib/protocol/*` | 帧格式 `#CMD:参数;CK:XX\n`，CRC8 多项式 0x07 |
| `CAL.*`（adcPct/voltageX10/tempC/currentX10/越界判定） | `firmware/arduino/src/hal/calibration.h` | 30K:4.7K 分压、NTC 10K B=3950 β 公式、ACS712 2.5V 零点 66mV/A |
| `WHEEL` / `wheelKph` | `firmware/arduino/src/hal/wheel_speed.h` | 500ms 窗、1.118m/圈；**TICKS_PER_REV=4 是固件占位默认**，仿真默认用 8 并可在故障页切回 4 对比 |
| `PROT` / `protEvaluate` | `firmware/arduino/src/hal/protection.h` | 阈值 21.0V / 28A / 75℃；恢复 22.0V / 25.0A / 70℃；30ms 确认窗 + 迟滞 + 锁存 |
| `computeMotorPwm` / `updateAwaitZero` / `drivePwm` | `firmware/arduino/src/main.cpp` | 物理刹车 > 急刹 > 失效安全 > 档位限速 > 轮速闭环；等油门回零锁存 |
| `Cerebellum` | `firmware/arduino/src/main.cpp` | 命令处理全分支（含 `ERR:REPLAY/INVALID_ARG/MOVING/WHEEL_FAULT/EBRK_BTN_HELD`）、序号防重放、按钮/坐姿轮询、STAT 10Hz、看门狗 250ms |
| `Brain` | `software/raspberry_pi/car_brain/brain.py` | 心跳 1s（带序号）、EBRK 100ms×2s / GEAR 250ms×1s 可靠重发、READY 握手（不同步档位）、3 个心跳周期离线检测、按钮处理 |
| `VOICE` | `software/raspberry_pi/car_brain/voice.py` | 规则表、唤醒 3s、分句否定、单字「别」例外表 |
| `LoginGuard` | `software/raspberry_pi/car_brain/login_guard.py` | 10 次/60s，失败不刷新窗口起点 |
| `Plant`（物理） | 简化模型 | 纵向动力学（含二次风阻/下坡重力）、转向运动学（轴距 1.0m，±25°）、霍尔脉冲、电池 OCV-内阻-SOC、NTC 热模型；**非高保真物理** |

## 已验证（2026-12-18，无头 Chrome + CDP 自动化）

- 上电握手（READY:V0.6 → 心跳 → STAT 10Hz）、D1/D2/D3/D4 档位限速闭环（4/6/9/12 km/h）、转向与轨迹、急刹（EBRK 重发 + 等油门回零）、物理急停按钮 + 家长解除返回 `ERR:EBRK_BTN_HELD`、行进中换档 `ERR:MOVING`、重放旧序号 `ERR:REPLAY`、坏帧丢弃、低压/过温锁存与断电重启恢复、轮速失效（故障位 16 + 强制 D1）、链路断开 3s 失效安全 + 大脑离线、MCU 卡死看门狗复位、语音「干杯出来，打开大灯」、家长登录/设档。全部通过，控制台零报错。

## 已知限制（如实标注）

- 物理为简化模型（单质点纵向 + 自行车转向模型），不是多体动力学；不对应真实加速度曲线。
- 4G/GPS 为模拟值；摄像头/对讲/远程上下电为占位（与项目现状一致：硬件继电器管理与 4G 模块未实现）。
- `TICKS_PER_REV=4`（固件默认）在 D1/D2 低速起步时 500ms 窗常读到 0，会按固件语义短暂误报轮速故障并强制降档——这是真实标定敏感点（`firmware_todo.md` §4 遗留），仿真里可切换 8/12 对比。
- 本页不构成安全认证；真车零真机验证。
