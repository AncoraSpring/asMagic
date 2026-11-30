# asMagic Python SDK

[English](README.md)

从 asMagic iPhone App 接收图像、深度、运动、手柄和追踪数据。SDK 也提供 iPhone 和 iPad 设备坐标系、MuJoCo 三轴标记和可打印的标定立方体。

## 安装

需要 Python 3.10 或更高版本，以及 Git。建议在虚拟环境中安装。

```bash
python -m pip install "asmagic @ git+https://github.com/AncoraSpring/asMagic.git@v1.3.0"
```

## 使用

在 iPhone 的 asMagic 中选择 **Stream → Camera + AR**，在 **Send settings** 启用 **AR Data**，并保持 App 在前台。USB 连接需要 asMagic 3.2 或更高版本。用支持数据传输的 USB 线连接 iPhone 并信任电脑。使用 Wi-Fi 时，将 `"usb"` 换成 iPhone 的 IP 地址。

```python
from asMagic import ARDataSubscriber

with ARDataSubscriber("usb") as receiver:
    frame = receiver.receive(timeout=3000)
    if frame is not None:
        print(frame.timestamp)
```

```python
import asMagic as am

phone = am.Device.DeviceFrames("iPhone17Pro", orientation="portrait")
print(phone.transform(target="01", source="11").translation)  # 单位是米

triad = am.Triad.AsTriad(size=20)  # 原点球直径为 20 mm
cube = am.Cube.AsCube.from_marker_design("blade34")
cube.export_stl("cube.stl")
cube.export_marker_svg("markers.svg")
```

也可以使用 `from asMagic import Device, Triad, Cube`。原有的 `asmagic` 接收器导入方式和命令继续可用。

连接和接收设置见 [Quick Start](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/quick-start)。各数据类型的 Wi-Fi 和 USB 脚本见[示例目录](examples/documentation/README.md)。
