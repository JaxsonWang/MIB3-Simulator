# AED 0412 原厂桌面与 4420 联动

在 Apple Silicon Mac 的专用 Android 9 模拟器中运行本地 0412 固件里的 `Home.HomeApp.apk`，保留原厂 APK 和签名

联动模式在原厂 AED 桌面内保留一个 WebView 66，加载本机 4420 升级包里的原厂 MMI

桌面和 MMI 共用从 0412 `SystemUI.apk` 加载的快捷栏，切换内容时两边都保留在内存里

## 选择启动方式

已有首次导入镜像可直接[从磁盘映像启动](#从-macos-磁盘映像启动)，从源码运行请先完成[环境准备](#首次准备)，已有 AED 独立环境可直接[准备联动组件](#准备联动组件)

| 模式 | 入口 | 适用范围 |
| --- | --- | --- |
| AED 与 4420 联动 | [Start Linked.command](Start%20Linked.command) | Apple Silicon Mac，从 AED 桌面进入 MMI |
| AED 独立桌面 | [Start AED.command](Start%20AED.command) | Apple Silicon Mac，仅运行原厂桌面和已有应用，无需 4420 |
| 4420 独立 HMI | [原有启动脚本](../README.md#快速启动) | Windows 或 macOS，在浏览器操作完整模拟面板，无需 AED |

### 从 macOS 磁盘映像启动

两种映像都在 Apple Silicon Mac 上使用，需要原生 64 位 Python 3.10 或更新版本，以及你有权使用的 4420 升级包目录

| 映像 | 第一次双击 **启动联动.command** 时选择 |
| --- | --- |
| `MIB3-Simulator-AED-Setup.dmg` | 先选完整的中国区 4420 固件目录，再选已安装所需组件的 Android SDK 根目录 |
| `MIB3-Simulator-AED.dmg` | 先选已准备好联动组件的 `output/aed-p1`，再选 4420 固件目录 |

首次导入版要求固件根目录直接包含 `Data`、`Meta`，并在 `Data/AED.OTAFilecopy_*/0/` 中保留原始 `AED_CN_OTA.zip`，仅支持 0412-13.3.0 完整包

SDK 中须已安装 Android Emulator、Platform-Tools 和 `system-images;android-28;google_apis;arm64-v8a`，请选择可信的本机目录，启动器会运行其中的模拟器和 ADB

首次导入会离线提取所需的原厂桌面、应用和通信资源，在 `~/Library/Application Support/MIB3-Simulator/Environments` 下创建专用 AVD，并引用你选的 SDK，不用手动解包、编译或安装 npm、JDK

运行期间保留固件、SDK 和磁盘映像，终端提示联动就绪后，可双击 **应用信息.command** 或 **Audi connect 设置.command** 打开原厂界面

重复启动遇到联动端口占用时只显示提示，不重启模拟器，按 `Ctrl+C` 停止联动后可推出映像，模拟器可从窗口单独关闭

两种映像共用 `~/Library/Application Support/MIB3-Simulator/linked.json`，已有可用记录时双击直接启动

需要更换环境时，先退出之前的联动和专用模拟器，将启动命令拖进终端，再追加空格和 `--configure`，首次导入版会新建独立环境，原先的 AVD 和用户数据保留

只有 AVD 路径、屏幕参数、系统镜像、联动组件和 4420 主屏资源全部通过预检后才更新记录，失败时保留上次配置，不要手动移动已创建的 AVD

如需只初始化并检查资源，可在挂载后执行以下命令，两步都不连接 ADB 或启动模拟器

```sh
START="/Volumes/MIB3 Simulator Setup/启动联动.command"
"$START" --configure --sdk "/path/to/Android/sdk" --firmware "/path/to/4420"
"$START" --check
```

#### 在本机制作映像

[构建器](image/build.py)将两种映像分别写入 `output/aed-p1/image-p5/`，不包含原厂固件、SDK、AVD、私钥或用户数据，均为个人本机验证用的未签名、未公证样品

精简版只携带联动程序和网页脚本，在项目根目录执行 `python3 -B aed/image/build.py` 即可制作

首次导入版另带自研的 3 个 APK、3 个 JAR、原生 arm64 esbuild 和只读提取工具，制作前须先完成[联动组件构建](#准备联动组件)

若 `output/aed-p1/node_modules/esbuild/bin/esbuild` 仍是 Node 包装脚本，确认项目锁定的依赖可信后执行 `npm rebuild esbuild --prefix output/aed-p1`

```sh
LIB="$(output/aed-p1/venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
python3 -B aed/image/build.py --setup --library "$LIB"
```

若使用其他环境，将 `LIB` 替换为按 [requirements.txt](requirements.txt) 安装了固定版本依赖的本机目录，其中应直接包含 `dissect` 和对应的 `.dist-info` 目录

首次导入版保留 dissect.extfs 的 AGPL-3.0-or-later、dissect.cstruct 和 dissect.util 的 Apache-2.0 及 esbuild 的 MIT 许可，分发前需另行确认相应义务

### 从 AED 进入 4420

1. 双击联动入口，选择直接包含 `Data` 和 `Meta` 的 [4420 升级包目录](../docs/testing.md#固件兼容性)，运行期间保留终端窗口
2. 如果 Android 显示首次全屏提示，点 **知道了**，等终端确认 AED、原厂快捷栏与 4420 都已就绪
3. 在 AED 小组件页向左滑到应用网格，点 **车辆**、**MMI 设置** 或 **媒体** 进入相应原厂页面
4. 点左侧 **Home** 返回 AED，再从左侧直接切到电台、媒体、电话或导航

### 原厂 Home 应用网格

在小组件页向左滑一次可看到第一屏，再向左滑进入第二屏，图标、标签、翻页和拖动由 0412 的原厂 Home APK 处理

| 应用网格 | 联动模式默认入口 |
| --- | --- |
| 第一屏 | 电台、媒体、电话、导航、手机应用、车辆、收藏、MMI 设置 |
| 第二屏 | 帮助、用户、信息、优选加油、智慧停车、关联手机应用、流量管家 |

[独立桌面](menu/LaunchTarget.java)按相同顺序平铺 11 个 MMI 示例图标，点按只返回桌面

第二屏的 4 个 Android 应用只显示驾驶员已安装且可启动的项，独立启动无需 `--catalog-only`，也不会额外安装这 4 个应用

联动模式的菜单顺序来自 `/system/etc/default-config/config.json` 的 `home.elements`，在[本地菜单适配器](menu/AppDisplayLib.java)中保留已接入的 MMI 命令和驾驶员当前可启动的原厂应用，模拟器未运行整套 AppInformationService、原厂配置和最近使用记录服务，实车还会根据车型、用户和服务状态调整菜单

原厂 **最近使用** 卡片要求登录 myAudi，模拟器不提供登录服务，原厂 `RecentsProvider` 以普通应用运行时也无法取得跨用户权限，模拟器保留现有授权

Home 应用上下文使用原包的 `Theme.Audi.Asterix` 主题，登录提示以深色背景和白字显示，关闭后恢复全屏

原配置的 `CONNECT_APPS` 在 0412 中没有可解析的独立应用入口，联动桌面不为它创建图标

6 个 WEB 候选、人工地点查询和道路救援缺少所需代理服务，应用市场和娱乐的原包与当前 ARM64 模拟器不兼容，这些条目也不在网格显示

首次联动时，启动器为专用驾驶员用户 10 按需安装 5 个原厂 APK，核对版本并保留原有安装，不自动授予这些应用权限、登录或代为接受协议

- **优选加油、智慧停车、关联手机应用、流量管家** 从第二屏直接启动，离线测试仅验证到原厂用户协议页
- **Audi connect 设置** 由 0412 默认菜单过滤，联动就绪后可从 Mac 双击 [Open Audi connect.command](Open%20Audi%20connect.command) 直接进入原厂应用，桌面的 **MMI 设置** 仍打开 4420 页面

打开独立 Android 应用后使用屏幕底部的 Android 返回键或主页键，原厂快捷栏只在桌面联动窗口内显示

### 原厂应用信息

联动就绪后，双击 [Open App Info.command](Open%20App%20Info.command)，或在磁盘映像内选择 **应用信息.command**

上下滑动浏览已安装应用，点左上角返回箭头或 Android 返回键退出

[只读宿主](appinfo/viewer/Viewer.java)在普通应用进程内加载 0412 `CarSettings.apk`，由原厂 `CarSettingActivity` 进入 `ApplicationSettingsFragment`，列表布局、图标和筛选逻辑由原厂组件处理

列表查询当前模拟器驾驶员的 Android 包管理器，因此会包含开发镜像自带的应用，原厂规则隐藏了部分系统组件及 MMI 代理，列表数量与固件包总数不同

宿主没有系统权限，不替换系统设置，不提供停用、强行停止、清除数据或变更权限等管理操作

编译时仅使用原厂类的声明，成品 JAR 只包含本地接线代码，原包和原厂车载接口库由启动器逐字节核对后从专用 AVD 的 `/system/usr` 加载

### 画面和触摸

[本地合成器](link/composer/DisplayLayers.java)在同一个 Android 窗口内分配触摸，手指从桌面开始滑动时，经过其他区域也由桌面继续处理

- **左侧快捷栏** 来自 0412 原厂 SystemUI 的 MGDA 控件，中间区域由当前显示的 AED 桌面或 4420 页面接收点击和滑动
- **顶部状态栏和通知中心** 由 4420 原厂 MMI 绘制，在 AED 桌面也能从顶部中央的短横条向下拖动，点左侧空白处收起通知中心
- **通知横幅** 只占用它覆盖的触摸区域，横幅外仍可操作当前页面
- 在应用网格打开 **帮助 → 配置向导**，4420 原厂弹窗会暂时盖住左侧快捷栏，点弹窗左上角的 **×** 关闭向导

Android 系统主页键会打开默认桌面，联动启动时仅当专用模拟器的驾驶员用户 10 尚未选择默认桌面，启动器才会为该用户选择 **Audi connect**

联动模式没有独立 HMI 的控制面板，不读取或保存浏览器的车辆档案

常驻只针对当前桌面会话，关闭服务、重启模拟器或桌面进程被回收后，不能保证保留页面状态

- **媒体** 会显示「未插入播放源」，即使浏览器正在播放音乐，联动窗口也不会读取其播放队列或播放本机音乐
- **电话** 和 **导航** 会显示未连接电话或缺少地图数据库的原厂提示
- **收藏** 和 **手机应用** 依赖外部服务或设备，联动窗口会提示不可用
- 要导入音乐或连接虚拟手机，请用 [4420 独立 HMI](../docs/guide.md)

原厂资源来自本机 `127.0.0.1:46142`，专用模拟器通过 `localabstract:aed_4420` 的 ADB 反向映射只读加载，无需打开模拟器 Wi-Fi

WebView 内的 `https://appassets.androidplatform.net/` 只标识本地内容，由应用在设备内处理，不向该域名联网

在终端按 `Ctrl+C` 停止联动服务，启动器会通知桌面收起 MMI 并移除本次创建的 ADB 端口映射，Android 模拟器可以保留

切回独立桌面请运行 `Start AED.command`，切换这两种菜单时专用模拟器会重启

如果启动器提示已有反向转发，请先结束占用该专用模拟器反向转发的服务

### 0412 SystemUI 组件

联动窗口保留 Android 9 开发镜像的系统界面，另在 `me.i95.mib3simulator.link:systemui` 进程运行[绑定服务](link/app/SystemUiHost.java)

[组件宿主](link/app/ServiceComponents.java)直接启动 0412 的三个原厂组件，`DeviceConfigServiceAccess` 校验屏幕尺寸，`ResourceServiceAccess` 读取五个快捷入口的图标、标题和状态色，`SystemUiServiceAccess` 处理导航栏显隐

桌面通过 Binder 接收结果，由[原厂 MGDA 控件](link/systemui/OemRail.java)绘制快捷栏

联动 APK 更新时，桌面等安装完成再重新绑定，不重建 4420 页面

检查启动结果时，`AED-OEM` 中三个组件都应进入 `RUNNING`，`AED-MGDA` 应显示 `ready, targets=5`

下拉通知和收起时可核对 `MGDA visible=false` 和 `visible=true`

### Asterix 触摸区域通信

联动启动时，[启动器](asterix.py)在专用 Android 模拟器内运行 0412 原厂 `broker` 和一个独立的[本地 MCP 接收端](link/asterix/comm/LocalMcp.java)，退出时回收本次创建的进程和临时目录

桌面通过[区域适配器](link/asterix/home/AsterixRegions.java)在后台调用 `ContextManager.apk` 的 `RegionManager` 和 `McpRudiClient`，只上报当前可见的 AED 区域，手指落点与移动仍由本地合成器分配

原厂 RUDI 运行时通过 AVD 回环内的 COMM 服务注册和发现 `/mcp`，使用 `/mcp/regionconfigurations` 新增、更新或撤销 AED 区域

首次登记及后续更新都会回读区域、坐标和焦点参数，启动器等首次核对成功后才报告联动就绪

| 画面 | 登记的 AED 触摸区域 |
| --- | --- |
| 桌面、应用网格 | 左侧快捷栏和内容区 |
| 4420 车辆、媒体等应用 | 只保留左侧快捷栏 |
| 下拉通知中心或全屏向导 | 撤销 AED 区域，关闭后重新登记 |
| 独立 Android 应用完全覆盖桌面 | 撤销快捷栏和内容区，返回时按当前画面恢复 |

启动器从同一 4420 发行版、同槽的 `MMX3.fs_root_ivi` 镜像中只读提取 `/etc/eso/displaymanager.json`，按 G45S 单屏配置选取 `Driver_Display`，不读写实车编码

0412 原厂客户端通过 `/mcp/displays` 查询台架发布的尺寸，再与 WebView 画布比较

0412 的 `ro.config.size_override` 和 4420 的 G45 主屏均为 1540 × 720

专用模拟器在 1540 × 800 窗口中居中显示原厂画面，登记前会扣除顶部 40 像素留白，例如窗口中内容区左上角 (127, 123) 对应主屏 (127, 83)

如需核对跨进程登记结果，可在本项目专用实例运行时查看以下标签，原厂配置和私有日志只保留在本机

```sh
output/aed-p1/sdk/platform-tools/adb -s emulator-5568 logcat -d -s AED-Layers AED-OEM AED-MGDA AED-Asterix AED-Regions
```

`MCP received` 由接收进程记录，`MCP readback matched` 来自桌面回读，`MCP cleared AED regions` 表示接收端已撤销区域

这段通信只在专用 AVD 内完成，MCP 接收端使用原厂 `McpProvider` 接口和本地会话数据，未接入实车的认证网关、视频采集或硬件触摸输入

如需检查 4420 与 0412 原厂转发器、触摸输入服务和视频接收器的启动与握手，请使用[独立的 ARM64 Linux 离线台架](ivi/README.md)，它与联动窗口分开运行

### 命令行启动

在项目根目录执行对应命令，联动模式可追加 `--slot 11` 指定应用槽位

```sh
python3 aed/linked.py "$HOME/Firmware/MIB3"
```

仅启动 AED 时执行以下命令，退出时关闭 Android 模拟器窗口

```sh
python3 aed/run.py
```

## 专用模拟器与数据

启动器只使用当前环境中的 `avd/AED_0412.avd` 和 `emulator-5568`，检查运行目录、开发镜像及驾驶员用户 10，端口已被其他模拟器占用时会停止，不能把目标改为真机

源码默认使用 `output/aed-p1`，磁盘映像使用 `linked.json` 中 `runtime` 指向的目录

启动器仅在专用模拟器内启用飞行模式、关闭 Wi-Fi 和移动数据，切换到驾驶员用户 10，唤醒屏幕、收起默认无口令锁屏并延长亮屏时间

首次创建驾驶员时设置简体中文，之后保留该用户自行选择的语言

从系统用户 0 切换至驾驶员前，启动器只暂时停用驾驶员用户 10 下已启用的原厂桌面，等该用户解锁并安装好依赖再启用，避免开机广播提前拉起后台同步服务

中途失败也会尝试恢复，原本已停用的桌面保持原状

原厂账户组件 `com.ticauto.account` 是桌面依赖，启动器只在首次安装后显式启用

模拟器不提供 myAudi 登录和在线同步，桌面显示的登录提示可以忽略

离线启动测试中曾观察到账户进程异常退出后自动重启，当时 AED 桌面仍在运行，若反复出现账户错误弹窗或桌面一同退出，请保留本机日志排查

请使用不含个人数据的全新 AVD，脚本会为驾驶员用户 10 的原厂桌面授予它启动所需的 `READ_EXTERNAL_STORAGE`，请勿在其中登录个人账户或导入私人文件

首次准备共享库和桌面时会使用开发镜像的 `adb root` 与 `adb remount` 并重启，模拟器退出后系统临时写入可能失效，下次启动会检查并按需重新准备

脚本不清空用户数据，不更改日常 AVD

启动器会核对驾驶员前台活动、窗口焦点和进程，进入桌面后横向滑动可在小组件和应用网格间切换

启动失败时可检查当前环境目录下的 `emulator.log`，请勿公开固件、解包产物、测试签名、日志、截图或模拟器数据

## 首次准备

以下步骤用于从源码准备环境，需要有权使用的 AED 0412 原始 ext4 系统镜像、64 位 Python 3.10+、JDK 21 和 Android SDK，AED 模式尚未在 Windows 或其他系统镜像上验证

示例使用 macOS 终端，从项目根目录执行，`ANDROID_HOME` 指向已有开发 SDK，包含命令行工具、平台工具、Android 28 平台和 Build Tools 36.0.0

### 提取本地桌面和依赖

将示例路径替换为实际的系统镜像路径，提取工具只读访问镜像，拒绝覆盖已有的 `payload` 目录

```sh
umask 077
P="$(pwd -P)/output/aed-p1"
python3 -m venv "$P/venv"
"$P/venv/bin/python" -m pip install -r aed/requirements.txt
"$P/venv/bin/python" aed/prepare.py "/path/to/aed_system.img"
python3 aed/build_menu.py
python3 aed/build_config.py
```

### 创建独立的 Android 9 模拟器

在同一终端中执行一次，SDK 组件下载到项目的 `output/aed-p1/sdk`，请按提示阅读并确认适用的 Android SDK 许可

```sh
TOOLS="$ANDROID_HOME/cmdline-tools/latest"
mkdir -p "$P/avd" "$P/sdk/cmdline-tools/latest"
IMAGE="system-images;android-28;google_apis;arm64-v8a"
"$TOOLS/bin/sdkmanager" --sdk_root="$P/sdk" "emulator" "$IMAGE"
ln -s "$ANDROID_HOME/platform-tools" "$P/sdk/platform-tools"
ln -s "$TOOLS/bin" "$P/sdk/cmdline-tools/latest/bin"
ln -s "$TOOLS/lib" "$P/sdk/cmdline-tools/latest/lib"
(
  export ANDROID_HOME="$P/sdk" ANDROID_SDK_ROOT="$P/sdk" ANDROID_AVD_HOME="$P/avd"
  export AVDMANAGER_OPTS="-Dcom.android.sdkmanager.toolsdir=$P/sdk/cmdline-tools/latest"
  echo no | "$TOOLS/bin/avdmanager" create avd -n AED_0412 -k "$IMAGE" -d pixel_c
)
```

在新建的 `$P/avd/AED_0412.avd/config.ini` 里将 `hw.lcd.width`、`hw.lcd.height`、`hw.lcd.density` 分别设为 `1540`、`800`、`160`

现在可以运行 `python3 aed/run.py`，也可以继续准备联动组件

### 准备联动组件

首次完整提取已包含 `output/aed-p1/payload/priv-app/SystemUI/SystemUI.apk`，仅旧版桌面环境缺少该文件时，才须从原来的 0412 系统镜像单独补提

```sh
output/aed-p1/venv/bin/python aed/prepare.py --system-ui-only "/path/to/aed_system.img"
```

首次完整提取已包含 `priv-app/CarSettings/CarSettings.apk` 和 `framework/android.car.jar`，旧环境升级时，在构建联动组件前从同一原厂镜像补提，内容不一致时工具会停止并保留现有文件

```sh
output/aed-p1/venv/bin/python aed/prepare.py --app-info-only "/path/to/aed_system.img"
```

首次准备联动或从早期联动版升级时，如果尚未生成 `output/aed-p1/payload/catalog/config.json`，先从同一个 0412 原始镜像提取菜单配置和 5 个原厂应用包

```sh
umask 077
output/aed-p1/venv/bin/python aed/prepare.py --catalog-only "/path/to/aed_system.img"
```

首次提取使用 `ANDROID_HOME` 下的 Build Tools 36.0.0 检查原包名称和版本，旧环境已有这 5 个原包时只补提菜单配置，保留原文件

联动还需同版 0412 的原始 `aed_vendor.img`，首次准备或升级旧环境时，若尚无 `output/aed-p1/payload/asterix`，从原始 system 和 vendor 镜像提取通信组件

```sh
umask 077
output/aed-p1/venv/bin/python aed/asterix_prepare.py "/path/to/aed_system.img" "/path/to/aed_vendor.img"
```

[通信提取工具](asterix_prepare.py)只读取镜像并保留 AVD 内所需的通信组件和配置，不复制车载证书、私钥或外部网关设置

升级时保留已有 AVD 与桌面环境，按下方步骤重新构建联动组件，首次切换会重启专用模拟器

联动模式需要 Node.js 18+、npm 和 4420 升级包，升级包须包含同一发行版的 `MMX3.fs_opt_ivi`、`HmiRes.UI` 和所选槽位的 `MMX3.fs_root_ivi`，独立浏览器模式不增加根镜像要求

请在项目根目录执行，沿用上面的 Android SDK 和 JDK

```sh
cp aed/js-tools/package.json aed/js-tools/package-lock.json output/aed-p1/
npm ci --prefix output/aed-p1 --ignore-scripts --no-audit --no-fund
python3 aed/build_link.py
```

联动菜单和图标转发入口单独构建，保留独立桌面的菜单，从旧版联动升级时也要重新运行 `python3 aed/build_link.py`

启动时使用本地 esbuild 为旧版 WebView 编译模拟器脚本，无需全局安装工具或改写原厂固件

## 适配范围

- 0412 和专用 AVD 均使用 Android 9，运行环境为 ARM64 Google APIs 开发镜像，未启动整套 AED 固件
- 专用 AVD 加载 4 个原厂共享库、1 个本地模拟库和 5 份原厂 XML 声明，原始固件与 `payload` 保持不变
- 联动时将 0412 原厂 `SystemUI.apk` 和 `com.elektrobit.aed.appdisplay.jar` 分别放入专用 AVD 的 `/system/usr/aed-ui-0412.apk` 和 `/system/usr/aed-adl-0412.jar`，启动器按原件校验，原厂组件宿主在独立进程中使用这两份归档
- 不要将 `SystemUI.apk` 放入 Android 9 会扫描的系统应用或框架目录
- 启动器在部署前和重启后检查 `com.android.systemui` 仍由原镜像的 `SystemUIGoogle.apk` 提供，检测到异常会停止，需另建专用 AVD
- Android 本地视图负责合成，[Asterix 触摸区域通信](#asterix-触摸区域通信)使用原厂 Android 客户端和台架接收端，联动窗口未运行完整 MIB3 Linux 系统
- 原厂桌面按原系统目录预装，专用权限清单只为它列出媒体控制 `MEDIA_CONTENT_CONTROL` 和小组件绑定 `BIND_APPWIDGET`，原厂账户组件作为普通应用安装
- [虚拟车辆接口](vehicle/Car.java) 提供离线停车场景，保留 0412 所需的旧版方法，不使用新版 Android Automotive 的车载框架
- [空白测试配置](config/EmptyConfig.java) 只返回空记录，无车辆、身份或授权值，不安装原厂配置和最近使用记录服务，测试组件仅在本地签名
- 联动网格用 [本地菜单适配器](menu/AppDisplayLib.java) 读取固件默认顺序，由原厂桌面绘制，两种模式的拖动布局都只保留在当前进程中

### 0412 整系统兼容性验证

另在隔离副本中用 QEMU TCG 启动未改动的 0412 `system` 分区，保留原厂签名和权限检查

以下结果仅用于说明整系统的兼容范围，项目未提供完整原厂系统启动入口

- 配合 Android 9 模拟器的 `vendor` 分区，补齐 32 位模拟器图形库后，32 位和 64 位 Zygote 都能加载 EGL，启动进入原厂 `SystemServer`，但平台拒绝注册 `TokenManager`，系统进程在请求启动 `SystemUIService` 之前退出
- 换用 0412 原厂 `vendor` 分区后，原车的 MSM8996 显示硬件与模拟器不匹配，`SurfaceFlinger` 异常退出，在隔离副本中适配虚拟显示硬件后，图形分配器和硬件合成服务仍无法稳定运行，`SurfaceFlinger` 反复重启

### 原厂 SystemUIService 启动验证

在另一台隔离的 Android 9 模拟器上，使用系统用户 0 下的普通应用 UID，由 Android 绑定测试服务，执行未修改的 0412 原厂代码

测试应用没有申请权限，也没有替换系统界面

实测 `SystemUIApplication.onCreate()` 正常返回，读取到 `AedSystemUiFactory` 和 21 项服务配置

原厂 `SystemUIService.onCreate()` 进入 `startServicesIfNeeded()` 后，Android 9 拒绝普通应用访问非 SDK 构造方法 `android.util.TimingsTraceLog(String, long)`，日志标记为 `dark greylist, linking`，随后抛出 `NoSuchMethodError`

此时还未启动列表中的首个组件，未进入 `SystemBars` 和 `StatusLineView`

| 运行环境 | 执行范围 |
| --- | --- |
| 系统用户 0 的原厂服务 | 完整配置包含 21 项，进入服务创建流程后受阻 |
| 驾驶员用户 10 的原厂次级服务 | 原厂配置只列出 `Dependency`、`NotificationChannels`、`Recents`，不含全局状态栏 |
| 驾驶员用户 10 的联动窗口 | [独立组件宿主](#0412-systemui-组件)运行屏幕配置、快捷栏资源和显隐三个原厂组件，仅作用于本窗口 |

要验证完整系统栏、通知及跨应用覆盖，仍需经授权的 0412 原厂台架或等效的厂商开发环境，提供匹配的系统框架、签名与权限配置、图形硬件及车载服务

验证在访问受限处停止，未放宽系统检查

测试 APK、归档和日志仅保留在本地忽略目录，不随联动映像发布
