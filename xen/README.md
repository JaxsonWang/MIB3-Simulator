# 原厂 4.4.36 双域 Xen 离线台架

该模块独立于 `mib3.py` 离线 HMI 与 `aed/` 联动入口，用于在不修改原厂升级包文件的前提下，使用标准 QEMU TCG 启动 MIB3 原厂 Xen 4.8.0 与双域原厂 Linux 4.4.36 内核，并通过原厂 `wahrheit` 挂载只读系统卷、应用卷和 UI 资源卷，验证原厂 IVI 服务运行与本地 HTTP 应答

## 运行要求

- Python 3.10 或更高版本（仅使用标准库，不依赖 `dtc` 或第三方包）
- 标准 `qemu-system-aarch64`（支持 `virt,gic-version=2,virtualization=on` 与 TCG，无需源码补丁）
- 本机已解压的 MIB3 升级包目录（包含 `Data` 与 `Meta`）

## 启动方式

```bash
python3 -m xen /path/to/MHI3_AS_AU_P4420_8W0906961DD
```

常用参数：

- `--slot <槽位>`：选择指定槽位，默认沿用 `mib3.py hmi` 的最小槽位规则，并核对 `Meta/` 清单与 A/B 一致性
- `--qemu <路径>`：显式指定 `qemu-system-aarch64` 可执行文件路径
- `--timeout <秒>`：调整总超时预算（30–600 秒，默认 180 秒，覆盖准备、启动与客机验证，阶段阈值随总预算按比例扩展）
- `--verify-all-chunks`：除默认对 6 个启动组件做全量 SHA-1 分块校验外，也对 4 个大型磁盘镜像执行全量分块校验
- `--save-log <路径>`：独占新建本地文件保存本次串口采样日志（原始字节上限 2 MiB，拒绝覆盖已有文件、跟随符号链接或写入升级包目录），默认仅在终端输出脱敏阶段结果

## 退出码与验收口径

- `0`：M1（Xen 4.8.0 + Dom0 与 IVI 4.4.36 启动 + 原厂 `wahrheit` 只读挂载 `/dev/dm-*` 到 `/` 与 `/gpl` + 串口 `INIT DONE` 与真实 `/usr/sbin/challenge` + 无内核 panic）、M2（原厂 `/opt` 与 `/mnt/hmi_ui_res` 经 `/dev/dm-*` 只读挂载 + 完整读取 `/opt/hmi/ui/app/index.html` + 4 条 `/mnt/hmi_ui_res/*` 软链可解析）与 M3（仅回环无网卡 + 同一 PID 的 `servicemgrmibhigh`、`broker` 与 `viwi_registry` 持续存活 + 本地 `14714` `LISTEN` 且完整 HTTP 200 JSON 含 `status=ok`）全部通过
- `1`：升级包校验、路径安全或 QEMU 环境检查失败
- `2`：启动超时、QEMU 异常退出、出现内核崩溃或任一客机验证项未通过

## 边界与未验证项

- 全部原厂镜像以 QEMU `read-only=true` 与 `offset=128`（`hmi_ui_res.img` 为 `offset=0`）零拷贝只读挂载，不向原厂磁盘写入或格式化
- 默认采用 `-nic none`，保留原厂 `nftables` 防火墙规则，不暴露宿主网络
- 已在 macOS + 无补丁 QEMU 10.2.0 实测通过 M1–M3；Windows 标准 QEMU 实测、真实 AED 视频投射与触控回传、原厂 GPU 渲染、Apple Silicon HVF 加速以及完整 SYS Dom0 服务均尚未在本模块实现或验证
