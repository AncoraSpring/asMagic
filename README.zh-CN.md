<h1 align="center">
  <img src="docs/assets/sdk-banner.png" alt="asMagic Python SDK">
</h1>

<p align="center">接收 iPhone 传感器数据，查询设备坐标，并为 MuJoCo 和 3D 打印生成几何模型。</p>

<p align="center">
  <a href="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml"><img alt="持续集成状态" src="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml/badge.svg"></a>
  <a href="#快速开始"><img alt="Python 3.10 或更高版本" src="https://img.shields.io/badge/Python-3.10%2B-385b91?logo=python&amp;logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/License-MIT-397161"></a>
</p>

<p align="center">
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="#模块">模块</a> ·
  <a href="examples/documentation/README.md">示例</a> ·
  <a href="README.md">English</a>
</p>

## 快速开始

需要 Python 3.10 或更高版本，以及 Git。建议在虚拟环境中安装。

```bash
python -m pip install "asmagic @ git+https://github.com/AncoraSpring/asMagic.git@v1.4.0"
```

查询 iPhone 的参考坐标，导出 MuJoCo 三轴坐标系，并生成可打印的标定立方体。

```python
import asDevice
import asTriad
import asCube

phone = asDevice.DeviceFrames("iPhone17Pro", orientation="portrait")
print(phone.transform(target="01", source="11").translation)  # 单位为米

asTriad.export_mjcf("axes.xml", size=20)  # 原点球直径为 20 mm

cube = asCube.AsCube.from_marker_design("blade34")
cube.export_stl("cube.stl")
cube.export_marker_svg("markers.svg")
```

也可以用 `from asMagic import asDevice, asTriad, asCube` 一次导入三个模块。MuJoCo 原生查看器需要桌面 OpenGL 环境，上述导出可以在无界面环境中运行。

## 模块

| 导入名 | 用途 | 文档 |
| --- | --- | --- |
| `asMagic` | 接收图像、深度、运动、手柄和追踪数据 | [接收示例](examples/documentation/README.md) |
| `asDevice` | 查询 iPhone 和 iPad 的参考坐标系并转换坐标 | [设备坐标标准](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/device-coordinate-standard) |
| `asTriad` | 在 MuJoCo 中绘制 RGB 三轴并导出可打印模型 | [asTriad 指南](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/astriad) |
| `asCube` | 生成 ArUco 标定立方体并添加 MuJoCo 视图控件 | [asCube 指南](https://doc.ancoraspring.com/asmagic/sensors-and-simulation/ascube) |

## 接收数据

在 [asMagic iPhone App](https://apps.apple.com/app/id6661033548) 的 **Stream** 中选择 **Camera + AR**，在 **Send settings** 启用 **AR Data**，并保持 App 在前台。使用 USB 时，需要 asMagic 3.2 或更高版本。用数据线连接 iPhone 并信任电脑。使用 Wi-Fi 时，将设备接入同一网络，并把 `"usb"` 换成 iPhone 的 IP 地址。

```python
from asMagic import ARDataSubscriber

with ARDataSubscriber("usb") as receiver:
    frame = receiver.receive(timeout=3000)  # 毫秒
    if frame is not None:
        print(frame.timestamp)
```

电脑端配置见 [USB 设置](docs/USB.md)，其他数据类型见 [Wi-Fi 和 USB 示例](examples/documentation/README.md)。使用 `asmagic-test` 诊断连接。

## 参与贡献

本地测试和示例维护见[贡献指南](CONTRIBUTING.md)，版本记录见[更新日志](CHANGELOG.md)。
