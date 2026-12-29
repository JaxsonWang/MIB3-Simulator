# MIB3-Simulator

面向 Windows 和 macOS 的非官方 MIB3 离线模拟器项目，目标是通过 QEMU 在本机运行不同版本的 MIB3 固件

目前可以列出升级包里的 MMX3 组件目录，检查本机 QEMU 版本及 `virt` 虚拟板支持情况

## 4420 MMI 离线界面演示

视频展示了 4420 MMI 的主屏、驾驶模式和虚拟驾驶舱，当前命令行工具（CLI）暂不能启动完整固件

https://github.com/user-attachments/assets/bc8e81e7-746a-4605-82fc-1031670dddab

## 准备环境

- 使用 Python 3.10 或更高版本，无需第三方 Python 包
- 仓库不提供固件或下载服务，请自行从有权使用的来源取得升级包，解压到仓库外，选择直接包含 `Data` 和 `Meta` 的目录
- 仅检查固件目录时无需 QEMU，检查模拟环境时请自行安装 [QEMU](https://www.qemu.org/download/)，将 `qemu-system-aarch64` 加入 PATH，或用 `--binary` 指定可信的本机可执行文件

## 使用

在项目根目录执行以下命令，按实际情况替换路径，两个检查可以独立运行

**Windows · PowerShell**

```powershell
py -3 mib3.py inspect "D:\Firmware\MIB3"
py -3 mib3.py qemu --binary "C:\Program Files\qemu\qemu-system-aarch64.exe"
```

**macOS · 终端**

```sh
python3 mib3.py inspect "$HOME/Firmware/MIB3"
python3 mib3.py qemu
```

`inspect` 按 `Data/MMX3.*` 目录名分组，不限定版本号，不读取镜像内容，检查通过只表示识别到对应布局，无法据此判断升级包是否完整或可启动

`qemu` 只查询程序版本和虚拟板列表，不加载固件，通用 `virt` 虚拟板与原厂车机硬件仍有差异

## 参与开发

下一步计划验证内核启动与只读文件系统挂载，再逐步适配车机服务和显示链路，反馈兼容性问题时请注明操作系统、固件版本和脱敏后的错误信息，请勿上传固件、解包文件或车辆个人数据
