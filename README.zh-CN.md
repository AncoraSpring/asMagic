<h1 align="center">
  <img src="docs/assets/sdk-banner.png" alt="asMagic Python SDK">
</h1>

<p align="center">实时接收 Apple 设备数据，转换设备坐标，并为 MuJoCo 和 3D 打印生成几何模型。</p>

<p align="center">
  <a href="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml"><img alt="持续集成状态" src="https://github.com/AncoraSpring/asMagic/actions/workflows/ci.yml/badge.svg"></a>
  <a href="#快速开始"><img alt="Python 3.10 或更高版本" src="https://img.shields.io/badge/Python-3.10%2B-385b91?logo=python&amp;logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/License-MIT-397161"></a>
</p>

<p align="center">
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="#接收数据">数据流</a> ·
  <a href="#模块">空间工具</a> ·
  <a href="#swift-软件包">Swift</a> ·
  <a href="https://doc.ancoraspring.com/asmagic">官方文档</a> ·
  <a href="README.md">English</a>
</p>

## 快速开始

需要 Python 3.10 或更高版本，以及 Git。请在虚拟环境中安装。

```bash
python -m pip install "asmagic @ git+https://github.com/AncoraSpring/asMagic.git@v1.4.0"
```

查询设备参考坐标，导出 MuJoCo 三轴坐标系，并生成可打印的标定立方体。这个示例可以在没有 iPhone 或图形窗口的环境中运行。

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

一次安装即可使用三个模块。也可以用 `from asMagic import asDevice, asTriad, asCube` 一次导入。

## 接收数据

在 [asMagic iPhone App](https://apps.apple.com/app/id6661033548) 的 **Stream** 中选择 **Camera + AR**，在 **Send settings** 启用 **AR Data**，并保持 App 在前台。使用 Wi-Fi 或以太网时，将 `"usb"` 换成 iPhone 的网络 IP 地址。USB 需要 asMagic 3.2 或更高版本。用数据线连接 iPhone 并信任电脑。主机配置和设备选择见[连接指南](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/quick-start)。

```python
from asMagic import ARDataSubscriber

with ARDataSubscriber("usb") as receiver:
    frame = receiver.receive(timeout=3000)  # 毫秒
    if frame is not None:
        print(frame.timestamp)
```

### 可接收的数据

| 数据与 Python 入口 | 可读取的内容 |
| --- | --- |
| [原生相机视频](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/camera-data-receiving-examples) · `CameraDataSubscriber` | 所选镜头的 RGB 帧、方向、分辨率、帧 ID 和 JPEG 或 HEVC 编码数据。可读取解码数组、预览转正后的图像或保存帧。 |
| [AR 与深度](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/ar-data-receiving-examples) · `ARDataSubscriber` | RGB、可用的深度与置信度、相机内参和位姿矩阵、速度及共享世界坐标信息。 |
| [iPhone IMU](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/imu-data-receiving-examples) · `IMUDataSubscriber` | 加速度计、陀螺仪、磁力计、重力与用户加速度。可用字段存在标志检查各传感器。 |
| [手柄](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/joystick-receiving-example) · `JoystickDataSubscriber` | 摇杆、命名按键、扳机、十字键，以及可用的运动、电量与连接状态。 |
| [3D 人体](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/body-tracking) · `BodyTrackingDataSubscriber`、`ARBodyDataSubscriber` | ARKit 的 91 关节骨架，或 MediaPipe 的 33 关键点多人输出。支持按名称读取关节，并查询置信度、人员 ID 和可用坐标空间。[关节目录](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/body-tracking/body-joint-catalog) |
| [2D 上半身](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/upper-body-tracking) · `BodyPoseDataSubscriber` | 上半身关键点、相对关节位置与角度、置信度和检测帧率。 |
| [手部](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/hand-tracking) · `HandPoseDataSubscriber` | 左右手、单手最多 21 个命名关节、置信度、像素坐标和固定排列的分析数组。 |
| [面部](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/face-and-hand-tracking) · `FaceDataSubscriber` | 面部位置和关键点。TrueDepth 可提供米制网格和 52 项表情系数，Vision 提供二维关键点。 |
| [AirPods 运动](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/airpods-and-gripper) · `AirPodsDataSubscriber` | 按 x、y、z、w 排列的头部旋转四元数和源时间戳。 |
| [Apple Watch 运动](docs/api.md#watch-http-interface) · `WatchIMUReceiver` | 姿态、角速度、重力和加速度。可接收 HTTP 批次或逐样本遍历，也可由 [iPhone 通过 USB 转发](docs/device-testing.md#usb-device-checks)。 |
| [夹爪数据](docs/protocols.md#controller-motion-and-gripper) · `ClawDataSubscriber` | 第一或第二个夹爪的开合角度与可用的电机数据。 |

旧版发送端可用 `FaceAndHandTrackingDataSubscriber`、`MagiClawDataSubscriber` 和 `LegacyWatchDataSubscriber` 接收。[兼容接口](docs/api.md#raw-and-legacy-apis) · [传输协议](docs/protocols.md)

### 数据处理与诊断

| 任务 | SDK 支持 |
| --- | --- |
| 接收与解码 | 接收单帧、连续遍历或逐帧回调。用 `subscribe()` 按名称选择数据流，读取帧的原始 Protobuf 或离线解码已保存的数据。也可用 `ProtobufSubscriber` 指定消息类型并接收原始消息。[Python API](docs/api.md) |
| 预览与绘图 | 显示 RGB 和深度，用 `TrackingPlotter` 绘制人体、手部和面部，或打开专用的 `HandTrackingWindow`。可在无窗口环境下保存图像。[追踪绘图 API](docs/api.md#optional-tracking-plots) |
| 查找 USB 设备 | 用 `usb_devices()` 和 `usb_status()` 列出设备并检查主机 USB 服务。用 `asmagic usb` 命令查询 UDID、诊断或配置连接。[USB 配置和设备选择](docs/USB.md) |
| 双向 USB 通信 | 使用 `USBConnection` 发布 JSON、JPEG 或二进制数据、接收数据包，以及和 App 交换有应答的命令。[USB 双向通信示例](docs/USB.md#send-data-and-receive-acknowledged-commands) |
| 测试数据流 | `asmagic-test` 支持 Wi-Fi 和 USB 引导检查，显示图像与追踪结果，并生成包含帧数和解码错误的 JSON 报告。[命令行指南](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/command-line) |

按数据类型运行 [Wi-Fi 和 USB 示例](examples/documentation/README.md)。遇到连接问题或字段缺失时，查阅[故障排查指南](https://doc.ancoraspring.com/asmagic/python-sdk/receiving-streamed-data/troubleshooting-and-compatibility)。

## 模块

### asDevice

提供 30 款 iPhone Pro、iPhone Pro Max 和 iPad Pro 的设备坐标。型号目录记录定义修订、标称尺寸和尺寸来源。[设备坐标标准](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard) · [型号参考](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard/models)

- 用 `DeviceFrames` 查询当前显示方向下的机身、屏幕和相机盖板参考系。传入实际画布尺寸，将 UI 像素转换到物理显示坐标系。
- 用 `Transform` 组合或求逆刚体变换，在坐标系间变换点和方向，以 `FrameGraph` 表示已知与待测的坐标关系。
- 用 `DeviceWorld` 把多台设备定位到同一坐标空间。可将世界坐标固定在参考设备的初始位姿，也可以让它跟随参考设备。
- 用标定后的 `CameraIntrinsics` 计算光线和视锥。用 `mujoco_body_xml()` 生成带参考点的 MuJoCo 机身。相机盖板坐标描述机械基准，光学对齐需要真机相机标定。

### asTriad

在 MuJoCo 中创建参数化的 RGB 坐标系。球心为原点，放置位置用米，原点球直径用毫米。[asTriad 指南](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad)

- 将坐标系放在固定位置，或通过局部偏移和旋转附着到 MuJoCo 的 body、geom 或 site。显示时可调整尺寸、逐轴显隐和控制标签。[放置和附着](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/simulation)
- 用 `TriadOverlay` 在现有查看器里同时显示多个坐标系，也可以运行 `asTriad` 查看器及附着演示。[查看器设置](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/quick-start) · [机器人示例](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/examples)
- 选择要保留的正方向轴，导出毫米制 STL 用于打印，或导出米制 MJCF 用于 MuJoCo。[打印导出](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/printing)

### asCube

生成可打印的标定立方体，并为 MuJoCo 提供相机视图导航。尺寸为相对平面间的距离，单位为毫米。[asCube 指南](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube)

- 用 `CubeSpec` 设置圆角、角部平面、嵌件孔和对角通道。可生成网格，导出 STL 或自包含的 MJCF 场景。[3D 打印](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/printing)
- 使用 `blade34` ArUco 预设或加载自定义 `MarkerLayout`。将标记 ID、标记到立方体的变换和角点导出为 JSON，或导出按实际尺寸打印的 SVG 标签。在 MuJoCo 中可开关标记显示。[ArUco 标记](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/markers)
- 将 `ViewCube` 加入仿真，通过点击切换视角、拖动旋转相机。用 `Viewer` 打开 MJCF 场景或接入运行中的 MuJoCo 模型。`ascube` 命令还支持正交视图、PNG 截图和无界面导出。[MuJoCo 集成](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/simulation) · [立方体快速开始](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/ascube/quick-start)

MuJoCo 原生查看器需要桌面 OpenGL 环境。几何文件可以在无界面环境中导出。

## Swift 软件包

Swift Package 独立发布。各指南列出了在 Xcode 中添加的包地址和产品名称。

| Swift 产品 | 平台与用途 |
| --- | --- |
| [`asDevice`](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/device-coordinate-standard/swift) | iOS 17+ 和 macOS 13+。设备参考系和共享坐标空间。访问条件见指南。 |
| [`asTriad`](https://doc.ancoraspring.com/asmagic/simulation-and-coordinates/astriad/realitykit) | iOS 15+、macOS 12+ 和 visionOS 1+。在 RealityKit 中使用原生 RGB 三轴实体。 |

## 参与贡献

本地测试和示例维护见[贡献指南](CONTRIBUTING.md)，版本记录见[更新日志](CHANGELOG.md)。源码采用 [MIT 许可证](LICENSE)。
