# MIB3-Simulator

在 Windows 或 macOS 的浏览器里离线运行奥迪 MIB3 原厂 MMI 界面

这款非官方模拟器只读访问本地升级包，无需实车或 QEMU，不启动完整车机系统

[使用指南](docs/guide.md) · [兼容性与测试](docs/testing.md) · [反馈问题](https://github.com/JaxsonWang/MIB3-Simulator/issues)

https://github.com/user-attachments/assets/bc8e81e7-746a-4605-82fc-1031670dddab

## 快速启动

1. [下载项目 ZIP](https://github.com/JaxsonWang/MIB3-Simulator/archive/refs/heads/main.zip) 并解压，安装 **64 位 Python 3.10 或更高版本**
2. 自备有权使用的 **奥迪 4420 升级包**（Audi GUI `39.20-232800`），解压到项目目录之外，仓库不含固件
3. 双击对应的启动脚本，选择直接包含 `Data` 和 `Meta` 的升级包根目录

| Windows | macOS |
| --- | --- |
| `Start HMI.cmd` | `Start HMI.command` |

浏览器会自动打开 MMI，运行期间请保留终端窗口，退出时按 `Ctrl+C`

如果缺少 Tkinter，或双击后没有弹出目录选择框，可用[命令行启动](docs/guide.md#命令行启动)

## 试一次模拟来电

1. 在 **本地音乐 → 添加音乐** 中选择一首歌，点击 **播放**
2. 打开 **虚拟车辆**，选择 **城市道路**，点击 **开始行驶**
3. 打开 **虚拟手机**，点击 **连接 → 模拟来电**，在浮窗接听后挂断

来电时音乐暂停，挂断后从原处继续播放，整个过程无需真实手机

想换辆车试试？打开 **车辆配置**，从 60 个车型选项中选择，也可以[保存多套车辆档案](docs/guide.md#车辆档案)
