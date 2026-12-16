# x86_64 OpenWrt 原生用户态构建 M8 实施计划

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

M8 从 M7 已放行的原生桌面配置接续，交付 **Qt 6.11.3、目标机 Qt 6 C++/QML 开发环境、KDE Frameworks 6.32.0 和 Plasma 6.8.3 Wayland 桌面**。Konsole 和 Dolphin 随 Plasma 入镜。完成配方移植后，在现有 OpenWrt 构建目录运行顶层 `make -j16`，生成同批签名 APK、索引和可启动镜像，在一台候选镜像 VM 中完成开发和桌面验收。 [M7 放行记录](native-userspace-build-validation.md#m7-in-progress) · [重做总计划](native-userspace-build-redo-plan.md#m8-qt6-plasma)

## 1. 输入与选包

- 从 M7 放行的 [原生桌面配置](../../../configs/x86-64-native-desktop.config) 派生候选配置，保留 8 GiB 根分区和已验收的路由、原生编译工具、Mesa/GLVND、Xwayland、虚拟化、Podman、Flatpak、AppImage。复用现有 `native-host`、`native-m2`、`native-root`、`kernel-tree`、统一签名仓和默认构建输出。内核输入一致时复用 M7 的 Track 1 代际，内核、kmod、开发头、镜像保持同代。
- 用 [qt6-dev.config](../../../configs/qt6-dev.config) 和 [plasma.config](../../../configs/plasma.config) 形成入镜配置。`qt6-dev` 沿用现有开发配置片段及模块 `*-dev` APK。Plasma 以 `openwrt-desktop-plasma`、`openwrt-desktop-plasma-rdp`、`luci-app-desktop` 的依赖作为安装根，同时保留声音主题和壁纸。`plasma-packages.config` 用于需要只出 APK 的桌面配置。纯路由继续使用自己的选包。
- 核对 `defconfig` 和最终有效配置，确保 Qt Base 的 ES2/EGL、GLib 事件循环、ICU、QtSql/SQLite、Wayland 和 xcb，以及开发片段的插件均实际生效。M7 配置的 `OPENGL_NONE=y` 要随 ES2 选择显式清除。检查 Plasma、开发包和测试所需开发工具的 `=y`、仅编译的工具与开发包，以及共享包的有效生产者。
- 共享组件按实际消费者引入。M8 的 Plasma 使用 `openwrt-desktop-base`、共享 Secret Service/keyring 和 `openwrt-flatpak-base`，其会话入口是 `sessions.d/plasma`。M9 接续 GNOME 会话、Plasma ↔ GNOME 热切换和 GNOME 应用集成。M10 负责安装 ISO、rolling、LAN Feed 正式发布和升级基线。

实施前使用 Kconfig 元数据预检合并配置，两个片段的 28 项设置均保留，KWin、Plasma Workspace、Wayland 和 xcb 被选中。M8.1 已将 `qt6base-dev` 切到基线的原生 `cmake`，重新归一化后仅由 `cmake` 提供 `/usr/bin/cmake`。最终选包和构建结果见 [M8 验收记录](native-userspace-build-validation.md#m8-原生-qt-6-与-plasma-实施记录)。

## 2. 配方与依赖迁移

迁移后每个用户态配方保留单一原生实现。依赖开发头、链接接口、协议或 CMake 包的消费者声明 `NATIVE_DEV_DEPENDS`，需执行命令的消费者声明 `NATIVE_TOOL_DEPENDS`，APK 运行闭包用包的 `DEPENDS` 声明。构建继续由普通用户在只读 `native-root` 和当前包的签名依赖叠层中运行。用 `include/cmake.mk` 的原生 `/usr` 配置、`DESTDIR` 安装和现有并行调度。用生成的包元数据与 `.packagedeps` 核实工具、开发包、运行库各自有实际生产者及正确顺序。以下批次用于移植和定位问题，最终由同一顶层 Make 依赖图构建。

### M8.1 Qt Base 和原生命令

1. 从 [video Qt 共享规则](../../../feeds/video/frameworks/qt6/common.mk)、[Qt CMake 规则](../../../feeds/video/frameworks/qt6/cmake.mk) 和 [qt6base](../../../feeds/video/frameworks/qt6/qt6base/Makefile) 入手。清理 `qt6base/host`、`wayland/host`、`QT_HOST_PATH=$(STAGING_DIR_HOSTPKG)`、交叉 mkspec 和复制旧宿主二进制的路径。Qt Base 自用工具由该配方在原生构建内生成，配置、构建、安装共用本批 Qt ABI。把 `moc`、`uic`、`rcc`、DBus 生成器、`qmake6`、`qtpaths6`、`qt-cmake` 和对应 CMake 工具导入项从同批产物打包。由已迁移的签名 `wayland-scanner` 提供 Wayland 协议生成，`qtwaylandscanner` 跟随 Qt Base 的 `qt6waylandclient-dev`。
2. 保持 Qt Base 的运行包、插件和开发包归属。Wayland 平台、shell integration、相关共享库及开发文件仍由 Qt Base 拆出 `qt6waylandclient` / `qt6waylandclient-dev`。补齐 xcb 插件实际使用的 XCB util/image/keysyms/render-util/wm/cursor、`libxkbcommon-x11` 和开发接口。按 M7 同批包复用字形、Mesa、Wayland、X11、ICU、OpenSSL、GLib 和 systemd udev。对 GUI、图形、SQL、平台和图片插件的实际配置检查 `PKG_CONFIG_DEPENDS` 覆盖，涉及 Qt 私有 ABI 的消费者随供给方改动重编。
3. 修正 `qt6base-dev` 对 `cmake-bin` 的依赖，使用 M7 原生 `cmake` 提供的 `/usr/bin/cmake`。跟随同一次安装生成 `/usr/include/qt6`、`.so` 链接、`/usr/lib/{cmake,pkgconfig}`、mkspec 与 metatypes。检查 `QLibraryInfo` 前缀、qmake 默认调用原生 GCC/G++、PIE/PIC 和信号连接，并核对 `Qt6::GuiPrivate` 等实际由下游消费的导出。插件由对应 APK 提供，按所支持的开发模块核对 CMake 导入目标存在。

### M8.2 Qt 模块与目标机开发环境

| 按依赖推进 | 需要交付的功能与开发接口 |
| --- | --- |
| `qt6shadertools` → `qt6quick`（Qt Declarative） | 将 `qsb`、`qmlcachegen`、`qmltyperegistrar`、`qmlimportscanner` 等实际工具从本配方原生安装产物提供给下游。保留 `qt6quick-dev`、`qt6quick-tools`、Quick Controls、Layouts、Dialogs、Effects 和 Plasma 实际导入的 Qt/Labs 拆包。核对 QML 的 `qmldir`、QML 源文件、插件和 metatypes 配套。 |
| `qt6svg`、`qt6tools` → `qt6translations` | 保留 SVG 运行库、开发接口和图像插件。`qt6tools` 提供 Linguist CLI 与 `libQt6UiTools.so.*`，后者由 Aurorae/KWin 消费。`qt6translations` 使用本批 `lrelease`。按当前配方保留 Designer 和 Linguist GUI 关闭的配置。 |
| `qt6charts`、`qt6multimedia` → `qt6speech` | 交付三个模块的运行和公开开发包。按当前 Qt Multimedia 选项补齐 FFmpeg、PulseAudio 客户端及着色器开发接口；桌面声音服务使用 M8 的 PipeWire。核对 TextToSpeech 的 flite 后端和 Charts 的 QML 导出。 |
| `qt65compat`、`qt6positioning` → `qt6location`，以及 `qt6wayland-extras` | 迁移 KDE 闭包消费的兼容和定位/QML 模块。现有可选模块 `qt6wayland-extras` 随 Qt 配方适配，可按需设为 `=m` 产出 APK。Wayland 客户端平台插件继续由 Qt Base 提供。构建依赖按实际 CMake 导入及生成器闭合，运行包跟随配置选入。 |

以 `qt6-dev.config` 确定目标机开发环境交付面，包含 `qt6base-dev`、`qt6quick-dev`、`qt6svg-dev`、`qt6charts-dev`、`qt6multimedia-dev`、`qt6speech-dev`、`qt6waylandclient-dev`、Qt/QML 与翻译工具、`wayland-scanner`、SQLite、offscreen/minimal 和 JPEG/GIF 插件。复用 `native-libs-dev` 聚合的原生图形及系统开发包。用空安装根核对模块 `find_package`、`.pc`、`.so` 链接及工具依赖能够只从本批签名索引解析。开发包提供的私有开发接口按实际 KDE 消费核实。 [Qt 6 开发接口](../../qt6-development.md) · [既有功能样例](../../qt6-development-validation.md)

### M8.3 KDE Frameworks、Plasma 和会话集成

1. 从 [KF6 共享配方](../../../include/kf6-package.mk)、ECM、`kf6-kconfig`、`kf6-kcoreaddons`、`kf6-ki18n` 开始。用签名包提供 ECM 模块、原生 `kconfig_compiler`、Qt DBus/Wayland 生成器和 gettext 工具，替换 `extra-cmake-modules/host`、`kf6-kconfig/host`、`KF6_HOST_TOOLING` 引用的宿主目录和 staging 路径。框架的头、CMake 生成器宏、链接接口与对应运行库分包，按消费者声明。保留实际需要的 `Qt6::*Private` 与 KF6 CMake 目标。按现有配方闭合 KIO、KNewStuff、KCMUtils、Kirigami、KRunner、KPackage 等子图，再编译 Konsole、Dolphin 及 Plasma 所用 Qt 辅助模块（如 polkit-qt6、qcoro6、qtkeychain-qt6、kirigami-addons、pulseaudio-qt）。保留 Konsole 的动态 QML 依赖和 `libutempter` 的 sysusers/tmpfiles 权限。
2. 以 `plasma-wayland-protocols`、KWayland、`layer-shell-qt`、KDecoration、KScreenLocker、KPipeWire、LibPlasma 为前置，接通 KWin → `plasma-workspace` → `plasma-desktop`、Breeze/QQC2 风格及系统设置。按现有 Make 依赖图处理具体包的排序。补齐 KWin 的 EGL/DRM、libinput/libei、显示信息、色彩、XCB、硬件 ID 和 Wayland/Xwayland 接口。保持 `KWIN_BUILD_X11=ON` 支持 KWin 拉起 Xwayland、`plasma-workspace` 的 `WITH_X11=OFF` 和现有可选功能开关。检查 `kactivitymanagerd` 实际能打开 SQLite，QML 插件可由 `plasmashell`、KRunner 和系统设置加载。
3. 恢复 `openwrt-desktop-plasma-core` / `openwrt-desktop-plasma` 日用闭包。沿用 LuCI 入口、PAM/logind VT7、`desktop-setup`、用户 D-Bus 和 `plasma-workspace-wayland.target`。安装 KDE portal 并保留 Secret Service 路由和共享 keyring 解锁。补齐 PipeWire/Pulse 兼容、WirePlumber、`plasma-pa` 和 Fcitx5 Qt/中文输入依赖。保留 KWallet 客户端配置及 KScreenLocker PAM。排查 `gnome-shell`、`mutter`、`openwrt-desktop-core` 或显示管理器被意外选入的依赖链。
4. 随 `plasma.config` 交付 `openwrt-desktop-plasma-rdp`，按实际选项迁移 FreeRDP 3 库和 KRdp，沿用本地 PipeWire RDPSND 补丁、凭据写入、LAN 监听和活动会话约束。Plasma 内启用 M7 已交付的 Flatpak、AppImage 和 virt-manager，KDE portal 应处理 Plasma 中的文件授权。 [Plasma 包和会话设计](../../kde-plasma.md) · [会话与 KRdp 参考用例](../../kde-plasma-validation.md)

## 3. 移植完成后从现有构建目录执行 `make`

在 `/srv/openwrt-validation/openwrt-native` 顶层运行。候选配置写入现有 `logs/`，用 `NATIVE_CONFIG` 指向它以保留工作区 `.config`。在 `defconfig` 后核对有效选包，再用同一配置编译和组装镜像。以下构建命令使用默认工作目录、原生构建根与 `bin/systemd/packages/x86_64/` 统一签名仓。

```sh
cd /srv/openwrt-validation/openwrt-native
./scripts/kconfig.pl + + configs/x86-64-native-desktop.config \
    configs/qt6-dev.config configs/plasma.config > logs/m8-desktop.config.new &&
    mv logs/m8-desktop.config.new logs/m8-desktop.config &&
    make NATIVE_CONFIG=logs/m8-desktop.config defconfig
```

```sh
make -j16 V=s NATIVE_CONFIG=logs/m8-desktop.config \
    NATIVE_IMAGE_OUTPUT=bin/systemd/targets/x86/64-glibc/openwrt-m8-plasma.img.gz \
    NATIVE_IMAGE_MANIFEST=logs/m8-image-manifest.json > logs/m8-world.log 2>&1
```

使用正常构建输出增量续编。若需单包定位，使用同一配置的顶层 `make package/<path>/compile`，修复后回到完整 `make`。保持 Make 的并行依赖调度，重配或重编范围由受影响的配方、配置和开发接口决定。开发期同版本重编后重建签名索引，已有一次性验证根用 `apk add --force-reinstall /path/to/package.apk` 明确重装本批有替换的 APK 及相关依赖。已装进 `native-root` 的工具发生更新时走 `make native-root-refresh`。记录主仓源码和修改 feed 的可恢复提交与补丁；需重建 feed 索引或链接时使用配置中的 feed 和 `./scripts/feeds update -i -a`、`./scripts/feeds install -a`。

## 4. 放行验收

在最终签名镜像上使用一台 OVMF/KVM 来宾完成下列运行检查。用同批 APK 和有效配置对照镜像内的文件归属与摘要。可复用既有 KDE VM 探针中的会话及 KRdp 操作，用本阶段的原生镜像启动与测试，安装 ISO 和双桌面切换分别在 M10 和 M9 验收。已有 M4–M7 结果按产物摘要复用，受所选功能或包改动影响的路径做定向回归。

| 门槛 | 实测证据 |
| --- | --- |
| G8-1 正常构建和签名 | 顶层 `make -j16` 由同一有效配置产出 Qt、开发包、KF6、Plasma APK 及镜像。验证单公钥签名和空根依赖闭包，核对所有关键生成器的 APK 来源、`DT_NEEDED`、CMake/`.pc`、Qt 私有 ABI、配置记录与 sandbox 依赖安装日志。检查构建前缀、旧宿主/交叉路径及重复文件所有权。记录镜像、配置、索引和关键 APK 摘要、根分区余量及 Track 1 代际。 |
| G8-2 目标机 Qt 开发 | 普通用户在来宾只用签名镜像内的工具和开发文件，分别以 CMake、`qmake6`、`pkg-config` + `g++` 编译并运行。测试 CMake Widgets 小程序中的 `Q_OBJECT`、`.ui`、`.qrc`、定时器和信号连接，通过 `QSQLITE` 读回写入值。用 `qt_add_qml_module` 生成新 QML 类型并在 Plasma Wayland 导入、显示和接收输入，检查生成器执行记录。验证 Linguist 翻译一次、Qt 公开模块的 CMake/`.pc`、常用图像和无头插件，并在 Xwayland/xcb 实跑一个 Widgets 程序。 |
| G8-3 声明依赖和功能开关 | 在临时消费根安装声明依赖，解析开发文件和工具归属。分别隔离必需头、`moc` 和 SQLite 插件，确认对应编译、生成和 SQL 探针失败，恢复本批 APK 后原路径通过。对已知受 Designer/X11 自动探测影响的消费者做定向对照，验证固定选项在可选依赖存在或缺席时的配置结果。 |
| G8-4 Plasma 日用会话 | 冷启动后对普通账号运行 `desktop-setup USER`，通过 `desktop-ctl --json status` 和 LuCI 确认 `plasma` 就绪。核对用户 unit、VT7/logind、KWin、`plasmashell` 与 Xwayland。打开 Konsole，在可见窗口键入带随机标记的命令，验证输出和 `/dev/pts/*`；再打开 Dolphin 和系统设置，测试 Konsole 的动态 QML 对话框就绪。实测锁屏解锁、Fcitx5 中文输入和 PipeWire 播放。通过原会话入口停启或重启，核对桌面与用户单元恢复。保存实际画面、进程与插件映射。 |
| G8-5 Plasma 应用与远程接入 | 用同一桌面账号从 KDE 文件选择器授权 M7 的 Flatpak 探针并验证写回，打开 AppImage 和 virt-manager 检查实际图形输入。对入镜 KRdp 使用真实客户端验证 LAN 监听、画面、输入、RDPSND 音频和断开重连。M7 已通过的 libvirt、虚拟机加速、Flatpak 安装和 FUSE 运行链按同一产物复用。 |

把 G8-1–G8-5 的结果写入 [原生构建验收记录](native-userspace-build-validation.md)，分别注明构建、包、VM 与物理设备的实测范围。放行时把通过的有效选包固化至共享原生桌面配置，交接同批签名仓、镜像、清单、日志及源码/feed 修订给 M9。
