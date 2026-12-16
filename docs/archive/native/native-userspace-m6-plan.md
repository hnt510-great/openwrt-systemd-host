# x86_64 OpenWrt 原生用户态构建 M6 实施总纲

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

> 本文档承接[重做总计划的 M6](native-userspace-build-redo-plan.md#m6-llvm-graphics-rust-bpf)，定义桌面配置、共享构建规则、实施顺序与最终验收。LLVM、图形栈、Rust/Cargo 和 Systemd BPF 的配方与子阶段验收见[执行路由表](native-userspace-m6-plan.md#m6-routing)。M6 交付可启动的原生桌面基线及入镜的 LLVM 和 Rust 工具链，供 M7–M9 消费。
>
> **前置基线**。M5.3 的 C1–C7 已通过，交接主仓提交为 `5e0e0467a9`，`feeds/packages` 提交为 `c8056051f1c6a9972d7fc458933e1fbfbf1bb785`。M6 的构建和 VM 验收见[放行记录](native-userspace-build-validation.md#m65-release)。 [M5 正式放行记录](native-userspace-build-validation.md#m53-总验收与-m5-放行2026-12-05)

---

<a id="m6-overview"></a>

## 架构定位、蓝本与实施顺序

<a id="m6-desktop"></a>

### 桌面蓝本

M4 与 M5 围绕纯路由配置（`x86-64-native-router.config` / `x86-64-native-router-dev.config`）完成了最小系统、统一 6 组件架构与开发工具链收敛。**自 M6 起不再基于 router config 增量修补**，而是直接以桌面双蓝本为准建立统一原生桌面配置 `configs/x86-64-native-desktop.config`（`x86-64-native-router*.config` 作为历史 M4/M5 归档保留，不删不破坏，但 M6 全程基于 `configs/x86-64-native-desktop.config` 开发与验收）：

| 比对维度 | `configs/x86-64-systemd-desktop.config` | `/srv/openwrt-validation/openwrt/.config` | M6 原生桌面蓝本 `configs/x86-64-native-desktop.config` 取舍 |
| --- | --- | --- | --- |
| **选包总规模** | 1,437（`y=1436, m=1`） | 1,644（`y=1551, m=93`，在 desktop 基础上叠加 Plasma `=m`、Konsole/Qt6 `=y`、`MESA_TARGET_LLVM=y`、`wayland-scanner=y`、XCB 扩展、`kmod-drm-mipi-dsi`/`kmod-hdmi`） | **取两者并集作为 M6–M9 总目标蓝本**：M6 启用全部桌面全局参数、内核/kmod/固件、M4/M5 底座+原生开发工具链、Systemd 全组件及 M6 四大支柱（LLVM+图形+Rust+BPF）；M7（虚拟化/容器/Flatpak/AppImage）、M8（Qt 6、开发环境、KF6 与 Plasma）及 M9（GNOME、双桌面切换与剩余桌面应用）选包待对应里程碑迁移配方后逐批打开。 |
| **根分区与引导** | `CONFIG_TARGET_ROOTFS_PARTSIZE=8192`、`CONFIG_TARGET_KERNEL_PARTSIZE=128`、`CONFIG_GRUB_BOOTOPTS="split_lock_detect=off"` | 一致（`8192` / `128` / `split_lock_detect=off`） | 继承 8 GiB GPT 根分区和引导参数，记录本批 SquashFS 与 `/overlay` 实测容量。 |
| **内核与 277 kmod** | 275 kmod `=y` + 19 固件 `=y`（含 `i915-firmware-{dmc,guc,huc}`、`iwlwifi-*`、`ibt`/`rtl8761bu`、`intel-microcode`、`wireless-regdb`） | **全部 277 kmod `=y`**（含 `kmod-drm-mipi-dsi=y`、`kmod-hdmi=y`、`kmod-drm=y`、`kmod-drm-i915=y`、`kmod-drm-vkms=y`、`kmod-sched-bpf=y`）+ 19 固件 `=y` | 对齐参考树的 277 个 kmod、19 个固件和 6 个硬件支持包，均置为 `=y`。Track 1 根据有效配置和账本复用或重建，镜像、内核、kmod 与 Kbuild 开发头使用同一代际。 |
| **全局编译与特性开关** | `CONFIG_BUILD_PATENTED=y`、`CONFIG_BPF_TOOLCHAIN_BUILD_LLVM=y`、`CONFIG_HAS_BPF_TOOLCHAIN=y`、`CONFIG_MESA_USE_LLVM=y`、`CONFIG_BINUTILS_VERSION="2.44"` | 同左，并新增 `CONFIG_MESA_TARGET_LLVM=y` | 沿用 `CONFIG_BUILD_PATENTED=y` 与 M2 的 GCC 15.3.0、binutils 2.46.1、glibc 2.44。Mesa、Rust 与 BPF 特性随配方落地逐步启用，旧宿主工具选择按 [Rust Kconfig](native-userspace-m6/m6.3-rust-cargo.md#m63-kconfig)和[Systemd BPF Kconfig](native-userspace-m6/m6.4-systemd-bpf.md#m64-kconfig) 检查。 |
| **已淘汰的交叉/嵌入式遗产** | 含 `apk-mbedtls`、`mtd`、`fwtool`、`openwrt-keyring`、`cmake-bin`、`libtool-bin`、`coreutils-*`、`perlbase-*`、`python3-{base,light,*-src}`、`libintl-full`、`libiconv-full`、`libxcrypt` | 同左 | **严格沿用 M3–M5 纯原生替代映射**（见 `scripts/native-root.py` `M3_PACKAGE_MIGRATIONS`）：统一使用 `apk-openssl`（零 `mbedtls`），使用合并原生 `coreutils`/`perl`/`python3`/`cmake`/`libtool`/`libcrypt-compat`/`shadow`/`glib2`，不复活任何已淘汰交叉遗产。 |
| **Systemd 完整组件** | `systemd` + `systemd-udev` + `systemd-{coredump,hostnamed,machined,nspawn,oomd}` 全部 `=y` | 一致 | **全部 `=y` 纳入 M6**，并启用 `CONFIG_SYSTEMD_BPF=y`（`-Dbpf-framework=enabled`）。 |
| **目标端开发工具链** | `native-build-deps`、`native-libs-dev`、`kernel-dev-headers`、`zsh`、`node-bin`（原交叉版无目标端 LLVM/Rust） | 一致 | 继承 M5.2 全部原生开发工具（`native-build-deps` + `native-libs-dev` + `kernel-dev-headers` + `zsh` + `node-bin`），**新增装入目标 rootfs 的完整原生 `llvm-toolchain` 与 `rust-toolchain`**（单包与元包均可 Kconfig 独立选择）。 |

<a id="m6-shared"></a>

### 共享构建规则与 Feed 分支

M6 沿用 [M5 六组件架构](native-userspace-m5-plan.md#final-six-components)（`native-host` / `native-m2` / `native-root` / `kernel-tree` / `packages` / `images`），各子阶段共用顶层 `make`、同一工作区和统一签名仓。构建根遵循方案 A（零非 libc `*-dev`、`/bin/sh -> /usr/bin/bash`），额外的签名依赖通过包级 `bwrap --ro-overlay` 只读叠装。

- **Feed 独立分支管理**：当前 `feeds/packages` 与 `feeds/luci` 已位于 `openwrt_native_build` 分支；`feeds/video`（当前 `master` @ `149e3d4`）与 `feeds/passwall_packages`（当前 `main` @ `81f9884`）在 M6 首次改动前须各自切出 `openwrt_native_build` 分支，并在 M6 交接时记录主仓及全部改动 feed 的精确提交与 `configs/feed-mirrors-snapshot.json` 映射。
- **自定义配方登记**：M6 新增或迁移到 `package/custom/` 的所有配方须登记于 [configs/custom-package-updates.json](../../../configs/custom-package-updates.json)。

```mermaid
flowchart TB
  M5["M5.3 放行基线<br/>6 组件 + 277 kmod 内核 + native-root (方案 A)"] --> M60["M6.0 桌面基线和原生适配<br/>(.dev-hash / Rust / Track 1 同代交付)"]

  M60 --> M61["M6.1 SPIR-V / Glslang / LLVM 23.1.6<br/>(Clang + LLD + SPIRV-LLVM-Translator<br/>X86;AMDGPU;NVPTX;BPF + 目标 rootfs 工具链)"]
  M60 --> M62A["M6.2 Wave A–B 图形前置栈<br/>(libpciaccess/lm-sensors/libdisplay-info/<br/>Python 代码生成/Wayland/最小 X11+XCB)"]

  M61 -->|Mesa 的 LLVM/CLC 输入| M62C["M6.2 Wave C 显卡驱动全栈<br/>(libdrm/libglvnd/Vulkan/libva/gmmlib/<br/>intel-media-driver/intel-gpu-tools/<br/>Mesa 26.3.1 全变体零 mesa/host)"]
  M62A --> M62C

  M60 --> M63["M6.3 Rust 1.99.1 & Cargo 自托管工具链<br/>(rustc/cargo/rust-std/libstd-rust/rust-src/clippy/rustfmt<br/>+ bindgen/cbindgen/cargo-c/corrosion +<br/>virtiofsd & shadowsocks-rust 实战验证)"]
  M61 -->|本批 libclang 供 bindgen，系统 LLVM 模式可选| M63

  M60 -->|准备 bpftool-minimal| M64
  M61 -->|Clang BPF 后端| M64["M6.4 原生 bpftool & Systemd BPF<br/>(bpftool 7.8.0 + systemd -Dbpf-framework=enabled<br/>+ 5 个桌面可选 systemd 服务)"]

  M62C --> M65["M6.5 全量 Kconfig 矩阵审计<br/>configs/x86-64-native-desktop.config 制镜<br/>与独立 QEMU/KVM VM 总验收 (G6-1–G6-8)"]
  M63 --> M65
  M64 --> M65
  M65 --> M7["放行 M7（虚拟化、容器与应用运行环境）"]
```

<a id="m6-routing"></a>

### 执行路由表

每个子计划写明所需签名输入、配方、构建顺序、本阶段验收及交接产物。跨阶段共享规则以总纲为准，M6.5 汇总同批证据并放行 M7。

| 阶段 | 实施位置 | 核心交付 | 验收 |
| --- | --- | --- | --- |
| **M6.0** | [桌面初版与共享适配](native-userspace-m6-plan.md#m6-baseline) | 开发包指纹与 Rust 沙箱适配、Feed 建分支、桌面初版配置与同代内核资产 | [V6.0-1–V6.0-4](native-userspace-m6-plan.md#m60-gates) |
| **M6.1** | [LLVM 与 SPIR-V](native-userspace-m6/m6.1-llvm-spirv.md) | 原生 SPIR-V Headers/Tools、Glslang 16.6.0 与 LLVM/Clang/LLD 23.1.6（+ SPIRV-LLVM-Translator 23.1.3，含 BPF 后端）及目标 rootfs `llvm-toolchain` | [V6.1-1–V6.1-5](native-userspace-m6/m6.1-llvm-spirv.md#m61-gates) |
| **M6.2** | [图形栈与 Mesa](native-userspace-m6/m6.2-graphics-mesa.md) | 完整桌面图形驱动栈（DRM、Wayland/X11 客户端、GLVND、Vulkan、VA-API、Intel 媒体驱动/监控与 Mesa 26.3.1 全变体，零 `llvm/host`、零 `mesa/host`） | [V6.2-1–V6.2-7](native-userspace-m6/m6.2-graphics-mesa.md#m62-gates)，含图形 VM 实测 |
| **M6.3** | [Rust 与 Cargo](native-userspace-m6/m6.3-rust-cargo.md) | 统一原生 Rust 1.99.1 + Cargo 工具链（离线自举 + 目标 rootfs 入镜 + `libstd-rust`）、生态工具（`bindgen`/`cbindgen`/`cargo-c`/`corrosion`）与真实消费者（`virtiofsd`/`shadowsocks-rust`） | [V6.3-1–V6.3-6](native-userspace-m6/m6.3-rust-cargo.md#m63-gates) |
| **M6.4** | [Systemd BPF](native-userspace-m6/m6.4-systemd-bpf.md) | 原生 `bpftool 7.8.0`、Systemd 262 cgroup BPF（复用 M6.1 原生 Clang BPF 后端，零 `tools/llvm-bpf`）与 5 个桌面可选 systemd 子包 | [V6.4-1–V6.4-5](native-userspace-m6/m6.4-systemd-bpf.md#m64-gates)，含 BPF VM 实测 |
| **M6.5** | [制镜与 VM](native-userspace-m6-plan.md#m6-final) | 全量 `menuconfig`/`Kconfig`/`defconfig` 矩阵验证、固化 `configs/x86-64-native-desktop.config`、顶层 `make -j16` 制镜与全新 QEMU/KVM OVMF VM 全项实测 | [G6-1–G6-8](native-userspace-m6-plan.md#m6-final-gates) |

<a id="m6-dependencies"></a>

### 依赖审查与开工顺序

2026-12-05 已用当前 `native-host` 公钥验证统一仓的 643 个 APK 及 `packages.adb`。可复用 GCC、binutils、CMake、Ninja、Meson、pkgconf、Python 及其 PEP 517 工具、`python3-packaging`、`python3-markupsafe`，以及 `zlib-dev`、`libzstd-dev`、`libxml2-dev`、`libexpat-dev`、`libffi-dev`、`systemd-dev`、`glib2-dev`、`elfutils-dev`、`libbpf-dev`、`libkmod-dev`、`libseccomp-dev` 和 Cargo 系统库所需的开发包。核查范围是当前产物及配方，新增包的断网编译和装包闭包待实测。

M6.1–M6.4 的全列表计约 57 个候选配方，含替代图形变体的工具、可选 `sccache` 及独立的 `libstd-rust` 生产者。实际构建范围按最终 Kconfig 和显式原生依赖确定。目标 APK 数按拆包结果统计。

| 批次 | 生产者与实施顺序 |
| --- | --- |
| M6.0 | 归一化桌面初版并准备同代的 Track 1 资产。选入六个硬件支持包，其中 `accel-support`、`kvm-support` 由现有 `package/system/hardware-support` 补产。先使用 BPF 关闭的 systemd 建立可启动基线。 |
| M6.1 | 4 个配方。先交付 `spirv-headers` 和 `spirv-tools`，再编 `glslang` 和 `llvm-project`。Translator 随 LLVM 编译。 |
| M6.2 | [图形配方清单](native-userspace-m6/m6.2-graphics-mesa.md#m62-recipes)列出 41 个候选配方。Wave A/B 可与 M6.1 并行，按默认桌面与独立变体的实际用途选入 Python 工具。Wave C 的 Intel Mesa 需要本批 LLVM 和 SPIR-V，VirGL/Venus 还要核对宿主图形能力。 |
| M6.3 | 按独立 `libstd-rust` 和可选 `sccache` 计 10 个配方，若 `libstd-rust` 由 Rust stage2 同批拆包则为 9 个。先锁源码、stage0 和 vendor 输入。内置 LLVM 的 Rust 可与 M6.1 并行，bindgen 等待本批 libclang，`virtiofsd` 等待 `libcap-ng-dev`。 |
| M6.4 | 2 个配方。先用现有 `elfutils-dev` 和 `zlib-dev` 编 `bpftool-minimal`，再用本批 Clang BPF 后端、`bpftool` 和 `libbpf-dev` 重编 systemd。同一配方产出五个桌面子包。 |

---

<a id="m6-baseline"></a>

## M6.0 桌面基线与共享适配

按下列源码核查结果确定初版配置与必要的原生适配。涉及具体配方的修改随相应子阶段验证。

<a id="m6-adapters"></a>

### 原生适配与内核代际

1. **Track 1 同代交付**。M5 开发配置的 277 个 kmod 中，58 个为 `y`、219 个为 `m`。参考桌面配置逐名匹配，277 个均为 `y`。按现有算法，两份配置的签名差在根分区大小（1024/8192 MiB）和内核序列号（1/92）。Track 1 还比较包集合、构建文件指纹和签名产物，`include/package-pack.mk` 已在指纹范围。沿用现有校验，允许在配置或输入变化时重建。归档本批序列号、账本、`bzImage` 与签名内核 APK 摘要，并核对镜像、kmod 与 Kbuild 开发头的代际。 [Track 1 复用检查](../../../scripts/native-kernel-track.py#L619)
2. **缺口 2：非 `-dev` 后缀的头/协议/宏包缺少 `.dev-hash`**
   - **现状举证**：[include/native-package.mk](../../../include/native-package.mk#L319) 与 [include/package-pack.mk](../../../include/package-pack.mk#L380) 硬编码 `$(filter %-dev linux-uapi-headers,$(NATIVE_PUBLISH_PKGS))`。M6 引入 `spirv-headers`、`vulkan-headers`、`xorgproto`、`xcb-proto`、`xtrans`、`util-macros` 等天然不带 `-dev` 后缀的编译期开发包；若消费者将其写入 `NATIVE_DEV_DEPENDS`，Make 会因找不到 `$(PKG_INFO_DIR)/<pkg>.dev-hash` 直接报错，且头/协议变更无法进入 `dev-closure.d`。
   - **最小修复**：让发布、仓恢复与 overlay 传递开发依赖追踪采用一致的识别规则，覆盖现有 `*-dev`、`linux-uapi-headers` 和新增的头、协议及宏包。用一组非 `-dev` APK 验证仓恢复后仍能触发直接及传递消费者重编。
3. **缺口 3：包级临时 overlay 内的 `NATIVE_TOOL_DEPENDS` 未展开 `ALTERNATIVES` 软链**
   - **现状举证**：[scripts/native-root.py](../../../scripts/native-root.py#L3796-L3815) 的 `overlay_install_unified()` 调用 `apk add --no-scripts` 向临时 `upper` 装包，而 `apply_openwrt_alternatives()` 仅在引导根装配时调用，未在包级 overlay 装配后执行。`bpftool-minimal` 通过 `ALTERNATIVES:=200:/usr/sbin/bpftool:/usr/libexec/bpftool-minimal` 提供 `/usr/sbin/bpftool`；若不在 overlay 内展开 `ALTERNATIVES`，`systemd` 编译沙箱中 `find_program('bpftool', '/usr/sbin/bpftool')` 将找不到命令。
   - **实施顺序**：先在 systemd 的原生 Meson 工具解析中验证能否直接选用 `/usr/libexec/bpftool-minimal`。若实际存在多个依赖方需要通用命令名，再补 overlay 支持，按基础根和本次安装 APK 的完整优先级写入 upper。目标镜像继续验收 `/usr/sbin/bpftool` 的 alternatives。
4. **缺口 4：Rust/Cargo 构建适配层缺少 `NATIVE_BUILD=1` 沙箱路径**
   - **现状举证**：[include/rust-values.mk](../../../include/rust-values.mk)、[include/rust-package.mk](../../../include/rust-package.mk)、[include/meson.mk](../../../include/meson.mk#L142-L167) 与 [include/cmake.mk](../../../include/cmake.mk#L18-L63) 尚未对 `NATIVE_BUILD=1` 适配，仍指向 `$(STAGING_DIR_HOST)/bin/rustc`、`$(STAGING_DIR)/host/bin/rustc`、`$(TARGET_CC_NOCACHE)` 与宿主机直接执行 `cargo`。
   - **最小修复**：
     - 在 `include/rust-values.mk` 的原生分支使用 `/usr/bin/rustc`、`/usr/bin/cargo`、目标 `x86_64-unknown-linux-gnu`、`LIBCLANG_PATH=/usr/lib`、`CLANG_PATH=/usr/bin/clang`。去掉指向 `STAGING_DIR` 的 sysroot 和交叉 wrapper，按 [动态 libstd 方案](native-userspace-m6/m6.3-rust-cargo.md#m63-libstd) 处理原生动态 sysroot，保留兼容所选标准库的 Rust 开关和硬化参数。
     - 将消费者对 `RUST_PKG_BUILD_DEPENDS` 的旧宿主边改为原生 `NATIVE_TOOL_DEPENDS += rust cargo rust-std`。动态标准库的依赖和 sysroot 按 [动态 libstd 方案](native-userspace-m6/m6.3-rust-cargo.md#m63-libstd) 的实际产物确定。
     - 在 `include/rust-package.mk` 中将 `Build/Compile/Cargo/Default` 切入 `$(NATIVE_PKG_RUN)`，透传 `MAKE_JOBSERVER` FIFO、强制 `--offline` + `--locked`、设置沙箱内 `CARGO_HOME=/work/build/.cargo-home`（消费源目录内已解包的 `vendor/` + `.cargo/config.toml`），并将 Cargo 关键配置变量并入 `NATIVE_FLAGS_KEY_VALUE` 以触发精准增量重编；
     - 在 `include/meson.mk` 与 `include/cmake.mk` 的 `NATIVE_BUILD=1` 分支中，当 `$(__inc_rust_values)` 已加载时自动透传 `LIBCLANG_PATH=/usr/lib`、`CLANG_PATH=/usr/bin/clang`、`Rust_CARGO_TARGET=x86_64-unknown-linux-gnu`、`Rust_COMPILER=/usr/bin/rustc`、`Rust_CARGO=/usr/bin/cargo`、`Corrosion_DIR=/usr/lib/cmake/Corrosion`；
     - 在 `feeds/packages/lang/rust/rust-package.mk` 与 `rust-values.mk` 中同步统一转发至 `$(INCLUDE_DIR)/rust-*.mk`，消除两套并行 Rust mk 规则漂移。

### 建立桌面基线配置与 Feed 分支

1. 为 `feeds/video`（从 `149e3d4`）与 `feeds/passwall_packages`（从 `81f9884`）各自创建 `openwrt_native_build` 分支，刷新 `./scripts/feeds update -i -a && ./scripts/feeds install -a`。
2. 以 `configs/x86-64-systemd-desktop.config` 与 `/srv/openwrt-validation/openwrt/.config` 为起点，经脚本生成并人工审核 `configs/x86-64-native-desktop.config` 初版：
   - 保留双蓝本的全部全局选项（`TARGET_ROOTFS_PARTSIZE=8192`、`BUILD_PATENTED=y`、`GRUB_BOOTOPTS="split_lock_detect=off"`、全量 277 kmod `=y`、19 固件 `=y`、6 个 `*-support` `=y`、全套内核 cgroup/BPF/BTF/perf/DRM/虚拟化/音频选项）；
   - 先启用 M4/M5 已验收的原生基础系统、认证、网络/防火墙、LuCI、`apk-openssl`、`native-build-deps`、`native-libs-dev`、`kernel-dev-headers`、`zsh` 和 `node-bin`。初版保持 Systemd BPF 关闭。随 M6.1–M6.4 逐步选入新包，五个 systemd 可选包在 M6.4 同批出包与验证。

<a id="m60-gates"></a>

### M6.0 验收（V6.0-1–V6.0-4）

| 编号 | 验收项 | 通过标准 |
| :---: | --- | --- |
| **V6.0-1** | **Track 1 代际一致性** | 使用同一个 `NATIVE_CONFIG=configs/x86-64-native-desktop.config` 分别运行 `make defconfig` 和 `make kernel-tree`。记录复用或重建结果，核对 277 个 kmod、19 个固件、内核 APK 和开发头的同批账本及签名。 |
| **V6.0-2** | **`.dev-hash` 与 overlay** | 验证非 `-dev` 头或协议包在发布、仓恢复及 `dev-closure.d` 中可追踪，修改后触发真实消费者重编。若扩展了 overlay alternatives，同批验证优先级与基础根摘要。 |
| **V6.0-3** | **原生 Rust 适配层静态检查** | 核验 `NATIVE_BUILD=1` 下 `include/rust-values.mk` / `rust-package.mk` / `meson.mk` / `cmake.mk` 零引用 `STAGING_DIR`、`STAGING_DIR_HOST`、`TARGET_CROSS` 与交叉 wrapper，且 `make defconfig` 扫描零警告。 |
| **V6.0-4** | **桌面基线初版可配置** | `make NATIVE_CONFIG=configs/x86-64-native-desktop.config defconfig` 与 `menuconfig` 无缺失符号、无已淘汰交叉包残留、无循环依赖。 |

---

<a id="m6-kconfig"></a>

## Kconfig 配置矩阵

逐项核对可配置选项的菜单可见性、`defconfig` 归一化和实际构建参数。派生符号核对其生效条件。当前 `MESA_TARGET_LLVM` 由变体派生，`MESA_SHARED_LLVM`、Intel CLC 与 Systemd BPF 也分别受 dylib、Translator 和 LLVM BPF 后端约束。

| 功能域 | 菜单路径（`make menuconfig`） | 核心配置符号（包与特性开关） | 桌面蓝本默认值 | 生效链路 |
| --- | --- | --- | :---: | --- |
| **全局与镜像** | `Target Images` / `Global build settings` | `CONFIG_TARGET_ROOTFS_PARTSIZE`、`CONFIG_GRUB_BOOTOPTS`、`CONFIG_BUILD_PATENTED`、`CONFIG_OPENWRT_SYSTEMD`、`CONFIG_OPENWRT_KERNEL_UPGRADE`、`CONFIG_SIGNED_PACKAGES` | `8192` / `split_lock_detect=off` / `y` | `native-image.py` / `mesa` / `kernel-tree` |
| **内核与硬件门控** | `Kernel modules` / `Firmware` / `Hardware support` | 全部 277 `CONFIG_PACKAGE_kmod-*`（含 `kmod-drm*`/`kmod-sched-bpf`）、19 固件包、6 个 `*-support`、`CONFIG_PACKAGE_kernel-dev-headers` | 全部 `=y` | Track 1 同代签名产物与离线装根 |
| **原生开发工具总集** | `Development` / `Utilities` | `CONFIG_PACKAGE_native-build-deps`、`CONFIG_PACKAGE_native-libs-dev`、`CONFIG_PACKAGE_zsh`、`CONFIG_PACKAGE_node-bin`（及可选聚合开关 `CONFIG_NATIVE_BUILD_DEPS_INCLUDE_LLVM`、`CONFIG_NATIVE_BUILD_DEPS_INCLUDE_RUST`） | `=y`（`llvm-toolchain` 与 `rust-toolchain` 独立 `=y`） | 目标 rootfs 开发环境 |
| [LLVM / Clang / LLD](native-userspace-m6/m6.1-llvm-spirv.md) | `Development -> LLVM` / `Libraries` | 包：`llvm-toolchain`、`clang`、`lld`、`llvm-tools`、`llvm-dev`、`libllvm`、`libclang`、`libclang-cpp`、`liblto`、`libremarks`、`libllvmspirv`、`spirv-headers`、`spirv-tools`、`spirv-tools-dev`、`glslang`、`glslang-dev`<br/>特性：`LLVM_TARGET_{X86,BPF,AMDGPU,NVPTX}`、`LLVM_ENABLE_{LLD,SPIRV_TRANSLATOR,RTTI,ZLIB,ZSTD,LIBXML2,ASSERTIONS}`、`LLVM_LINK_DYLIB`、`LLVM_PARALLEL_LINK_JOBS` | 工具链全 `=y`；4 后端 `=y`；`DYLIB=y`；`ASSERTIONS=n`；`LINK_JOBS=2` | `feeds/video/libs/llvm/Makefile` + `PKG_CONFIG_DEPENDS` |
| [图形驱动与 Mesa](native-userspace-m6/m6.2-graphics-mesa.md) | `Libraries -> Video` / `Utilities -> Video` / `Libraries -> X.Org client libraries` / `Video` | 包：`libmesa-virtualization`（及全部独立 `libmesa-*`/`libvulkan-*` 变体）、`libmesa-dev`、`libdrm`+`libdrm-{intel,amdgpu,radeon,nouveau,tests,dev}`、`libglvnd`(+`-dev`)、`vulkan-{headers,loader,loader-dev}`、`vulkaninfo`、`libva`(+`-dev`)、`libva-utils`、`libigdgmm`(+`-dev`)、`intel-media-driver`、`intel-gpu-tools`、`libwayland`/`wayland-scanner`/`libwayland-dev`/`wayland-protocols`(+`-dev`)、`libdisplay-info`(+`-dev`)、`edid-decode`、`libpciaccess`/`libsensors`/`libsysfs`/`libpci`(+`-dev`)、X11/XCB 客户端(+`-dev`)<br/>特性：`MESA_USE_LLVM`、`MESA_TARGET_LLVM`、`MESA_SHARED_LLVM`、`MESA_VIRT_LLVMPIPE`、`MESA_VIRT_AMD`、`MESA_INTEL_RT`、`MESA_GALLIUM_VA`、`LIBGLVND_{X11,GLX}`、`VULKAN_LOADER_{WAYLAND,X11,XCB}`、`LIBVA_{WAYLAND,X11,GLX}`、`INTEL_MEDIA_NONFREE_KERNELS`、`LIBPCIACCESS_ZLIB` | `libmesa-virtualization=y`、`MESA_USE_LLVM=y`、`MESA_SHARED_LLVM=y`、`MESA_VIRT_LLVMPIPE=y`、`MESA_VIRT_AMD=n`、`MESA_INTEL_RT=y`、`INTEL_MEDIA_NONFREE_KERNELS=y`、`VULKAN_LOADER_WAYLAND/X11/XCB=y` | `mesa`/`libdrm`/`libva`/`vulkan-*`/`intel-media-driver` Makefile + `PKG_CONFIG_DEPENDS` |
| [Rust 与 Cargo](native-userspace-m6/m6.3-rust-cargo.md) | `Toolchain -> Rust toolchain options` / `Languages -> Rust` / `Development` | 包：`rust-toolchain`、`rust`、`cargo`、`rust-std`、`libstd-rust`、`rust-src`、`rust-clippy`、`rustfmt`、`rust-llvm-tools`、`rust-bindgen`、`cbindgen`、`cargo-c`、`corrosion`、`sccache`、`virtiofsd`、`shadowsocks-rust-*`<br/>特性：`USE_RUST_TOOLCHAIN`、`RUST_PREFER_DYNAMIC`、`RUST_PANIC_IMMEDIATE_ABORT`、`RUST_USE_SYSTEM_LLVM`、`RUST_LLVM_TARGETS`、`RUST_BUILD_{CLIPPY,RUSTFMT,LLVM_TOOLS}`、`BUILD_BINDGEN`、`USE_CBINDGEN`、`USE_CORROSION`、`RUST_SCCACHE`、`RUST_SCCACHE_DIR` | `rust-toolchain=y`、`USE_RUST_TOOLCHAIN=y`、`RUST_PREFER_DYNAMIC=y`、`RUST_USE_SYSTEM_LLVM=y`、内置 LLVM 后端默认 `RUST_LLVM_TARGETS="X86"`、`BUILD_BINDGEN`/`USE_CBINDGEN`/`USE_CORROSION=y`、`virtiofsd=y`、`shadowsocks-rust-ssserver=y` | `toolchain/Config.in` + `include/rust-*.mk` + `feeds/packages/lang/rust/Makefile` |
| [Systemd BPF 与桌面组件](native-userspace-m6/m6.4-systemd-bpf.md) | `Toolchain -> BPF toolchain` / `Base system` / `Network` | 包：`systemd`、`systemd-udev`、`systemd-{coredump,hostnamed,machined,nspawn,oomd}`、`systemd-dev`、`libbpf`、`libbpf-dev`、`bpftool-minimal`、`bpftool-full`<br/>特性：`LLVM_TARGET_BPF`、`HAS_BPF_TOOLCHAIN`、`SYSTEMD_BPF`，full 变体使用 LLVM 反汇编 | M6.4 后原生 BPF 与 `SYSTEMD_BPF=y`，5 个可选 systemd 包及 `bpftool-minimal=y` | `toolchain/Config.in` + `package/system/systemd/Makefile` + `bpftool/Makefile` |

---

<a id="m6-final"></a>

## M6.5 制镜与整机放行

### 固化配置与标准顶层构建流程

核对[执行路由表](native-userspace-m6-plan.md#m6-routing)中 M6.0–M6.4 的交付物和实测记录。沿用输入一致的单包、签名仓和依赖验证证据。M6.5 在同一批桌面镜像汇总验证运行行为。固化 `configs/x86-64-native-desktop.config`，使用原版 OpenWrt 顶层入口执行端到端构建与增量复用验证：

```sh
desktop_config=configs/x86-64-native-desktop.config
desktop_image="$PWD/bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-desktop-squashfs-combined-efi.img.gz"

# 归一化后以独立文件名构建 8192 MiB 桌面镜像
make NATIVE_CONFIG="$desktop_config" defconfig
make -j16 NATIVE_CONFIG="$desktop_config" NATIVE_IMAGE_OUTPUT="$desktop_image"

# 同一配置再次构建，记录复用结果并排查多余用户态重编
make -j16 NATIVE_CONFIG="$desktop_config" NATIVE_IMAGE_OUTPUT="$desktop_image"
```

记录完整日志、耗时、有效配置 SHA-256、统一 `bin/systemd/packages/x86_64/packages.adb` 摘要、镜像 `.manifest.json`、SquashFS 实测体积与 `/overlay` 实测可用空间。

<a id="m6-final-gates"></a>

### M6 放行门禁（G6-1–G6-8）

使用全新的独立 QEMU/KVM OVMF 来宾执行通用运行时门禁。使用一次性 `qcow2`、独立 OVMF 变量盘、隔离 LAN/WAN 和测试账户，配置 `virtio-vga` 或 `virtio-gpu-pci`。普通 VM 验证 DRM、软件渲染、LLVM/Rust 与 cgroup BPF。VirGL/Venus 加速和 Intel VA-API 硬解使用具备相应后端或硬件的环境，按实际覆盖记录结果。通用门禁缺实测证据时保持待验收。

| 编号 | 验收项目 | 必须取得的实测放行证据 |
| :---: | --- | --- |
| **G6-1** | **桌面蓝本配置、内核代际与沙箱隔离** | 核对[配置矩阵](native-userspace-m6-plan.md#m6-kconfig)中的关键开关的可见性、约束与归一化结果。使用 Track 1 账本、镜像清单和来宾 `kernelctl check` 验证内核、277 个 kmod 与 Kbuild 开发头同代。记录 Track 1 实际复用或重建结果。核对 `build_dir/native-root/` 符合方案 A，构建前后摘要一致。 |
| **G6-2** | **目标 Rootfs 原生 LLVM/Clang/LLD + SPIR-V + Glslang** | 在冷启动后的 UEFI VM 内直接执行（不依赖宿主机）：<br/>1. `clang --version`、`lld --version`、`llvm-config --version --targets-built --has-rtti`（确认 `23.1.6`、`X86 AMDGPU NVPTX BPF`、`YES`）；<br/>2. `clang` 编译运行 C 程序，`clang++` 默认 `_GLIBCXX_USE_CXX11_ABI=1` 链接 M2 `libstdc++` 编译运行 C++ 程序（验证 PIE/SSP/RELRO）；<br/>3. `clang -fuse-ld=lld` 链接并运行程序；<br/>4. `clang -target bpf -O2 -g -c` 配合目标机 `/usr/include` + `libbpf-dev` 编译生成合法 BPF `.o`；<br/>5. `spirv-as` + `spirv-val`、`llvm-spirv` 与 `glslangValidator` 实测通过。 |
| **G6-3** | **显卡与图形驱动（DRM、Mesa、Vulkan、VA-API）** | ① 核对 DRM、VKMS、i915、MIPI DSI、HDMI kmod 与 i915 固件入镜。当前 `virtio_gpu` 内建，检查设备绑定，按需加载 `vkms` 并验证 DRM 节点及其 udev 权限。② 在来宾编译运行 EGL/GBM/GLES 离屏探针，记录渲染器和读回像素。用 `vulkaninfo --summary` 验证 Lavapipe，附本批 LLVM 的 ELF 依赖及 softpipe 构建证据。③ 本批镜像或 APK 核查 iHD、`vainfo`、EDID 和 IGT 工具的归属及运行库。具备匹配 Intel GPU 时验证 `vainfo` 的 iHD 初始化，具备相应宿主后端时验证 VirGL/Venus。 |
| **G6-4** | **目标 Rootfs 原生 Rust/Cargo 工具链、生态工具与消费者** | 在冷启动 VM 内完全断网实测：<br/>1. `rustc --version`、`cargo --version`、`cargo clippy --version`、`rustfmt --version` 均指向本批 `1.99.1`；<br/>2. 在目标机创建含本地路径依赖 crate 与 C FFI（调用 `zlib`）的 Rust 工程，执行 `cargo build --offline`、`cargo test --offline` 并运行产出二进制，核对 ELF 动态依赖；<br/>3. 目标机实测 `bindgen /usr/include/zlib.h`（调用本批 `libclang`）、`cbindgen` 生成 C 头文件、`cargo cbuild --version`、`cmake` `find_package(Corrosion)`；<br/>4. 目标机核验 `virtiofsd --version`、`ssserver --version` 及动态/静态 `libstd-rust` 契约。 |
| **G6-5** | **Systemd cgroup BPF 真实流量拦截与桌面 Systemd 全组件** | 在冷启动 VM 内实测：<br/>1. `systemctl --version` 显示 `+BPF_FRAMEWORK`，`/sys/kernel/btf/vmlinux` 存在，`bpftool version` 与 `bpftool prog show` 正常；<br/>2. 使用 [M6.4 来宾探针](native-userspace-m6/m6.4-systemd-bpf.md#m64-gates)，确认地址策略保留 `127.0.0.1` 并阻断无策略时可达的对端，服务存活期间用 `bpftool cgroup tree` 观测 `cgroup_skb` 挂载；<br/>3. 用同一探针验证 `RestrictNetworkInterfaces=lo` 与 `SocketBindDeny=tcp:18080` 的允许和拒绝对照，记录连接结果和绑定错误；<br/>4. 验证 `coredumpctl`、`hostnamectl`、`machinectl`、`systemd-nspawn`、`oomctl` 可用，且系统抵达 `multi-user.target` 无未解释失败 unit。 |
| **G6-6** | **ELF ABI、签名、归属与零污染全仓审计** | 仅信任 `build_dir/native-host/keys/public-key.pem` 通过 `bin/systemd/packages/x86_64/` 全仓与索引验签；审计全部 M6 新增/重编 APK 的 ELF `PT_INTERP`、`DT_NEEDED`、`RPATH`/`RUNPATH`、`.pc`/`.cmake`/Python 脚本 0 宿主或 `/work` 路径泄漏、0 文件所有权冲突；核对镜像实际 SquashFS 大小与 8192 MiB GPT 分区 `/overlay` 充足余量。 |
| **G6-7** | **M4/M5 既有能力零退化** | 在同一张 M6 桌面基线镜像上复验：`systemd` PID 1 + `procd --systemd=units`、`/bin/sh -> ash` + 用户登录 `zsh`、GNU `ALTERNATIVES`、目标机 `gcc`/`cmake`/`meson`/`kernel-dev-headers`、`scripts/test-image-network.py` 网络与 LuCI 套件、`apk-openssl` 离线验签装包与异钥拒绝、正常 `reboot` 持久化与 `failsafe=true` 恢复。 |
| **G6-8** | **提交、Feed 快照与证据归档** | 主仓与 `feeds/packages`、`feeds/video`、`feeds/passwall_packages` 各自干净提交并记录精确哈希；登记新增 `package/custom/` 配方到 `configs/custom-package-updates.json`；在 `/srv/openwrt-validation/native-userspace-m6-YYYYMMDD/` 归档构建日志、配置摘要、仓索引与 VM 原始输出，并按"源码/包检查、一次性 QEMU/KVM VM 验证、物理设备（未执行/说明范围）"三栏更新 [docs/native-userspace-build-validation.md](native-userspace-build-validation.md)。 |

---

## 共享风险、范围与后续交接

<a id="m6-boundaries"></a>

### 阶段范围

1. **Qt 6、开发环境、KF6 与 Plasma** 归 [M8](native-userspace-m8-plan.md)。XCB 扩展库及 `libxkbcommon-x11` 从首次实际消费的批次开始迁移。
2. **虚拟化、容器及应用运行环境** 归 [M7](native-userspace-m7-plan.md)。按实际消费迁移 QEMU/libvirt/Podman、Flatpak/AppImage 及其 GTK 3、GI、2D 字体、PipeWire 库和其他共享依赖。M6.3 的 Rust 消费者验证已交付 `virtiofsd` 和 `shadowsocks-rust`。GNOME 会话、双桌面切换和剩余桌面组件归 M9。
3. **不含 `libclc` / Mesa `rusticl` / NVK 强制启用**：桌面双蓝本均未启用 `rusticl` 与 `libvulkan-nouveau`，M6 不提前引入无真实消费者的 `libclc` 与 25 个 Rust Meson wraps；若后续需要，可在已具备的原生 Rust + `bindgen` + `cbindgen` + `meson-vendor-wraps` 底座上随时增量开启。
4. **不含离线安装 ISO、rolling 与 LAN Feed 正式发布**：统一归 **M10**；M6 期间继续允许在本地统一 `packages` 仓中覆盖重编同版本 APK 并原子重签索引。

### 跨阶段风险

| 风险点 | 触发场景与表现 | 预防与应对措施 |
| --- | --- | --- |
| **LLVM / Rust 链接内存峰值 OOM** | `-j16` 下多个大型 `.so`/可执行文件同时链接耗尽宿主机内存 | 默认 `CONFIG_LLVM_PARALLEL_LINK_JOBS=2`（LLVM 与 Rust 共用链接并发上限）；开启 `LLVM_LINK_LLVM_DYLIB=ON` 与 `llvm.link-shared=true` 显著降低链接输入体积。 |
| **SquashFS 体积与根分区容量** | 加入 GCC + LLVM/Clang/LLD + Rust/Cargo + Mesa + Node 后镜像超 1 GiB | M6.0 起即切至桌面蓝本 `CONFIG_TARGET_ROOTFS_PARTSIZE=8192`（8 GiB），配合 LLVM dylib 与 Rust shared LLVM 将 SquashFS 控制在合理范围并保留充足 `/overlay`。 |

<a id="m6-handoff"></a>

### M7–M9 交接

M6 通过 **G6-1–G6-8** 放行后，[M7（虚拟化、容器与应用运行环境）](native-userspace-m7-plan.md)、[M8（Qt 6、开发环境、KF6 与 Plasma）](native-userspace-m8-plan.md)及 M9（GNOME 与双桌面切换）可直接消费以下已验证的统一签名仓接口：
1. **桌面统一配置与 8 GiB 镜像基线**：`configs/x86-64-native-desktop.config` 与本批 Track 1 账本，包含 277 个 kmod、内核 APK 和同代 Kbuild 开发头。
2. **原生图形开发闭包**：`libmesa-dev`、`libglvnd-dev`、`libdrm-dev`、`libwayland-dev`、`wayland-protocols-dev`、`wayland-scanner`、`vulkan-headers`、`vulkan-loader-dev`、`libva-dev`、`libdisplay-info-dev` 与 X11/XCB 客户端 `*-dev`；
3. **原生 LLVM/Clang/LLD + SPIR-V/Glslang**：既可作为下游编译期 `NATIVE_DEV_DEPENDS`/`NATIVE_TOOL_DEPENDS`（如 Qt ShaderTools / 未来 clang 消费者），也可直接于目标机运行开发；
4. **原生 Rust 1.99.1 / Cargo + `bindgen` / `cbindgen` / `cargo-c` / `corrosion`**：直接支撑 M9 `librsvg`、`glycin`、`loupe`、`resources`、`mozjs140` 与任何新的 CMake/Meson/Cargo 离线构建，并在目标机开箱即用；
5. **完整桌面 Systemd + cgroup BPF**：为后续桌面会话、容器（`podman`/`systemd-nspawn`）、`libvirt` 与 cgroup 资源隔离提供开箱即用的 BPF 框架与全部桌面 daemon。
