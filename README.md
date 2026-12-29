# MIB3-Simulator

在 Windows 或 macOS 的浏览器里离线运行奥迪 MIB3 原厂 MMI 界面

这款非官方模拟器只读访问本地升级包，无需实车或 QEMU，不启动完整车机系统

[使用指南](docs/guide.md) · [兼容性与测试](docs/testing.md) · [反馈问题](https://github.com/JaxsonWang/MIB3-Simulator/issues)

## AED 应用页

双击 [Start AED.cmd](<Start AED.cmd>) 可在 Windows 上单独预览 AED，无需启动虚拟机。使用自动分配的回环端口和独立的浏览器预览档案。点击底部页码或左右滑动翻页，左侧主页键可回到原主屏。原有浏览器标签页需要刷新一次。

第 4 页显示常用应用，第 5 页按参考图排列八个入口，第 6 页显示最近打开的应用。常用和最近记录保存在当前浏览器。日历显示本机日期，其余入口展示离线说明，未接入在线服务或运行 Android APK。图标取自用户提供的截图，标题、按钮和分页独立渲染。

## 本机 QEMU 原厂内核诊断

[Start MMI VM.cmd](<Start MMI VM.cmd>) 只调用固件 Xen 双域启动测试，默认读取 `D:\Downloads\Other\B9-40XX` 分组 11。测试隔离网络，使用只读 IVI 镜像，最长运行 12 秒，串口日志保存在 `.local/serial-*.log`。此入口不启动 Alpine，也不会在失败后打开网页。详见 [Xen 诊断](docs/xen.md)。

当前测试中 IVI 在 `do_verity_setup` 返回 -3 后崩溃，未进入 MMI。`Stop MMI VM.cmd` 只用于旧版网页虚拟机，不控制限时原厂诊断。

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
