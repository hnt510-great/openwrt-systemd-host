# x86_64 OpenWrt 原生用户态构建 M9 实施计划

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

M9 接续 M8 R3 的原生桌面镜像，交付 **GNOME 51 Wayland、GNOME 应用和共享账号下的 Plasma ↔ GNOME 切换**。两套桌面通过同一个 `openwrt-desktop-base` 在 VT7 启停，由 LuCI 选择活动会话。保留 Plasma、Qt 6 开发环境、虚拟化和应用运行环境，交付同批签名 APK、镜像及双桌面实测记录。M10 接收该候选配置，负责离线安装 ISO、rolling、LAN Feed 正式发布和升级基线。 [重做总计划](native-userspace-build-redo-plan.md#m9-gnome) · [M8 放行记录](native-userspace-build-validation.md#m8-原生-qt-6-与-plasma-实施记录)

## 1. 基线与选包探查

- 追溯基线使用 `logs/m8-handoff/desktop.config`、`repository/packages.adb`、`keys/`、`image-manifest.json`、`SHA256SUMS` 和 `source/`。本次核对了配置、Track 1 manifest 的摘要与 R3 镜像清单一致，并以交接公钥验证了包含 1,471 个条目的签名索引。M8 镜像使用 `7.3.7-92-openwrt`，根分区配置为 8 GiB。实施时对照当前主仓和 feed 修订与 M8 交接的补丁，保留工作区已有的 Chrome、Plasma 等后续改动。
- 主配置由 M8 放行选包加 [gnome-desktop.config](../../../configs/gnome-desktop.config) 得到。`openwrt-desktop` 选择 GNOME core 和 RDP，`openwrt-desktop-core` 已选择 GNOME 日用应用。完整片段另启用 `openwrt-flatpak`、GNOME 输入法与 Sunshine。`openwrt-flatpak` 在共享 `openwrt-flatpak-base` 上选择 GNOME core 和 GTK/GNOME portal，Plasma 仍由自己的包提供 KDE portal。`gnome-desktop-core.config` 适用于旧纯路由蓝本的最小 GNOME 加 RDP，本阶段以完整片段和 M8 基线的合并结果为准。 [GNOME 拆包](../../../package/custom/openwrt-desktop/Makefile) · [Flatpak 拆包](../../../package/custom/openwrt-flatpak/Makefile)
- 桌面浏览器按桌面蓝本列入 M9 的应用批次。选包时叠加现有 [Firefox ESR](../../../configs/firefox-esr.config) 和 [Chrome](../../../configs/google-chrome.config) 片段，保留当前工作树已明确选入的 Chrome。两者使用配方所固定的上游二进制和哈希，按原生 APK 接口核对依赖和相应封装。探查以 M8 R3 配置为起点，因此下面的浏览器差异包含已经在当前工作树启用的 Chrome。

2026-12-06，在临时目录用当前扫描产物的副本运行 Kconfig `conf --fatalrecursive`，再用 `scripts/package-metadata.pl --selective` 生成 Make 依赖图，传入现有原生根和 Track 1 manifest。下列数字为本次探针的 `CONFIG_PACKAGE_*` 选包符号数，签名索引条目数和镜像安装包数使用各自清单。新增包的构建输入与最终签名 APK 求解由放行门槛验证。

| 对照 | 观察结果 |
| --- | --- |
| M8 R3 → M8 + GNOME 完整片段 | `y` 从 1,182 变为 1,265，`m` 为 62。85 个新设为 `y` 的符号映射到 68 个配方，`libcap-bin` 已存在于 M8 签名索引。`weston`、`seatd` 从 `y` 退出，`WESTON_XWAYLAND` 随之退出，独立 `xwayland` 保持 `y`。内核与 kmod 选项无差异，M8 已启用本片段要求的 `KERNEL_PREEMPT` 和 `KERNEL_RT_GROUP_SCHED_DEFAULT_DISABLED`。 |
| 完整片段的 Sunshine 开关 | 移除单个 `CONFIG_PACKAGE_sunshine` 选择后减少 14 个 `y` 项，为 Sunshine、11 个 Boost 拆包、`libminiupnpc` 和 `libcap-bin`。Sunshine 可独立于 GNOME Shell 迁移，最终仍需合入同一候选镜像。 |
| 完整片段 + 浏览器片段 | 增加 `firefox-esr-bin`、`google-chrome-bin` 两个 `y` 项，并把 `FFMPEG_VAAPI` 打开。`libva`、Intel media driver、x264 等已经选入；FFmpeg 开关变化仍需走生产者重建和共享消费路径验证。 |
| 已有签名生产者 | M8 已含 `gtk4`/`gtk4-dev`、`libibus`/`libibus-dev`、`glib2-gir-dev`、`gobject-introspection-dev`、`python3-gobject`、`python3-cairo`、`python3-libxml2`、`libpulse-mainloop-glib`/`libpulse-dev`、`libfreerdp3-dev`、`libxcvt-dev`、`wayland-scanner`、`glslang`、`spirv-tools` 和 M6 的 Rust 工具。从 M8 签名索引离线模拟请求其中 18 个相关开发包和工具，空根求解出 180 个 APK。构建验收须核对实际装入文件与 ABI。 |
| Make 依赖图检查 | 生成成功，但扫描报出本阶段选中配方仍引用 `glib2/host`、`rust/host` 等旧生产者，保留了指向 `blueprint-compiler/host`、`cbindgen-bin/host`、`libxcvt/host`、`samba4/host` 和 `node/host` 的构建边。`gnome-tweaks` 对 `python3-light`、`python3-xml`、`python3-logging`，Sunshine 对 `glib2-gio`、`shadow-groupadd` 的运行依赖仍使用旧包名。须修正对应配方后重做依赖检查，按选中配方追踪诊断。 |

重点检查的 feed 生产者包括 `glib-networking → libgio-gnutls`、`libical → libical/libical-glib`、`avahi → avahi-dbus-daemon/libavahi-{client,dbus-support,glib}`、`samba4 → samba4-libs`、`krb5 → krb5-libs`、`gst1-plugins-good → gst1-mod-{matroska,vpx}`，以及 `fdk-aac`、`libvpx`、`boost`、`miniupnpc`、`libdaemon`。主树的 `libcap-bin`、`libpopt` 分别由 `package/libs/libcap`、`package/libs/popt` 生产。GNOME、Sunshine 和两个浏览器的本地配方在 `package/custom/`。实施时用有效配置中新增和变化的包名对照 `.packageinfo` 的 `Package`/`Source-Makefile` 列，构建专用依赖再查 `.packagedeps`。同一源码产出多个 runtime APK，只迁移并调度一次对应配方。

## 2. 配方迁移顺序与依赖

按下列依赖批次处理。构建头、链接接口、协议、GIR 源文件及开发数据用 `NATIVE_DEV_DEPENDS`，执行工具用 `NATIVE_TOOL_DEPENDS`，运行闭包由 APK `DEPENDS` 声明。先按已接受的签名 APK 核实生产者，再给缺失接口补最小拆包。Meson、CMake、Autotools 和 Cargo 复用仓库的原生沙箱规则，工具、源码和编译命令均使用包的实际沙箱路径。数据、运行 `.typelib` 和版本化共享库随运行包，供下游编译所需的 GIR、`.pc` 和链接接口随开发包。逐批重跑生成的 `.packagedeps` 并在沙箱日志核对实际装入的 APK，最终走同一顶层 Make 构建。

### M9.1 原生生成器与 GNOME 平台库

1. 迁移 [gnome-package.mk](../../../include/gnome-package.mk) 的共享声明，清掉自动加入的 `glib2/host`、`MESON_USE_STAGING_PYTHON` 和 staging 下的 `GI_TYPELIB_PATH`、`XDG_DATA_DIRS`。按现有 [GI 接口](../../../include/gobject-introspection.mk) 与 [原生 Meson 规则](../../../include/meson.mk) 运行签名的 `g-ir-scanner`/`g-ir-compiler`。已迁移的 GTK4、libibus 先做消费探针。用 `libibus-dev` 的 `ibus-1.0.pc` 和 GIR 编译、生成并加载 typelib，再用 GJS 或 PyGObject 导入 `IBus`。GTK4 保留 Wayland/X11 两个后端，并用 `Gtk` typelib 做实际导入。`python3` 提供原生解释器及标准库，在同批环境实际导入 `gi`、`cairo`、`libxml2`，核对扩展模块由哪个 APK 提供。 [libibus 配方](../../../package/custom/libibus/Makefile) · [GTK4 配方](../../../package/custom/gtk4/Makefile)
2. `blueprint-compiler` 目前的 `BUILDONLY` 定义和 `HostBuild` 没有签名 CLI 可供消费者安装。让配方产出可用的原生工具 APK，依赖本批 Python/PyGObject，使用 GTK4/libadwaita 的实际 typelib 编译 `.blp`。把 Shell、Settings、Nautilus、GNOME portal 等旧的 `/host` 边改为工具 APK，依据源码及配置核对输入 typelib。`gweather-locations` 的生成器同样用原生 Python/PyGObject 和 GLib typelib，保持 little-endian GVariant 检查，给 `libgweather` 保留数据库及 `.pc` 位置。`gtksourceview` 开启 VAPI，先落实 `vala` 原生命令 APK 和 XML 工具，再推进 Text Editor。`gnome-terminal` 改用 M8 已供给的 `xsltproc`，逐个替换仍在图中的生成器 `/host` 边。 [Blueprint 配方](../../../package/custom/blueprint-compiler/Makefile) · [地点数据库](../../../package/custom/gweather-locations/Makefile) · [GtkSourceView](../../../package/custom/gtksourceview/Makefile)
3. 先交付两组被 Shell 和 Settings 消费的平台接口。一组是 `GTK4 → libadwaita`、`gsettings-desktop-schemas + GTK4/GTK3 → gnome-desktop`、`gcr4`、`libgdm`、`libportal`，保留 `libgdm` 客户端库、typelib 和登录屏幕 schema 的现有拆分。另一组是 `libical-glib → evolution-data-server`、`gweather-locations + geocode-glib + libsoup3 → libgweather`，以及 `colord`、`libgusb`、`libnotify`、`libgtop`、`libpwquality`、`libudisks2`、`gsound`、`geoclue`、`upower`。按上游实际启用项确认 GLib/GIO、SQLite、NSS、GnuTLS、systemd、PAM 与 udev 的开发包和生成器接口。`glib-networking` 产出 `libgio-gnutls` 给 Shell，与 `ca-bundle` 一起做真实 GIO HTTPS 检查。 [EDS 配方](../../../package/custom/evolution-data-server/Makefile) · [libical 配方](../../../feeds/packages/libs/libical/Makefile) · [libgdm 补丁](../../../package/custom/libgdm/patches/001-client-library-only.patch)

### M9.2 Rust、SpiderMonkey、GJS 与 Mutter

| 先交付 → 再消费 | 实施要点 |
| --- | --- |
| 签名 `rust`/`cargo`/`rust-std`、`cargo-c` → `librsvg` → `glycin` → Shell、Nautilus、Loupe | 替换 [gnome-rust.mk](../../../include/gnome-rust.mk) 的交叉文件、`gi-target-runner`、staging Rust/Cargo 和旧 `cargo-c-bin/host`，编译和 Meson install 内重跑的 Cargo target 使用同一原生环境。按 `Cargo.lock` 准备校验过的离线输入，按源码实际调用使用签名 bindgen/libclang 接口。保留 librsvg 的 SVG pixbuf loader、GIR、开发链接接口，核对 glycin 的 GTK4 接口、loader 和 Bubblewrap 沙箱。`resources` 同批迁移，消费 GTK4/libadwaita 与原生 Rust；`corrosion` 仅在配方确实调用 CMake/Cargo 桥接时声明。 [原生 Cargo 规则](../../../include/rust-package.mk) · [librsvg](../../../package/custom/librsvg/Makefile) · [glycin](../../../package/custom/glycin/Makefile) |
| 签名 Python、Rust/Cargo、`cbindgen`、系统 ICU/zlib → `mozjs140` → `gjs` → GNOME Shell | 用签名 `cbindgen` 替换 `cbindgen-bin/host`，清理宿主 Python/sysroot 路径，将 configure、make 和 install 统一到原生沙箱。给 GJS 提供 `mozjs-140.pc`、头与匹配的库，核对 GJS CLI、`gjs-1.0.pc` 和运行库同批。M8 索引里的 `libatomic1` 提供 `libatomic`，验证实际 APK 和 `DT_NEEDED` 的对应关系。Firefox ESR 的预编译浏览器有独立来源。 [mozjs140 配方](../../../package/custom/mozjs140/Makefile) · [GJS 配方](../../../package/custom/gjs/Makefile) |
| M6/M7 图形与媒体接口 + `gnome-desktop`、`colord` → Mutter 51 → Shell | 用签名 `wayland-scanner`、`wayland-protocols-dev`、`libxcvt-dev` 替换旧构建边，核实上游实际调用的是库还是命令。补全 Meson 实际探测的 DRM/EGL/GBM、libei/libeis、libinput、libdisplay-info、PipeWire、XCB 和 Xwayland frame helper 所需 GTK3；保留源码内的 GVDB。核对 `libmutter-51`、`mutter-clutter-51`、`mutter-cogl-51`、`mutter-mtk-51` 四组 `.pc`/库/typelib，保留 Shell 实际使用的编译目录与安装路径差异。Shell 的 GJS CLI 生成步骤也要声明签名工具输入。 [Mutter 配方与补丁](../../../package/custom/mutter) · [Shell 配方与补丁](../../../package/custom/gnome-shell) |

### M9.3 会话、应用及远程接入

1. **会话**。按现有包清单接通 `gnome-settings-daemon`、`gnome-control-center`、`gnome-session` 和 `gnome-shell`。保留 systemd 用户会话、Xwayland、仓库既有 Settings 面板选项、Fcitx5 GNOME kimpanel 及 PipeWire/WirePlumber 音频链。Shell 截屏/录屏校验关联 `gst1-mod-opengl`、`gst1-mod-videoconvertscale`、`gst1-mod-vpx`、`gst1-mod-matroska` 与 PipeWire GStreamer 插件。`libpulse-mainloop-glib` 已在 M8 安装，保留 PulseAudio 配方中与该拆包对应的配置输入，验证 GNOME Settings 和现有 PipeWire Pulse 兼容路径。 [GNOME 功能契约](../../gnome-desktop.md) · [PulseAudio 配方](../../../feeds/packages/sound/pulseaudio/Makefile)
2. **应用**。`GVfs + tinysparql + libportal + glycin → Nautilus`，其中 GVfs 的 DNS-SD 和 SMB 分别需要 Avahi D-Bus 库/守护进程与 `samba4-libs`。把 Waf 和原生 Python/Perl 等实际生成输入纳入依赖，核对 GVfs 的 `smb` 后端所用 `libsmbclient` 接口，维持 `samba4-server` 关闭。并行接通 `GTK3 + VTE3 + libhandy → Terminal`、`GtkSourceView + libspelling → Text Editor`、`Poppler → Evince`、`gnome-autoar + libarchive → 文件归档路径`。GNOME Tweaks 改用现行 `python3` 与显式 `python3-gobject`，运行时检查模块目录和真实导入。用 `openwrt-desktop-core` 的依赖作为最终日用应用清单。 [GNOME 应用文档](../../gnome-desktop.md) · [GVfs](../../../package/custom/gvfs/Makefile) · [Samba](../../../feeds/packages/net/samba4/Makefile)
3. **GNOME RDP**。复用 M8 FreeRDP 3 的 client/server/WinPR 接口，与 PipeWire、libei、TPM2、FUSE、VA-API/Vulkan、Opus 和新增的 `fdk-aac` 配套。现有 `nv-codec-headers` 只有 `BUILDONLY` 和 `Build/InstallDev`，需产出可签名安装的 `ffnvcodec` 开发接口，由 `NATIVE_DEV_DEPENDS` 调度。沿用本地着色器补丁所需的 `glslangValidator`、`spirv-opt` 签名工具。保持活动用户会话共享及 LAN 绑定，保留现有音频延迟与剪贴板行为。 [GNOME RDP 配方](../../../package/custom/gnome-remote-desktop/Makefile) · [ffnvcodec 配方](../../../package/custom/nv-codec-headers/Makefile)
4. **Sunshine 和浏览器**。Sunshine 把 `glib2-gio`、`shadow-groupadd` 改为当前提供 GIO、`groupadd` 的 `glib2`、`shadow`，替换旧 `node/host`、Jinja2 和 Wayland 生成器边。使用当前可执行的签名 Node/npm，核对 `node-bin` 提供的命令及其依赖，按 release lockfile 准备离线 npm 输入，保留来源固定的子模块。FFmpeg 静态 `libavcodec.a` 与私有头已经由 `libffmpeg-dev` 提供，消费本批 SDK 并在沙箱用配套的 `gcc-ranlib`。Firefox 片段打开 VA-API 后，以变更后的 FFmpeg 检查 Firefox、Sunshine 和 Qt Multimedia 的消费路径。Chrome 复用现有 GTK 封装与普通用户沙箱，连同 Firefox 检查动态依赖、图形输入及媒体播放。 [Sunshine 配方](../../../package/custom/sunshine/Makefile) · [FFmpeg 配方](../../../feeds/packages/multimedia/ffmpeg/Makefile) · [Chrome](../../google-chrome.md)

### M9.4 同一账号的会话切换

- 保留 `sessions.d/{gnome,plasma}`、`desktop-setup`、`desktop-ctl` 和 `luci-app-desktop` 的现有接口。双插件同时安装时，空 `desktop.main.session` 无法自动选择。VM 第一次 `desktop-setup USER` 前显式选择 `plasma`，并验收用户身份、home、VT7 和旧会话退出。共用 `gnome-keyring-daemon` 的 Secret Service 和账户内数据。凭据用既有 `desktop-rdp-setup USER --session gnome|plasma` 分别配置。沿用 LuCI `Switch & Restart`、`active.env` 旧会话跟踪和用户环境清理。 [会话协议](../../desktop-session-switcher.md)
- 校验 GNOME 与 KDE 的 portal 选择。KDE 包安装 `kde-portals.conf`，GNOME portal 51 源码中的 `gnome.portal` 声明 `FileChooser`、`ScreenCast`、`RemoteDesktop` 并把文件选择委托给 Nautilus。当前 GNOME 配方和上游归档没有 `gnome-portals.conf`，须从双桌面运行结果核实 GNOME 的默认选择与文件对话框实际归属。若错误选择 GTK/KDE 后端，沿用现有每桌面配置机制补 GNOME 路由。若用户 D-Bus 服务跨切换保留旧环境，修正会话 stop/start 对相关 portal 前端、后端及环境的处理，并定向验证两次切换。 [KDE portal 配置](../../../package/custom/openwrt-desktop-plasma/files/kde-portals.conf) · [GNOME portal 配方](../../../package/custom/xdg-desktop-portal-gnome/Makefile) · [Flatpak 会话](../../flatpak.md)
- 同时检查用户 `systemd --user` 环境的 `XDG_CURRENT_DESKTOP`、`WAYLAND_DISPLAY`、会话 target、Fcitx5 与 PipeWire 连接。GNOME RDP 与 KRdp 由活动会话拥有监听，切换后用真实客户端重新连接。Sunshine 使用当前会话的 portal 和 PipeWire，若已配置，检查捕获授权、输入和切换后重连。

## 3. 构建与产物

先在临时输出中完成元数据预检。收敛配方后，在正常构建目录使用同一候选配置完成 `defconfig`、顶层 Make 和镜像装配。下列命令约定实施时从 M8 交接配置派生候选，并按本计划纳入两个浏览器片段。

```sh
mkdir -p logs/m9
./scripts/kconfig.pl + + + logs/m8-handoff/desktop.config \
    configs/gnome-desktop.config configs/firefox-esr.config \
    configs/google-chrome.config > logs/m9/desktop.config.new &&
    mv logs/m9/desktop.config.new logs/m9/desktop.config &&
    make NATIVE_CONFIG=logs/m9/desktop.config defconfig
```

```sh
make -j16 V=s NATIVE_CONFIG=logs/m9/desktop.config \
    NATIVE_IMAGE_OUTPUT=bin/systemd/targets/x86/64-glibc/openwrt-m9-dual-desktop.img.gz \
    NATIVE_IMAGE_MANIFEST=logs/m9/image-manifest.json > logs/m9/world.log 2>&1
```

- 对照选包、生成的 `.packagedeps`、实际沙箱依赖与 `make` 产出的 APK/镜像清单，逐包记录生产者、所用签名开发/工具 APK、运行 APK 和入镜用途，明确仅构建的 `-dev`/工具 APK。保留同一有效配置下的 Qt SDK、PAM/Polkit、UCI 路由、GStreamer、PipeWire、FFmpeg 及 OpenSSL 后端。新增 GIO TLS 和 Avahi/GVfs 各自核对运行服务。跟踪发生变化的共享包的配置键与实际功能。
- 校验 Track 1 指纹和 manifest 后复用同代内核、kmod、固件和开发头。开发期同版本包重签索引，使用干净验证根。已有一次性验证根以 `apk add --force-reinstall /path/to/package.apk` 明确替换本批 APK 及同样需要替换的依赖。基础构建根的已装工具发生变化时用 `make native-root-refresh`。记录主仓及改动 feed 的可恢复修订，生成索引或链接时使用现有 `scripts/feeds update -i -a` 和 `scripts/feeds install -a`。

## 4. 放行门槛

用最终签名镜像的一台 OVMF/KVM 来宾完成会话和应用验证。可复用 `gnome-desktop-vm.py` 的 `--raw`/`--out` 来宾驱动、M8 的 Flatpak/AppImage fixture、QMP 输入与 FreeRDP 客户端流程。现有 `test-native-plasma-vm.py` 是单 Plasma 用例，M9 的来宾操作须显式设初始会话并覆盖两个方向。行为相关的 M7/M8 证据按 APK/镜像清单和实际影响复用。 [GNOME VM 驱动](../../../scripts/tests/gnome-desktop-vm.py) · [M8 来宾流程](../../../scripts/tests/test-native-plasma-vm.py) · [Flatpak 授权探针](../../../scripts/tests/flatpak-portal-probe.c)

| 门槛 | 放行证据 |
| --- | --- |
| G9-1 构建与签名闭包 | 正常 `make -j16` 由同一有效配置产出同批签名 APK、索引及镜像。空根验签、安装，核对两个桌面元包和浏览器的 APK 求解、实际文件归属、关键 `DT_NEEDED`、SONAME、RPATH、`.pc` 和 typelib、显式工具生产者及根分区余量。由镜像清单追到同代 Track 1；检查交叉或宿主构建路径残留。 |
| G9-2 生成器与基础功能 | 在干净消费环境用本批签名 GI、GTK4、libibus、Blueprint 和 Python 扩展生成或导入实际产物，GJS 能运行且读取 Mutter/Shell 所需 GI。保存 Cargo 离线构建和工具归属记录。对变更的共享功能做最小回归，含 GIO HTTPS、Pulse GLib 音频、FFmpeg/VA-API 和 GVfs 的 SMB/DNS-SD 拆包。以最终配置和 NEEDED 比对复用 M8 的 Qt 证据。 |
| G9-3 GNOME 会话与应用 | 普通用户在 GNOME Wayland 实际打开 Terminal、Settings、Nautilus，键入并读回随机标记，检查 Xwayland 应用、Fcitx5 中文输入、PipeWire 播放及重登。日用应用按其功能打开代表性文件，覆盖 SVG/图片、文本、归档和 PDF。触发 Shell 截屏/录屏，核查产出。两个浏览器以普通用户打开本地测试页并验证画面、输入和媒体，硬件编解码按来宾能力另记。 |
| G9-4 LuCI 双向切换 | 同一 VM、同一普通账号通过 LuCI `Switch & Restart` 从 Plasma → GNOME → Plasma。保存每次的可见画面和应用输入结果、`desktop-ctl --json status`、`loginctl`、`active.env`、用户 unit 与 D-Bus 状态。确认旧 compositor、旧 RDP 监听和会话专属服务退出，新会话环境正确且既有用户文件及 keyring 可用。比对来宾重启后实际选择的桌面。 |
| G9-5 Portal、应用运行环境与远程 | 在 GNOME 中操作 virt-manager、AppImage 和 Flatpak。Flatpak 实测文件授权、写回及未授权文件仍隔离，记录实际 FileChooser 后端，并在切回 Plasma 后重验 KDE 后端。用 FreeRDP 客户端验证 GNOME RDP 的 LAN 监听、画面、输入、剪贴板、音频及断开重连，切回 Plasma 验证 KRdp 监听移交和客户端重连。对入镜 Sunshine 走 portal 授权并通过 Moonlight 验证捕获、输入、音频和重连。 |

放行后把有效选包固化至 [原生桌面配置](../../../configs/x86-64-native-desktop.config)，交给 M10 同批签名仓、公钥、镜像、有效配置、生产者清单、摘要、日志和可恢复的主仓/feed 修订。将 G9-1–G9-5 结果按构建、APK、VM 与物理设备分别记录到 [原生构建验收记录](native-userspace-build-validation.md)。若 TPM2 密封、Intel/NVIDIA 硬件加速或物理端口行为在 VM 无法覆盖，记录实测路径和待测设备。
