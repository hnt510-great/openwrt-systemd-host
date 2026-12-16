# 2026-12-16 原生构建、虚拟机与发布验证

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

本次在 `openwrt_native_build` 的主树基线 `2356549b1f` 和本地改动上使用 x86/64
native 桌面配置。两个 feed 的本地提交分别是 packages 的 `cb355c7f7` 和 video 的
`361caee`。六个 feed 都与更新后的快照逐树匹配。顶层 `.config` 的摘要保持不变。

## 增量编译

从顶层 `./scripts/build-and-publish.sh -j16 V=s` 开始。按要求暂停发布后，将构建、
虚拟机和发布分开执行。比较每个变体的准备、配置、编译、安装、打包记录和 APK
生产者清单，并核对 M2、内核、工具及签名包摘要。日志里的 `package/.../compile`
也包含 Make 进入目录检查依赖的时间，不能据此统计实际重新编译次数。

| 检查 | 观察结果 |
| --- | --- |
| 构建前后 | 740 个源码目录、743 个变体中有 63 个变体的 `.built` 发生变化。初始预期清单 39 项全部命中 |
| 必要变动 | 37 项初始更新，加上 6 项 Qt 私有接口消费者及 1 项 dnsmasq 修复，共 44 项。这包括无编译步骤的配方 |
| 修复前的多余变动 | 2 个 bpftool 变体随日志开关变化，3 个桌面或 Flatpak 变体被 Poppler 带动，qcoro6 和 13 个 KF6 变体被 Qt Quick 的新增库带动，共 19 项 |
| 打包 | 公共打包规则改变，742 个变体刷新了 1,543 个安装记录。单独核对 `.built` 后确认 LLVM、Rust 工具链、cargo-c、QEMU、Mesa、FFmpeg、GTK4、GNOME Shell、Mutter、Python、Perl 和 CMake 均未重编 |
| 持续复用 | 无改动的 `--rolling -j16` 分别耗时 173、167、191、183、163 秒，包含切换 `V=s`。每轮重新编译、安装、打包和 APK 生产者变动均为 0，重型产物和内核工具也没有变化 |

### 依赖规则

- 按变体实际发布的每个 APK 核对上次 ELF 导入，合并运行、开发、同一配方内的
  库及已签名 M2 提供的隐式库。始终跟踪 ABI 包名版本。首次构建或缺少必需
  SONAME 时保留保守依赖。同一配方的 `.provides` 用于保证检查顺序，
  `.sibling-abi` 决定内容是否失效。
- SONAME 相同也可能发生私有接口变化。Qt 6.11.3 升至 6.12.1 后，KWin 和
  Plasma Workspace 的旧二进制缺少所需的 Qt 符号。将 kwin、kwayland、
  layer-shell-qt、fcitx5-qt、plasma-integration、plasma-workspace 明确绑定到
  对应 Qt 开发包的内容摘要并升到 r2。重建后用最终仓库检查 150 个包的
  817 个 ELF 文件，缺少的依赖、符号和动态加载错误均为 0。
- 修复 btrfs-progs 的运行库与开发链接拆分，补齐 Qt Core 所需依赖和导入工具。
  Make 生成器在没有显式同名包或虚拟提供者时接受带 ABI 后缀的名字。
  Rust 和 cargo-c 的两条 `libopenssl3` 误报警告消失，实际 Make 依赖图的
  SHA-256 未改变。另有 313 条去重后的诊断来自本次没有选中的配方。

在隔离的依赖元数据副本中对每个变体运行 GNU Make，并按原有 ELF 导入独立计算
使用者集合。每行的实际集合和预期集合逐项相等。这里只改动依赖输入副本，
不替换真实仓库中的库。

| 模拟变更 | 应受影响的变体 | 实际命中 | 漏项 | 多余 |
| --- | ---: | ---: | ---: | ---: |
| 原样输入 | 0 | 0 | 0 | 0 |
| 提供者增添未使用库 | 0 | 0 | 0 | 0 |
| OpenSSL 两个共享库 | 31 | 31 | 0 | 0 |
| libstdc++ | 142 | 142 | 0 | 0 |
| zlib | 69 | 69 | 0 | 0 |
| zstd | 16 | 16 | 0 | 0 |
| Qt Quick | 39 | 39 | 0 | 0 |
| Qt Core | 102 | 102 | 0 | 0 |
| Poppler GLib | 1 | 1 | 0 | 0 |
| Expat | 12 | 12 | 0 | 0 |

### 内核与构建中断

本次变更涉及 AArch64 的 CPU 参数。schema 3 根据实际 `CONFIG_ARCH` 判断
`include/target.mk` 里 DUMP CPU 表的分支。只忽略可确定不匹配且结构完整的表。
共享设置、当前架构和不能判定的语法均保留。新增架构的等值和 `findstring`
分支均有正反例测试。schema 2 保留全文件规则。旧版全文件摘要只有在历史原文、
子平台架构、其他 Linux 输入和打包输入都可以验证时才延续使用。

在一次支持包重建中受到中断。重试最初误判需要第 107 代，同时残留的空对象导致
GRUB EFI 缺少 `minix3.mod`。改为只从符合原清单全部指纹的历史记录恢复输入依据。
未完成提交的支持包对象单独轮换，检查 GRUB 链接产物和实际模块集合。
修复后 PC 273 个模块、EFI 268 个模块齐全。21 个支持包及启动介质组件和原始
摘要一致。第 106 代的 Linux、390 个模块、头文件及全部 7 个签名内核包保持原样。
当前 amd64 清单与旧版 `7.3.8-99-openwrt` 清单分别通过独立校验。

## 冻结产物

冻结 3,181 个文件、1,631 个 APK。镜像内安装 1,251 个包，逐个校验源文件摘要。
本地复核的 96 组同版本差异采用已发布的原签名字节，其中 85 个在镜像内。
本地选择按发布端和工作区两个摘要绑定，未改写历史版本。

| 文件 | SHA-256 |
| --- | --- |
| `manifest.json` | `a8e394b84b0541911b299842eeb8cc68d82d55bcd33306ce03be3896673d797f` |
| `effective.config` | `63ebf7ffed203d353f9541e530cdb659cb413bf84d8049b186bfe5f7495809da` |
| `kernel-manifest.json` | `0941f5994827cbcbebe8d8dccfe8a05ed839c420b061ca2a5c4ea2c7272c1d62` |
| `packages/packages.adb` | `e5dd65e8f425ce64c679460be2d6832388312389dbda8aa60650954b1f591834` |
| `openwrt-x86-64-generic-squashfs-combined-efi.img.gz` | `a0a94844311d0427331cf9cc69c26f0bb8b7878d0b3020582da1b25845995e76` |
| 原始磁盘 | `f969fde6b57a636a2c59ebff23baf9c48adb68f71a39a0bb99d15abeae54bfa9` |
| `openwrt-x86-64-generic-installer.iso` | `07dc9fa85ac52124d83c114ae8975a03fe1628fe91637cc593c4b4df1e7afd28` |

## 虚拟机结果

在 KVM 中从同一份只读基础盘创建独立写层，隔离 LAN、上游和测试客户端。
使用桌面镜像验证实际路由功能，纯路由配置另做 Kconfig 隔离检查。验证期间未改动实机配置。

| 项目 | 实测结果 |
| --- | --- |
| 基础网络 | 9 项全部通过，覆盖 systemd、路由服务、WAN/LAN DHCP、DNS、NAT、LuCI 认证及 HTTP、ubus。外部内核模块编译与加载通过 |
| 双栈 | WAN 获得 DHCPv6-PD /62，LAN 获得 /64。客户端通过 IPv4 和 IPv6 访问上游 HTTP，路由器可直连 LAN 测试服务，WAN 非请求连接在两种协议下均被阻止 |
| NAT 与转发 | 三机测试切换 Full Cone 的 0、2、0 模式。始终能收到原端点的 UDP 回包，仅在模式 2 能收到不同上游地址及端口的回包。每次切换后双栈 HTTP 仍通。添加端口转发后服务可达，撤销并重载后关闭 |
| PPPoE | 隔离的 AC、路由器和客户端使用同批签名 APK。强制断线后自动重拨，断线前后 LAN 均经 NAT 取得上游响应。两次 `pppd` 都由 ujail 以 UID 454 运行 |
| 恢复入口 | UEFI 引导和可写 overlay 正常。由 GRUB 进入 failsafe，挂载后写入标记，重启后恢复 systemd 并读回标记 |
| 桌面 | 26 项全部通过。Plasma → GNOME → Plasma 的 Wayland 会话切换，LuCI 重启，文件管理器、终端、Qt SDK/QML、virt-manager、锁屏、GTK3/GTK4 及中文输入均正常。切回后系统与用户失败单元均为 0 |
| 桌面和路由并用 | 两种桌面会话下都单独验证 DHCP、DNS、LAN 经 NAT 访问 WAN。KRDP 首连及重连均有画面、按键、剪贴板和音频通道活动。GNOME RDP 首连及重连均验证画面、按键和双向剪贴板 |
| 安装 ISO | UEFI 光盘 / NVMe / ext4 / DHCP，BIOS USB / SATA / Btrfs / 静态地址，UEFI USB / virtio / XFS / PPPoE 与 Full Cone。三个目标盘都独立启动，另接客户端均获得租约、LuCI HTTPS 200 和 SSH 响应。第一组还检查了 GNOME、早期驱动和 extroot |

### 发现与修复

1. dnsmasq 主配置变化时，procd 已按新配置重启实例，原脚本把“无需再发
   SIGHUP”的条件值当作失败退出。更新到 `dnsmasq-full-2.93-r4`，保留真实
   procd 和信号错误。三机实测按 53 → 1053 → 1053 → 53 连续重载，
   每次命令返回 0，独立 LAN 客户端都从指定端口收到正确的 DNS 答复。
2. 恢复测试需要正常的 LAN 链路供内核接管检查使用。QEMU 保留网卡并限制外联。
   在本机 Fedora 的 QEMU 11.1.3 和 OVMF 环境，无固件日志端口时多次在
   failsafe 重启后、GRUB 出现前停住，测试需要 QMP 复位。等 15 秒也不能稳定
   解决。启用独立调试端口记录固件进度的 5 组对照均为 `plain_reboot`，
   包括 2 组相同虚拟硬件的复测。测试脚本复用已有 OVMF 探测逻辑并记录固件
   日志。未给来宾添加启动延迟，未据此推断物理机固件行为。
3. 宿主原版 FreeRDP 3.34.2 的 FUSE 客户端只检查对端的剪贴板锁定能力，
   在本端未声明支持时也请求锁定。GNOME 向客户端复制失败。相同源码在本地测试
   客户端改为同时核对双方能力后，两次连接均通过。复测时可在 FreeRDP 3.34.2
   源码根目录用 `patch -p1` 应用[宿主测试客户端补丁](../../../scripts/tests/xfreerdp-client-fix.patch)，
   再单独构建客户端。系统级 FreeRDP 安装未改动。
   OpenWrt 来宾的 FreeRDP 构建关闭了 FUSE。GNOME 的双向剪贴板结果适用于修正后
   的宿主客户端，Plasma 使用原版客户端。

### 复测命令

以下命令中的 `bundle` 和 `work` 分别指向新的冻结目录和一次性测试目录。
`--desktop` 要求安装桌面和会话包。省略时保留纯路由镜像的排除项检查。

```sh
python3 -B scripts/build-and-publish.py build-only --vm-artifacts "$bundle" -j16 V=s
python3 -B scripts/test-image-network.py --image "$bundle"/*.img.gz \
    --work-dir "$work/network" --kernel-manifest "$bundle/kernel-manifest.json"
python3 -B scripts/tests/test-systemd-router-pppoe-vm.py --desktop \
    --image "$bundle"/*.img.gz --work-dir "$work/pppoe" \
    --ac-apk "$bundle"/packages/rp-pppoe-*.apk
./scripts/publish-changed-feeds.sh --artifacts "$bundle" --dry-run --no-progress
```

源码及隔离测试汇总为 535 个 Python 用例，通过 532 个。未提供 M11 v1 迁移
目录和两组历史 APK 样本，相关 3 个用例跳过。历史发布器测试在临时目录中用
本机 native-host APK 和一次性签名的内核测试包运行。两个 LuCI 前端测试、
feed 快照审计和 `git diff --check` 均通过。

## 发布与回读

预演通过后，用上述冻结目录复跑 `--desktop`。本机 2 MiB OVMF 使用独立固件
日志端口，failsafe 直接重启回到 systemd，记录为 `plain_reboot`。PPPoE 首拨、
强制断线重拨和两次 LAN 经 NAT 访问上游都通过。复核冻结文件摘要和路由器基线
后执行正式发布。

```sh
./scripts/publish-changed-feeds.sh --artifacts "$bundle" --no-progress
```

2026-12-16 13:26:13（新加坡时间）发布完成，`active` 从 `native-1hapyeuq`
切换到 `native-251ppegq`。发布清单与 VM 使用的清单完全一致。升级预检覆盖
1,277 个包、3,540 个 ELF 文件。实机模拟结果为 126 项版本升级，新增、删除、
降级、重装均为 0。内核及 `kmodloader-compat` 均不在变更列表中。

| 仓库 | 发布前 APK 数 | 发布后 APK 数 | 索引 SHA-256 |
| --- | ---: | ---: | --- |
| `current/native` | 2,273 | 2,415 | `d14c178f1577983699bb4fa9135d1f409c7012272c4e9af854fe20f6b23bc89d` |
| `kernel-upgrades` | 40 | 40 | `36975c4dd8b5ed61c756c5277aa3a6c117cc4682118ff415cb9f6c3f314a90c3` |

用户空间新增 142 个 APK，原有文件全部保留。内核升级仓库新增
`apk-openssl-3.0.10_git20261208-r1.apk`，移出 `apk-openssl-3.0.5-r5.apk`。
全部 17 个 Linux APK 的摘要不变，其中第 106 代有 7 个。发布后 M2 和内核均
判定为 `reuse`，本地及已发布的内核输入差异均为空。

核对两个签名索引和仓库文件集合，验证全部 APK 签名。从实际 HTTP 入口回读
2,457 个文件，共 3,807,792,232 字节，逐个 SHA-256 与磁盘及清单相符。
冻结目录选取的 1,631 个 APK 均能从已发布仓库取得相同字节。

本次仅发布软件源。发布前后实机系统说明、运行内核、`kernelctl list` 和
`/etc/apk/world` 的 391 项记录完全相同。保留的救援内核仍需要
`kmodloader-compat`，已确认它处于安装状态且在 world 中。未执行实机升级。
