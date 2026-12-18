# 🚗 OpenKidCar

**🏎️ 干杯一号 Ganbei No.1 — AI 驱动的智能儿童卡丁车**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![PRD](https://img.shields.io/badge/PRD-干杯一号-blue)](docs/product_requirements.md)

> 同步维护于 [GitCode](https://gitcode.com/LLLAAAAA/OpenKidCar) 与 [GitHub](https://github.com/RevolutionLA-Bot/OpenKidCar)，两边内容保持一致，欢迎在任一平台提 Issue / PR。

<p align="center">
  <img src="media/宣传物料/干杯一号效果图.png" alt="干杯一号效果图" width="85%">
</p>

<p align="center">
  <img src="media/宣传物料/干杯一号三视图.png" alt="干杯一号三视图" width="70%">
  <br>
  <sub>科幻赛车风格 · 红金配色 · 为 3 岁儿子亲手打造</sub>
</p>

<p align="center">
  <a href="media/宣传物料/干杯一号爆炸图.png">🔍 查看爆炸图</a> ·
  <a href="media/宣传物料/OpenKidCar宣传片.mp4">🎬 观看宣传片</a>
</p>

<p align="center">
  <img src="media/images/架构图示.png" alt="OpenKidCar 系统架构图示" width="100%">
</p>

## 爸爸想给你做一辆小汽车，爸爸想多陪陪你。

> 不是仅买一辆玩具车给你，而是成为你的榜样。

---

## ⚠️ 速度上限与合规（先看这个）

- 四档速度上限：**4 / 6 / 9 / 12 km/h**，R 档 3 km/h（原 10/15/20/25 km/h 已废止）。
- 依据：GB 6675.2-2025（2025-10-05 发布、**2026-11-01 实施**）按年龄分级限速，3–6 岁档 12 km/h。
  本项目目标用户是 3–8 岁儿童，按最严的 3–6 岁档取值。
- ⚠️ 标准分级数值来自检测机构与培训材料的转述，**落地前需核对标准原文条款**；
  最高档只在**封闭场地**、成人全程陪同下使用。
- **本车目前零真机验证**，详见 `.github/SECURITY.md` 的"儿童载具风险披露"。

## 🌱 项目起源

我的儿子今年三岁。

这个年龄的孩子，会对各种各样的车感兴趣，公交车、卡车、摩托车、赛车、挖掘机、吊车、网约车……

大多数父母会选择购买一辆现成的儿童汽车。

但我想做一件不同的事情：

**亲手为他制造一辆车。**

这辆车不一定是世界上最快的，也不一定是最豪华的。

但它会拥有：

- 爸爸亲手设计的外观；
- 爸爸写的代码；
- 爸爸搭建的电子系统；
- 爸爸完成的创造过程。

我希望未来孩子长大以后，记住的不只是一辆车。

而是：

> 曾经爸爸尝试用自己的双手创造一些东西。

---

# 🚀 项目愿景

OpenKidCar 是一个基于 **AI + 开源硬件 + 嵌入式系统** 的智能儿童电动车开源项目。

目标不是简单制造一辆儿童玩具车，而是探索：

> 在 AI 时代，一个普通人是否可以借助 AI 完成过去需要专业团队才能完成的硬件创造？

OpenKidCar 希望打造一个：

- 开源的软件平台；
- 模块化的硬件架构；
- 可扩展的智能车系统；
- 普通家庭也可以参与的 Maker 项目。

---

# ✨ 项目特点

## 🤖 AI 驱动

利用 AI 辅助完成：

- 产品设计
- 软件开发
- 硬件学习
- 电路设计
- 三维建模
- 文档编写
- 问题调试

OpenKidCar 本身也是一次关于：

**AI 如何帮助普通人创造真实世界产品**

的实验。

---

## 🔧 模块化架构

OpenKidCar 采用类似真实汽车的分层设计：

```
                    AI智能层

              大脑

                    │

              通信接口

                    │

              车辆控制层


                    │

        ┌───────────┼───────────┐

        │           │           │

      电机        传感器       灯光

                    │

              电动车硬件平台
```

---

# 🏗️ 系统架构

## AI 控制单元（Raspberry Pi）

负责：

- AI交互
- 语音识别
- 摄像头视觉
- 数据处理
- 手机端连接
- 高级控制逻辑


## 车辆控制单元（Arduino）

负责：

- 油门控制
- 电机控制
- 灯光控制
- 传感器读取
- 安全保护
- 实时控制


## 硬件执行层

包括：

- 电池系统
- 电机系统
- 电机控制器
- 车架
- 传感器
- 自定义外壳

---

# 📌 当前阶段

## ✅ 软件与安全固件已就绪 → 等待实车联调

当前处于「**数字孪生验证决策逻辑 + 真车安全固件完成，等待硬件到货联调**」的阶段：

- ✅ 大脑（决策）+ 小脑（实时执行）真实信号链路已在仿真中全链路跑通
- ✅ 物理刹车踏板（A1）进入控制闭环，急刹/缓刹/失效安全优先级明确
- ✅ 24V 动力体系统一，电压/电流按 24V 重新标定
- ✅ 轮速采样改为 500ms 窗口，档位限速闭环可真实工作
- ✅ 真车转向基线确定为**机械转向**（D10 舵机仅台架/线控演示）
- 🚧 **动力选型计算书**：[docs/powertrain_sizing.md](docs/powertrain_sizing.md) —— 电机/电池/电调选型依据
- 🚧 **接线图指导书**：[docs/wiring_guide.md](docs/wiring_guide.md) —— 非电子背景照做即接
- 🚧 **固件待办清单**：[docs/firmware_todo.md](docs/firmware_todo.md) —— 从仿真到真车的软件缺口

> 造车哲学：车架/承重/刹车等安全关键件用成熟现成部件，3D 打印仅用于外观装饰（可绕开）；先让现成的车"开窍"，再谈外观。

## V0.1 桌面智能车控制 Demo（数字孪生双端）

目标：

在没有真实车体的情况下，用「大脑 + 小脑」真实信号链路完成智能车辆核心系统验证。

已实现：

✅ Raspberry Pi 与 Arduino 通信（协议 **V0.6**，CRC 校验 / 心跳 / 滚动序号防重放 / 安全命令 / 物理刹车状态）

✅ 大脑（决策）+ 小脑（执行）真实协同，信号走真实协议链路

✅ 数字孪生双端：小车端（仪表盘 + 控制区）+ 家长端（GPS / 电量 / 对讲 / 视频）

✅ **干杯助手**（AI 语音助手）：按住说话 → 小智官方服务器 → 语音回复流式播放（替代了旧的 vosk 离线语音控制）

✅ **干杯助手语音控制小车**：说"打开大灯/灯带/静音/档位/急刹"→ MCP 工具 → 大脑 → 小车执行

✅ 真实音效（引擎 / 喇叭 CC0 录音，随油门变速）

✅ 对讲机（双向按住说话）、视频通话（小车单向推流给家长）

### 🚗 小车端（http://localhost:8000）

<img src="media/images/小车端仿真.png" alt="小车端仿真界面" width="75%">

一屏显示：环形速度仪表、油门/刹车竖向长杆（转向联动转向灯）、档位、8 功能键（大灯/静音/灯带/喇叭 + 干杯助手/急刹/视频/对讲）、电量/电压/电流/温度/GPS、灯光状态排、事件日志。

### 📱 家长端（http://localhost:8001，手机友好）

<img src="media/images/家长端仿真.png" alt="家长端仿真界面" width="42%">

手机一屏监护：GPS 实时轨迹地图（**含轨迹回放**）、电量监控、视频通话（按需显示窗格）、对讲机、**远程急刹 + 远程设档位 + 远程上下电**。

**演示效果**：孩子说"打开大灯"，干杯助手（AI 语音）识别 → 大脑决策 → 协议 → 小脑执行 LED 亮起；家长在手机上可实时看到 GPS 位置、远程急刹、语音对讲、视频画面。

---

# 🛣️ Roadmap

> 阶段划分以 [`docs/roadmap.md`](docs/roadmap.md) 为准（6 段：V0.1 → V0.5 → V1.0）。
> README 早期是 4 段旧版（V0.1/V0.2/V0.3/V1.0），已与规划文档对齐（issue #24）。

| 阶段 | 主题 | 状态 |
|---|---|---|
| **V0.1** | 电子原型验证（AI 驾驶舱 Demo） | 🟢 软件完成 |
| **V0.2** | 核心驾控系统（动力 + 操控 + 安全固件） | 🟡 安全固件就绪，**待实车联调**（issue #6） |
| **V0.3** | 智能座舱（灯光 + 音响） | ⬜ 未开始 |
| **V0.4** | 互联智能（家长 APP + 语音） | ⬜ 未开始 |
| **V0.5** | 车体与防水集成 | ⬜ 未开始 |
| **V1.0** | 干杯一号整车交付 | 🏁 目标 |

# 📂 项目目录

```text
OpenKidCar/
├── README.md
├── LICENSE
├── .github/               # 社区文档 + Issue / PR 模板
│   ├── CONTRIBUTING.md
│   ├── CODE_OF_CONDUCT.md
│   └── SECURITY.md
├── docs/                  # 产品需求、架构、协议、路线图
│   ├── product_requirements.md
│   ├── roadmap.md
│   ├── architecture.md
│   ├── chassis_design.md        # 车体结构/尺寸/安全基线
│   ├── hardware_io_map.md       # 引脚分配图（接口契约）
│   ├── hardware_deployment_guide.md  # 硬件部署指导书（连线/下载/烧录）
│   ├── communication_protocol.md
│   ├── hardware_bom.md
│   ├── powertrain_sizing.md     # 动力系统选型计算书（电机/电池/电调）
│   ├── wiring_guide.md          # 接线图指导书（拿来即用版）
│   ├── firmware_todo.md         # 固件待办清单（从仿真到真车）
│   ├── xiaozhi_integration.md   # 小智语音助手集成方案
│   ├── development_notes.md     # 开发笔记与状态存档
│   └── development_log.md
├── hardware/
│   ├── bom/               # BOM 清单
│   ├── circuit/           # 电路设计
│   └── pcb/               # PCB 设计
├── firmware/
│   └── arduino/           # Arduino 固件
├── software/
│   ├── raspberry_pi/      # Raspberry Pi 软件
│   │   └── tools/         # 开发辅助工具（OCR 读图 / CDP 真实截图）
│   └── simulation_platform/  # 单页整车仿真台（index.html，双击离线可用）
├── cad/
│   └── body_design/       # 车身三维模型
├── media/
│   ├── images/            # 图片与视频素材
│   ├── 宣传物料/           # 效果图/三视图/爆炸图/宣传片
│   ├── prototype/         # 原型照片与视频
│   └── videos/            # 项目视频
└── logs/
    └── 开发日记/           # 开发过程记录
```

# 🖥️ 双端数字孪生（v1，开发中）

> 用**真实的大脑（树莓派）+ 小脑（Arduino）代码**跑真实信号，双端共享同一辆车。
> 无 3D 车模 —— 仪表盘 + 控制区 + 家长区。

```
一个进程 TwinCore（真实 Brain + CerebellumSim）
 ├─ http://localhost:8000  小车端：仪表盘区 + 控制区
 └─ http://localhost:8001  家长端：GPS / 电量 / 对讲 / 视频（手机友好）
```

<p align="center">
  <img src="media/images/twin_kid.png" alt="小车端：仪表盘区 + 控制区" width="72%">
  <img src="media/images/twin_parent.png" alt="家长端：GPS/电量/对讲/视频" width="24%">
</p>

运行方式：

```bash
# 一键启动：数字孪生双端 + 干杯助手桥接
cd software/raspberry_pi
scripts/start_xiaozhi.bat            # Windows：同时起 twin_server + xiaozhi_bridge

# 或手动分别启动：
.venv/Scripts/python.exe digital_twin/backend/twin_server.py 8000 8001
py-xiaozhi/.venv/Scripts/python.exe digital_twin/backend/xiaozhi_bridge.py 8010
# 浏览器打开 http://localhost:8000（小车端）与 http://localhost:8001（家长端）
# 手机访问家长端：同一 Wi-Fi 下用电脑局域网 IP，如 http://192.168.x.x:8001
```

> 双端数字孪生网页已完整开源在 GitHub（`software/raspberry_pi/digital_twin/`），代码见 [开发日志 Day 4](logs/开发日记/20260807-day4.md)。

# 🧪 整车仿真台（单页，离线可用）

一个网页看全项目：**双击 [`software/simulation_platform/index.html`](software/simulation_platform/index.html) 即可运行**（纯前端、零依赖、零网络请求）。

<p align="center">
  <img src="media/images/simulation_platform.png" alt="干杯一号 · 整车仿真台" width="92%">
</p>

- **大脑 + 小脑逻辑镜像**：`sim.js` 对照 `firmware/arduino/src/main.cpp`、`protection.h`、`calibration.h`、`wheel_speed.h`、`car_brain/brain.py`、`voice.py`、`login_guard.py` 实现（常量与判定顺序一致）
- **车辆视图**：顶视图（随车旋转、轨迹、前大灯光束、刹车灯、转向灯、灯带光晕、喷口蓝光、辐条转动）+ 侧视图（防滚架 968mm 参考线 / 头顶高度）
- **仪表**：速度弧表、SOC、电压/电流/温度、轮速闭环、里程、乘员/SSF
- **串口协议**：真实 CRC8 帧 `#CMD:参数;CK:XX` 双向滚动 + 解码标签；**手动发帧**输入框可发任意命令（自动补 CRC）
- **小脑 I/O · 保护 · PWM**：A0–A5 ADC 与换算、D9 电调脉宽、故障位 b1–b32、`compute_motor_pwm` 逐步拆解
- **故障注入**：链路断开 / 小脑不回包 / 低压 / 过流 / 过温 / NTC 断线 / 轮速失效 / 轮速标定 / 下坡超速 / CRC 错帧 / 重放旧序号 / MCU 卡死看门狗复位 / 断电重启
- **家长端手机**：密码门（10 次/60s 限速）、远程急刹（100ms×2s 重发）、设档位（250ms×1s 重发，`ERR:MOVING`）、GPS 轨迹、对讲/视频/上下电占位
- **语音指令**：唤醒 3s、一句话连说、分句级否定（「别停车」不触发）
- **项目资料**（8 个分页）：总览 / 功能矩阵（PRD 51 条逐项标注在本页的呈现状态）/ 协议与阈值 / 引脚分配 / 车体与质量（质量表 18 项、安全件与 S1–S4 检查单）/ 硬件与 BOM（51 项、4 块自研板、接线要点）/ 进度与评审 / 文档索引（17 篇）

> 说明与限制见 [`software/simulation_platform/README.md`](software/simulation_platform/README.md)：物理为简化模型；4G/GPS/远程上下电为占位；不构成安全认证。

# 🚀 快速开始

项目正处于 V0.1 原型开发阶段。可以先阅读 [产品需求文档](docs/product_requirements.md) 了解干杯一号的完整功能规划，或从 [系统架构](docs/architecture.md)、[通信协议](docs/communication_protocol.md) 和 [开发日志](docs/development_log.md) 开始了解技术细节。

想要参与共同开发？请先阅读 [贡献指南](.github/CONTRIBUTING.md) 与 [行为准则](.github/CODE_OF_CONDUCT.md)。

---

# 🧩 硬件计划

## 安全硬件基线（真车）

- **动力**：24V 动力系统，主回路 30A 慢断保险、**10AWG** 线、XT90-S 防打火
- **低压**：24V→5V/10A 分路供电（树莓派 5A / 灯带 5A / 外设 3A）
- **制动**：机械刹车为主 + A1 断电辅助 + 自锁急停/接触器双通道
- **转向**：机械转向，软件不控制前轮；D10 舵机仅台架演示
- **车体**：承重结构用钢管/铝架，3D 打印只做装饰；详细约束见 [chassis_design.md](docs/chassis_design.md)
- **电子接口**：传感器保护板 v0.1（KiCad）：A0–A5 RC 滤波/钳位 + 24V 分压；UART 电平转换模块 v0.1（TXS0102DCT）、IO 转接板 v0.1、急停/接触器控制板 v0.1，见 [hardware/circuit/README.md](hardware/circuit/README.md)

当前实验平台：

| 硬件 | 用途 |
|---|---|
| Raspberry Pi | AI主控 |
| Arduino | 车辆控制器 |
| OLED显示屏 | 仪表盘 |
| LED灯 | 状态显示 |
| 按钮 | 人机输入 |
| 传感器 | 环境感知 |
| 电机系统 | 后续接入 |

---

# 📖 开发日志

这个项目会记录完整过程。

包括：

- 从零学习电子控制；
- 第一次让 Raspberry Pi 和 Arduino 通信；
- 第一次控制电机；
- 第一次设计车身；
- 第一次让孩子驾驶自己制造的汽车。


开发过程本身，也是项目的一部分。

**最新进度**：[Phase 1 安全闭环](logs/开发日记/20261216-phase1.md)：物理刹车、500ms 轮速、24V 体系、机械转向、离线/EBRK 重发

---

# 🤝 欢迎参与

OpenKidCar 欢迎所有人的参与。

无论你擅长：

- AI开发
- Python
- Arduino
- 嵌入式
- 电路设计
- 机械设计
- 3D建模
- 产品设计

都可以参与。

贡献前请阅读 [贡献指南](.github/CONTRIBUTING.md) 与 [行为准则](.github/CODE_OF_CONDUCT.md)。如发现安全问题，请通过 [SECURITY.md](.github/SECURITY.md) 中说明的方式私密反馈。


你不需要是专家。

因为这个项目本身，就是探索：

**普通人如何借助 AI 学习并创造。**

---

# ❤️ 致我的孩子

也许多年以后，

你不会记得这辆车。

但我希望你记得：

你的爸爸曾经努力尝试创造一个属于你们的作品。

这个世界不仅可以被购买。

也可以被创造。

---

## 找得到我 / Find me

刘昂（RevolutionLA）—— 做本地优先的 AI 工具、开源硬件和昇腾部署。这个项目在 [GitHub](https://github.com/RevolutionLA-Bot/OpenKidCar) 与 [GitCode](https://gitcode.com/LLLAAAAA/OpenKidCar) 同步维护。

[GitHub 主页](https://github.com/RevolutionLA-Bot) · [GitCode 主页](https://gitcode.com/LLLAAAAA) · [个人站](https://revolutionla-bot.github.io/) · 公众号《理工男的内心骄傲》

有问题请开 Issue；想聊聊合作，欢迎邮件 [liuang0307@foxmail.com](mailto:liuang0307@foxmail.com)。

# 📜 License

本项目采用 [MIT License](LICENSE)，属于宽松型开源许可证：允许自由使用、修改与分发，包括商业用途，但需保留版权声明。