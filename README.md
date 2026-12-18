# 干杯一号 · OpenKidCar

AI 驱动的智能儿童卡丁车：24V 电动，四档限速 4 / 6 / 9 / 12 km/h，机械转向 + 机械主制动 + 双通道急停，树莓派（大脑）+ Arduino Mega 2560（小脑）分层架构。含固件、上位机软件、自研 PCB、整车 CAD 与单页仿真台。

> 同步维护：[GitCode](https://gitcode.com/LLLAAAAA/OpenKidCar) · [GitHub](https://github.com/RevolutionLA-Bot/OpenKidCar)

<p align="center">
  <img src="media/宣传物料/干杯一号效果图.png" alt="干杯一号效果图" width="85%">
</p>

## 速度上限与安全基线

- 四档上限 **4 / 6 / 9 / 12 km/h**，R 档 3 km/h（GB 6675.2-2025 3–6 岁档，2026-11-01 实施；落地前需核对标准原文）。
- **机械线拉碟刹（140mm）为主制动**；A1 物理刹车踏板由固件直接断动力；`EBRK` 急刹最高优先级；自锁急停 + 30A 接触器硬件断电为第二通道。
- 承重 / 转向 / 制动 / 安全件用成熟金属件或采购件，3D 打印只做非承重外观件。
- **当前零真机验证**（未采购、未打样、未装车）；人机工程校核完成前不得载人，详见 [SECURITY.md](.github/SECURITY.md)、[chassis_design.md](docs/chassis_design.md)、[powertrain_sizing.md](docs/powertrain_sizing.md) §11。

## 系统架构

```
应用层    小车端仪表(:8000) / 家长端(:8001，密码门 + session)          —— 浏览器
   │ WebSocket
大脑      树莓派 4B：Brain 状态机 · 语音（干杯助手 MCP / vosk 规则）· 心跳 1s · 离线检测 3×
   │      EBRK 100ms×2s / GEAR 250ms×1s 可靠重发 · 16 位滚动序号防重放 · 登录限速 10 次/60s
   │ UART 115200   帧： #CMD:参数;CK:CRC8\n
小脑      Arduino Mega 2560：协议解析 · compute_motor_pwm · 保护判定 · 硬件看门狗 250ms · STAT 10Hz
   │ HAL（hal_mega.cpp / hal_sim.cpp）
执行层    D9 电调(50Hz 1000–2000µs) · D2 大灯 · D3 刹车灯 PWM · D4/D5 转向灯 · D11 WS2812B
          D21 轮速霍尔 · D22 急停回读 · D23–D27 按钮 · A0–A5 传感器（经传感器保护板）
```

**动力链优先级（`compute_motor_pwm`）**：物理刹车 > 急刹 > 失效安全 > 保护故障 > 等油门回零 > 档位限速 > 轮速闭环（接近上限线性收油、超速断油）。
**失联保护**：链路 3s 无有效命令 → 断动力（恢复需油门回零）；主循环卡死 → 看门狗 250ms 复位 MCU。
**保护判定（`protection.h`）**：低压 <21.0V / 过流 ≥28A / 过温 ≥75℃ / 传感器越界 → 30ms 确认后锁存断动力（恢复阈值 22.0V / 25.0A / 70℃）；轮速传感器失效 → 故障位 16，强制最低档。

## 交付物

| 模块 | 位置 | 状态 |
|---|---|---|
| 小脑固件（Arduino Mega 2560） | [`firmware/arduino/`](firmware/arduino/) | 编译通过；native 测试 71/71 |
| 大脑软件（树莓派）+ 双端数字孪生 | [`software/raspberry_pi/`](software/raspberry_pi/) | Python 测试 72/72；e2e 脚本入 CI |
| 整车仿真台（单页，离线） | [`software/simulation_platform/`](software/simulation_platform/) | 大脑/小脑逻辑镜像 + 协议监视器 + 故障注入 + 项目资料 8 分页 |
| 自研 PCB（KiCad） | [`hardware/pcb/`](hardware/pcb/) · [`hardware/circuit/`](hardware/circuit/) | 在产 3 块（SensorProtection / UARTLevelShifter / IOBreakout）：ERC 0 错、DRC 0 error、gerbers 齐备；SafetyBoard 已废弃 |
| 整车结构 CAD v0.3（FreeCAD 参数化） | [`cad/body_design/vehicle_structure/`](cad/body_design/vehicle_structure/) | 238 实体 / 17 组；自动核对全部通过（见下） |
| 3D 打印可行性审计 | [`cad/body_design/scripts/check_printability.py`](cad/body_design/scripts/check_printability.py) · [报告](docs/3d_printing_audit.md) | 131 件推荐打印；结构类分组螺栓孔/轴承座 = 0 |
| 设计文档 | [`docs/`](docs/) | 需求 / 架构 / 协议 V0.6 / 引脚 / 车体 / 动力 / 接线 / 部署 / 评审 / 审计，共 17 篇 |

<p align="center">
  <img src="media/images/simulation_platform.png" alt="整车仿真台" width="88%">
</p>

## 整车仿真台（推荐先看）

一个网页看全项目，**双击 [`software/simulation_platform/index.html`](software/simulation_platform/index.html) 即可离线运行**（纯前端、零依赖、零网络请求；家长端演示密码 `ganbei2026`）。

- 大脑 / 小脑逻辑镜像：常量与判定顺序对照 `main.cpp`、`protection.h`、`calibration.h`、`wheel_speed.h`、`brain.py`、`voice.py`、`login_guard.py`
- 车辆视图（顶视 + 侧视）、仪表、串口协议监视器（真实 CRC8 帧，可手动发帧）
- 小脑 I/O · 保护位 · `compute_motor_pwm` 实时拆解
- 故障注入：链路断开 / 低压 / 过流 / 过温 / NTC 断线 / 轮速失效 / 下坡超速 / CRC 错帧 / 重放旧序号 / 看门狗复位 / 断电重启
- 家长端手机：密码门、远程急刹、设档位、GPS 轨迹（模拟值）、对讲/视频占位
- 项目资料 8 分页：总览 / 功能矩阵（PRD 51 条逐项标注）/ 协议与阈值 / 引脚分配 / 车体与质量 / 硬件与 BOM / 进度与评审 / 文档索引

## 已验证的数字（2026-12-18）

| 项 | 结果 |
|---|---|
| 大脑 Python unittest | **72/72** 通过 |
| 固件 native 测试 | **71/71** 通过（需 g++ 在 PATH） |
| Mega2560 编译 | 通过（RAM 10.2% / Flash 5.9%） |
| 整车 CAD 核对 | 长 1481 × 宽 988 × 高 1006 mm；轴距 1000 / 轮距 900 / 离地 100；跨组干涉 0（23 对白名单）；转向 ±25° 无碰撞；纵梁 80kg 弯曲 σ=50.0 ≤ 80 MPa |
| 质量（表列估算） | 不含电池不含外观壳 **33.2 kg ≤ 35 ✓**；含可拆外观壳 35.3 kg（+0.3 WARN）；SSF 15kg = 1.23 ✓ / 30kg = 1.00 ✗ → 禁载 >15 kg |
| 电子 | 3 块在产板 BOM/MPN 核对 PASS；KiCad DRC 0 error；文档链接 61 条 OK |
| CI | 6 个 job：python / firmware / docs / e2e / bom / kicad |

## 快速开始

```bash
# 1) 整车仿真台：浏览器直接打开 software/simulation_platform/index.html（离线可用）

# 2) 大脑测试（Python 3.12+）
cd software/raspberry_pi && python -m unittest discover -s tests -v

# 3) 固件 native 测试 / Mega 编译（PlatformIO）
cd firmware/arduino && pio test -e native && pio run -e mega2560

# 4) 重建整车 CAD 并核对（FreeCAD 1.1 freecadcmd）
freecadcmd cad/body_design/scripts/build_vehicle_structure.py
freecadcmd cad/body_design/scripts/check_vehicle_structure.py   # 退出码 0 = 全部通过
freecadcmd cad/body_design/scripts/check_printability.py

# 5) 文档链接检查
python tools/check_doc_links.py
```

## 目录

```
docs/                    需求 / 架构 / 协议 V0.6 / 引脚 / 车体 / 动力选型 / 接线 / 部署 / 评审 / 审计
firmware/arduino/        小脑固件（main.cpp · hal/{hal_mega,hal_sim,protection,calibration,wheel_speed} · lib/protocol · test）
software/raspberry_pi/   大脑（car_brain/brain.py · protocol · digital_twin/ 双端网页 · tools/ · tests/）
software/simulation_platform/  单页整车仿真台（index.html · sim.js · app.js · project_data.js）
hardware/pcb/            4 块自研板 KiCad 工程 + manufacturing（gerbers / drill / drc）
hardware/circuit/        原理图 PDF/SVG + 分组 BOM + check_bom_mpn.py
cad/body_design/         vehicle_structure v0.3（FCStd/STEP/STL + 核对脚本）· electronics_tray · dashboard_panel
media/                   渲染图（media/images/vehicle_structure/）· 宣传物料
logs/开发日记/           开发过程记录
```

## 关键文档

| 文档 | 内容 |
|---|---|
| [docs/product_requirements.md](docs/product_requirements.md) | 产品需求（F-xx / NF-xx 共 51 条） |
| [docs/communication_protocol.md](docs/communication_protocol.md) | 通信协议 V0.6：帧格式、命令集、错误码、STAT、保护阈值、滚动序号 |
| [docs/hardware_io_map.md](docs/hardware_io_map.md) | 引脚分配（树莓派 GPIO + Mega A0–A5 / D2–D27 / 串口） |
| [docs/powertrain_sizing.md](docs/powertrain_sizing.md) | 动力选型计算书：24V / 250W 有刷 / 21:1 / 24V 10Ah / 30A 慢断 + 10AWG / 制动距离与载重校核 |
| [docs/chassis_design.md](docs/chassis_design.md) | 车体结构基线（§6.1 整车结构 v0.3：尺寸、质量表、SSF、安全件） |
| [docs/hardware_bom.md](docs/hardware_bom.md) | 硬件清单 BOM v0.4（51 项，含安全关键件） |
| [docs/wiring_guide.md](docs/wiring_guide.md) · [docs/hardware_deployment_guide.md](docs/hardware_deployment_guide.md) | 接线要点 · 连线/下载/烧录 |
| [docs/3d_printing_audit.md](docs/3d_printing_audit.md) | 3D 打印可行性审计（可打印清单 / 强度对照 / 装配接口缺口） |
| [docs/roadmap.md](docs/roadmap.md) · [docs/blue_team_review.md](docs/blue_team_review.md) | 路线图 V0.1→V1.0 · 蓝军评审与修复记录 |

## 已知限制

- **零真机**：ADC 标定、ESC 行程校准、踏板与轮速标定、真串口联调均待上板；4G/GPS 为模拟值；坐垫自动上下电仅上报；灯带仅常亮；远程上下电/对讲/视频为占位。
- **人机工程缺口**：140mm 碟刹拉线张力 117–175 N，3 岁儿童踩不动 → 校核完成前不得载人。
- **载重**：禁载 >15 kg（SSF 30kg = 1.00 < 1.1）；8 岁坐高超过防滚架顶杆。
- **CAD 不是制造图**：无安装孔/轴承座（打印审计实测 0 个孔）；外观概念壳为实心包络非薄壳；悬挂仅前绞牙示意；质量未称重。
- 仿真台物理为简化模型，不构成安全认证。

## License

[MIT](LICENSE)
