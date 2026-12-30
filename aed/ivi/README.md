# 4420 与 0412 原厂转发器离线台架

该入口在一次性 ARM64 Linux 客机内运行 4420 的 SYS、IVI 组件和 0412 的 Android 原生组件，供核对转发器、输入服务、视频接收器及其硬件依赖

它与 [Android 桌面联动窗口](../README.md) 各自独立，不读写 AVD，不向车机发送消息，也不转发电脑的实际触摸

## 准备

在模拟器仓库根目录使用 64 位 Python 3.10+、Go、bsdtar 和 qemu-system-aarch64

本机使用 Apple Silicon macOS、QEMU 10.2.0 和 Debian ARM64 Linux 6.12.117+deb13-arm64，已分别验证 HVF 和 TCG 两种运行方式

用本地有权使用的 4420 升级包及 0412 的 system、vendor 原始 ext4 镜像，不需预先解开升级包

另准备一个本机私有目录，包含下列来自同一架构的文件

| 文件名 | 来源 |
| --- | --- |
| linux | ARM64 可直接启动的 Linux Image，需支持 PL011、initramfs、devtmpfs |
| evdev.ko、uinput.ko、binder_linux.ko | 必须与内核版本相同，使用已解压的模块 |
| busybox | ARM64 静态版，需包含 sh、su、chroot、mount、ip、insmod、nc、timeout、printf、awk 等常见工具，本机使用 Debian busybox-static 1.37.0 |

可从 Debian 的 arm64 安装器 netboot 目录取得 linux，从匹配版本 linux-image 包内取出上述三个驱动模块，为避免交叉污染，工具、依赖和镜像均保留在本机，勿提交到版本库

```sh
umask 077
python3 -m venv output/ivi-env
output/ivi-env/bin/python -m pip install -r aed/ivi/requirements.txt
output/ivi-env/bin/python -m aed.ivi /path/to/4420 /path/to/system.img /path/to/vendor.img \
  --runtime /path/to/arm64-runtime --qemu /path/to/qemu-system-aarch64
```

默认使用 HVF，支持用 `--slot 9` 显式指定与桌面 HMI 一致的应用槽位，也可用 `--accel tcg` 切换至 QEMU 软件模拟

## 本机验证结果

使用 4420 槽位 9 与 0412，两个原厂转发器在 14752 完成 RSTP 初始化并分别收到心跳，抽样时 12 个原厂进程存活

| 域 | 核对的进程 |
| --- | --- |
| 4420 SYS | broker、mcp_displaymanager、mcp_inputmanager、mcp_viwibridge、mcp_touchserver、mcp_input_hmi_test |
| 4420 IVI | comm_forwarder_rstp_host、viwi_registry、asterix |
| 0412 Android 原生组件 | broker、comm_forwarder_rstp_remote、RemoteTouch HAL |

客机通过原厂 TargetTouchEmu 接口发送固定滑动样本，原厂 `mcp_touchserver` 按顺序记录了主屏的三个坐标

该检查仅确认输入源接收，未观察到下游 `mcp_input_hmi_test` 收到对应触点，也未验证真实 AED 窗口响应

本机同时观察到 RSC 配置等待、RemoteTouch 挂起、TEE 驱动缺失与 HDCP 初始化失败，未观察到视频帧抵达

## 验证范围

- 仅读取已选升级包中的同版 SYS 和 IVI 根文件系统、LGPL 库，以及 0412 原厂转发器、broker、RemoteTouch 库和服务
- 仅在客机临时副本提高通信日志级别，原厂二进制、双端接口映射、连接参数和访问配置保持原样
- QEMU 使用 `-nic none` 和内存盘，在客机的回环上配置所需域地址，没有主机目录共享、外设直通、车载凭据、物理 UART 或对外监听
- 以客机内的进程、套接字与协议日志区分服务启动、套接字连接、握手及触点解析，输出只含固定阶段标记，原始服务日志留在客机
- 工具结束后自动关闭客机，清理临时文件，保留本机 Go 构建缓存

TCP 连接建立不能证明触摸已注册或投递，原厂输入管理器仍须等待显示管理器取得 RSC 配置，0412 端还需要 Android 上层服务初始化触摸设备

视频接收器能监听 4573 时，仍可能因缺少原车 TEE、HDCP 和 AED 视频对端而无法输出图像，本台架不替换认证，也不执行真实视频播放或 Android 图层合成

- 退出码 0 表示进程和通信检查通过，仍可能报告上述硬件限制
- 退出码 1 表示台架启动或镜像读取失败
- 退出码 2 表示采样完成但有检查未通过，或者参数、依赖检查失败
