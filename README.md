# 柔性力学传感器

这是一个面向柔性力学传感器的实验项目，目标是把 `ESP32-S3` 采到的模拟量稳定接入 `ModLink Studio`，先完成从板端到桌面端的实时链路，再逐步扩展后续的数据处理与力值换算能力。

当前版本采用：

- 板端：`ESP32-S3-N16R8 + MicroPython`
- 传输：USB 串口
- 桌面端：ModLink driver 插件
- 输出数据：板端串口保留 `raw ADC` 与 `uV`，桌面端暴露 `uV` 与 `kOhm` 两条信号流

## 项目状态

当前仓库是首版实现，范围刻意控制为：

- 一块 `ESP32-S3-N16R8`
- 一个柔性传感器
- 一个 `ADC1` 通道
- 不做力值换算
- 不引入 `esp-idf`

这版重点是先把采样、串口协议、桌面端接入和 ModLink 实时显示链路跑通。

## 展示图

| 开发板 | 传感器 |
| --- | --- |
| ![ESP32-S3 开发板](assets/esp32-s3-square.jpg) | ![传感器](assets/sensor-square.jpg) |

## 功能概览

- 板端以 `50 Hz` 采集 `GPIO4 / ADC1_CH3`
- 每个样本同时输出：
  - `raw_u16`
  - `uv`
- 桌面端通过 USB 串口自动探测设备
- ModLink 中暴露两条 `signal` 流：
  - `adc_uv`
  - `sensor_resistance_kohm`
- 数据按固定 `chunk_size = 10` 打包发送给宿主

## 仓库结构

```text
repo/
├─ assets/                 # 图片资源与 README 用裁剪图
├─ firmware/               # 板端脚本与固件说明
│  ├─ main.py
│  └─ README.md
└─ desktop/                # 桌面端 ModLink 插件项目
   ├─ pyproject.toml
   ├─ flexible_mechanical_sensor/
   ├─ tests/
   └─ README.md
```

板端和桌面端虽然放在同一仓库，但环境和职责完全分开：

- `firmware/` 不依赖桌面端 Python 环境
- `desktop/` 是独立的 `uv` 项目

## 硬件信息

- 开发板：`ESP32-S3-N16R8`
- ADC 引脚：`GPIO4`
- ADC 通道：`ADC1_CH3`
- 衰减：`ATTN_11DB`
- 串口波特率：`115200`
- 采样率：`50 Hz`

## 快速开始

### 1. 刷写 MicroPython 固件

固件来源使用官方页面：

- 下载页：<https://micropython.org/download/ESP32_GENERIC_S3/>
- 选择项：`Firmware (Support for Octal-SPIRAM)`
- 说明：官方页面明确要求 Octal SPIRAM 板卡使用 `spiram-oct` 变体

截至 `2026-04-08`，页面显示的最新稳定版为 `v1.28.0`，发布日期为 `2026-04-06`。

本仓库不固定某个固件二进制文件名。建议始终从官方页面下载当前版本后再刷写。

示例流程：

```powershell
esptool --port COM14 erase_flash
esptool --port COM14 --baud 460800 write_flash 0 .\ESP32_GENERIC_S3-SPIRAM_OCT-<version>.bin
```

如果高波特率刷写失败，可以去掉 `--baud 460800` 重试。

### 2. 部署板端脚本

把 [`firmware/main.py`](/d:/Projects/MechanicalSensor/firmware/main.py) 复制到板端文件系统根目录：

```powershell
mpremote connect COM14 fs cp .\firmware\main.py :main.py
mpremote connect COM14 soft-reset
```

板端启动后会自动开始输出采样数据。

### 3. 初始化桌面端环境

桌面端依赖位于 [`desktop/`](/d:/Projects/MechanicalSensor/desktop)，直接依赖已发布的 `modlink-studio`。

```powershell
cd .\desktop
uv sync --dev
```

### 4. 启动 ModLink Studio

```powershell
cd .\desktop
uv run modlink-studio
```

由于 `uv sync` 会把当前插件项目安装到同一环境中，ModLink Studio 启动后可以直接发现 `flexible-mechanical-sensor` 这个 entry point。

## 数据链路

板端通过 USB 串口输出 UTF-8 文本行：

```text
MLINK,device=flexible_mechanical_sensor,proto=1,board=esp32-s3-n16r8,rate_hz=50,pin=4,adc=adc1_ch3,atten_db=11,raw=read_u16,unit=uV
DATA,<ticks_us>,<raw_u16>,<uv>
```

其中：

- `raw_u16` 来自 `ADC.read_u16()`
- `uv` 来自 `ADC.read_uv()`

桌面端插件会：

- 忽略启动噪声和坏格式行
- 先等待 `MLINK` banner
- 再把板端 `uv` 样本转换成两条并行 `signal` 流

两条流的定义如下：

- `adc_uv`
  - 含义：微伏值
  - 单位：`uV`
  - shape：`[1, 10]`
- `sensor_resistance_kohm`
  - 含义：传感器电阻
  - 单位：`kOhm`
  - shape：`[1, 10]`

电阻换算基于分压接法：`680k` 固定电阻接 `3.3V`，传感器电阻接地，ADC 采中点电压。桌面端使用：

```text
R_sensor_kOhm = 680.0 * (uv / 1_000_000) / (3.3 - uv / 1_000_000)
```

当电压达到或超过 `3.3V` 时，电阻流输出 `inf`，表示分母趋近 0 的饱和/开路状态。

## 开发与测试

运行桌面端测试：

```powershell
cd .\desktop
uv run pytest
```

当前测试覆盖：

- 串口协议解析
- banner 校验
- 串口设备探测
- uv / resistance 双流发帧
- 超时与串口异常上报

## 子目录说明

- 板端说明见 [`firmware/README.md`](/d:/Projects/MechanicalSensor/firmware/README.md)
- 桌面端说明见 [`desktop/README.md`](/d:/Projects/MechanicalSensor/desktop/README.md)
