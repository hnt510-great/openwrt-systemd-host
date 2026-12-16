# x86_64 OpenWrt 原生用户态构建 M7 实施计划

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

M7 恢复原桌面配置中的虚拟化、容器和应用运行环境。交付一张可冷启动的原生镜像，在同批签名 APK 上实测 rootless Podman、QEMU/KVM、libvirt/virsh、virt-manager、UEFI/vTPM 2.0、SPICE VirtIO-GPU 3D、Flatpak 和 AppImage。G7-1–G7-7 已完成本地构建与来宾验收，共享桌面配置交接给 [M8](native-userspace-m8-plan.md)。 [M7 放行记录](native-userspace-build-validation.md#m7-in-progress) · [重做总计划](native-userspace-build-redo-plan.md#m7-virtualization) · [M6.5 放行记录](native-userspace-build-validation.md#m65-release)

## 输入与配置

- 以 M6.5 验收归档中的 `desktop.config`、统一签名仓及 Track 1 账本为构建输入。通过的 M7 配置固化在 [原生桌面配置](../../../configs/x86-64-native-desktop.config)。保留 8 GiB 根分区和已有路由、开发工具、Mesa/GLVND、systemd cgroup BPF、`tpm2-tss`、`virtiofsd`。核对 KVM、TUN、FUSE、用户命名空间、cgroup v2、DRM 及 virtiofs 所需内核能力。Track 1 按输入复用，确有缺口时才通过 `kernel-tree` 重建，保持内核、kmod、开发头和镜像同代。
- 按 [原桌面配置](../../../configs/x86-64-systemd-desktop.config) 与 `/srv/openwrt-validation/openwrt/.config` 核对本阶段功能选项。以 [Podman](../../../configs/podman.config)、[无头虚拟化](../../../configs/virt-headless.config)、[SPICE/VirtIO](../../../configs/virtio-spice.config)、[Flatpak](../../../configs/flatpak.config)、[AppImage](../../../configs/appimage.config) 片段作选包参考，逐项核对当前配方和 `defconfig` 结果。恢复蓝本中已选的 Distrobox、LuCI Podman 和 LuCI QEMU 入口。纯路由 profile 不自动引入这些组件。
- M7 使用最小 Weston Wayland 会话和 Xwayland 验证图形路径。Weston 通过 `WESTON_XWAYLAND` 在测试配置中启用 Xwayland，并核实 compositor 实际拉起本批 `Xwayland`，同时配齐 PAM 登录、用户 D-Bus、运行目录及会话环境。测试会话所用 APK 与候选镜像来自同一签名仓。Flatpak 选 `openwrt-flatpak-base` 和 GTK portal，原片段中的 `openwrt-flatpak` 会拉入 `openwrt-desktop-core`，在 M9 的 GNOME 配置中启用。M8 交付 Qt 6、开发环境、KF6 与 Plasma，并在 Plasma 中验证 KDE portal 和应用启动。M9 验证 GNOME portal 和双桌面切换。 [Flatpak 包拆分](../../flatpak.md#build) · [Weston 配方](../../../feeds/video/frameworks/weston/Makefile)
- 从 M6 配置副本经顶层 `make NATIVE_CONFIG=<配置副本> defconfig` 归一化，然后 `make -j16 NATIVE_CONFIG=<同一配置副本> NATIVE_IMAGE_OUTPUT=<M7 镜像路径>`。复用现有 `logs/`，保留工作区 `.config`、个人 overlay 和已验收镜像。阶段放行后固化共享桌面配置，测试会话与探针仅作为验收输入。

## 实施顺序

| 批次 | 迁移与交付 |
| --- | --- |
| M7.1 共享依赖与 rootless Podman | 按真实消费者补齐原生 Go 引导及 Go/CGO 适配、Protobuf 工具和 `libseccomp`、GPGME 等依赖。用有版本及摘要记录的 Go 引导输入和离线源码依赖产出原生 Go 工具 APK，再由其构建 Podman 和所需 Go 工具。恢复 `conmon`、`crun`、`catatonit`、`passt`/pasta、Netavark、Aardvark DNS、FUSE OverlayFS、subuid/subgid 与 `newuidmap`/`newgidmap`，复用 `openwrt-podman-rootless` 账户配置、TUN ACL 和 systemd 用户单元。保留 ext4 原生 OverlayFS 及既有 FUSE 后备策略。 [Rootless Podman](../../podman-rootless.md) · [用户单元](../../podman-systemd.md) |
| M7.2 QEMU/KVM、libvirt 与 TPM 2.0 | 迁移 `qemu-x86_64-softmmu`、`qemu-img`、所选固件和 helper、`libvirt`、`libvirt-daemon`、`virsh`、`virt-install` 及 `python3-libvirt`。QEMU 的 Meson/Python 依赖用签名原生工具包离线满足。启用 `QEMU_TPM`、`QEMU_UI_SPICE`、`QEMU_OPENGL`、`QEMU_VIRGLRENDERER` 和蓝本原有 VNC、USB、seccomp、Linux AIO、io_uring 开关。恢复 OVMF、`libtpms`、`swtpm` 和 CA 配置。M6 配置缺 `OPENSSL_WITH_CAMELLIA`，按 `libtpms` 实际链接需要开启，并验证同批 OpenSSL 运行包、开发包和受影响消费者。复用模块化 libvirt、`qemu:///system`、现有 UNIX socket 授权和 `br-lan`，接通已迁移的 `virtiofsd`。 [libvirt](../../libvirt.md) · [UEFI/vTPM 参考](../../libvirt-uefi-passthrough-validation.md) · [Virtiofs 参考](../../virtiofs-validation.md) |
| M7.3 virt-manager 与 SPICE VirtIO 3D | 迁移实际依赖的 2D 字体栈、GTK 3、GI/PyGObject、`gtk-vnc`、libosinfo、`libvirt-glib`、GStreamer 子库和 `spice-gtk`。在原生根生成并装入本批 GIR/typelib，检查 Python 实际导入。复用 M6 Mesa/GLVND 驱动及开发包，构建 `libspice-server`、`virglrenderer` 和启用 EGL 的 `spice-gtk`，补齐 Weston/Xwayland 测试会话。保留 virt-manager 的 render 节点枚举及原有 2D 默认值。 [virt-manager](../../virt-manager.md#spice-virtio-and-opengl) · [SPICE EGL 参考](../../spice-egl-build-validation.md) |
| M7.4 Flatpak 与 AppImage | 迁移 Flatpak、OSTree、AppStream、OSTree/GPG 签名依赖、Bubblewrap、`xdg-dbus-proxy`、`xdg-desktop-portal`、`xdg-desktop-portal-gtk` 和 FUSE 3。按真实依赖接入所需 PipeWire 库和 portal 接口文件。迁移 `openwrt-appimage`、FUSE 2/3、GTK 3、Xwayland、GLVND/GLX 和实际需要的 glibc 兼容库。核对 setuid helper、udev 权限及普通用户数据路径。 [Flatpak](../../flatpak.md) · [AppImage](../../appimage.md) |
| M7.5 同批镜像验收 | 组装同批签名镜像，按下表一次覆盖四条运行链。利用同一个 Linux 客体覆盖 x86_64 KVM、UEFI/vTPM、virtiofs 与 SPICE 3D；软渲染和无显示环境的探针单独标注覆盖。 |

批次内按实际依赖排序，允许共享依赖先行。每个迁移配方使用单一原生实现，编译期头、`.pc`、GIR 生成器、Go/Python 工具和协议包用 `NATIVE_DEV_DEPENDS` / `NATIVE_TOOL_DEPENDS` 声明，运行依赖继续由 APK 表达。通过顶层 Make 的调度日志确认用户态没有沿用旧的 `golang/host`、`python3/host`、`glib2/host` 或 GI 交叉扫描路径。构建沙箱继续只读挂载 `native-root`，按方案 A 将编译依赖装入包级叠层。开发期同版本重编后重签索引，验收用空根或显式重装本批 APK。构建根中已安装的工具换包使用 `make native-root-refresh`。

## 放行门槛

| 门槛 | 最小运行证据 |
| --- | --- |
| G7-1 构建、配置与签名 | 顶层 `defconfig` 和 `make -j16` 从原生配置产出镜像；本批索引及 APK 单公钥验签，在空根解析开发和运行依赖，核对 ELF、GIR/typelib、helper 权限与文件归属。记录镜像摘要、实际 APK 摘要、根分区余量、Track 1 代际和主仓/各修改 feed 的可恢复提交。 |
| G7-2 rootless Podman | 用普通账号经 PAM 登录及 `podman-rootless-setup`，确认 subuid/subgid 命名空间、systemd cgroup v2 和默认 pasta。用固定摘要的 OCI 镜像实跑容器，证明 DNS/连接、挂载卷持久化及 ext4 原生 OverlayFS，另核对 FUSE 后备可用。在 reboot 后确认已启用 linger 的用户单元恢复容器。用同一测试镜像或相容镜像冒烟检查 Distrobox，在 LuCI Rootless Podman 选择该账号并确认能看到同一容器。 [Podman 探针](../../../scripts/tests/podman-systemd-guest-smoke.sh) |
| G7-3 QEMU/KVM、libvirt、UEFI/vTPM | 经 `virt-install` 或定义 XML 创建 qcow2 客体，授权账号用 `virsh -c qemu:///system` 查询、启动、正常关机和重启。验证实际 KVM 加速、`br-lan` 上的 OpenWrt DHCP、正常 virtiofs 文件读写、未授权账号的管理访问被拒及 LuCI QEMU 的查看和生命周期入口。选用原有 OVMF Secure Boot 模板及 `swtpm`/`tpm-crb`，客体内实际读 TPM 2.0 PCR 或等效命令，记录停止并重启后 TPM 状态和 NVRAM 持久化。保留现有节点枚举、网络过滤及 PCI/USB 直通配置，按可用硬件记录相关覆盖。 [来宾探针](../../../scripts/tests/libvirt-guest-smoke.sh) · [次级驱动检查](../../../scripts/tests/test-libvirt-secondary-drivers.py) |
| G7-4 virt-manager / SPICE VirtIO 3D | 用经 `virt-manager-setup` 授权且重新登录的普通桌面用户打开 virt-manager，选择 libvirt 枚举的 `/dev/dri/renderD*`，以 SPICE Listen None 和 VirtIO 3D 启动 Linux 客体。核对本批 `spice-gtk` 的 EGL 能力与默认 `gl-scanout`，实际观察 GL scanout、图形帧、键鼠输入和断开重连。记录实际 GPU 后端和客体 VirGL 渲染器，并用已知像素或等效渲染探针确认实际加速。2D/VNC、软件渲染和 QMP 截图可用于诊断。实际加速需在提供 GPU 加速的验收宿主或独立测试机完成，缺硬件时将此项记为待验收。 [SPICE 客户端探针](../../../scripts/tests/spice-gl-console.py) · [EGL 探针](../../../scripts/tests/virtio-egl-probe.c) |
| G7-5 Flatpak | 以普通用户验证已签名 remote 的安装和更新。在实际 Wayland 窗口输入，通过 GTK 文件选择器写入获授权文件，并检查沙箱隔离无关文件、Bubblewrap 正常及 document portal FUSE 挂载。重启后检查应用和持久化数据。蓝本支持的 system 安装 helper 用现有授权方式测一次，KDE portal 在 M8 验证，GNOME portal 在 M9 验证。 [Portal 探针](../../../scripts/tests/flatpak-portal-probe.c) · [Flatpak 参考验证](../../flatpak-validation.md) |
| G7-6 AppImage | 以普通用户直接启动固定摘要的 x86_64 Type 2 AppImage。用旧/新 runtime probe 分别验证 FUSE 2、FUSE 3、参数与退出卸载；至少用一个图形 AppImage 验证 Xwayland 窗口实际显示和键鼠输入。若使用 Electron 样例，保留并验证其内建沙箱。 [AppImage 探针](../../../scripts/test-appimage.sh) · [AppImage 参考验证](../../appimage-validation.md) |
| G7-7 整机交接 | 最终镜像冷启动并正常重启，对本阶段受影响的路由、LuCI、登录和目标 APK 验签作回归。归档配置、`logs/` 路径、签名索引、镜像清单和 VM/图形记录，在总验证记录中分别填写源码/包、VM、物理设备结果。 [总验证记录](native-userspace-build-validation.md) |

G7-1–G7-7 通过后，将桌面 profile、同批原生签名仓和最小 Wayland 验证环境交给 M8。Windows 全安装、物理 PCI/USB 直通及生产设备部署各按实际环境记录；正式离线安装介质、rolling、LAN Feed 发布和升级基线由 M10 验收。
