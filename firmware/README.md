# 柔性力学传感器固件说明

这个目录只负责板端部分，不包含桌面端依赖和上位机运行逻辑。

## 包含内容

- `main.py`：部署到开发板文件系统根目录的 MicroPython 启动脚本

## 适用硬件

- 开发板：`ESP32-S3-N16R8`
- ADC 引脚：`GPIO4`
- ADC 通道：`ADC1_CH3`
- 衰减：`ATTN_11DB`
- 采样率：`50 Hz`
- 串口波特率：`115200`

## 固件来源

MicroPython 固件镜像请从官方页面下载：

<https://micropython.org/download/ESP32_GENERIC_S3/>

对于 `ESP32-S3-N16R8`，应选择：

- `Firmware (Support for Octal-SPIRAM)`

官方页面说明 Octal SPIRAM 板卡需要使用 `spiram-oct` 变体。

## 部署步骤

### 1. 刷写 MicroPython

```powershell
esptool --port COM14 erase_flash
esptool --port COM14 --baud 460800 write_flash 0 .\ESP32_GENERIC_S3-SPIRAM_OCT-<version>.bin
```

如果刷写失败，可降低速率后重试。

### 2. 复制启动脚本

```powershell
mpremote connect COM14 fs cp .\firmware\main.py :main.py
mpremote connect COM14 soft-reset
```

## 脚本行为

[`main.py`](/d:/Projects/MechanicalSensor/firmware/main.py) 启动后会：

1. 初始化 `GPIO4 / ADC1_CH3`
2. 每秒打印一次设备 banner
3. 按 `50 Hz` 持续输出采样数据

输出格式如下：

```text
MLINK,device=flexible_mechanical_sensor,proto=1,board=esp32-s3-n16r8,rate_hz=50,pin=4,adc=adc1_ch3,atten_db=11,raw=read_u16,unit=uV
DATA,<ticks_us>,<raw_u16>,<uv>
```

其中：

- `ticks_us`：板端时间戳
- `raw_u16`：`ADC.read_u16()` 的原始值
- `uv`：`ADC.read_uv()` 的微伏值
