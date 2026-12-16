# x86_64 OpenWrt 原生用户态构建 M1–M10 重做计划

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

本文保留各阶段的原始目标和验收基线。当前入口见[构建指南](../../local-build.md)。
M11 已统一构建路径，M12 增加[通用 amd64 内核](../../native-kernel-m12.md)，
原有模块分包数量只适用于当时的配置。

**执行起点（2026-11-29；2026-12-01 重构为 M1–M3 分层自举；2026-12-02 M2 放行后修订 M3+ 为可维护演化的基础根与纯原生新版本包粒度；2026-12-03 M3 放行后细化 M4 为通用 x64 Linux 纯路由分阶段方案；2026-12-04 修订 M5+：M4.4 验收后正式告别实验阶段，新增 M5 收敛为最终 6 组件架构、顶层 `make -j16` 入口、全量 277 kmod 内核与 Seed 开发工具链 Kconfig 入 rootfs，原 M5–M8 顺延为 M6–M9；2026-12-05 细化 M6：切换为桌面双蓝本基线，合并打通 LLVM/Clang/LLD、显卡驱动全栈、Rust/Cargo 与 Systemd BPF 并将 LLVM/Rust 工具链 Kconfig 化装入目标 rootfs；2026-12-05 在 M6 放行后插入虚拟化与应用运行环境 M7，原 M7–M9 顺延为 M8–M10；M8 细化为 Qt 6、目标机 Qt 6 开发环境与 Plasma）**　从实施前基线重新实施，逐关验收。旧 M1–M4 代码、包和 VM 记录作为原型参考。新一轮的放行以本文件、各阶段细化方案（[M1](native-userspace-m1-plan.md) · [M2](native-userspace-m2-plan.md) · [M3](native-userspace-m3-plan.md) · [M4](native-userspace-m4-plan.md) · [M5](native-userspace-m5-plan.md) · [M6](native-userspace-m6-plan.md) · [M7](native-userspace-m7-plan.md) · [M8](native-userspace-m8-plan.md) · [M9](native-userspace-m9-plan.md)）和对应批次的实测证据为准。

目标是由宿主机交叉构建 **M1 阶段 0 临时基本组件**（`seed-root-m1`，一次性引导跳板），随后**只读挂载 `seed-root-m1`**，在隔离沙箱内完成 **M2 GCC 15.3.0 严格三阶段自举、原生 `glibc`/`binutils`/核心工具链重编与冻结**（`m2-toolchain-root`），再以 M2 自举工具链构建 **M3 完整原生 Shell、GNU 基础工具与全量编译体系**，剥离独立宿主打包资产并**彻底物理退场 M1**，按**方案 A（自举工具链 + 全部 M3 纯构建工具，严格排除非 libc 库 `-dev` 头）** 组装 **可维护升级、不冻结的基础构建根 `seed-root-m3`**。自 M3 起原生构建作为独立新版本推进：不再背负 OpenWrt 交叉编译兼容包袱，按实际发行需求合理合并/拆分包粒度并同步调整纯路由与桌面 `.config`，且基础构建根磁盘本身不冻结（发现基础依赖或 flag 缺口时可经刷新入口增量更新，无需触发全仓重编）。此后 **M4** 在隔离的实验期内先交付可独立冷启动的纯路由镜像并完成 R1–R7 总验收；**自 M5 起正式告别实验阶段**，将系统收敛为长期演进的最终 6 组件形态（`native-host` / `native-m2` / `native-root` / `kernel-tree` / `packages` / `images`），彻底消除构建系统运行时的阶段概念、直接切换根目录 `Makefile` 与 `.config` 恢复标准 `make defconfig/menuconfig && make -j16` 体验并退役 `native.mk`，对齐 `/srv/openwrt-validation/openwrt` 纳入全量 277 kmod 与 `kernel-dev-headers`（复用 `linux-image-*-openwrt` 机制），同时将全部 seed 开发工具、编译工具链、基础库 `*-dev` 与原生 `zsh` 做到 Kconfig 可配置并装入开发版 rootfs。无论 M4 还是收敛后的 M5–M10，单包编译进入 `bwrap` 沙箱时始终以只读视图挂载基础构建根（有包级 `-dev` 增量依赖时经非特权内核 OverlayFS 叠层），确保未声明依赖绝不被公共环境掩盖。**M6** 告别纯路由配置、直接以桌面双蓝本为基线打通 LLVM/Clang/LLD、显卡驱动全栈、Rust/Cargo 与 Systemd BPF 并将 LLVM/Rust 工具链全量 Kconfig 化装入目标 rootfs；**M7** 恢复桌面虚拟化、rootless Podman、Flatpak 与 AppImage；**M8** 在统一的桌面基线上迁移 Qt 6、目标机 Qt 6 开发环境、KF6 与 Plasma，**M9** 接续 GNOME 和双桌面切换，**M10** 完成离线安装 ISO、rolling、LAN Feed 正式发布与升级基线验收。Linux、外部 kmod、内核专用工具、宿主签名和镜像组装沿用既有流程。OpenWrt 构建系统分层边界与源码入口见[架构原则、OpenWrt 构建系统边界与源码入口](native-userspace-build-redo-plan.md#arch-and-entries)，修复前 ABI 复现命令见[附录](native-userspace-build-redo-plan.md#appendix-abi-probe)。

<a id="native-recipe-cleanup"></a>

## M4.0 后的开发分支收敛

- 从 M4.1 起，`openwrt_native_build` 上已迁移和新迁移的用户态只保留原生配方。M4 期间由 `native.mk` 调度，M5.0 起由根目录 `Makefile` 直接调度并退役 `native.mk`，全程使用签名 `-dev` APK 和 `NATIVE_DEV_DEPENDS` / `NATIVE_TOOL_DEPENDS`。共享 Make 的 `NATIVE_BUILD` 仍用于扫描、沙箱和打包。Track 1 内核、kmod、固件、PC/EFI GRUB 与宿主打包工具沿用独立轨道并由顶层统一编排。
- M1 冷建使用对应历史验收主仓、feed、子模块及配置。收敛前的 M4.0 现场由主仓标签 `native-m4.0-dual-baseline` 和该提交的 `configs/feed-mirrors-snapshot.json` 记录。改动过的 feed 在同名 `openwrt_native_build` 分支各自开发，里程碑交接时记录可恢复的精确提交。
- M4–M9 的同阶段及跨阶段构建都允许重编同版本 APK。原生路径不加载旧交叉发布账本。M4 签名合仓对同名同架构采用后阶段产物，M5 起直接收敛至单一签名 `packages` 仓库；装根始终使用当前签名索引和空根。检查已安装环境时明确重装选中的 APK，避免仅按包名请求后仍使用同版本旧字节。基础工具已装进 `seed-root-m3` / `native-root` 时，通过显式刷新入口（M4 为 `native-m3-refresh`，M5 起为 `native-root-refresh`）重新装根。版本分配、正式发布和升级验证从 M10 开始。
- M4.1 的前置是收敛后运行隔离的 M4.0 配置扫描、从空输出构建、验签装根及受影响的启动检查，比较配置选包与关键运行行为。使用已验证的 M2/M3 和内核资产；独立验证受影响的 Track 1 和宿主工具入口。既有 M4.0 验收记录保留其原始提交和产物摘要。

## 执行边界与交付方式

1. **一次只实施一个里程碑，禁止提前实现后续功能。** 每项生产代码改动都要对应当前阶段的真实消费者和一条验收条件。后续阶段可能使用的接口、配置项、目录或空实现不得合入。发现后续问题时记录触发条件；若它确实阻断当前目标，先用正常入口复现并检查已有真实依赖。确需改变里程碑边界时，先修订计划。
2. **先复用，缺口要举证。** 新增锁、事务、缓存、状态机或依赖解析器前，须写明本阶段的触发命令、实际错误或错误产物、试过的现有机制，以及该机制无法满足的具体验收条件。现有机制能通过就直接采用。原型里已经有一套实现、预计后续包数量很大，都不能作为举证。
3. **沿用 OpenWrt 构建系统主干，只对原生执行层做薄适配。** 源码下载校验、解包/quilt 补丁、包元数据与 stamp、拆包（`Package/*/install`）、merged-`/usr`、ELF/ucode 检查、APK 签名和索引全部沿用 OpenWrt 现有机制；跨顶层调用用 checkout 锁，包内沿用 `-jN`。仅在 `NATIVE_BUILD=1` 下由薄适配层（`include/native-package.mk` + `scripts/native-run.py`）将 `Configure`/`Compile`/`Install` 切换进 `bwrap` 内核只读根并隔离每阶段目录与包仓。[顶层入口](../../../include/toplevel.mk) · [包构建与 stamp](../../../include/package.mk) · [打包](../../../include/package-pack.mk) · [索引](../../../scripts/apk-index.py)
4. **包编译沙箱内全程只读视图挂载（隔离并发构建；`seed-root-m3` 磁盘本身可维护演化）。** M1（`seed-root-m1`）与 M2（`m2-toolchain-root`）在磁盘上冻结；M3 基础根（`seed-root-m3`）本身不冻结、不锁只读权限，维护期可经 `make native-m3-refresh` 增量升级或增补包。无论哪一阶段，单个包编译进入 `bwrap` 沙箱时均通过宿主机 `Linux 7.3` + `bubblewrap 0.13.1` 原生非特权内核 OverlayFS 以只读视图挂载基础根，防止 `-j16` 并行包构建写脏公共 `/`：
   - **无额外依赖时**：直接 `bwrap --unshare-user --unshare-net --ro-bind <只读根> /`；
   - **需要本包/本轮增量依赖时**：装包阶段由宿主 `apk` 在 `bwrap --unshare-user --uid 0 --gid 0 --unshare-net --overlay-src <上一级只读根> --overlay <临时upper> <临时work> /target` 中把增量 APK 只写入 `<临时upper>`（`<上一级只读根>` 为只读 `lowerdir`、零写入）；编译阶段再以 `bwrap --unshare-user --unshare-net --overlay-src <上一级只读根> --overlay-src <临时upper> --ro-overlay / --bind <work> /work` 挂载，确保沙箱内整个 `/` 由内核强制返回 `EROFS` 只读，只有 `/work` 可写。
5. **独立重开并冻结输入。** 主仓、各 feed 与子模块按本批基线提交冻结；新工作树有独立输出目录，保留已有工作区、配置、overlay 和原型记录。冻结种子、桌面、纯路由的有效配置及 SHA-256，主仓和 feed 提交、必要源码补丁、验收实际使用的签名 APK/索引及 VM 镜像摘要。正式验收输入必须能还原；参与构建的未提交内容要保存实际差异。签名私钥留在宿主。
6. **干净产出可以继承。** 本阶段新迁移包从空包构建目录和空 `DESTDIR` 开始。只使用已校验源码、声明依赖、前序已验收签名产物和明确登记的交叉输入。根内断网，隔离旧 hostpkg、交叉目标 staging 和未声明候选包。手装缺件、借用宿主库、空包代替依赖，均判失败。
7. **逐阶段交付并停下。** 主仓与 feed 分别提交，新增 custom 配方登记现有 updater。在[验证记录](native-userspace-build-validation.md)中为重做批次单列源码、有效配置摘要、入口命令、预期与实测、退出码、APK/索引摘要和原始证据路径。检查本阶段 diff，移出无法对应本阶段目标的改动。必测项失败、跳过或缺证据，保持待验收；正式通过后再派下一阶段。

**apk 的执行位置。** M1 构建宿主工具 `package/system/apk/host/compile`。M1–M10 全程在宿主用已验收的 host `apk` 验签、离线装根、审计和向临时 overlay 安装增量开发包。M4 起不再背负 OpenWrt 嵌入式小闪存的 `mbedtls` 限制，统一使用 M3 已交付的 OpenSSL 3.5.9，在 M4.0 首次通过 `package/system/apk/compile` 原生交付目标 **`apk-openssl`**（同等提供 `apk` 与 `openwrt-kernel-policy`），并在本批 QEMU/KVM 镜像中实际验证 `/usr/bin/apk`。

<a id="m1-temp-seed"></a>

## M1　阶段 0 临时基本组件（宿主交叉构建，冻结只读 `seed-root-m1`）

M1 定位为**纯一次性临时自举跳板**（类比 LFS 第 5–6 章 Temporary Tools），负责用 OpenWrt 现有交叉工具链一次性编译出 M2 自举所需的全部临时基本组件，离线验签装入 `seed-root-m1` 并冻结只读。**M1 产出的任何目标 APK 均不进入正式发行包仓，M3 完成后彻底退场。**

### 实施步骤

1. **实现 `make native-seed` 与扩展阶段 0 临时种子配置。** 在独立 `TOPDIR` 中从空的 `tmp`、`build_dir`、`staging_dir`、`bin` 和 `seed-root-m1` 开始，只共享已校验下载缓存。保留 APK 格式与宿主签名，显式关闭目标 `apk-mbedtls`/`apk-openssl`，并关闭 M1 临时 BusyBox 的 PAM 支持（`CONFIG_BUSYBOX_CONFIG_PAM` 等），避免在自举闭环前拉入 `libpam`/Meson。顶层编译请求覆盖两类 M2 自举刚需组件（均复用现有 OpenWrt / `feeds/packages` 交叉配方）：
   - **宿主打包工具与临时交叉工具链**：`package/system/apk/host/compile`、`package/libs/toolchain/compile`（`libc`/`libpthread`/`librt`/`libgcc1`/`libstdcpp6`/`libatomic1`）、目标 `gcc`、`binutils`（6 个子包）、`make`、`zlib`、`libzstd`（含 M2 破环轮所需的临时编译头文件与链接桩）；
   - **M2 自举必需的临时基本工具**：`bash`（根内统一令 `/bin/sh -> /usr/bin/bash`）、GNU `coreutils`、`sed`、`grep`、`gawk`（`glibc` configure 刚需）、`diffutils`（`cmp`/`diff`，GCC stage2/stage3 比对刚需）、`findutils`（`find`/`xargs`）、`m4`（GMP/MPFR/MPC 刚需）、`tar`、`gzip`、`bison`（`glibc` 刚需）、`perl` 以及最小 `python3`（`python3-base`/`python3-light`，`glibc 2.44` 构建刚需，关闭蓝牙/图形等无关扩展）。
   宿主 `apk` 从 M1 自签索引离线装入 merged-`/usr` 的 `seed-root-m1`，实现幂等校验、显式 `NATIVE_REBUILD=1`/`NATIVE_SEED_FORCE=1` 精确等值重建门禁与 `make -n` 零写入。[种子配置](../../../configs/native-seed.config) · [种子入口与根审计](../../../scripts/native-seed.py)
2. **修正目标 GCC 默认 libstdc++ ABI。** 将 x86_64/glibc 目标 GCC 的默认 libstdc++ ABI 修正为 `1`（`--enable-libstdcxx-dual-abi --with-default-libstdcxx-abi=new`），保留 dual ABI 和既有 default PIE，提升 release 并同步 `packages` feed 镜像补丁与清单。
3. **实现内核只读运行器（`make native-shell` / `scripts/native-run.py`）。** 使用普通用户 `bwrap`（`--unshare-user --unshare-net`），支持两种内核只读根模式：纯只读根 `--ro-bind <root> /` 与多层只读叠层 `--overlay-src <base> --overlay-src <upper> --ro-overlay /`（以及供宿主 `apk` 写入增量层的 `--overlay-src <base> --overlay <upper> <work> /target`）。拒绝未审计的任意 `NATIVE_ROOT`/`--root` 覆盖，经顶层 checkout 锁互斥，导出并校验目标 CPU、优化与硬化参数。[运行器](../../../scripts/native-run.py) · [导出编译参数](../../../scripts/native_flags.py)

### 验收与交付

- **核对交叉构建范围与有效配置。** 保存 M1 种子、桌面与纯路由三份归一化有效配置及 SHA-256、顶层请求、空输出冷构建日志和全部 M1 签名 APK 清单。日志须显示宿主 `apk` 已构建，未执行目标 `package/system/apk/compile`，未调度桌面 LLVM、Mesa、Qt，且未拉入 `libpam`、OpenSSL、Mbed TLS、Lua、ubus、UCI、ucode 等路由/目标 apk 链包。
- **核对离线装根与宿主审计。** 宿主 `apk verify` 仅信任本批公钥验签索引与全部 M1 APK，离线装入空 merged-`/usr` `seed-root-m1`，运行 `apk audit` / `audit --full` 及 `native-seed.py --verify`。根内无 `/usr/bin/apk` 与 `etc/apk/repositories*`，`/etc/apk` 仅含 `arch`、`world`、`keys`，`/bin/sh` 解析到 `/usr/bin/bash`。
- **跨库 `std::string` ABI 与 ELF 对比。** 保留修复前旧 `gcc-15.3.0-r15` 默认链接失败基线对照（见[附录](native-userspace-build-redo-plan.md#appendix-abi-probe)）。修复后在 `seed-root-m1` 内不加 ABI 宏（默认 `_GLIBCXX_USE_CXX11_ABI=1`）即可链接交叉 GCC 生成的库并运行成功；显式选择旧 ABI（`0`）亦可运行。
- **UAPI、架构、硬化、LTO、工具可用性与只读隔离探针。** 在 `--ro-bind seed-root-m1 /` 内验证：头文件版本匹配 Linux `7.3.6`；默认通用 `x86-64`，输出 ELF 命中 PIE、SSP（`__stack_chk_fail`）、`GNU_RELRO`、`BIND_NOW`、`RELR`，LTO 探针通过；验证 `bash`/`gawk`/`bison`/`diff`/`cmp`/`m4`/`sed`/`grep`/`find`/`xargs`/`perl`/`python3` 均可正常运行；验证断网无外部路由、外联失败、写入 `/` 触发内核 `EROFS` 只读拒绝、`/work` 可写、无私钥；同时验证 `bwrap --overlay-src` / `--ro-overlay` 对 `seed-root-m1` 的零写入与内核只读生效；验证 `NATIVE_ROOT` 拒绝、并发 checkout 锁互斥、`NATIVE_REBUILD`/`NATIVE_SEED_FORCE` 精确等值 `1` 门禁、`make -n` 零写入及宿主单测全部通过。
- **产出**为冻结只读的阶段 0 临时根 `seed-root-m1`、签名索引、运行器与探针记录，供 M2 只读挂载执行 GCC 自举。

<a id="m2-gcc-bootstrap"></a>

## M2　只读挂载 M1 完成 GCC 严格三阶段自举与核心工具链收敛（冻结只读 `m2-toolchain-root`）

M2 全程以 **`seed-root-m1` 为不可变内核只读 `lowerdir`**，绝不修改 `seed-root-m1`。借助 OpenWrt 原生适配层（`include/native-package.mk` + `NATIVE_STAGE` 分阶段目录与包仓隔离），经明确的两轮收敛完成 **GCC 15.3.0 严格原生三阶段自举（`--enable-bootstrap`）** 与核心工具链（`linux-uapi-headers`、`glibc 2.44`、`binutils 2.46.0`、`zlib`、`libzstd`、`make`）全量原生重编，产出 **100% 零交叉残留的正式工具链签名仓 `m2-toolchain-repo`** 与**内核只读根 `m2-toolchain-root`**。

### 实施步骤与构建系统改动

1. **建立 OpenWrt 原生构建薄适配层与 `NATIVE_STAGE` 隔离。** 新增 [include/native-package.mk](../../../include/native-package.mk)（配合 `scripts/native-run.py` / `scripts/native-pkg.py`）：
   - 在 `NATIVE_BUILD=1` 下保留 OpenWrt 的下载校验、解包、quilt 补丁、`Package/*/install` 拆包、`merge-usr.py`、`elf-abi.py`、`ucode-abi.py`、`apk mkpkg` 与宿主签名；
   - 彻底接管 `Build/Configure`/`Compile`/`Install` 使其运行在 `bwrap --clearenv --ro-overlay /` 沙箱内，禁止写入全局交叉 `STAGING_DIR`；
   - 将 `BUILD_DIR`、`STAGING_DIR_ROOT`、`PKG_INFO_DIR`、`PACKAGE_DIR` 按 `NATIVE_STAGE`（`m2-pass1`、`m2-pass2`、`m2-final`）隔离到独立原生输出目录，确保 `elf-abi.py` 绝不串读交叉 `staging_dir/root-x86`；
   - 新增顶层自举入口（如 `make native-m2`），复用 checkout 锁、`NATIVE_REBUILD=1` 精确等值门禁与 `make -n` 零写入语义；严格限定交叉 `TOOLCHAIN` 仅允许宿主侧只读 ELF 工具使用，禁止任何目标配方再从交叉工具链或交叉 target staging 拷贝目标库或头文件。
2. **补齐原生核心工具链配方与文件归属切分。**
   - **`linux-uapi-headers` 原生封装包**：复用 [toolchain/kernel-headers/Makefile](../../../toolchain/kernel-headers/Makefile) 的 Linux `7.3.6` `headers_install` 纯头文件导出，打包为独立签名 APK；
   - **原生 `glibc 2.44` 配方**：新增复用 [toolchain/glibc/common.mk](../../../toolchain/glibc/common.mk) 锁定源码、补丁与硬化开关（`--enable-stack-protector`、`--enable-bind-now`、`--enable-fortify-source=1`、`--enable-kernel=6.6.0`）的 `package/` 配方；显式过滤 `-Os` 改 `-O2`，不向外层强塞会破坏早期启动代码的 `-fstack-protector`/`-D_FORTIFY_SOURCE` 宏，输入只读消费 `linux-uapi-headers`，核对 merged-`/usr` 下 `libc.so` 链接脚本与 `gconv` 路径；同批拆出 **`libc`、`libpthread`、`librt`、`libthread-db`（桌面 profile 已启用）、`glibc-gconv`** 与独立开发包 **`libc-dev`**（头文件、`crt*.o`、`*nonshared*.a`、`libm.a`）；
   - **原生 `gcc 15.3.0` 配方**（[feeds/packages/devel/gcc/Makefile](../../../feeds/packages/devel/gcc/Makefile) `NATIVE_BUILD=1` 段）：
     - 强制使用 **out-of-tree 构建子目录**（规避上游 GCC 不支持源码目录内 `--enable-bootstrap` 的限制）；
     - 清理交叉旧参数（`--with-host-libstdcxx=-lstdc++`、`--with-stage1-ldflags=-lstdc++` 及旧 `ENVLDFLAGS`），配置 `--build=x86_64-openwrt-linux-gnu --host=x86_64-openwrt-linux-gnu --target=x86_64-openwrt-linux-gnu --enable-languages=c,c++ --enable-shared --enable-default-pie --enable-__cxa_atexit --enable-libstdcxx-dual-abi --with-default-libstdcxx-abi=new --enable-target-optspace --with-gnu-ld` 与 LTO/硬化参数，并**启用 `libatomic` 与 `libquadmath`**（对齐 [x86-64-systemd-desktop.config](../../../configs/x86-64-systemd-desktop.config) 已启用的工具链运行库，避免后续里程碑被迫解冻 M2）；
     - 彻底移除从交叉 `$(TOOLCHAIN_ROOT_DIR)` 拷贝 `include`/`*.{o,so*}`/`*nonshared*.a`/`libm.a` 的旧逻辑；`gcc` APK 显式依赖 `libc-dev` 与 `linux-uapi-headers`（彻底消除 APK 文件所有权冲突），并由 `stage3` 同批拆出 **`gcc`、`libgcc1`、`libstdcpp6`、`libatomic1`、`libquadmath0`**，设置明确的自举 `PKGVERSION` 以便 ELF `.comment` 溯源；
   - **原生 `binutils 2.46.0`、`zlib`、`libzstd`、`make`**：补齐 `NATIVE_BUILD=1` 段（`libzstd` 在 M2 使用纯 C 上游 Makefile 编出同 ABI 的 `libzstd`/`libzstd-dev` 供 GCC LTO 使用，避免把 Meson 提前拉入 M2）。
3. **执行单次 3 阶段 GCC 自举与基础工具链直出（均以 `seed-root-m1` 为只读 `lowerdir`）。** M2 仅允许一次标准 GCC 三阶段 bootstrap（总计 3 遍 GCC），M1 布局差异由轻量只读软链叠层补齐，不为此额外引入完整 GCC 构建轮次，也不因 `.comment` 历史标记触发重编：
   - **M2.1 单次严格三阶段 GCC 自举（`NATIVE_STAGE=m2-final`，挂载 `--overlay-src seed-root-m1 --overlay-src m2-m1-crt-layer --ro-overlay /`）**：在 `seed-root-m1` 上直接执行 **GCC 15.3.0 严格三阶段自举（`--enable-bootstrap`）**，跑完 `stage1` → `stage2` → `stage3` 并执行 `compare` / `do-compare`（验证 stage2 与 stage3 目标文件逐字节一致），从 `stage3` 产出最终冻结的 `gcc`、`libgcc1`、`libstdcpp6`、`libatomic1`、`libquadmath1`、`libgomp1`；
   - **M2.2 直接构建正式基础工具链（`NATIVE_STAGE=m2-final`）**：将 `stage3` GCC 挂载为只读叠层，一次性直接原生编译 **`linux-uapi-headers`、`glibc 2.44`（全部 12 个拆包）** → 原子 `scripts/native-run.py --apk-overlay-install` 切换所有权并 whiteout M1 旧 `gcc` 文件 → 并行编译 **`zlib*`/`libzstd*`（`-flto=auto`）/`pkgconf*`** → 并行编译 **`binutils 2.46.0`（6 个拆包）/`make 4.4.1`**。
4. **组装并冻结只读 `m2-toolchain-root`。** 汇总 `stages/m2-final/packages` 全部 32 个正式签名 APK 生成 **`m2-toolchain-repo`**（含签名 `packages.adb`），由宿主 `apk` 验签并离线装入空目录 **`m2-toolchain-root`**（仅含 27 个核心工具链与运行包，**零 M1 包、零非 libc `-dev` 包**），写入 `m2-manifest.json`（含 `generation_id`、全部 APK SHA-256 与 stage2/stage3 比对证据）并冻结只读。

### 验收与交付

M2 必须同时满足以下全部标准，缺一项均保持待验收：

- **GCC 严格三阶段自举实证。** 保存 M2.1 `configure` 与完整编译日志，证明 out-of-tree 构建、`--build`/`--host`/`--target` 均为 `x86_64-openwrt-linux-gnu`、`--enable-bootstrap`、`BUILD_CONFIG=""`，明确记录 `stage1` → `stage2` → `stage3` 完成且 `compare`/`do-compare` **零差异、退出码 `0`**；证明入包的 21 项编译器/插件/运行库均源自 `stage3`。
- **全量核心工具链来源审计与 ELF/RPATH 净化。** 验签解包 `m2-toolchain-repo` 全部 32 个正式 APK 并扫描其中全部 ELF（含 `gcc`、`cc1`、`cc1plus`、`ld.bfd`、`as`、`ar`、`objdump`、`libc.so.6`、`crt*.o`、`libgcc_s.so.1`、`libstdc++.so.6`、`libatomic.so.1`、`libquadmath.so.0`、`libgomp.so.1`、`libthread_db.so.1`、`make`、`libz.so.1`、`libzstd.so.1`）：
  - 全仓**零**宿主机 Debian GCC 残留；全部 26 个非 GCC 基础工具链包的 `.comment` 100% 归属 Stage 3 `native-m2` GCC（`0` 处 M1 `toolchain-*`）；6 个 Stage 3 GCC 家族 APK 实证含 `native-m2`（允许历史链接 M1 `crt*.o`/`fixincl` 标记，不为此触发额外重编）；
  - 逐包核对 `SONAME`/`DT_NEEDED`/`RUNPATH`/`RPATH`：M1 遗留的交叉 staging `RPATH` 全部清零，零宿主机或交叉 `staging_dir` 路径泄漏；
  - 全部正式 APK 与 M1 零同名同版本冲突，`gcc`、`libc-dev`、`linux-uapi-headers` 同根安装无文件所有权冲突。
- **完整工具链 ABI、硬化与内核只读挂载复验。**
  - 宿主 `apk verify` 验签 `m2-toolchain-repo` 索引与全部 APK，`m2-toolchain-root` 离线装根审计通过且包含 0 个 M1 包；
  - 跨库 `std::string` ABI 探针（默认 `_GLIBCXX_USE_CXX11_ABI=1` 链接交叉库与原生库均成功，显式 `-D_GLIBCXX_USE_CXX11_ABI=0` 亦可运行，保留旧 `gcc-15.3.0-r15` 失败基线对照）；
  - UAPI `7.3.6`、通用 `x86-64`、PIE/SSP/RELRO/BIND_NOW/RELR、`LTO=42` 探针全部通过；
  - 验证整个 M2 执行前后 `seed-root-m1` 全目录摘要零变化，且 `m2-toolchain-root` 内核只读挂载（`EROFS`）、断网、无私钥与门禁单测全部通过。
- **产出**为冻结的 `m2-toolchain-repo`、`m2-toolchain-root` 与自举审计记录，放行进入 **M3**。

## M3.0　生产线贯通验证（OpenWrt Make 依赖图 × 原生 APK/OverlayFS 闭环）

进入大批量用户态构建前，先以 **M3.0** 验证核心生产线（**先验证生产线，再往生产线上放几百个零件**）：直接利用现有 M1 纯 Shell/GNU 脚手架与已放行的 M2 原生 GCC（白名单拼装 `m3-wave1-bootstrap-root`），仅选 **5 个有真实依赖关系的 M3 软件包**（3 跳链 `attr → acl → sed` + 并行 2 跳链 `pcre2 → grep`），通过薄入口 `native.mk` 直接复用 OpenWrt 原有 `include/scan.mk`（隔离 `TMP_DIR`）+ `scripts/package-metadata.pl`（`tmp/.packagedeps`）+ `package/Makefile` + `make -j16`，验证 7 项生产线基本能力（详细命令与实现见 [M3.0 执行任务书](native-userspace-m3/m3.0-pipeline-validation.md) 与 [M3 总纲共享契约 B](native-userspace-m3-plan.md#make-apk-bridge)）：

- **依赖调度（P1）**：空输出请求 `sed/compile`，OpenWrt Make 依赖图自动依次构建 `attr → acl → sed` 并完成 `-dev` 叠装；
- **并行构建（P2）**：`make -f native.mk -j16 sed/compile grep/compile` 真实并行（`attr` ∥ `pcre2`、`acl` ∥ `grep`），依赖顺序正确、`.repo-index.flock` 索引并发刷新零竞态，且顶层 FIFO jobserver 透传进沙箱（记录实际并发度，杜绝包内乘法超卖）；
- **增量构建（P3）**：连续两次 `make -f native.mk -j16`，第二次 0 configure / 0 compile / 0 repack；
- **局部更新（P4）**：改叶子 `grep` 只重编 `grep`；改 `libacl-dev` 头文件仅重编 `acl` + `sed`；改传递依赖 `libattr-dev` 头文件（`libacl-dev` 自身不变）经 `dev-closure.d` 同步重编 `acl` + `sed`；仅改 `pcre2` 内部实现不改头/SONAME 时 `grep` 0 重编；
- **开发包管理（P5）**：全根实际文件扫描确认基础根零非 libc/UAPI/GCC 头文件与 `.pc`/`.cmake`/`.a`，且 `/usr/lib/lib*.so` 严格落入冻结 M2 入根包白名单（并清除过渡根借用 M1 旧运行库遗留的未版本化 `.so`），用同一份可正确编译链接源码做裸根（必报缺头文件）与叠装声明 `-dev`（成功）的成对正反测试；
- **配置变化（P6）**：修改 `pcre2` 单包 flags（`CONFIG_PCRE2_JIT_ENABLED` 或 `NATIVE_EXTRA_CFLAGS`），准确触发 `pcre2` 重编且无关包 0 重编；
- **产物交付闭环（P7）**：编译、空 `DESTDIR` 安装、拆包、签名、原子索引及下游离线 `apk` 安装执行 `grep -P`/`sed` 全通过。

**M3.0 不做事项**：不提前解决其余全部 M3 包依赖，不在 M3.0 测试 CMake/Meson/Perl/Python 或清理 M1，不做无休止的安全攻防审查；通过后也不冻结构建系统，后续发现实际问题正常修改即可。

<a id="m3-build-tools"></a>

## M3（M3.1–M3.3）　原生编译完整构建环境、退场 M1 并交付可演化基础根 `seed-root-m3`（方案 A）

M3.0 生产线验证通过后，M3.1–M3.3 直接在已验证的 `make -f native.mk -j16` 生产线上批量铺开剩余包配方，使用 M2 最终 `stage3` 自举 GCC 原生构建通盘支撑 M4–M8 所需的完整 Shell 环境、GNU 工具、基础库、解释器、代码生成器、Autotools 宏生态、现代构建系统与 Python PEP 517 打包链（全部经 OpenWrt `NATIVE_BUILD=1`、APK 拆包、ELF/ucode 检查和宿主签名交付至 `m3-tools-repo`）。本阶段将最小宿主打包工具、M2 同源密钥与基线配置剥离至独立的 `build_dir/native-host/`，**物理删除 `build_dir/native-seed/` 完成 M1 彻底退场**，并按**方案 A** 从空目录离线装入 **`m2-toolchain-repo` + `m3-tools-repo` 的纯构建工具运行包（严格排除非 libc 库 `-dev` 头）**，交付 **磁盘可维护升级（不冻结）、包编译进沙箱时只读挂载的基础构建根 `seed-root-m3`**。完整波次拓扑、合并/拆分清单、必开 flags、M3.0–M3.3 步骤与 P1–P7 / G1–G7 验收细则见 [native-userspace-m3-plan.md](native-userspace-m3-plan.md)。

### 架构分工与 M3+ 新版本包粒度策略

1. **纯原生新版本，卸下交叉编译历史包袱**：M3 起用户态不再维护与旧交叉编译路径的兼容（不再保留 `Build/InstallDev`、全局 `STAGING_DIR`、`*/host` 双编、`hostperl-wrapper`、大杂烩 `native-libs-dev` 与预编译 `cmake-bin`）；纯路由与桌面 `.config` 随实际合并/拆分包名同步更新。
2. **包合并与拆分**：合并过度碎裂的小包（`coreutils` 103→1、`perl` 111→1+`perl-dev`、`python3` 44→`libpython3`+`python3`（保留 `.py`+`.pyc`）+`python3-dev`、`findutils` `find`+`xargs` 合并、统一 `libtool 2.5.4`、升级 `automake 1.18.1`、源码自举 `cmake 4.4.3`）；全部基础库严格按 runtime（仅带 SOVERSION `.so.<N>*`）/ `<lib>-dev`（仅留 repo）/ CLI 三分；纯 glibc 下淘汰 `libxcrypt` 静态包、`libiconv-full`，`gettext` 直连 glibc（`--without-included-gettext`，不再产 `libintl-full`）。
3. **两阶段 Shell 与 Wave 1b 完成后即刻退场 M1**：Wave 1 使用宿主 `apk --initdb` 从空目录按白名单拼装一次性 `m3-wave1-bootstrap-root`（工具链 100% 来自 `m2-toolchain-repo`，严禁直接叠在 `seed-root-m1` 上，并显式清理 M1 遗留未版本化 `.so`）；Wave 1b 编完立即装配零-M1 `m3-wave1-root`，随即执行 `make native-retire-m1`（先隔离隐藏 M1 → 仅用 `native-host` + `m3-wave1-root` 跑通校验与完整签包 → 再物理删除 `build_dir/native-seed/` 与 `m3-wave1-bootstrap-root`），使整个 Wave 2 全程在 M1 物理不存在的环境中自托管运行；沙箱统一以 `bwrap --unshare-user --uid 1000 --gid 1000 --unshare-net` 运行为确定性 `builder` 身份，内置静态 `/etc/{passwd,group,shells,hosts}`、`/bin/sh -> /usr/bin/bash`、GNU alternatives、M2 `glibc-locale-utf8`（`C.UTF-8`）与 `terminfo`。

### 包范围与依赖顺序（通盘对齐 M4–M8）

| 波次与顺序 | 包与必要闭包（详见 [M3 细化方案](native-userspace-m3-plan.md)） | 纳入理由 |
| --- | --- | --- |
| Wave 1a：基础库与基础系统库（零交叉过渡） | `pcre2`（一次开启 8/16/32 位 + JIT）、`libcrypt-compat`、`ncurses`（widec + 原生 `tic` + `terminfo`）→ `readline`、`attr` → `acl`、`libcap`、`gmp`（`--enable-fat --enable-cxx` 通用 x86-64 基线）→ `mpfr` → `libmpc`（复用既有 `feeds/packages/libs/libmpc`，仅作系统基础库，绝不重链冻结 M2 GCC）、`libffi`、`expat`（开启 DTD + XML Namespace）、`bzip2`、`xz`（多线程 + 符号版本）、`liblz4`/`lz4`、`libmd` → `libbsd`、`libunistring`、`sqlite3`、`gdbm`、`elfutils`（`libelf`/`libdw`+`eu-*` 全压缩支持，关闭 `debuginfod`）、`util-linux`（`libuuid`/`libblkid`/`libmount`/`libsmartcols`/`libfdisk` 与 `getopt`/`flock`/`hexdump`/`mount`/`blkid` 等基础工具，PAM/systemd 集成允许 M4 按需开启）；全部严格拆出仅留 repo 的 `<lib>-dev`。 | 对标 LFS 第 8 章建立完整基础库底座并消除旧交叉参数缺陷；一次满足 `grep`/`coreutils`/`bash`/`gawk`/`perl`/完整 `python3`/`cmake`/`gettext` 及 M4–M7 长期消费。 |
| Wave 1b：GNU 基础工具与 Shell（编完立即退场 M1） | `m4`、`sed`、`grep`（`--enable-perl-regexp`）、`diffutils`、`patch`、合并单包 `findutils`、合并单包 `coreutils`（永久 `--without-openssl` 使用内置哈希，不等 OpenSSL）、`bash`、`gawk`（`--with-mpfr`）、`bc`、`less`、`tar`（gz/bz2/xz/zstd + ACL/xattr）、`gzip`、`zstd` CLI、`which`、`file`（含完整 `magic.mgc`）。完成后立即装配 0-M1 `m3-wave1-root`，经 `make native-retire-m1` 隔离实证全绿后物理删除 `build_dir/native-seed/` 与 `m3-wave1-bootstrap-root`。 | 建立完整原生 Shell 与 GNU 文本/文件/补丁/归档/基础开发工具环境并立即退场 M1，确保 Wave 2 全程无 M1。 |
| Wave 2a：解释器、OpenSSL、解析器与汇编器（零-M1） | 合并单包多线程 `perl`（`-Dusethreads -Duseshrplib`，含 `GDBM_File` + `perl-dev`）→ `openssl 3.5.9`（`libopenssl3`/`openssl-util`/`libopenssl-dev`）；并行 `bison`、`gperf`（补齐安装）、`nasm`（纯 C 无依赖）。 | 解锁完整无阉割 `python3` 与启用 OpenSSL 的 `cmake`，支撑 Autotools、Mesa/libxkbcommon/KF6/GI 及 M6/M7 编解码器。 |
| Wave 2b：两条构建链（并行，零-M1） | 传统链：`autoconf`、`autoconf-archive`、`missing-macros`、`automake 1.18.1`、统一 `libtool 2.5.4`（+ `libltdl`/`libltdl-dev`）、`flex`（+ `flex-dev`）。现代链：完整标准库合并单包 `python3`（+ `python3-dev` 留 repo，一次编齐 `_ssl`/`_hashlib`/`_sqlite3`/`_dbm`/`_gdbm`/`_uuid`/内置 `libmpdec` `_decimal`，去 PGO/BlueZ）→ `ninja 1.13.2` → `cmake 4.4.3`（源码自举，启用 `-DCMAKE_USE_OPENSSL=ON`）。 | 补齐 M4–M7 20+ 个 `autoreconf` 配方必需的 `AX_*`/桩宏，交付完整原生 CMake/Ninja/Python3。 |
| Wave 2c：XML 与翻译链（零-M1） | CMake 原生构建 `libxml2`（+ `libxml2-dev` + `libxml2-utils`/`xmllint`）→ 直连 glibc 的 `gettext-tools`（`--without-included-gettext`，完整打包 `msgfmt`/`gmsgfmt`/`msgmerge`/`xgettext`/`autopoint`/ITS 规则/`archive.dir.tar.xz`/`aclocal/*.m4`）。 | 满足 KF6 KI18n、Flatpak、GTK/GNOME 的 XML/ITS 与 Autotools 国际化需求，彻底消除 `libintl-full` 双头冲突。 |
| Wave 2d：Python PEP 517 闭环、模板链与 Meson（零-M1） | `flit-core` → `installer` → `packaging` ∥ `pyproject-hooks` → `build` → `wheel`（破环去 `setuptools` 依赖）∥ `setuptools` → `meson 1.11.2` ∥ `python3-markupsafe` → `python3-jinja2`。 | 支撑 M4–M7 全部 Meson、PEP 517 离线构建与 `systemd` 模板生成。 |

### 工具就绪、OpenWrt Make 自动调度与精准增量重编

- **直接复用 OpenWrt Make 依赖图（绝不另起 Python 调度器）**：经 `native.mk` + 隔离 `TMP_DIR` 下的 `include/scan.mk`、`scripts/package-metadata.pl`（`tmp/.packagedeps`）与 `package/Makefile` + `make -j16`（经单文件 FIFO jobserver 透传进沙箱统一控并发）驱动全部依赖调度与并发；本波新增工具（`NATIVE_TOOL_DEPENDS`）与 `-dev` 共用包级私有叠装入口，但行为等价的工具维护性升级仅走 order-only `|`、不将底座摘要或通用工具版本写入下游 stamp → 升级 `coreutils` 或向底座补充无关工具对已有产物 **0 级联重编**（影响生成代码或 ABI 的工具更新则允许按需触发受影响消费者重编）。
- **独立状态目录、完整 `-dev` 闭包与单包 flags 精准重编**：包级叠层与 `flags.stamp` 置于独立于 `PKG_BUILD_DIR` 的 `$(NATIVE_PKG_STATE_DIR)`（彻底避开 `STAMP_PREPARED` `rm -rf` 竞态）；运行时 ABI 变更 100% 复用 OpenWrt 既有 `$(PKG_INFO_DIR)/<dep>.{version,sonames,private}`；编译期 `-dev` 输入通过内容寻址 `$(PKG_INFO_DIR)/<pkg>.dev-hash` 及叠装后自动写出的 `dev-closure.d` 追踪完整传递闭包（含 `libattr-dev` 等传递头变更），由宿主 `apk` 在 `.repo-index.flock`（`LOCK_SH`）下自动求解叠装；单包 flags 经内容寻址 `flags.stamp` 触发该包重编而不波及无关包。
- **不冻结演化机制**：通过 `make native-m3-refresh` 支持对已有工具原地升级或热补充新依赖并原子切换新代际 `seed-root-m3`。

### 验收与交付（集中于 G1–G7）

M3 验收在 **执行 `make native-retire-m1` 物理删除 `build_dir/native-seed`、仅挂载 `seed-root-m3`** 的条件下集中验证以下 7 项核心门禁（量化细则见 [M3.3 执行任务书（G1–G7）](native-userspace-m3/m3.3-retire-m1-and-gates.md#gates-g1-g7)）：

| 编号 | 验收焦点 | 核心通过条件 |
| :---: | --- | --- |
| **G1** | **M1 可以彻底退场** | M3.1 Wave 1b 结束已按“先隔离隐藏 M1 → 仅用 `native-host` 跑通校验与签包 → 物理删除 `build_dir/native-seed` 与过渡根”完成退场，Wave 2 全程无 M1；M3.3 复验物理不存在、`native-host/m2/m3 --verify`、`apk verify`、userns uid 0 下 `apk audit --system`（0 行）/`--full`（仅静态白名单条目）及现场单包完整签包闭环全通过，0 个 M1 包。 |
| **G2** | **完整原生 Shell 和 GNU 工具环境** | `--ro-bind seed-root-m3 /`（`builder 1000:1000`）写 `/` 返回 `EROFS`、断网、无私钥；`/bin/sh -> /usr/bin/bash`、`C.UTF-8`、`terminfo`、全部 GNU alternatives、`grep -P`、`gawk -M`、`patch`、`bc`、`less`、`getopt`/`flock`/`hexdump`、`eu-readelf`、`tar` 五种压缩、`which`、`file`、`nasm` 与未补丁 Ninja `od`/`sed` 全部实测通过，0 BusyBox 依赖。 |
| **G3** | **主流构建体系能够实际工作** | 原生 Autotools（含 `autoconf-archive` + `missing-macros` + `pkg.m4`）、多线程 Perl（含 `GDBM_File`）、Bison/Flex/Gperf、gettext XML/ITS（直连 glibc）、CMake 4.4.3（启用 OpenSSL）/ Meson 1.11.2 / Ninja 1.13.2、完整标准库 Python3（含 `_ssl`/`_hashlib`/`_sqlite3`/`_dbm`/`_gdbm`/`_uuid`/`_decimal`）、MarkupSafe/Jinja2 与 PEP 517（Flit-Core + Setuptools 双后端及缺失后端负例）全部实测通过。 |
| **G4** | **APK 依赖管理和自动构建调度正常** | 全根文件检查 + 同源码成对正反测试（裸根必报缺头文件、叠装声明 `-dev` 成功）；以 `m3-wave1-root` 为沙箱只读挂载基线单目标冷跑 `make -f native.mk -j16 package/libs/libxml2/compile` 验证跨波次工具与 `-dev` 自动调度叠装、FIFO jobserver、并发索引无竞态、失败零污染与重试、`--no-install`、同版本确切重装与第二空 `DESTDIR` 重装全通过。 |
| **G5** | **增量构建不会产生全仓重编风暴** | 行为等价升级签名 `coreutils` 后 `ninja`/`cmake` **0 阶段重跑、APK 摘要零变化**（新构建目录实证调用新 `od`；影响生成代码/ABI 的工具允许按需触发受影响消费者重编）；修改直接或传递 `-dev` 头文件仅精确触发对应消费者重编，`m4` 0 重编；无内容变更重打包均 0 重编。 |
| **G6** | **产物无非预期宿主依赖** | 用 `readelf`/`apk`/`grep` 等现有标准命令直接验收（不开发庞大的专用审计脚本、不以 `.comment` 段作为硬门禁）：继承的 M2 APK 按已放行 `m2-manifest.json` 核对；M3 新产物 ELF `DT_NEEDED` 全由 M2/M3 仓满足、0 非法 RPATH、`PT_INTERP` 与通用 x86-64 合规；`.pc`/`.cmake`/Python/Perl/脚本 0 非预期宿主路径泄漏。 |
| **G7** | **基础环境可以持续升级和补充依赖** | `make native-m3-refresh` 实测既有工具原地升级与新依赖/新 flag 增量热补充，原子切换新 `generation_id`、`--verify` 通过、回滚有单测覆盖且下游不引发全仓重编。 |

**放行 M4。** 交付独立的 `build_dir/native-host/`、经 M3.0 验证的 `native.mk` Make×APK 生产线、可演化基础根 `seed-root-m3`、`m3-tools-repo` 签名仓、增量刷新入口、旧→新包名映射表与 P1–P7 / G1–G7 完整验收记录，正式放行进入 **M4**。

<a id="m4-router"></a>

## M4（M4.0–M4.4）　原生 OpenWrt-systemd 纯路由系统与总验收

M4 以 [configs/x86-64-systemd-router.config](../../../configs/x86-64-systemd-router.config) 为功能基线，交付依赖闭合的签名原生用户态包、同批签名索引和可在 QEMU/KVM OVMF UEFI 中冷启动的纯路由镜像。Systemd cgroup BPF 列入[后续独立任务](native-userspace-build-redo-plan.md#post-m4-bpf)，顶层默认入口与最终 6 组件收敛由 M5 承接，LAN Feed 正式发布与离线安装 ISO 留待 M10。共享契约和验收范围见 [M4 总纲](native-userspace-m4-plan.md)及其分册。

- **通用 x64 Linux 策略（摆脱交叉与嵌入式闪存束缚）**：统一采用 M3 `libopenssl3`（`apk-openssl`、`libustream-openssl`、OpenSSL 版 `curl`，纯路由**零 `mbedtls`**）；合并碎包（`shadow` 18→1 改连 M3 `libcrypt-compat` 淘汰 `libxcrypt`、`glib2` 5→1+`glib2-dev` 消除 `glib2/host`，复用 M3 `coreutils`/`python3`）；引入通用 Linux `iproute2`（`ip-full` + `ss`）；退场 x86_64/APK+systemd 不再需要的闪存/opkg 遗产（`mtd`/`fwtool`/`usign`/`openwrt-keyring`/`urngd`/`urandom-seed`）与全部用户态 `*/host` 双编（含改造 `feeds/luci/luci.mk`）；保留正式 PAM 版 `busybox` 作 OpenWrt 脚本/登录/`udhcpc`/`sysntpd`/`cron`/failsafe 兼容层。
- **完整保留 `procd + systemd` 交互**：原样保留 preinit → 可写 `/overlay` → systemd PID 1 交接、`failsafe=true` 恢复、`procd --systemd=units` 瞬态 unit 托管、`systemd-udevd` + `openwrt-udev-forward` 热插拔转发、`openwrt-services` / `openwrt-network-wait-online`、`openwrt-service-bridge`（`systemctl openwrt@NAME`）、统一 journald + `logd` (`journal-reader-v1`) 及 `kernelctl` 并行内核管理。
- **隔离双轨与排除边界**：M2/M3 的 `seed-root-m3` 在单包编译沙箱内全程只读挂载消费；M4 全部产物隔离在 `build_dir/native-m4/`（不改动根 `.config`）；BlueZ/Bluetooth 与图形栈明确排除在 M4 之外。
- **M4.0 起按 OpenWrt Kconfig 配置构建和装镜像。** 复用隔离的 `defconfig`、`menuconfig` 和 `CONFIG_PACKAGE_*=y/m/n`。Make 依赖随选中的包和变体生效，配方声明的编译期包自动入仓并进入沙箱，跨轨道依赖由已验签的内核和引导包满足。M4.0–M4.3 叠加版本化片段，构建与装镜像共用同一份有效配置。M4.4 固化 M4.3 已验收的配置和选包，从已签名的产物装配最终候选。详见 [M4 配置契约](native-userspace-m4-plan.md#m4-kconfig)。

### 分阶段交付与 VM 验收

1. **[M4.0 首张可冷启动 QEMU UEFI 镜像（首要目标）](native-userspace-m4/m4.0-bootable-vm-image.md)**：首次贯通 **轨道 1（OpenWrt 工具链一次编齐 Linux 7.3 纯路由内核 + 全部 65 个 `kmod-*` + `kernel-bundle` + `grub2`/`grub2-efi` 引导资产，M4.1–M4.4 0 重编内核）** × **轨道 2（`seed-root-m3` 原生构建 31 个最小启动闭环用户态配方，复用 M2/M3 `libc`/`openssl`/`python3`/`coreutils`/`util-linux`）** × **汇合层（`scripts/native-image.py` 合并 4 仓、严格验签装根、`merge-usr.py`、`mksquashfs4` + `gen_image_generic.sh` 生成 `openwrt-m4.0-boot-combined-efi.img.gz`）**。在 QEMU/KVM UEFI 中通过 **V0-1–V0-7** 验证冷启动、持久 `/overlay`、`systemd` PID 1、`procd --systemd=units`、`openwrt-service-bridge`、`systemd-udevd` 热插拔、`kernelctl check`、原生 `apk-openssl`、正常重启与 `failsafe=true`。
2. **[M4.1 通用 x64 认证授权、远程管理与 HTTPS 客户端](native-userspace-m4/m4.1-auth-apk-kernelctl.md)**。先[重编启用 bcrypt 的 `libcrypt-compat` 并刷新 M3 种子](native-userspace-m4/m4.1-auth-apk-kernelctl.md#m41-bcrypt)，再增量构建 9 个原生配方（合并版 `glib2` + `glib2-dev`、`libduktape`、`polkit`、合并版 `shadow`、`sudo`、PAM 版 OpenSSH、`ca-bundle`、`libnghttp2`、OpenSSL 版 `curl`）。复用 M4.0 内核产物装镜像，在 VM 中通过 **V1-1–V1-6** 验证 bcrypt 密码、`ttylogin` PAM/logind、LAN SSH + user D-Bus、`sudo`、`polkit` 拒绝与放行、目标端 `apk-openssl` 离线签名包实装与未受信负例，以及开启证书校验的 HTTPS 请求。
3. **[M4.2 核心路由数据面](native-userspace-m4/m4.2-router-datapath.md)**。增量构建 16 个镜像配方（包括 `iproute2` 所需的 `libbpf`）和 1 个仅留仓的测试配方 `rp-pppoe`，继续复用 M4.0 内核。在多机隔离 VM 中通过 **V2-1–V2-5**，覆盖 LAN DHCP/DNS/NAT、WAN 阻断、Full Cone NAT、PPPoE 拨号和重拨、IPv6、服务桥接及网络诊断。 [依赖与修复顺序](native-userspace-m4/m4.2-router-datapath.md#m42-dependencies)
4. **[M4.3 Web 管理与 RPC 层](native-userspace-m4/m4.3-luci-web-rpc.md)**：改造 `feeds/luci/luci.mk` 彻底消除 `luci-base/host`/`csstidy/host`/`ucode/host`/`lua/host` 双编，增量构建 10 个编译配方（`iwinfo`、`rpcd*`、`uhttpd*`、`cgi-io`、`lucihttp`、`ucode-mod-html`、`rpcd-mod-{luci,rrdns}`、`csstidy`、`luci-base` + `luci-build-tools`）与 14 个纯数据纯路由 LuCI 模块/应用/协议/中文翻译（保留 Full Cone NAT UI 与 APK 包管理页），通过 **V3-1–V3-4**（含 `scripts/test-image-network.py` 全项与零 `*/host` 审计）。
5. **[M4.4 纯路由配置定型与总验收](native-userspace-m4/m4.4-router-profile-and-gates.md)**。沿用 M4.3 已验收的包与配置，固化 `configs/x86-64-native-router.config` 和双闭包账本 `m4-manifest.json`。从交接签名产物装配 `openwrt-m4-router-combined-efi.img.gz`，用同一张最终镜像完成 **R1–R7** 并归档。

### 强制放行条件（M4.4 单批最终纯路由镜像全项实测，R1–R7）

在全新的独立 QEMU/KVM VM 中，从本批 `openwrt-m4-router-combined-efi.img.gz` 创建一次性磁盘，使用新的 UEFI 变量文件，从虚拟盘实际冷启动。保存镜像 SHA-256、虚拟机参数、串口和 journal；测试使用隔离的 LAN/WAN 和 test-only 账号。每行都要有同一候选的实测证据（详细验收步骤见 [M4.4 分册](native-userspace-m4/m4.4-router-profile-and-gates.md#m44-gates)）。既有 VM 脚本可直接复用其适用用例。[现有镜像网络用例](../../../scripts/test-image-network.py) · [冷启动与 PPPoE 用例](../../../scripts/tests/test-systemd-router-pppoe-vm.py) · [服务桥接用例](../../../scripts/tests/systemd-service-bridge-guest.py)

| 编号 | 项目 | 放行证据 |
| :---: | --- | --- |
| **R1** | 安装集与产物来源 | 宿主只信任 `native-host` 公钥，对本批索引及 APK 验签并离线安装。核对定型原生 profile、实际选中的提供者和版本，APK 实装集合及理由逐项对齐。来宾核对 `/proc/1/exe`、`systemctl`、udevd、PAM 模块、`shadow` 工具、Polkit、dbus-daemon、实际加载的 `glib2` 库、procd、服务桥、ubusd、UCI、ucode 与模块、netifd、fw4、nft、`/usr/bin/apk`（`apk-openssl`）、BusyBox/login、`sshd`、`uhttpd`、`rpcd`、`kernelctl`、`python3` 的包归属、实际文件摘要和链接目标；对应到已验签 APK 内容、生产者与编译证据，并核对运行内核和已加载 kmod 的代际。构建图、日志、候选仓和镜像清单均排除 BlueZ/Bluetooth、图形栈与 `mbedtls`。来宾运行 `kernelctl check`，用该批 Python 实际创建 IPv4/IPv6 socket 并确认无 Bluetooth 依赖。 |
| **R2** | 冷启动、设备与服务 | 串口和 journal 记录正常 preinit、可写持久 overlay 与 systemd PID 1，抵达 `multi-user.target`，关键服务就绪，无未解释的失败 unit 或启动循环。查询 udev 对实际虚拟网卡与块设备的记录及 OpenWrt 设备可见性。对真实路由服务执行 `systemctl` 管理动作，核对状态、进程和 journal，再通过 `ubus call service list` 观察 procd 兼容层登记及对应 systemd 瞬态实例。 |
| **R3** | 用户、认证与授权 | 用本批合并版 `shadow` 命令创建普通用户并设置密码，核对账号、bcrypt 哈希与组。一次性 guest 开启现有 `ttylogin` 路径，以错误密码验证拒绝、正确密码验证登录，检查 PAM session 与 logind 记录。再用 PAM 版 OpenSSH 从 LAN 实际登录并核对 session、`user@UID.service` 与 `sudo`。验证 Polkit 对普通用户的无交互受限请求拒绝，以及受权身份/`systemd-access` 授权后对同一动作获准，记录实际返回值。 |
| **R4** | 两条 IPC 与配置 | 通过系统 D-Bus 对 logind 或 Polkit 做真实方法调用，并在普通用户会话中验证 user bus。通过 ubus 查询 board、service 和 network；用 UCI 写入、提交并读回测试配置，借现有 ucode 模块读取同一配置及调用 ubus。 |
| **R5** | 网络、防火墙、PPPoE、IPv6 与 LuCI | 独立 LAN 端取得 DHCP 租约、经路由器解析 DNS 并通过 WAN 访问受控端点。核对 netifd 状态和内核路由；以真实流量验证 LAN→WAN 转发/NAT、Full Cone NAT 与 WAN→LAN 非请求流量被拒绝，保存 fw4 规则及对应 nftables 链的计数或跟踪。用隔离 PPPoE AC 和 IPv6 对端验证非特权 `pppd` 拨号/重拨与 IPv6 连通及防火墙路径，并通过 LAN 确认 LuCI（含防火墙/APK/中文）可用。 |
| **R6** | 目标端 APK | 在 VM 中以 `apk info --who-owns /usr/bin/apk` 和摘要确认本批原生 `apk-openssl`。只指定本批候选仓及其公钥，从仓内离线安装一个初始镜像里未装的签名包（如 `dbus-utils`），核对退出码、版本和文件归属。从尚未安装探针包的一次性副本执行负例，只提供未受信签名的包或索引，确认目标 APK 拒绝且安装集合未变。 |
| **R7** | 正常重启与 failsafe | 经系统正常 `reboot` 路径重启，记录新的 boot ID、systemd PID 1、相同内核代际、关键服务恢复、UCI 与测试包状态持久和 LAN/WAN 重新连通。保留原生 failsafe，复用已有冷启动/恢复用例验证 `failsafe=true` 可到达、可挂载 `/overlay` 及返回正常启动。 |

**放行 M5。** 交付可追溯的纯路由镜像、签名 APK/索引、定型原生纯路由配置、两个依赖闭包（`m4-manifest.json`）和独立 VM 记录。先取得上述静态、产物和冷启动证据，结束实验阶段并进入 **M5（最终构建架构收敛、全量内核与原生开发工具链）**。

<a id="m5-convergence"></a>

## M5（M5.0–M5.3）　最终 6 组件架构收敛、全量内核与原生开发工具链入 rootfs

M4.4 验收通过后，本项目正式告别实验阶段、转向大规模移植。自 M5 起，**M3/M4/M5 仅作为开发里程碑概念，不再是构建系统运行时需要感知的阶段概念**；不再按里程碑重复生成独立 rootfs 或阶段仓库，而是收敛为面向日常开发与大规模移植的最终 6 组件形态，并直接恢复标准 OpenWrt 的 `.config` + `make -j16` 体验。完整共享契约与分册验收细则见 [M5 总纲](native-userspace-m5-plan.md)。

### 最终 6 组件形态与架构收敛

- **`native-host`（`build_dir/native-host/`）**：宿主侧调度、密钥、验签打包与镜像组装工具（统一收口原 `native-host` 工具与 `mksquashfs4`/`ptgen`/`mkfs.fat`/`mcopy`/`mmd`/`pigz`/`grub-bios-setup` 等镜像宿主工具）。
- **`native-m2`（`build_dir/native-m2/`）**：冻结的原生自举工具链，磁盘只读使用；其 32 个已签名 APK 导入统一 `packages` 仓，常规构建默认满足、不自动重编。
- **`native-root`（`build_dir/native-root/`）**：由 `seed-root-m3` 演进而来的统一原生构建环境，通过 APK 管理基础构建工具并由 M4/M5 及后续全部包共用。**统一 `native-root` 绝不放弃沙箱隔离**：`native-root` 仍严格遵循方案 A（零非 libc `*-dev` 头文件），单包编译始终通过 `bwrap` + 内核 OverlayFS 只读挂载 `native-root`，并仅按配方声明的 `NATIVE_DEV_DEPENDS`/`NATIVE_TOOL_DEPENDS` 叠装私有临时层，杜绝未声明依赖被公共环境掩盖。
- **`kernel-tree`（`build_dir/kernel-tree/`）**：独立的内核、全量 kmod、固件、裸机 GRUB（`pc`/`efi`）与 `kernel-dev-headers` 构建路径。对齐 `/srv/openwrt-validation/openwrt/.config` 及内核配置/模块定义（同步 `other.mk` 与 `mac80211` 补丁差异），默认启用全量 **277 个 kmod**（含 `button-hotplug` 与 `mac80211` 外部模块）与全量固件，复用现有 `package/kernel-bundle`（`linux-image-<release>` + `linux-headers-<release>` + `linux-image-openwrt`）机制，使纯路由、开发与后续桌面配置默认共享同一内核代际。
- **`packages`（`bin/systemd/packages/x86_64/`）**：唯一的统一签名 APK 仓库（单一 `packages.adb`），汇聚 `native-m2`、`kernel-tree` 及全部原生用户态与 `*-dev` APK。
- **`images`（`bin/systemd/targets/x86/64-glibc/`）**：按不同 `.config` 从统一 `packages` 仓离线验签求解装根、组装最终镜像与 manifest。
- **直接切换顶层 `Makefile` 并退役 `native.mk`**：用户按原版 OpenWrt 方式使用根目录 `.config`（`make defconfig` / `make menuconfig`）与 `make -j16`（或 `make package/<path>/compile`），不再维护 `native.mk` 与 `NATIVE_STAGE`/`NATIVE_ROOT_STAGE`/`NATIVE_WAVE*_RECIPES`/`NATIVE_M4_OVERRIDE_BUILDDIRS`。

### 分阶段交付与总验收

1. **[M5.0 最终 6 组件收敛与顶层 `make -j16` 接管](native-userspace-m5/m5.0-architecture-convergence.md)**：完成 6 组件目录归一、统一签名 `packages` 仓、镜像宿主工具收口至 `native-host`、切换根目录 `Makefile` / `include/toplevel.mk` 并**直接退役删除 `native.mk`**；以 M4.4 路由配置回归验证增量构建与单包沙箱隔离零退化（**V5.0-1–V5.0-6**）。
2. **[M5.1 对齐 `/srv/openwrt-validation/openwrt` 全量内核、277 kmod 与 `kernel-dev-headers`](native-userspace-m5/m5.1-full-kernel-and-kmods.md)**：同步内核模块/补丁差异，去硬编码改造 `scripts/native-kernel-track.py` 使其按根 `.config` 动态驱动全量 277 kmod、全量固件、裸机 GRUB 与 `kernel-dev-headers`，复用 `package/kernel-bundle` 输出并入统一 `packages` 仓，校验 `kernel-dev-headers` 工具链兼容与内核复用（**V5.1-1–V5.1-5**）。
3. **[M5.2 Seed 全量开发工具、编译工具链、`*-dev` 与原生 `zsh` Kconfig 化入 rootfs](native-userspace-m5/m5.2-devtools-kconfig-and-rootfs.md)**：将 `seed-root-m3` 全部 121 个 M2/M3 工具/工具链包、仓内基础库 `*-dev`、`kernel-dev-headers` 与新迁移的原生 `zsh` 全部接入 Kconfig / `menuconfig` / `defconfig`；改造 `native-build-deps` 与 `native-libs-dev` 为纯原生 APK 元包；全面清理 GNU 工具/`binutils`/`util-linux`/`bash` 与 `busybox` 的 `ALTERNATIVES` 冲突，明确**构建沙箱 `/bin/sh -> /usr/bin/bash`、目标系统默认 `/bin/sh` 保持 BusyBox `ash` 兼顾 OpenWrt 兼容、用户登录 shell 为 `zsh`**；固化纯路由与含完整开发工具链两套默认启用全量 277 kmod 的配置（**V5.2-1–V5.2-5**）。
4. **[M5.3 顶层 `make -j16` 端到端验收与目标机本地自编译 VM 实测](native-userspace-m5/m5.3-end-to-end-and-gates.md)**：经标准 `make defconfig && make -j16` 产出镜像并验证两套配置共享同一内核代际与统一 `packages` 仓；在全新独立 QEMU/KVM OVMF VM 中完成 **C1–C7** 全项实测（涵盖目标机 `gcc`/`g++`、`cmake`+`ninja`、`meson`、`autotools`、`pkgconf`+基础库 `*-dev`、Python PEP 517、`kernel-dev-headers` 编外部模块、`ash` `/bin/sh` + `zsh` 登录、277 kmod 与 `kernelctl`、路由/LuCI/APK 零退化及构建沙箱隔离负例）后放行 **M6**。

<a id="m6-llvm-graphics-rust-bpf"></a>
<a id="post-m4-bpf"></a>

## M6（M6.0–M6.5）　桌面蓝本基线、LLVM/Clang、显卡驱动、Rust/Cargo 与 Systemd BPF

G6-1–G6-8 已通过。M7 以 M6.5 的桌面镜像、有效配置、同代 Track 1 内核和统一签名仓为基线。 [M6 放行记录](native-userspace-build-validation.md#m65-release)

自 M6 起，以 [x86-64-systemd-desktop.config](../../../configs/x86-64-systemd-desktop.config) 与 `/srv/openwrt-validation/openwrt/.config` 为蓝本建立 `configs/x86-64-native-desktop.config`，使用 8192 MiB 根分区，选入 277 个 kmod 与 19 个固件。分批打通 LLVM/Clang/LLD、图形驱动、Rust/Cargo 和 Systemd cgroup BPF，将 LLVM 与 Rust 工具链装入目标 rootfs。Track 1 按现有规则复用或重建，核对本批内核、模块、开发头与镜像的代际。共享配置、依赖审查和整机验收见 [M6 实施总纲](native-userspace-m6-plan.md)，各阶段配方和验收入口见 [M6 执行路由表](native-userspace-m6-plan.md#m6-routing)。

### 实施步骤

1. **M6.0 桌面基线与原生适配**。先建立关闭 Systemd BPF 的可启动桌面初版，使用本批配置与 Track 1 账本。让发布、恢复和 overlay 一致追踪头、协议和宏包的 `.dev-hash`，补齐 Rust 原生沙箱和离线 vendor 接口。为修改的 feed 建立 `openwrt_native_build` 分支。
2. **M6.1 SPIR-V、Glslang 与 LLVM/Clang/LLD 23.1.6**。先交付 SPIR-V 头与工具，再构建 Glslang 和带 Translator 23.1.3 的 LLVM，交付 `llvm-toolchain`。核对 SPIRV-Tools 的 CMake/pkg-config 库闭包，以及 Clang 对 M2 GCC 开发文件的依赖。
3. **M6.2 图形驱动**。原生迁移 PCI/DRM、Wayland、最小 X11/XCB、GLVND、Vulkan、VA-API 与 Intel 工具。Mesa 直接使用本批 LLVM、显式的 Python 工具及离线 `venus-protocol 1.1.3`，交付桌面驱动、开发包和非 LLVM 对照变体。各替代驱动依配置验证安装归属。
4. **M6.3 Rust 1.99.1 与 Cargo**。依据源码的 stage0 清单锁定引导输入，准备离线归档，验证同批 stage2 与动态标准库的 sysroot、SONAME 和运行依赖。迁移 bindgen、cbindgen、cargo-c、Corrosion；以 `virtiofsd` 与 `shadowsocks-rust` 验证实际消费者。
5. **M6.4 原生 bpftool 与 Systemd cgroup BPF**。先编 bpftool，再声明本批 Clang BPF 后端、bpftool 与 `libbpf-dev` 为原生构建依赖。核对旧宿主工具调度边的关闭及 Track 1 的独立配置。同批出包并验证五个桌面 systemd 可选组件。

### 验收与交付（G6-1–G6-8）

- 核对 Kconfig 可见性、依赖约束和正反切换，验证 `native-root` 保持方案 A、Track 1 产物与镜像同代。用 `NATIVE_IMAGE_OUTPUT` 生成独立命名的桌面镜像。
- 在全新 QEMU/KVM OVMF UEFI VM 冷启动桌面镜像，实测目标机 LLVM、Rust 离线编译、DRM 与软件渲染、cgroup BPF 流量策略及 M4/M5 既有功能。核查 Intel/VirtIO 加速相关 APK 的归属和运行库，按硬件与宿主后端的实际覆盖记录加速测试。
- **产出**为固化桌面基线配置 `configs/x86-64-native-desktop.config`、进入统一 `packages` 仓的 LLVM/图形驱动/Rust/Systemd BPF 签名 APK 与开发包、多仓精确提交快照及 [native-userspace-build-validation.md](native-userspace-build-validation.md) M6 实测记录，放行进入 [M7（虚拟化、容器与应用运行环境）](native-userspace-m7-plan.md)。

<a id="m7-virtualization"></a>

## M7　桌面虚拟化、rootless Podman、Flatpak 与 AppImage

以 M6.5 放行的原生桌面配置和签名产物为起点，按原桌面配置恢复 rootless Podman、QEMU/KVM、libvirt/virsh、virt-manager、UEFI/vTPM 2.0、SPICE VirtIO-GPU 3D、Flatpak 和 AppImage。复用 M6 的 Mesa/GLVND、systemd cgroup BPF、Track 1 和 `virtiofsd`，只迁移这些功能实际消费的共享包与构建工具。

使用最小 Wayland/Xwayland 会话完成普通用户、真实虚拟机控制台、VirGL 加速、Flatpak GTK portal 与 AppImage FUSE 验收。M7 交付同批签名仓、桌面配置、镜像和 G7-1–G7-7 运行证据。Plasma 在 M8 接续，GNOME 与双桌面切换归 M9。[M7 实施计划与放行门槛](native-userspace-m7-plan.md)

<a id="m8-qt6-plasma"></a>

## M8　Qt 6、Qt 6 开发环境与 KDE Plasma

从 M7 放行配置接续，将 Qt 6.11.3、目标机 `qt6-dev` 环境、KF6 6.32.0 和 Plasma 6.8.3 的依赖闭包迁移为单一原生配方。沿用模块开发 APK、现有 Plasma 会话和 LuCI 集成，同镜像安装 Qt 开发包、Plasma 日用桌面、Konsole、Dolphin 和 KRdp。完成移植后，在现有 OpenWrt 构建目录用同一有效配置执行顶层 `make -j16`，复用默认原生构建根、统一签名仓和已验收的 Track 1 资产。

在最终候选镜像中验证本机 Qt C++/QML 开发、Plasma Wayland 会话、图形输入、KDE portal 和 KRdp。交付同批签名 APK、镜像、配置、构建日志、开发文件与生成器归属及来宾验收记录。 [M8 实施计划与放行门槛](native-userspace-m8-plan.md)

<a id="m9-gnome"></a>

## M9　GNOME 用户态与双桌面切换

从 M8 R3 放行配置和签名仓接续，复用 GTK4、libibus、GI、共享桌面底座和 Plasma，按依赖迁移 GNOME 51 平台库、Rust/SpiderMonkey/GJS、Mutter/Shell、桌面应用与远程接入。保留 M6–M8 的图形与开发工具链、虚拟化、Podman、Flatpak 和 AppImage。使用同一有效配置从顶层 `make -j16` 产出签名仓、镜像及生产者清单。

在同一候选镜像来宾中验证本批 GI 与 Python、GNOME Wayland 输入、应用和 portal 文件授权，通过 LuCI 用同一普通账号完成 Plasma → GNOME → Plasma，并验证用户服务、凭据和远程接入随切换正确交接。 [M9 依赖探查、实施顺序与放行门槛](native-userspace-m9-plan.md)

<a id="m10-status"></a>

## M10　离线安装 ISO、rolling、LAN Feed 正式发布与升级基线

**M10 已完成。** 首个独立原生批次 `7.3.8-92-openwrt` 于 2026-12-07 正式发布。
冻结 ISO 通过空盘离线安装与首次启动，真机通过发布预检，并从 LAN 源安装了单包。
全量 rolling 冷编和跨代实际升级随适用的后续候选记录。
[M10 验收记录](native-userspace-build-validation.md#m10-completion) ·
[正式发布记录](../release/native-publications.md#native-first-release-validation)

**后续观察项**是主仓能否持续稳定地合并 OpenWrt 上游、各 feed 能否同步上游变更，
以及合并后原生构建和适用的发布预检能否持续通过。用后续实际合并和验证结果判断稳定性。

- 2026-12-10 晚间同步合入 OpenWrt main `dbb8aa82ac`、packages
  `be4b2e107` 和 Passwall LuCI `9024cd96`，其余六个 feed 已包含各自的上游提交。
  packages 原生分支 `fec1c93973` 和 Passwall LuCI 原生分支 `2ac8b7d9cd`
  已录入 [可重放快照](../../../configs/feed-mirrors-snapshot.json)。
  三个原生 profile 的隔离 `defconfig` 均保留原选包。38 个更新的用户态
  APK 和隔离索引验签通过。内核保持 7.3.8，本次合并移除旧 SPI ioctl 补丁，
  并纳入 TPM TIS 共用模块分包。桌面磁盘镜像和安装 ISO 构建通过。UEFI QEMU
  从磁盘镜像启动 `7.3.8-60001-openwrt`，验证了 TPM 2.0、GDB/strace、
  UCI/ucode、hostapd、uhttpd P-384 证书、更新后的 Python 包和 Passwall LAN
  直连开关。[内核审查与构建记录](../../mainline-kernel-patch-review.md#openwrt-upstream-sync-through-dbb8aa82ac-2026-12-10)

- 2026-12-11 同步合入 OpenWrt main `28cabc6858`、packages `5c8ae217e`、
  LuCI `7ff2e3ba0f`、Passwall LuCI `799bda60` 和 Passwall packages
  `21737c8`。routing、telephony、taskplan 和 video 已包含各自的上游提交。
  四个更新后的原生 feed 均可从[快照](../../../configs/feed-mirrors-snapshot.json)重放。
  Custom 包 WirePlumber 升至 0.5.21。三个原生 profile 的现有选包均保留。
  Linux 仍为 7.3.8，x86/64 启用 ACPI EC，并移植桥接 ARP 和 RTL8251B PHY
  修正。hostapd 通过签名 APK 使用与内核 mac80211 backports 一致的 nl80211
  头文件。隔离环境构建并验签了 56 个用户态 APK，并生成桌面 EFI 镜像和安装 ISO。
  三个 profile 均选用带 PAM 的 OpenSSH。Dropbear 及 curl 的 GnuTLS 变体另以
  `m` 验证配方。QEMU 从桌面 EFI 镜像启动，核对 OpenSSH 安装集和内核模块，
  并验证 hostapd、WireGuard 看门狗启停以及 WirePlumber、curl、SQLite、
  pip 和 lxml。WireGuard 用来宾内的回环端点验证。
  [内核审查](../../mainline-kernel-patch-review.md#openwrt-upstream-sync-through-28cabc6858-2026-12-11)
  正式批次 `native-gs2ebmiv` 已发布第 97 代内核及 52 个新用户态 APK 身份，
  沿用 164 个同版本包已发布的签名字节。冻结镜像通过 QEMU 测试，路由器升级预演
  及线上索引验签通过。[发布记录](../release/native-publications.md#native-generation-97-publication-on-2026-12-11)

- 2026-12-12 合入 OpenWrt main `d5ef2f6245`、packages `c73ff30d5`、
  LuCI `b4afcdef6f` 和 Passwall LuCI `4c8de81e`。其余五个 Git feed
  已包含各自的上游提交。六个[原生 feed 快照](../../../configs/feed-mirrors-snapshot.json)
  均能精确重放。三个 profile 的选包与 12 月 11 日一致。
  [内核审查](../../mainline-kernel-patch-review.md#openwrt-upstream-sync-through-d5ef2f6245-2026-12-12)
  确认保留 Linux 7.3.8，无需新增移植补丁。
  APK 3.0.5-r5 采用上游 libuclient 修正，删除重复的本地补丁。隔离根内通过
  回环 HTTP 下载验签和 404 测试。util-linux 升至 2.42.4，保留原生修订号覆盖。
  ECM 和 54 个 KF6 配方升至 6.33.0，KConfig 显式依赖 Qt Concurrent。
  桌面配置下验签了 156 个有变化的 APK，其中 KWin、Plasma Workspace 和
  Dolphin 为同版本开发重建。隔离环境启动 KWin 虚拟输出、Plasma Shell 和
  Dolphin，D-Bus 查询返回一块屏幕。可选包配置另验签了 15 个新增或变化的
  APK，其中 uapi 用签名 Python 工具压缩 OpenAPI 文件，解析后内容一致。
  旧版 APK 修订号测试使用历史 ELF 分配表，合并前后相同的 10 项断言失败。
  本次仅验证源码、构建和隔离运行，未制镜、启动 VM、实机部署或发布。
- 2026-12-13 合入 OpenWrt main `afb0e4724a`、packages `41e35c6a2`、
  LuCI `fde109ce24`、video `64e7054`、Passwall packages `c3dc849`
  和 Passwall LuCI `44d7e44f`。其余三个 Git feed 已同步，六个
  [本地快照](../../../configs/feed-mirrors-snapshot.json) 均可精确重放。
  custom 检查未发现当前维护线内的升级，保留 23 项跨系列提示。
  原生签名索引增加 `Packages.manifest`，安装器兼容新旧 GRUB 配置。
  适配 netifd、odhcp6c、ubox 和 OpenSSH，保留日志集成和重连逻辑。
  [内核审查](../../mainline-kernel-patch-review.md#openwrt-upstream-sync-through-afb0e4724a-2026-12-13)
  记录 Linux 7.3.8 的 DMA-BUF 移植及 359 个补丁的零模糊度验证。
  本次按要求只同步和检查源码，未编译、启动 VM、部署或发布。
- 2026-12-14 合入 OpenWrt main `16caa1fe55`、packages `2cdd21341`、
  LuCI `87d7143d75` 和 Passwall LuCI `e4b4564e`。其余五个 Git feed
  已同步，六个本地快照均可精确重放。保留 libmd 原生修订号、OpenSSL
  的 Perl 构建依赖和 Passwall 独立版本规则。索引仍选用本地 systemd
  版 PipeWire 和 WirePlumber。PyGObject 升至 3.58.2，保留 23 项跨系列提示。
  [内核审查](../../mainline-kernel-patch-review.md#openwrt-upstream-sync-through-16caa1fe55-2026-12-14)
  确认 6.18 无需向 7.3.8 移植新补丁。仅做静态检查，未编译、运行或发布。

### 实施步骤

1. 在 M5 已完成顶层 `Makefile` 默认原生入口收敛的基础上，接通 `rolling-packages`、`rebuild-targets` 与正式发布/重建诊断工作流，确保同一正式批次内每个 APK 身份只有一个生产者且满足正式不可变规则。
2. 分别构建纯路由、含开发工具链与桌面配置。按既有配置片段纳入 Plasma 与离线安装器；运行 `python3 scripts/build-and-publish.py build-only --vm-artifacts <新目录> -j16` 冻结桌面介质。由正式 Make 清单关联同批统一 `packages` 仓 APK、签名索引、镜像和 ISO。
3. 建立首个独立原生发行基线，以全新安装接收。正式发布执行签名、产物来源和适用的发布预检，首版冻结后按既有规则维护 APK 身份。首个后续版本以原生首版的签名索引为升级基线。正式发布与物理设备安装各自需要授权。

#### 安装器实施顺序

1. 在原生桌面配置启用现有的 `CONFIG_INSTALLER_ISO_IMAGES`。从顶层 `make` 完成选包和签名索引后，由 `images` 同批装配 EFI 磁盘镜像和安装器 ISO。已备齐同批输入时，`make images` 可以单独重做介质。
2. 按原生仓的包名校准组件目录。复用安装器组件脚本，用同一签名索引、内核和 libc 版本创建基础 squashfs，并按依赖闭包冻结十个可选组件的签名离线仓。基础系统只叠加 Git 跟踪的 `files/`。
3. 校验 Track 1 的 BIOS、UEFI 和混合 MBR 文件摘要，使用同代签名内核包里的配置检查光盘启动所需内建驱动。复用现有 initramfs 和 xorriso 组装脚本，将 ISO 摘要及离线索引摘要纳入原生镜像清单。
4. 用 `test-installer-components-vm.py --offline-only --case full_desktop` 检查混合启动项、基础系统和离线签名仓，并在空虚拟盘验收 UEFI USB 全桌面安装与首次启动。另用 BIOS 光驱检查光盘引导。rolling、LAN Feed 正式发布及跨代升级分别验收。

### 验收与交付

- 普通单包、多包重编、`rolling-packages` 与 `rebuild-targets` 在默认配置下均选中预期生产者。各追踪一个 `=y` 包、`=m` 包和带 ABI 后缀的包，从正式 Make 清单追到统一 `packages` 仓 APK、索引、rolling 清单和相应镜像或 ISO。`=m` 包在仓中可用，且不会仅因构建而进入基础镜像。
- 从冻结的 `installer.iso` 向空虚拟盘完成一次离线 `full_desktop` 安装和首次启动，核对实际安装组件与本批签名索引。正式纯路由镜像完成首次启动并核对安装集、默认生产者和镜像来源。安装器用例顺带检查的桌面行为计入同一次记录。[安装器 VM 用例](../../../scripts/tests/test-installer-components-vm.py)
- 有上一批原生发行物时，同代用户态升级先模拟，再于一次性环境实际执行。原有安装选择保留，ELF/ucode 依赖可满足。核对代际判定以及对应的内核 bundle、kmod、headers 和既有回退路径；指纹改变时记录实际输入。[内核复用](../../kernel-generation-reuse-plan.md) · [发布预检](../../publication-readiness.md)
- 核对正式纯路由与桌面镜像的关键运行组件归属和摘要，含 `/usr/bin/apk`，追溯到本批正式清单。按下表引用 M4/M5 的纯路由与开发工具链运行证据，按影响范围重验变化项。
- **最终产出**为纯路由/开发/桌面正式介质、离线安装 ISO、rolling/发布流水线、首个原生签名发行基线与 M1–M10 验证记录。源码/包、VM、物理设备三类结果分别填写。

## M11　原生构建系统统一与磁盘空间优化（已切换）

三份配置已完成构建、制镜和一次性 VM 验证，内核阶段已并入顶层原生 Make。旧镜像清单仍引用 v1 工作树，暂留原目录。详见 [M11 实施计划](../../native-build-m11-plan.md)及[验收和退役清单](../../native-build-m11-validation.md)。

## 验收去重与包对比

| 验证对象 | 主验阶段 | 后续重验的触发条件 |
| --- | --- | --- |
| 阶段 0 临时基本组件（`seed-root-m1`）：宿主 `apk` 验签装根、C++ ABI、UAPI、硬化、内核只读挂载与 overlay 运行器 | M1 | 阶段 0 种子配置、宿主 `apk`、交叉编译器、内核头、参数或隔离运行器改变 |
| GCC 严格三阶段自举（`stage2 == stage3`）、两轮收敛零交叉 `.comment`/RPATH 残留、`m2-toolchain-root` 冻结与 ABI/硬化/LTO 探针 | M2 | GCC/binutils/glibc/zlib/libzstd/make 配方、内核 UAPI 头、编译参数、自举收敛脚本或输入改变 |
| 可演化基础根 `seed-root-m3`（方案 A）G1–G7 验收：M1 退场、Shell/GNU、主流构建体系、APK/DAG 自动调度、增量防重编风暴、零宿主依赖、基础环境持续升级 | M3 | `native-host`、`m2-toolchain-root`、`native-root` 组成、原生适配层、命令提供者、DAG 调度或 stamp/`.dev-hash` 规则改变 |
| 纯路由同批镜像、启动/重启、认证（含正式 PAM BusyBox/`libpam`）、IPC、网络、防火墙与目标端 APK 事务 | M4 | profile、有关运行组件或镜像输入、目标 apk、加密后端、下载器或验签安装路径改变 |
| 6 组件最终形态收敛、顶层 `make -j16` 入口与 `native.mk` 退役、全量 277 kmod + `kernel-dev-headers` 内核复用、Seed 全量开发工具/`*-dev`/`zsh` Kconfig 入 rootfs 与目标机自编译、沙箱隔离保持 | M5 | 顶层 `Makefile`/调度器、6 组件目录或刷新逻辑、内核配置/kmod 集合、`native-build-deps`/`ALTERNATIVES`、shell 策略或工具链组成改变 |
| 桌面蓝本配置、全量 Kconfig 开关、LLVM/Clang/LLD（入 rootfs）、显卡/Mesa/Vulkan/VA-API 全栈、Rust/Cargo 及生态工具（入 rootfs）、Systemd cgroup BPF | M6 | 桌面配置基线、LLVM、Mesa/驱动栈、Rust/Cargo、bpftool 或 systemd BPF 配置与接口改变 |
| Rootless Podman、QEMU/KVM/libvirt/virsh、UEFI/vTPM、virt-manager/SPICE VirtIO 3D、Flatpak、AppImage | M7 | 对应运行库、驱动、内核能力、会话或权限规则改变 |
| 顶层 Make 的 Qt/KF6/Plasma 调度、Qt 开发环境与生成器来源 | M8 | 调度图、对应工具、开发文件归属、运行库或插件改变 |
| Plasma 会话、Konsole 图形输入、KDE portal 与 KRdp | M8 | 相关 profile、桌面服务、运行库或会话组件改变 |
| GNOME 会话、GNOME portal 与双桌面切换 | M9 | 对应 profile、服务或会话组件改变 |
| rolling、ISO 离线安装、LAN Feed 正式发布与同代/跨代升级基线 | M10 | 介质组装、rolling/发布流水线、内核代际或升级路径改变 |

每阶段按受影响配方和有效配置枚举新增或变化的原生包。核对包文件、权限、链接目标、依赖、provides、SONAME、`DT_NEEDED`、RPATH、`.pc` 与 CMake 导入项，使用干净安装根验证归属与功能。以本批 APK 摘要核对实际装入的产物。相同产物的后续验收直接引用已有结果。正式发行身份规则从 M10 的首个原生基线生效。

<a id="arch-and-entries"></a>

## 架构原则、OpenWrt 构建系统边界与源码入口

1. **M1 独立 `TOPDIR` 与阶段 0 隔离。** `make native-seed` 在独立种子树中使用专用 x86_64/glibc 配置，复用现有 OpenWrt 交叉 toolchain 与 `feeds/packages` 配方一次编出临时基本组件，只共享下载缓存；`rules.mk` 从 `$(TOPDIR)/.config` 取配置并派生 `tmp`/`build_dir`/`staging_dir`。内核 UAPI 由 `headers_install` 纯头文件导出；`kernel-dev-headers` 继续服务外部内核模块。[目录与配置来源](../../../rules.mk) · [UAPI 导出](../../../toolchain/kernel-headers/Makefile)
2. **全程内核只读挂载与运行器边界。** `make native-shell` 与所有 M2–M10 批量构建共用普通用户 `bwrap --unshare-user --unshare-net` 入口、根内 `/usr/bin`、只读源码与可写 `/work` 目录；下载与哈希校验沿用宿主 `dl/`，签名私钥留在宿主。无增量依赖时使用 `--ro-bind <只读根> /`，有增量依赖时宿主 `apk` 仅向临时 `<pkg-upper>` 写入，编译时由 `--overlay-src <只读根> --overlay-src <pkg-upper> --ro-overlay /` 强制内核只读。CPU 基线保持通用 x86-64（`-march=x86-64 -mtune=generic`），继承用户态优化、PIE、FORTIFY、SSP、RELRO、BIND_NOW、RELR 及包级例外，去掉宿主 sysroot、交叉 specs 路径和包装器专用参数。[硬化策略](../../../include/hardening.mk) · [顶层锁](../../../include/toplevel.mk)
3. **OpenWrt 构建系统在 M1–M3 中的职责切分与 7 项薄适配边界。** OpenWrt 构建系统可一路支撑 M1–M3 及 M4–M10，前提是明确切分宿主侧与沙箱侧职责，并在 `NATIVE_BUILD=1` 下处理以下 7 处现有硬编码交叉假设：
   - **构建环境与交叉变量隔离**（[include/package.mk](../../../include/package.mk)、[include/package-defaults.mk](../../../include/package-defaults.mk)）：屏蔽宿主机 `STAGING_DIR`、`PKG_CONFIG_PATH`、`ACLOCAL_INCLUDE`、`CONFIG_SITE`、`TARGET_CROSS`，改为沙箱内原生 `--build`/`--host` 与 `/usr/bin/gcc`；
   - **构建器适配**（[include/autotools.mk](../../../include/autotools.mk)、[include/cmake.mk](../../../include/cmake.mk)、[include/meson.mk](../../../include/meson.mk)）：关闭宿主机侧 `autoreconf`/`gettext-version` 钩子与 `--cross-file`/`CMAKE_FIND_ROOT_PATH`，改在沙箱内直接调用根内原生 `autoreconf`、`cmake -G Ninja -DCMAKE_INSTALL_PREFIX=/usr`、`meson setup --prefix=/usr`；
   - **禁用全局 `STAGING_DIR` 写入**（[include/package.mk](../../../include/package.mk)）：原生模式不执行全局 `Build/InstallDev` 拷贝，所有开发文件一律通过正式签名 `-dev` APK 交付并按声明装入包级临时叠层；
   - **打包与 ELF 检查目录隔离**（[include/package-pack.mk](../../../include/package-pack.mk)、[scripts/elf-abi.py](../../../scripts/elf-abi.py)）：按阶段将 `BUILD_DIR`、`STAGING_DIR_ROOT`、`PKG_INFO_DIR`、`PACKAGE_DIR` 重定向到独立原生输出目录，原样复用 `merge-usr.py`、`elf-abi.py`、`ucode-abi.py`、`apk mkpkg` 与签名；
   - **补齐 `glibc` 与 `linux-uapi-headers` 原生 `package/` 封装**：复用 [toolchain/glibc/common.mk](../../../toolchain/glibc/common.mk) 与 [toolchain/kernel-headers/Makefile](../../../toolchain/kernel-headers/Makefile) 锁定输入，经 `package-pack.mk` 拆出完整运行时与独立 `libc-dev`；
   - **避免 M2/M3 误拉交叉 `*/host/compile`**（[scripts/package-metadata.pl](../../../scripts/package-metadata.pl)、[package/Makefile](../../../package/Makefile)）：M2/M3 由原生阶段拓扑入口直接调度 `make -C <pkg-dir> NATIVE_BUILD=1 NATIVE_STAGE=<stage> compile`；M4+ 接入全局 Make 调度时同步切换 `tmp/.packagedeps` 依赖边（不再触发桌面 `llvm/host`、`qt6base/host`、`glib2/host` 双编）；
   - **按 `NATIVE_STAGE` 隔离多轮收敛（M2–M4 实验期，M5.0 起收敛退役）**：M2–M4 期间通过 `NATIVE_STAGE` 隔离自举多轮收敛与纯路由阶段输出；M5.0 起收敛至统一 `build_dir/native/` 与 `bin/systemd/packages/x86_64/`，移除运行时阶段变量并退役 `native.mk`。
4. **开发包接管与 APK 打包。** 开发包从该包 `DESTDIR` 导出头文件、`.pc`、CMake 元数据和链接软链；由独立原生开发包声明实际依赖并验证干净根的文件归属。APK 打包沿用 per-package 安装、merged-`/usr`、strip、conffiles、alternatives、ucode/ELF 检查（严格限定原生阶段根）与宿主签名；单次正式构建中每个 APK 身份只有一个生产者。[UCI 导出](../../../package/system/uci/Makefile) · [ELF 检查边界](../../elf-abi-upgrades.md) · [zlib 拆包规则](../../../package/libs/zlib/Makefile)

<a id="appendix-abi-probe"></a>

## 附录：修复前种子与 ABI 复现探针

用于复现修复前旧 `gcc-15.3.0-r15` 的 C++11 ABI 链接失败基线（从仓库根以普通用户运行，需要宿主 `apk`、合并索引、公钥目录、交叉 GCC 和支持用户命名空间的 x86_64 Linux 宿主）：

```sh
(
set -eu
probe_dir=$(mktemp -d)
trap 'rm -rf -- "$probe_dir"' EXIT
root="$probe_dir/root"
work="$probe_dir/work"
mkdir -p "$work" "$root/usr/bin" "$root/usr/sbin" "$root/usr/lib" \
    "$root/etc/apk/keys" "$root/dev" "$root/proc" "$root/tmp"
ln -s usr/bin "$root/bin"
ln -s usr/sbin "$root/sbin"
ln -s usr/lib "$root/lib"
ln -s usr/lib "$root/lib64"
ln -s lib "$root/usr/lib64"

keys="$PWD/build_dir/target-x86_64_glibc/root-x86-systemd/etc/apk/keys"
index="$PWD/staging_dir/packages/x86/packages.adb"
apk="$PWD/staging_dir/host/bin/apk"
"$apk" verify --keys-dir "$keys" "$index"
unshare --user --map-root-user --net -- "$apk" --root "$root" --initdb \
    --arch x86_64 --keys-dir "$keys" --no-network --no-cache --no-logfile \
    --repositories-file /dev/null --repository "file://$index" \
    add --no-scripts gcc make busybox apk-mbedtls

cat > "$work/library.cc" <<'CPP'
#include <string>
std::string message() { return "cross-library OK"; }
CPP
cat > "$work/use.cc" <<'CPP'
#include <cstdio>
#include <string>
std::string message();
int main() { std::puts(message().c_str()); }
CPP
cat > "$work/uapi.c" <<'C'
#include <asm/unistd.h>
#include <drm/drm.h>
#include <linux/mount.h>
#include <linux/netfilter/nf_tables.h>
#include <linux/version.h>
#include <stdio.h>
int main(void) {
    printf("%d.%d.%d\n", LINUX_VERSION_MAJOR, LINUX_VERSION_PATCHLEVEL,
           LINUX_VERSION_SUBLEVEL);
}
C
cross="$PWD/staging_dir/toolchain-x86_64_gcc-15.3.0_glibc/bin/x86_64-openwrt-linux-gnu-g++"
STAGING_DIR="$PWD/staging_dir/target-x86_64_glibc" "$cross" -fPIC -shared \
    "$work/library.cc" -o "$work/libsample.so"

bwrap --unshare-user --unshare-net --ro-bind "$root" / --dev /dev --proc /proc \
    --bind "$work" /tmp --chdir /tmp --clearenv --setenv PATH /usr/bin:/usr/sbin \
    --setenv HOME /tmp /bin/sh -ec '
    gcc -dumpmachine
    gcc uapi.c -o uapi && ./uapi
    printf "#include <string>\n" | g++ -x c++ -dM -E - | grep "^#define _GLIBCXX_USE_CXX11_ABI "
    g++ -D_GLIBCXX_USE_CXX11_ABI=1 use.cc -L. -lsample -Wl,-rpath,/tmp -o explicit
    ./explicit
    g++ use.cc -L. -lsample -Wl,-rpath,/tmp -o default && ./default
    '
)
```

旧 GCC 预期依次输出 `x86_64-openwrt-linux-gnu`、内核 UAPI 版本、ABI `0`、`cross-library OK`；最后一次默认链接报 `undefined reference to message()` 并返回非零。M1/M2 修复后的同一探针（无需安装 `apk-mbedtls`）应输出 ABI `1`、连续两次 `cross-library OK`，整体退出码为零。
