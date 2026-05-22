# 柔性力学传感器桌面端插件说明

`desktop/` 是柔性力学传感器项目的桌面端子项目，用来把板端串口数据接入 `ModLink Studio`。

## 项目职责

桌面端插件负责：

- 探测符合协议的 USB 串口设备
- 读取板端 `MLINK` 协议数据
- 校验 banner
- 将样本转换成 ModLink 可识别的两条 `signal` 流：
  - `adc_uv`
  - `sensor_resistance_kohm`

板端串口仍输出微伏值，桌面端按 `680k` 固定电阻接 `3.3V`、传感器电阻接地的分压关系换算电阻：

```text
R_sensor_kOhm = 680.0 * (uv / 1_000_000) / (3.3 - uv / 1_000_000)
```

## 环境管理

这个目录是一个独立的 `uv` 项目，直接依赖已发布的 `modlink-studio`。

初始化环境：

```powershell
cd .\desktop
uv sync --dev
```

## 运行方式

启动测试：

```powershell
cd .\desktop
uv run pytest
```

启动 ModLink Studio：

```powershell
cd .\desktop
uv run modlink-studio
```

当前插件通过 `modlink.drivers` entry point 暴露给宿主，因此只要和 `modlink-studio` 处于同一环境，宿主启动时就能自动发现它。

## 目录结构

```text
desktop/
├─ flexible_mechanical_sensor/
│  ├─ driver.py
│  ├─ factory.py
│  └─ protocol.py
├─ tests/
├─ pyproject.toml
└─ README.md
```

## 更多说明

硬件接线、MicroPython 固件刷写、板端脚本部署和整体使用流程，请查看仓库根目录的 [README.md](/d:/Projects/MechanicalSensor/README.md)。
