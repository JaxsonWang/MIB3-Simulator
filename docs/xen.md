# 离线试启动

在项目目录使用可信的本地固件包，按需指定 QEMU 可执行文件。

```powershell
python mib3.py run "D:\Firmware\MIB3"
python mib3.py run "D:\Firmware\MIB3" --domain dom0sl --variant 11 --seconds 5 --binary "C:\Program Files\qemu\qemu-system-aarch64.exe"
```

默认选择 domuli 和分组 11，运行约 5 秒后自动退出。仅支持已识别的 128 字节 ESO SWUP 头、ARM64 Image 和 gzip/newc 初始内存盘。程序将两份载荷复制到临时目录，使用 QEMU virt 自带设备树，不挂载车机磁盘，不启用虚拟网卡或图形窗口。控制连接仅使用本机回环地址。临时文件随测试结束清理。未验证原厂签名。

退出码 1 表示输入或运行环境错误，2 表示启动初期检测到多次取指异常，0 仅表示测试完成。P4420 在 Windows QEMU 11.2.0 上测试两个内核均遇到重复取指异常，尚未进入 MMI。

## 参与开发

下一步计划验证内核启动与只读文件系统挂载，再逐步适配车机服务和显示链路，反馈兼容性问题时请注明操作系统、固件版本和脱敏后的错误信息，请勿上传固件、解包文件或车辆个人数据
## 通过原厂 Xen 试启动 Dom0

```powershell
python mib3.py run "D:\Firmware\MIB3" --xen
python mib3.py run "D:\Firmware\MIB3" --xen --verbose --seconds 10
```

此模式使用 dom0sl、4 个虚拟 CPU 和 3072 MiB 内存。需要 QEMU 同目录或 PATH 中的 dtc。程序在临时目录内修改 QEMU 生成的设备树，只读取原始升级包。未挂载车机磁盘，未启用虚拟网卡。默认显示关键日志，--verbose 输出串口日志的前 1 MiB。

在 Windows、QEMU 11.2.0 和 P4420 上，Xen 4.8.0 已引导 Dom0 Linux 4.4.36，解包 initramfs 并运行原厂 PID 1，串口可见 `[wahrheit] Version: 0.2.7`。此配置按 P4420 的设备树设置唤醒和电源管理参数，为四个虚拟 CPU 分配两组调度掩码，并保留 Xen 自动生成的共享内存节点。

启动参数指定只读根设备 `/dev/sda8`，虚拟机尚未连接这块磁盘。内核启用了 Exynos 平台 UFS，未启用 QEMU 所提供的 PCI UFS 驱动。测试中 PID 1 报告过未定义指令，随后仍打印版本信息。尚未确认根文件系统挂载，未启动 MMI。

此模式返回 1 表示环境或输入错误，2 表示检测到崩溃，3 表示未观察到 Linux 版本日志，0 仅表示观察到版本日志。

## 双域诊断

```powershell
python mib3.py run "D:\Downloads\Other\B9-40XX" --dual --seconds 7 --verbose
```

在 QEMU 11.2.0 上使用八个虚拟 CPU，同时启动 Dom0 与 IVI。IVI 通过 virtio 只读访问分组 11 的根镜像。P4420 测试中两个 Linux 4.4.36 内核均进入初始内存盘，IVI 的 wahrheit 报告 `-3 (do_verity_setup)`，随后内核崩溃。此路径无法进入 MMI。使用界面请运行项目根目录的 Start MMI VM.cmd。

## 临时串口记录

在当前 PowerShell 会话设置 `$env:MIB3_SERIAL_LOG = '1'`，Xen 诊断退出时会将已有串口文件完整复制到 `.local/serial-*.log`。默认关闭，使用 `Remove-Item Env:MIB3_SERIAL_LOG` 恢复默认。控制台仍只读取前 1 MiB。日志仅保存在本机，可能含设备信息。

使用 `python -X utf8 serial_report.py .local/dual-final.log` 离线读取单次启动记录。每个文件应只含一次启动。报告按原始行号排列，区分 IVI 和未标记输出，省略该域首次崩溃后的重复内容。模块初始化返回 0 无法证明根卷验证成功。缺少事件也可能源于日志截断或过滤。
