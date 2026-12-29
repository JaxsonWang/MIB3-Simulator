# 兼容性与测试

[返回首页](../README.md) · [使用指南](guide.md)

## 固件兼容性

当前适配奥迪 4420 升级包中的 Audi GUI `39.20-232800`，请自行从有权使用的可信来源取得升级包，仓库不提供固件或下载服务

4420 的应用镜像超过 2 GiB，需要 64 位 Python 3.10 或更高版本

模拟器在 `Data` 下查找同一发行版的 `MMX3.fs_opt_ivi_*` 和 `HmiRes.UI_*` 目录，以只读方式从配套镜像的 TFFS 文件系统按需加载界面资源，无需另行提取到磁盘

默认选择编号最小的应用槽位，已核对的 4420 包中，`9`、`11`、`12` 和 `13` 使用同一版界面，可在[启动命令](guide.md#命令行启动)后追加 `--slot 11` 指定槽位

### 4420 车型检查结果

在 macOS 和 Chrome 上检查了 60 个车型选项，均能进入车辆和设置首屏、切换驾驶模式并回读

检查范围内有 53 项资源完整，另 7 项缺少对应的驾驶模式图片或动画，编号为 `38000`、`38500`、`49000`、`49506`、`51227`、`58000`、`58106`

以上结果仅适用于本次检查的 4420 包，其他版本和 Windows 实机运行情况尚未验证

## 检查升级包和 QEMU 环境

以下命令均从项目根目录运行，请把示例路径换成本机路径

- `inspect` 按目录名列出 MMX3 组件，不验证镜像完整性或启动能力
- `qemu` 检查 [QEMU](https://www.qemu.org/download/) 版本及 `virt` 虚拟板支持情况，未将 `qemu-system-aarch64` 加入 PATH 时可用 `--binary` 指定路径

正常使用 HMI 不需要运行这两项检查，`qemu` 命令也不会启动虚拟机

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

## 自动化验收

仅批量检查需要安装 [requirements-audit.txt](../requirements-audit.txt) 中的可选依赖，验收工具启动独立的本机只读服务和无头浏览器，不复用日常浏览器的登录资料，也不读写个人车辆档案

**Windows · PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-audit.txt
.\.venv\Scripts\python.exe mib3.py audit "D:\Firmware\MIB3" --browser msedge
```

**macOS · 终端**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-audit.txt
.venv/bin/python mib3.py audit "$HOME/Firmware/MIB3"
```

### 检查范围

默认运行以下两组检查

- **车型矩阵** 在车型模式进入主屏，核对车辆首屏的动力和监视器入口，打开驾驶模式，切换到动态并回读虚拟车辆状态，再进入设置首屏
- **多级菜单** 在全功能预览模式下，从燃油 A4 的可见入口逐层导航，再检查 RS、纯电和插电混动的差异菜单，页面可见仅代表已进入页面，未逐一操作所有控件

| 参数示例 | 作用 |
| --- | --- |
| `--scope matrix` | 仅检查车型，默认遍历 60 项 |
| `--scope menus` | 仅检查多级菜单 |
| `--model 49100 --model 49106` | 限定车型矩阵中的车型，可重复指定，不能与 `--scope menus` 同用 |
| `--max-depth 8` | 菜单遍历深度，默认 5，范围 1 到 8 |
| `--jobs 4` | 并发页面数，默认 4，范围 1 到 8 |
| `--slot 11` | 指定应用槽位 |
| `--browser msedge` | 使用已安装的 Edge，默认使用 Chrome（`chrome`），也支持另行安装的 Playwright `chromium` |

### 查看结果

每次检查会在 `output/audit-*` 下创建新目录并逐项写入 JSON，结束后打开 `report.html` 查看截图及结果，或读取 `report.json` 进行分析

- 车型交互完成但缺少界面素材时，报告会单独标注并列出资源路径
- 车型检查失败、缺少素材、页面异常、空白或点击无变化会返回非零退出码
- 持续加载、功能不可用、重复、跳过和未覆盖会分别列出，不计作有效页面

截图可能包含原厂界面，请仅在本机保留

## 反馈兼容性问题

请在 [GitHub Issues](https://github.com/JaxsonWang/MIB3-Simulator/issues) 注明操作系统、浏览器、固件版本、所选槽位和脱敏后的错误信息，请勿上传固件、解包文件或车辆个人数据
