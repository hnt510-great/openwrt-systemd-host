# x86_64 OpenWrt 原生用户态构建 M5 实施总纲（架构收敛、全量内核与原生开发工具链）

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

> 本文档是 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md#m5-convergence) 中 **M5（告别实验阶段，收敛最终 6 组件构建架构、切换顶层 `make -j16`、对齐 `/srv/openwrt-validation/openwrt` 全量 277 kmod 内核与将全部 seed 开发工具链通过 Kconfig 放进 rootfs）** 的总纲与跨阶段共享契约。参照 M3/M4 拆册模式，各子阶段实施细则与验收门禁拆分至 `docs/native-userspace-m5/`。
>
> **前置基线**：须先完成 **M4.4 纯路由总验收（R1–R7）** 并正式关闭 M4 后方可启动 M5。
>
> **M5.0 已放行，可进入 M5.1。** [放行记录](native-userspace-build-validation.md#m50-放行决定)

---

## 分阶段执行路由表（各阶段 Agent 按此只读本阶段分册）

| 执行阶段 | 独立分册（本阶段唯一主任务书） | 必读总纲锚点 | 本阶段核心目标与交接门禁 |
| :---: | --- | --- | --- |
| **M5.0** | [m5.0-architecture-convergence.md](native-userspace-m5/m5.0-architecture-convergence.md) | [契约 A](native-userspace-m5-plan.md#final-six-components) · [契约 D](native-userspace-m5-plan.md#m5-boundaries) | 收敛至最终 6 组件布局（`native-host` / `native-m2` / `native-root` / `kernel-tree` / `packages` / `images`），合并统一签名 `packages` 仓，切换根目录 `Makefile` 与 `.config` 实现 `make defconfig/menuconfig && make -j16`，**直接退役删除 `native.mk`**，验证单包沙箱隔离与 M4.4 路由配置回归零退化（**V5.0-1–V5.0-6**）。 |
| **M5.1** | [m5.1-full-kernel-and-kmods.md](native-userspace-m5/m5.1-full-kernel-and-kmods.md) | [契约 A](native-userspace-m5-plan.md#final-six-components) · [契约 B](native-userspace-m5-plan.md#unified-kernel-contract) | 同步 `/srv/openwrt-validation/openwrt` 内核模块/补丁差异，去硬编码改造 `scripts/native-kernel-track.py` 使其按根 `.config` 动态编排全量 **277 个 kmod**（含 `mac80211` 外部模块）、全量固件、裸机 GRUB 与 `kernel-dev-headers`，复用 `package/kernel-bundle` 输出 `linux-image-<release>`、`linux-headers-<release>` 与 `linux-image-openwrt` 入统一 `packages` 仓（**V5.1-1–V5.1-5**）。 |
| **M5.2** | [m5.2-devtools-kconfig-and-rootfs.md](native-userspace-m5/m5.2-devtools-kconfig-and-rootfs.md) | [契约 A](native-userspace-m5-plan.md#final-six-components) · [契约 C](native-userspace-m5-plan.md#rootfs-devtools-kconfig) | 将 121 个 seed 包、基础库 `*-dev`、`kernel-dev-headers`、原生 `zsh` 和 `node-bin` 纳入开发版选包。重构两个 APK 元包，解决 BusyBox 文件归属冲突并落实 Shell 分工。纯路由与开发版共用顶层 `make`、统一签名仓和同代内核，使用正常制镜的临时目标根验收（**V5.2-1–V5.2-5**）。 |
| **M5.3** | [m5.3-end-to-end-and-gates.md](native-userspace-m5/m5.3-end-to-end-and-gates.md) | [契约 A](native-userspace-m5-plan.md#final-six-components) · [契约 B](native-userspace-m5-plan.md#unified-kernel-contract) · [契约 C](native-userspace-m5-plan.md#rootfs-devtools-kconfig) · [契约 D](native-userspace-m5-plan.md#m5-boundaries) | 经标准顶层 `make defconfig && make -j16` 端到端产出两套配置镜像并验证共享同一内核代际与统一 `packages` 仓；在全新 QEMU/KVM OVMF VM 中完成 **C1–C7**（含目标机 `gcc`/`cmake`/`meson`/`autotools`/`pkgconf`+`*-dev`/Python PEP 517/`kernel-dev-headers` 自编译探针、`ash`/`zsh` 兼容、277 kmod、`kernelctl`、路由/LuCI/APK 零退化及沙箱隔离负例）后放行 **M6**。 |

---

<a id="final-six-components"></a>

## 1. 共享契约 A：最终 6 组件形态、去阶段化与顶层 `make -j16`

M4.4 验收后，本项目正式告别“按里程碑生成各自 rootfs 与阶段仓库”的实验期。**M3、M4、M5、M6 等仅作为开发与验收里程碑名称存在，构建系统运行时彻底不再感知阶段概念。**

### 1.1 最终 6 组件与落地目录（贴近 OpenWrt 布局）

```mermaid
flowchart TB
  CFG["根目录 .config (make menuconfig / make defconfig)"] --> TOP["顶层 Makefile (make -j16 / make package/<p>/compile)"]

  subgraph BUILD["中间构建资产（build_dir/）"]
    HOST["native-host<br/>build_dir/native-host/<br/>(宿主调度/验签/打包/镜像工具 + 私钥)"]
    M2["native-m2 (冻结只读)<br/>build_dir/native-m2/<br/>(32 冻结自举工具链 APK)"]
    NROOT["native-root (方案 A，并发只读挂载)<br/>build_dir/native-root/<br/>(自举工具链 + 核心构建工具，零非 libc -dev)"]
    KT["kernel-tree (独立内核轨道)<br/>build_dir/kernel-tree/<br/>(Linux 7.3 + 277 kmod + 固件 + GRUB pc/efi + kernel-dev-headers)"]
    WORK["native 用户态工作区<br/>build_dir/native/<br/>(build_dir / pkginfo / 包级临时 overlay / tmp)"]
  end

  subgraph OUT["统一交付产物（bin/systemd/）"]
    PKGS["packages (唯一统一签名 APK 仓)<br/>bin/systemd/packages/x86_64/<br/>(单一 packages.adb)"]
    IMGS["images (按 .config 离线验签组装)<br/>bin/systemd/targets/x86/64-glibc/<br/>(*-combined-efi.img.gz + manifest)"]
  end

  TOP --> HOST
  TOP --> KT
  TOP --> WORK
  M2 -->|"基线导入"| PKGS
  KT -->|"内核/kmod/固件/GRUB/headers 签名入仓"| PKGS
  NROOT -.->|"bwrap --ro-overlay 只读 lowerdir"| WORK
  PKGS -.->|"仅按声明叠装 NATIVE_DEV/TOOL_DEPENDS"| WORK
  WORK -->|"原生用户态 + -dev 签名入仓"| PKGS
  PKGS -->|"离线验签 + 依 .config 求解装根"| IMGS
  HOST -.->|"apk / mksquashfs4 / ptgen / grub-bios-setup"| IMGS
```

| 组件 | 落地路径 | 长期职责与硬约束 |
| --- | --- | --- |
| **`native-host`** | `build_dir/native-host/` | 持有宿主侧调度、签名钥匙与全部打包/镜像工具：`apk`、`fakeroot`、`mkhash`、`file`、`sed`，以及从原 `kernel-tree` 收口归拢的 `mksquashfs4`、`ptgen`、`mkfs.fat`、`mcopy`、`mmd`、`pigz`、`grub-bios-setup`。`images` 组装只消费 `native-host`，不再跨目录翻取 `kernel-tree/staging_dir/host/bin`。 |
| **`native-m2`** | `build_dir/native-m2/` | 冻结的 M2 自举原生工具链，磁盘只读。每代 32 个签名 APK 保存在私仓，其余 31 个导入统一仓，普通 UAPI 独立发布。有效工具链输入变化时先验收候选再切换。 |
| **`native-root`** | `build_dir/native-root/` | 从 `seed-root-m3` 迁移演进而来的统一原生构建环境，通过宿主 `apk` 从统一 `packages` 仓装配。严格遵守**方案 A**（仅含工具链与核心构建工具，**严禁安装任何非 libc/UAPI/GCC 的 `*-dev` 头文件与 `.pc`/`.cmake`**）。`/bin/sh -> /usr/bin/bash`。 |
| **`kernel-tree`** | `build_dir/kernel-tree/` | 独立的内核、kmod、固件、裸机 GRUB（`pc`/`efi`）与 `kernel-dev-headers` 构建路径。由根 `.config` 驱动，内核与 kmod 输入不变时增量跳过（0 重编），所有签名产物同步入统一 `packages` 仓。 |
| **`packages`** | `bin/systemd/packages/x86_64/` | **唯一统一签名 APK 仓库**（单一 `packages.adb`，单一 `native-host` 公私钥体系）。涵盖 `native-m2`、`kernel-tree` 与全部原生用户态及 `*-dev` APK；同包同版本在开发期（M5–M9）按覆盖写入并原子重签索引，正式不可变发布规则自 M10 生效。 |
| **`images`** | `bin/systemd/targets/x86/64-glibc/` | 根据根目录 `.config`（`CONFIG_PACKAGE_*=y`）从统一 `packages` 仓严格验签（禁止 `--allow-untrusted`）离线求解装根，经 `merge-usr.py` 与 x86 UEFI/GPT 规则生成最终镜像与 `.manifest.json`。 |
| *(用户态构建工作区)* | `build_dir/native/` | 单一原生用户态构建工作区（`build_dir/`、`staging_dir/pkginfo/`、`staging_root/`、`pkg-state/`、`tmp/`），彻底替代原先分散的 `build_dir/native-m3/stages/m3` 与 `build_dir/native-m4/stages/m4`。 |

### 1.2 统一 rootfs 绝不放松沙箱隔离

- **并发编译只读挂载**：每次单包编译仍由 `scripts/native-run.py` 在 `bwrap --unshare-user --uid 1000 --gid 1000 --unshare-net` 内执行：
  - 无额外编译依赖时：`--ro-bind build_dir/native-root /`；
  - 声明了 `NATIVE_DEV_DEPENDS` 或 `NATIVE_TOOL_DEPENDS` 时：宿主 `apk` 在 `.repo-index.flock` 读锁下从 `bin/systemd/packages/x86_64/` 仅将声明依赖及传递闭包装入该包私有的临时 `upperdir`，随后编译以 `--overlay-src build_dir/native-root --overlay-src <pkg-upper> --ro-overlay /` 启动，内核强制保证 `/` 全程 `EROFS` 只读，仅 `/work` 可写。
- **`native-root` 刷新严格序列化**：并行 `make -j16` 期间禁止修改 `build_dir/native-root/`。当核心构建工具升级或增补时，通过显式入口 `make native-root-refresh`（取代 `native-m3-refresh`）在顶层 checkout 锁下从 `bin/systemd/packages/x86_64/` 原子装入新目录并切换 `generation_id`。

### 1.3 顶层 `Makefile` 直接接管与 `native.mk` 退役

- 在根目录 [Makefile](../../../Makefile) 与 [include/toplevel.mk](../../../include/toplevel.mk) 中保留 `NATIVE_KERNEL_TRACK=1` 分流供 `kernel-tree` 内部递归执行原版内核/kmod/tools Make；非 `NATIVE_KERNEL_TRACK=1` 的所有常规用户入口直接走统一原生架构：
  - `make defconfig` / `make menuconfig` / `make oldconfig` / `make nconfig`：在 `NATIVE_BUILD=1` 下扫描包与目标元数据，直接操作根目录 `.config`；
  - `make -j16`（默认 `world` 目标）：按依赖自动完成 `native-host` 核验 → `native-m2`/`native-root` 冷建、按需更新或核验 → `kernel-tree` 同步/构建 → 原生用户态 DAG 并发构建（FIFO jobserver 透传）→ `images` 镜像装配；
  - `make package/<path>/{compile,clean,prepare,refresh}`：直接调度对应单个原生配方；
  - 维护显式辅助目标：`make native-host`、`make native-root-refresh`、`make kernel-tree`、`make images`。
- **彻底删除运行时阶段概念与 `native.mk`**：移除 `NATIVE_STAGE`、`NATIVE_ROOT_STAGE`、`NATIVE_SELECTIVE`、`NATIVE_WAVE1_RECIPES`、`NATIVE_WAVE2_RECIPES`、`NATIVE_M4_OVERRIDE_BUILDDIRS`；原有 M3 用户态配方（除冻结的 `native-m2` 外）全部回归正常 Make 依赖图与 stamp 增量管理；M5.0 验证通过后**直接删除仓库根目录 `native.mk`**，消除双入口漂移。

---

<a id="unified-kernel-contract"></a>

## 2. 共享契约 B：对齐 `/srv/openwrt-validation/openwrt` 全量内核、277 kmod 与 `linux-image-*-openwrt` 复用

M5 起，`kernel-tree` 不再绑定 M4 的 65 个纯路由 kmod 硬编码子集，而是全面对齐参考树 `/srv/openwrt-validation/openwrt/.config` 及其内核配置/模块定义：

1. **内核配置与模块补丁同步**：
   - 经比对，`target/linux/generic/config-7.3`、`target/linux/x86/config-7.3` 与 `target/linux/x86/64/config-7.3` 当前已与 `/srv/openwrt-validation/openwrt` 一致；
   - 同步 `package/kernel/linux/modules/other.mk` 的 DMA-BUF heap 定义及 `kmod-tee` 条件依赖、Linux 7.3 的 `908-dma_buf_heaps_module.patch` 和 `package/kernel/mac80211/patches/` 中的 Linux 7.3 更新。参考配置已选 277 个 kmod，两个 DMA-BUF heap 定义需同步但未在该配置中启用。
2. **默认全量 277 kmod 与动态驱动的 `kernel-tree`**：
   - `/srv/openwrt-validation/openwrt/.config` 共选中 **277 个 `kmod-*`**（273 个树内包和 4 个树外包）、**19 个固件包**和 `kernel-dev-headers`。固件包含 17 个 linux-firmware 子包、`wireless-regdb` 和 `intel-microcode`。 [M5.1 生产者、依赖关系与解阻步骤](native-userspace-m5/m5.1-full-kernel-and-kmods.md)
   - 改造 [scripts/native-kernel-track.py](../../../scripts/native-kernel-track.py)，按生效的 `.config` 与 `.packageinfo` 动态提取全部选中的 `kmod-*`（`=[ym]`）、固件包、裸机 GRUB（`pc`/`efi`）与 `kernel-dev-headers`（`=[ym]`），编译签名后汇入统一 `bin/systemd/packages/x86_64/`。
3. **复用现有 `linux-image-*-openwrt`（`package/kernel-bundle`）机制**：
   - 原样沿用 `make package/kernel-bundle`（[scripts/kernel-bundle.py](../../../scripts/kernel-bundle.py)），按内核构建号打包：
     - `linux-image-<kver>-<seq>-openwrt`（含 `vmlinuz`、`config`、`System.map`、`image.json` 与全部已选 `.ko`）；
     - `linux-headers-<kver>-<seq>-openwrt`（当 `CONFIG_PACKAGE_kernel-dev-headers=[ym]` 时自动产出）；
     - `linux-image-openwrt` 元包；
     - 每个 `kmod-*` APK 仅保留 autoload/modprobe 配置，与用户态解耦。
   - 由于 `kernel-bundle.py` 的 `selected_kmods()` 同时囊括 `=y` 与 `=m`，所有标准配置（纯路由、含开发工具链配置及后续桌面配置）**默认启用全部 277 个 kmod**（精简镜像可按需将非必需 kmod 置为 `=m` 留在仓内），从而跨 profile **共享完全相同的内核代际、vermagic 与 `linux-image-*` 包**，切换用户态配置触发 **0 次内核重编**。
4. **`kernel-dev-headers` 目标端可用性核验**：
   - 核查 `kernel-dev-headers` 打包的 `scripts/*` 与 `tools/objtool` 在 `CONFIG_NATIVE_TOOLCHAIN=y` 下链接的 glibc 版本与运行依赖，确保装入目标系统 rootfs 后配合目标机原生 `gcc`/`make` 可实际编译树外内核模块。

---

<a id="rootfs-devtools-kconfig"></a>

## 3. 共享契约 C：Seed 全量开发工具、编译工具链与 `*-dev` Kconfig 化及 Shell 分工

Seed 开发工具、编译工具链、基础库 `*-dev`、`kernel-dev-headers`、`zsh` 和 `node-bin` 通过 Kconfig 选择，由标准顶层 `make` 从统一签名仓组装进目标镜像。M5.2 沿用现有 `native-root` 和内核资产，装根验收使用制镜流程自动回收的临时目录。

1. **完整范围（选项 B，粒度到单包且提供原生元包）**：
   - **M2 工具链（27 个入根包）**：`gcc`、`binutils`、`ar`、`objdump`、`make`、`pkgconf`、`libc-dev`、`linux-uapi-headers` 及全套 glibc/GCC 运行库（含 `libatomic1`、`libgomp1`、`libquadmath1`、`libthread-db`、`glibc-gconv`、`glibc-getent`、`ldconfig`、`ldd`）。在 Kconfig 选中时使用统一仓内的签名 APK。目标选包复用当前 M2，日常 UAPI APK 由原生配方构建。
   - **M3 构建工具与运行环境（94 个入根包）**：`bash`、`coreutils`、`findutils`、`sed`、`grep`、`gawk`、`diffutils`、`patch`、`tar`、`gzip`、`bzip2`、`xz`、`lz4`、`zstd`、`bc`、`less`、`which`、`file`、`elfutils`、`util-linux` 工具集、`m4`、`bison`、`flex`、`gperf`、`nasm`、`autoconf`、`autoconf-archive`、`automake`、`missing-macros`、`libtool`、`gettext-tools`、`cmake`、`ninja`、`meson`、`perl`、`python3` + 全套 PEP 517（`build`/`flit-core`/`installer`/`packaging`/`pyproject-hooks`/`setuptools`/`wheel`/`jinja2`/`markupsafe`）及全部对应运行库、`terminfo`、`glibc-locale-utf8`。
   - **基础库 `*-dev` 与内核开发头**：M2/M3/M4 已拆分产出的标准 `*-dev` APK（`zlib-dev`、`libzstd-dev`、`libopenssl-dev`、`libpcre2-dev`、`libncurses-dev`、`libreadline-dev`、`libxml2-dev`、`libsqlite3-dev`、`util-linux-dev`、`elfutils-dev`、`libcap-dev`、`libacl-dev`、`libattr-dev`、`libffi-dev`、`libexpat-dev`、`libgmp-dev`、`libmpfr-dev`、`libmpc-dev`、`libbz2-dev`、`liblzma-dev`、`liblz4-dev`、`libbsd-dev`、`libmd-dev`、`libunistring-dev`、`libmagic-dev`、`libgdbm-dev`、`libcrypt-compat-dev`、`libltdl-dev`、`flex-dev`、`perl-dev`、`python3-dev`、`libpkgconf` 等）及 `kernel-dev-headers`。
   - **原生元包重构**：改造 [package/custom/native-build-deps/Makefile](../../../package/custom/native-build-deps/Makefile) 为依赖上述真实原生 M2/M3 工具与元包的纯原生入口（清除旧 `cmake-bin`、`coreutils-*`、`python3-pip` 等交叉残留）；将 [package/custom/native-libs-dev/Makefile](../../../package/custom/native-libs-dev/Makefile) 改造为依赖真实基础库 `*-dev` APK 的纯元包（彻底淘汰手工拷贝交叉 `staging_dir` 头文件），确保 0 文件重复归属。
   - **Node.js**。通过现有 `node-bin` 入口选用官方 x86_64/glibc 二进制及其自带的 `npm`、`npx`。开发版直接启用 `CONFIG_PACKAGE_node-bin=y`。见 [node-bin 配方](../../../package/custom/node-bin/Makefile)。
2. **明确的 Shell 与 BusyBox 兼容契约**：
   - **构建沙箱 `native-root`**：`/bin/sh -> /usr/bin/bash`（仅面向沙箱内编译构建）。
   - **目标系统 rootfs**：
     - 默认 **`/bin/sh` 严格保留给 BusyBox `ash`**，确保 OpenWrt preinit、`/etc/init.d/*`、UCI/netifd 脚本及 `failsafe=true` 100% 兼容；
     - `bash` 安装至 `/usr/bin/bash`，不抢占 `/bin/sh`；
     - **迁移原生 `zsh`**（`feeds/packages/utils/zsh`）并接入 Kconfig，配合仓库已跟踪的 `files/etc/uci-defaults/99-zsh-default`、`files/etc/zsh/zshrc` 与 `files/etc/skel/.zshrc`，将**交互式用户登录 shell 设为 `/usr/bin/zsh`**；
     - 审计并修复所有 GNU 工具、`binutils`、`util-linux` 与 `busybox` 之间的命令路径重叠，确保全部经标准 `ALTERNATIVES`（GNU/util-linux 高优先级，BusyBox 保底）无冲突共装。
3. **两套固化配置与分区容量**：
   - `configs/x86-64-native-router.config`：更新为默认启用全量 277 kmod（共享统一内核代际），用户态保持精简纯路由（工具链/`*-dev` 可按需 `=m` 或 `=n`）。
   - `configs/x86-64-native-router-dev.config` 在纯路由与全量 277 kmod 的基础上启用完整原生编译工具链、全部 seed 开发工具、基础库 `*-dev`、`kernel-dev-headers`、`zsh` 和 `node-bin`。按实际 SquashFS 体积和 `/overlay` 余量核定 `CONFIG_TARGET_ROOTFS_PARTSIZE`。

---

<a id="m5-boundaries"></a>

## 4. 共享契约 D：M5 明确排除项与交接边界

1. **不包含图形用户态、桌面与虚拟化/容器用户态**：SPIR-V / LLVM / Clang / Mesa 归 **M6**，虚拟化、容器及 Flatpak / AppImage 归 [M7](native-userspace-m7-plan.md)，Qt 6、Qt 6 开发环境、KF6 与 Plasma 归 [M8](native-userspace-m8-plan.md)，GNOME 与双桌面切换归 **M9**；M5 仅在内核侧通过全量 277 kmod 与固件提前补齐驱动基础，不构建用户态图形库。
2. **不包含 Systemd cgroup BPF**：继续按 [独立后续任务](native-userspace-build-redo-plan.md#post-m4-bpf) 排期至 M6（复用原生 LLVM/Clang 的 BPF 后端），M5 保持 `CONFIG_BPF_TOOLCHAIN_NONE=y`。
3. **不做离线安装 ISO、rolling 流水线与 LAN Feed 正式发布**：`CONFIG_INSTALLER_ISO_IMAGES`、`rolling-packages`、`rebuild-targets`、`scripts/publish-changed-feeds.sh` 与正式不可变版本分配/升级基线统一归 **M10**。M5–M9 仍允许在本地统一 `packages` 仓中重编同版本 APK 并原子重签索引。
4. **保持活动 M2 只读**。工具链换代在隔离候选内完成，验收后整体接管。

---

## 5. M5 最终交付产物与放行条件总览

M5.0 已按放行记录关闭。M5.1（**V5.1-1–V5.1-5**）和 M5.2（**V5.2-1–V5.2-5**）逐关通过，且 M5.3 经标准顶层 `make -j16` 完成 **C1–C7** 全项冷启动与目标机本地自编译实测后，正式放行进入 **M6（SPIR-V、LLVM/Clang 与 Mesa）**。

1. **最终 6 组件构建体系与顶层入口**：完成收敛的根目录 `Makefile`、`include/toplevel.mk`、`include/native-package.mk`、`scripts/native-{host,root,kernel-track,image}.py`（`native.mk` 已删除），支持 `make menuconfig/defconfig && make -j16` 与单包 `make package/<p>/compile`，无运行时阶段概念，且完整保留 `bwrap` + 内核 OverlayFS 沙箱隔离。
2. **全量 277 kmod 统一内核资产**：对齐 `/srv/openwrt-validation/openwrt` 的内核模块/补丁、`build_dir/kernel-tree/kernel-manifest.json`、277 个 `kmod-*`、全量固件、`linux-image-<release>`、`linux-headers-<release>` 与 `linux-image-openwrt`。
3. **Kconfig 化的原生开发工具链与双配置**。交付原生 `zsh`、`node-bin`、重构后的 `native-build-deps`/`native-libs-dev` 元包、零冲突 `ALTERNATIVES` 规则，以及 `configs/x86-64-native-router.config` 和 `configs/x86-64-native-router-dev.config`。
4. **实测证据**：[docs/native-userspace-build-validation.md](native-userspace-build-validation.md) 中的 M5.0–M5.3 验收记录与 `/srv/openwrt-validation/native-userspace-m5-YYYYMMDD/` 外部原始证据。
