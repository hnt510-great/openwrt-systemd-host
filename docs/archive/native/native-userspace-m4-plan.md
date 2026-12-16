# x86_64 OpenWrt 原生用户态构建 M4 实施总纲（索引与共享契约）

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

> 本文档是 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md#m4-router) 中 **M4（以通用 x86_64 Linux 方式实现完整可独立冷启动的 OpenWrt-systemd 纯路由系统）** 的总纲与跨阶段共享契约。参照 M3 拆册模式，各阶段详细包表、构建适配、镜像装配与 QEMU/KVM 验收细则已按 **1 总纲 + 5 分册** 拆分至 `docs/native-userspace-m4/`，便于逐阶段实施与独立验收。
>
> **前置基线（2026-12-03）**：M1 已物理退场（0 M1 包）；M2 冻结工具链 `m2-toolchain-root`（代际 `m2-966a74e5d0c4df72`，GCC 15.3.0 Stage 3 + glibc 2.44 + binutils 2.46.0 + Linux 7.3.7 UAPI）与 M3 可演化基础根 `seed-root-m3`（代际 `m3-8d2a6c8e36e5f7a2` / `m3-ddad208197fc9e8a`，主仓 `1d3d0b6329`，`feeds/packages` `0e1923d1f`，`feeds/luci` `51bc79ca02`）已验收通过并正式放行进入 M4。
>
> **状态**：**M4.0–M4.4 已全部验收通过，M4 正式关闭并放行进入 M5**。 [验收与交接记录](native-userspace-build-validation.md#m44-validation)

---

## 分阶段执行路由表（各阶段 Agent 按此只读本阶段分册）

| 执行阶段 | 独立分册（本阶段唯一主任务书） | 必读总纲锚点 | 本阶段核心目标与交接门禁 |
| :---: | --- | --- | --- |
| **M4.0**（首要目标） | [m4.0-bootable-vm-image.md](native-userspace-m4/m4.0-bootable-vm-image.md) | [策略](native-userspace-m4-plan.md#global-policies) · [契约 A](native-userspace-m4-plan.md#hybrid-image-contract) · [配置](native-userspace-m4-plan.md#m4-kconfig) · [契约 B](native-userspace-m4-plan.md#procd-systemd-contract) | 接通隔离的 OpenWrt Kconfig、原生 APK 构建与混合签名仓装配。一次编齐内核、kmod 与 GRUB2，产出首张可冷启动镜像，通过 **V0-1–V0-7** 的配置选包、`procd + systemd`、持久 `/overlay` 与 `failsafe` 实证。 |
| **M4.0 后配方收敛** | [Redo plan](native-userspace-build-redo-plan.md#native-recipe-cleanup) | [契约 D](native-userspace-m4-plan.md#m4-boundaries) | 清理已迁移用户态的旧路径，冻结历史源码基线。以隔离输出验证原生 M4.0 构建、同版本签名合仓及启动回归后进入 M4.1。 |
| **M4.1** | [m4.1-auth-apk-kernelctl.md](native-userspace-m4/m4.1-auth-apk-kernelctl.md) | [策略](native-userspace-m4-plan.md#global-policies) · [配置](native-userspace-m4-plan.md#m4-kconfig) · [契约 C](native-userspace-m4-plan.md#feature-parity-map) | 先[刷新支持 bcrypt 的 M3 种子](native-userspace-m4/m4.1-auth-apk-kernelctl.md#m41-bcrypt)，再构建 9 个认证、授权、SSH 与 HTTPS 配方。通过 **V1-1–V1-6** 验证 PAM/logind、SSH、Polkit、目标端 `apk-openssl` 离线验签和 HTTPS 请求。 |
| **M4.2** | [m4.2-router-datapath.md](native-userspace-m4/m4.2-router-datapath.md) | [策略](native-userspace-m4-plan.md#global-policies) · [契约 C](native-userspace-m4-plan.md#feature-parity-map) | 构建 16 个镜像配方和 1 个测试配方 `rp-pppoe`。交付 Full Cone NAT、`dnsmasq-full`、IPv6、非特权 PPPoE，以及 `iproute2`、`libbpf` 和 `tcpdump`。复用 M4.0 内核，在多机隔离 VM 中通过 **V2-1–V2-5**。 |
| **M4.3** | [m4.3-luci-web-rpc.md](native-userspace-m4/m4.3-luci-web-rpc.md) | [策略](native-userspace-m4-plan.md#global-policies) · [配置](native-userspace-m4-plan.md#m4-kconfig) · [契约 C](native-userspace-m4-plan.md#feature-parity-map) | 新增 11 个编译配方和 11 个纯数据配方，随配方产出三个简体中文 APK。接通 `uhttpd`、`rpcd` 和原生 `luci.mk`，消除用户态 `*/host` 双编，通过 **V3-1–V3-4** 的 Web 登录、RPC、Full Cone NAT、防火墙与 APK 管理界面实证。 |
| **M4.4** | [纯路由配置定型与 M4 总验收](native-userspace-m4/m4.4-router-profile-and-gates.md) | [策略](native-userspace-m4-plan.md#global-policies) · [契约 A](native-userspace-m4-plan.md#hybrid-image-contract) · [契约 D](native-userspace-m4-plan.md#m4-boundaries) | 固化 M4.3 已验收的配置，复用签名 APK 和既有内核资产，装配最终纯路由镜像并归档双闭包清单。同一张镜像完成 **R1–R7** 后放行 M5。 |

---

<a id="global-policies"></a>

## 1. 定位与通用 x64 Linux 策略（卸下 OpenWrt 交叉与嵌入式闪存包袱）

M4 以 [configs/x86-64-systemd-router.config](../../../configs/x86-64-systemd-router.config) 为功能基线，交付可直接在 QEMU/KVM UEFI 虚拟机冷启动运行的纯路由系统。验收范围见[功能对齐矩阵](native-userspace-m4-plan.md#feature-parity-map)和[交接边界](native-userspace-m4-plan.md#m4-boundaries)。M4 面向通用 x86_64 Linux 发行版重新梳理包结构，并完整保留本项目的 `procd + systemd` 协作架构。

### 1.1 五项核心工程策略

1. **统一 OpenSSL 3.5.9 TLS 栈，纯路由彻底移除 `libmbedtls`**：
   - M3 已交付原生 `libopenssl3`（`3.5.9-r9`）与 `libopenssl-dev`；实查纯路由内全部 TLS 消费者均已原生支持 OpenSSL：
     - 目标包管理器采用 **`apk-openssl`**（[package/system/apk/Makefile](../../../package/system/apk/Makefile) 已有定义，`-Dcrypto_backend=openssl -Durl_backend=libuclient`，`PROVIDES:=apk openwrt-kernel-policy`）；
     - `ustream-ssl` 采用 **`libustream-openssl`**（服务 `libuclient`/`uclient-fetch` 与 `uhttpd` HTTPS）；
     - `curl`/`libcurl` 采用 **`CONFIG_LIBCURL_OPENSSL=y`**（启用 HTTP/2 + zlib + zstd + IPv6 + `ca-bundle`）；
     - `systemd`、`openssh-server-pam`、`tpm2-tss`、`python3` 原本即消费 `libopenssl3`。
   - **收益**：纯路由无需再维护双套 TLS 加密库（仅 `dnsmasq-full` DNSSEC 因上游限制继续消费 `libnettle` + M3 `libgmp10`）。
2. **通用 x64 Linux 包粒度合并与标准 `-dev` 拆分**：
   - 延续 M3 合并 `coreutils`/`perl`/`python3` 的原则。方案 A 将头文件、仅供链接的符号链接和 `.pc`/CMake 开发元数据拆到签名仓的 `<lib>-dev`。按实际链接和装载关系保留运行库、PAM/ucode 模块与 TLS 插件。

   | 原交叉路由碎包/旧形态 | M4 通用 x64 Linux 新形态 | 理由与兼容说明 |
   | --- | --- | --- |
   | `apk-mbedtls` + `libmbedtls` + `libustream-mbedtls` + `libcurl` (mbedtls) | **`apk-openssl`** + **`libustream-openssl`** + **`libcurl` (OpenSSL)** | 全路由统一 OpenSSL 3.5.9；`apk-openssl` 同等提供 `apk` 与 `openwrt-kernel-policy`。 |
   | `shadow-common` + `shadow-utils` + **16 个 `shadow-*`**（依赖退场的静态 `libxcrypt`） | **单包 `shadow`**（链接 M4.1 前置修复后的 M3 `libcrypt-compat`，支持 bcrypt 与 subordinate IDs） | `passwd` 通过 alternatives 接管命令。BusyBox PAM `/bin/login` 继续提供 `login.sh` / `ttylogin` 路径。 |
   | `glib2-core` + `glib2-gmodule` + `glib2-gthread` + `glib2-gobject` + `glib2-gio` + `glib2/host` | **`glib2`**（统一运行时）+ **`glib2-utils`** + **`glib2-dev`**（含原生 `gdbus-codegen`/`glib-mkenums`/`glib-compile-resources`，留 repo） | 消除 5 个内部拆分包与 `glib2/host` 双编；直连 glibc，去掉 `libiconv-full`/`libintl-full`。 |
   | `coreutils-timeout`、`python3-*`（20 个子包） | 直接复用 M3 合并单包 **`coreutils`** 与 **`python3`**（+ `libpython3-3.14`，无 BlueZ） | 同步更新 `systemd-openwrt` `DEPENDS`（`+coreutils-timeout` → `+coreutils`）。 |
   | BusyBox 简陋 `ip` applet | 新增 **`iproute2`**（`ip-full` + `ss`，prio 300 alternatives 覆盖 BusyBox `ip`） | 通用 x64 Linux 刚需完整 `ip netns`、`ip -j`、`ss` 与高级路由诊断，直接支撑 `systemd-service-bridge-guest.py --network`。 |
   | `mtd`、`fwtool`、`usign`、`openwrt-keyring`、`urngd`、`urandom-seed` | **在原生 x64 APK+systemd 路由中退场** | `mtd`/`fwtool` 为闪存与非 systemd sysupgrade 遗产（`base-files` 在 `OPENWRT_SYSTEMD` 下已删 `fwtool.sh`/`validate_firmware_image`）；`usign`/`openwrt-keyring` 为旧 `opkg` 验签（APK 使用 `/etc/apk/keys` ECDSA 公钥）；Linux 7.3 内核 CRNG + `systemd-random-seed.service` 取代 `urngd`/`urandom-seed`。 |
   | 各类用户态 `*/host` 双编（`libjson-c/host`、`libubox/host`、`ucode/host`、`lua/host`、`glib2/host`、`luci-base/host`、`csstidy/host`、`usign/host`、`fwtool/host`） | **全部取消**，改由 `seed-root-m3` 或 `NATIVE_TOOL_DEPENDS` 叠装原生工具包（`ucode`、`lua`、`luci-build-tools`、`csstidy`、`glib2-dev`） | 彻底消除跨宿主机双编与 `STAGING_DIR_HOSTPKG` 污染。 |

3. **保留正式 PAM 版 `busybox` 作 OpenWrt 脚本兼容层，由标准 GNU/Linux 工具占优**：
   - `busybox`（启用 `CONFIG_BUSYBOX_DEFAULT_PAM=y`）保留 OpenWrt 依赖的 `/bin/login`（PAM + `-f root` 自动登录与 `ttylogin`）、`udhcpc`、`sysntpd`、`crond`（原生 `cron.service`）、failsafe `start-stop-daemon` 与 `ash`；
   - M3 `coreutils`（prio 300）、`findutils`/`sed`/`grep`/`gawk`/`tar`/`gzip`、`util-linux`（`mount-utils`/`blkid`/`swap-utils`/`partx-utils`）、`kmod`（prio 200）、`iproute2`（prio 300）、`shadow` 覆盖对应常规命令。
4. **M4.0 打通 QEMU 冷启动和 `procd + systemd` 交互，M4.1–M4.3 分层交付，M4.4 总验收。**
   - M4.0 接通 OpenWrt 内核工具链、原生用户态 APK 构建与 UEFI 镜像装配。M4.1–M4.3 增量构建认证/APK、路由数据面和 LuCI。M4.4 沿用交接产物装配最终镜像并实测。
   - **内核一次编齐、M4.0–M4.4 全程复用**。M4.0 按纯路由内核配置编好 Linux `7.3.x` `bzImage`、全部 65 个纯路由 `kmod-*`、`kernel-bundle`（`linux-image-7.3.x-1-openwrt` + `linux-image-openwrt`）与 `grub2`/`grub2-efi` 引导资产，并固化在独立 `build_dir/native-m4/kernel-tree/`。
5. **保持与 M3 一致的沙箱与增量构建**：
   - M4 全部用户态包均在 `build_dir/native-m4/` 独立阶段目录下由 `make -f native.mk -j16 NATIVE_BASE_DIR=build_dir/native-m4 NATIVE_STAGE=m4 NATIVE_ROOT_STAGE=m3 NATIVE_SEED_DIR=build_dir/native-m3` 驱动构建；
   - 单包编译时以内核只读视图挂载 `seed-root-m3`（若有基础工具缺口，通过 `make native-m3-refresh` 增量刷新底座，绝不手工改底座）；
   - M4–M9 可在同阶段或跨阶段重编同版本 APK。每批重建签名索引并从空根装配，已有根中的开发测试需要明确重装本批签名 APK。正式发布与升级留到 M10。

---

<a id="hybrid-image-contract"></a>

## 2. 共享契约 A：双轨混合构建与 QEMU UEFI 镜像装配架构

M4 首次打通“OpenWrt 内核/引导链路”与“原生用户态 APK 链路”的汇合面。**不触碰、不覆盖仓库根目录现有的 `.config`、`staging_dir/` 或 `bin/`**，所有 M4 产物均隔离在 `build_dir/native-m4/`：

```mermaid
flowchart TB
  subgraph KERNEL["轨道 1：Debian 宿主 GCC + OpenWrt 镜像工具（build_dir/native-m4/kernel-tree/，M4.0 编一次，全程复用）"]
    KT["tools/install + Debian 宿主 GCC (CONFIG_NATIVE_TOOLCHAIN=y; 宿主镜像工具: mksquashfs4/ptgen/mkfs.fat/mtools/pigz/grub2-host)"]
    KT --> LINUX["target/linux/compile -> Linux 7.3.x bzImage + 65 个纯路由 kmod-*"]
    KT --> GRUB["package/boot/grub2/compile -> boot.img / gpt-core.img / bootx64.efi + grub2/grub2-efi 资产包"]
    KT --> FW["bnx2-firmware / r8169-firmware (纯数据)"]
    LINUX --> KB["scripts/kernel-bundle.py -> linux-image-7.3.x-1-openwrt + linux-image-openwrt (使用 native-host 私钥签名)"]
  end

  subgraph USERLAND["轨道 2：原生用户态（make -f native.mk -j16，只读挂载 seed-root-m3）"]
    M2R["build_dir/native-m2/repo (32 冻结工具链 APK)"]
    M3R["build_dir/native-m3/repo (M3 运行库与工具 APK，含 python3/coreutils/openssl/util-linux)"]
    M4R["build_dir/native-m4/stages/m4/packages (M4.0–M4.4 原生用户态 APK，使用同一 native-host 私钥签名)"]
  end

  subgraph IMAGE["汇合层：scripts/native-image.py（纯离线验签组装，不触及发布/ISO）"]
    MERGE["合并 4 仓 -> build_dir/native-m4/image-repo/packages.adb<br/>(校验同一 name-version-arch 字节唯一 + 同一公钥验签)"]
    ROOTFS["native-host apk --initdb --no-scripts (严格验签，零 --allow-untrusted)<br/>-> merge-usr.py --aliases -> postinst + rc.common enable"]
    DISK["x86 EFI 镜像规则: LZ4 SquashFS + sparse GPT<br/>(p1 128 MiB FAT, p2 1024 MiB rootfs)<br/>-> grub-bios-setup -> pigz"]
    OUT["build_dir/native-m4/images/openwrt-m4.<stage>-combined-efi.img.gz<br/>(直接交付 QEMU/KVM OVMF UEFI 冷启动)"]
  end

  KB --> MERGE
  GRUB --> MERGE
  FW --> MERGE
  M2R --> MERGE
  M3R --> MERGE
  M4R --> MERGE
  MERGE --> ROOTFS --> DISK --> OUT
```

### 2.1 四项关键衔接规则

1. **统一单一信任根（同一套 `build_dir/native-host/keys/` 公私钥）**：
   - 轨道 1 产出的 `kernel`、`kmod-*`、`linux-image-*`、`linux-image-openwrt`、`grub2`/`grub2-efi`、`bnx2-firmware`/`r8169-firmware` 统一由 `build_dir/native-host/keys/private-key.pem` 签名；
   - 轨道 2 的 M2/M3/M4 原生用户态 APK 同样由该私钥签名；`base-files` 嵌入对应的 `public-key.pem` 到镜像 `/etc/apk/keys/`；
   - 装根阶段宿主 `apk` **禁止** `--allow-untrusted`，严格只信任 `build_dir/native-host/keys/public-key.pem`。
2. **按包和变体交接内核与 GRUB 产物。**
   - 轨道 1 提供已验签的内核、kmod、PC/EFI 裸机引导模块和固件。按内核账本中的包名、版本、变体及摘要满足原生构建的跨轨道依赖。镜像 APK 求解保留这些运行依赖。
   - 同一 GRUB 配方的 `none` 变体由轨道 2 原生编译，交付运行在目标系统上的 `grub2-editenv` 和 `grub2-bios-setup`。装配器使用轨道 1 的宿主工具，以及同一内核批次中的 GRUB 资产、`bzImage` 和签名内核包。
3. **扩展 `native.mk` 与 `scripts/native-root.py` 以支持独立 `build_dir/native-m4/`**：
   - 修正 `scripts/native-root.py:seed_m3_baseline()`：当 `NATIVE_SEED_DIR`（`build_dir/native-m3`）与 `NATIVE_BASE_DIR`（`build_dir/native-m4`）不同时，从 `NATIVE_SEED_DIR/repo` 预置 M3 基线元数据到 `$(NATIVE_STAGE_DIR)/staging_dir/pkginfo` 与 `staging_root`（`overlay_install` 已支持跨仓自动挂载 M2 + M3 + 本阶段仓）；
   - `native.mk` 默认保持 M3 兼容。M4 的 `defconfig`、`menuconfig` 与各阶段构建入口共同消费隔离的 `NATIVE_CONFIG`，详见下方配置契约。
4. **独立、可重复的镜像装配脚本 `scripts/native-image.py`（复用现有 OpenWrt 镜像逻辑）**：
   - 复用签名索引、APK 依赖求解和 `prepare_rootfs`。同名同架构的用户态 APK 按阶段顺序取候选，合仓保存候选字节并对新索引及全部 APK 验签。内核和用户态的包归属保持唯一。x86 走已有 GRUB EFI 模板、GPT 根分区标识和 FAT 引导布局。核对 ESP 引导内核、安装的内核包和 kmod 的代际一致。
   - 每次装根输出 `build_dir/native-m4/images/<name>.manifest.json`，记录有效配置 SHA-256、请求安装集、APK 实装包名与 SHA-256、各包来源轨道、内核代际和镜像 SHA-256。开发包与构建工具留签名仓，镜像使用仓库内受版本控制的集成资产，排除个人 `files/` overlay。

<a id="m4-kconfig"></a>

### 2.2 M4.0 起共用的 OpenWrt Kconfig 入口

- 用 `NATIVE_BUILD=1` 扫描得到的同一份 `.packageinfo`，通过现有 `scripts/package-metadata.pl config` 和 `mk` 生成包菜单与 Make 依赖。复用 OpenWrt 的目标与通用 Kconfig、`conf` 和 `mconf`，在 M4 的独立输出目录生成元数据。将 `KCONFIG_CONFIG` 指到 `NATIVE_CONFIG` 对应的有效配置，自定义构建默认使用 `build_dir/native-m4/.config`。
- M4.0–M4.3 以 `configs/native-router/m4.<阶段>.config` 记录新增选择和选项。用 `scripts/kconfig.pl + <上一阶段验收配置> <本阶段片段>` 合并到本阶段的独立配置文件，再运行 `defconfig`。M4.4 直接将 M4.3 已归一化的有效配置固化为 `configs/x86-64-native-router.config`。自定义配置使用独立工作文件。
- 沿用 `CONFIG_PACKAGE_*=y/m/n`。`y` 调度构建或复用已验收 APK 并加入镜像安装请求，`m` 供仓内按需安装，`n` 取消显式选包。归一化配置决定参与构建的包及变体，只有这些子包的运行依赖边进入原生 Make 图，源配方的编译依赖继续生效。由配方声明的 `NATIVE_DEV_DEPENDS` 与 `NATIVE_TOOL_DEPENDS` 自动产包或复用签名 APK，再叠装进沙箱。实际运行依赖由 APK 求解并记录。
- 构建和装镜像消费同一份有效配置。镜像装配器以 `--config` 读取该配置，复用包元数据和 APK 依赖求解，阶段名称仅标识产物。轨道 1 内核和 kmod 由隔离内核配置锁定，所有阶段共用同一代际。用户态选包变动可复用现成内核与 APK。
- 后续阶段使用前一阶段交接记录中的实际目录和配置。若在独立工作目录完成验收，按交接记录传入 `NATIVE_BASE_DIR`、`NATIVE_SEED_DIR`、`NATIVE_KERNEL_MANIFEST`，镜像装配显式使用对应的 `--base-dir`、`--m3-dir` 和 `--kernel-manifest`。合并签名仓包含 M4.1 验收的 bcrypt 版 `libcrypt-compat`。

---

<a id="procd-systemd-contract"></a>

## 3. 共享契约 B：`procd + systemd` 完整交互保留清单（M4.0 起硬约束）

本项目在 x86_64 上的核心架构是 **“OpenWrt preinit 挂载可写 overlay → 原生 systemd PID 1 托管全局与瞬态单元 → procd 作为非 PID 1 服务/热插拔/ubus API 守护进程”**。M4 全程必须原样保留以下 7 条交互链路，**M4.0 首张镜像即须全部打通并实证**：

| 编号 | 交互环节 | 涉及包与关键文件 | M4 必须保留的行为 |
| :---: | --- | --- | --- |
| **I1** | **Preinit → 可写 Overlay → Systemd PID 1 交接** | `procd` (`/sbin/init` + 补丁 `100`/`140`)、`base-files` (`/etc/preinit`、`/lib/preinit/{79,80,81,82,99}*`、`/etc/openwrt-systemd`)、`fstools` (`mount_root`)、`e2fsprogs` + `f2fs-tools` (`mkfs.ext4`/`mkfs.f2fs`)、`systemd-openwrt` (`openwrt-systemd-prepare`)、`kmod-fs-vfat` + `nls_{cp437,iso8859-1}` | 内核挂载只读 LZ4 SquashFS → `/sbin/init` 执行 preinit → 挂载 FAT `/boot` → `mount_root` 首次冷启动自动格式化并挂载持久可写 `/overlay` → `board_detect`/`config_generate` 生成 `/etc/config/{network,system}` → `openwrt-systemd-prepare` 校验 merged-`/usr`、`/usr/share/logd/journal-reader=journal-reader-v1`、执行 `kernelctl prepare` 与 `depmod -a` → `execv("/usr/lib/systemd/systemd")` 成为 PID 1。 |
| **I2** | **原生 Failsafe 恢复路径** | `procd` (`/sbin/init`)、`base-files` (`99_10_failsafe_login`)、`busybox` (`start-stop-daemon` + `ash`)、`grub-efi.cfg` (`failsafe=true`) | 内核命令行含 `failsafe=true` 时跳过 systemd 交接，`/sbin/init` 留在 PID 1 并拉起 failsafe 串口 shell，可手工 `mount_root` 挂载 `/overlay` 修复配置并重启回 systemd PID 1。 |
| **I3** | **systemd 托管 `ubusd` 与 `procd --systemd=units`** | `systemd`（补丁 `001`/`002`）、`ubus` (`ubusd`)、`procd`（补丁 `120`/`130`、`/usr/libexec/openwrt-cgroup`）、`systemd-openwrt` (`openwrt-ubusd.service`、`openwrt-procd.service`、`openwrt.slice`) | `openwrt-procd.service` 以 `Type=notify` 启动 `/sbin/procd --systemd=units -S`；procd 通过 systemd 私有套接字把普通服务实例注册为 `openwrt-SERVICE.slice` 下的瞬态 `openwrt-SERVICE@INSTANCE.service`（含 respawn/restart 映射）；`vrf`/`trace`/fd-passing/`ujail` console 实例回落至 `openwrt-*.scope`；PID 1 拒绝非 procd 客户端直接 start/stop/restart/reload 瞬态实例单元。 |
| **I4** | **统一 udev 热插拔转发** | `systemd-udev` (`systemd-udevd` + 审核版 `99-systemd.rules`)、`procd` (`openwrt-udev-forward` + `90-openwrt-hotplug.rules` + `/etc/hotplug-systemd.json`) | `systemd-udevd` 拥有内核 uevent 与设备节点，通过 `90-openwrt-hotplug.rules` 调用 `openwrt-udev-forward` 向 root-only `procd.udev` ubus 对象转发事件，由 `procd` 分派 `/etc/hotplug.d` 与 `/etc/rc.button`；`openwrt-procd` 启动后经 `udevadm trigger` 补齐冷插拔事件。 |
| **I5** | **OpenWrt RC 序列与网络就绪门控** | `systemd-openwrt` (`openwrt-services.service`、`openwrt-rcS`、`openwrt-network-wait-online.service`)、`netifd`、`coreutils` (`timeout`)、`jsonfilter` | `openwrt-services.service` 按 `/etc/rc.d/S*` 顺序启动 OpenWrt 服务（跳过由原生 unit 接管的 `dbus`/`sshd`/`umount`），关闭时以 `timeout -s TERM 25` 执行 `K*`；`openwrt-network-wait-online.service` 持有 `network-online.target` 直至 `netifd` 拉起静态本地接口。 |
| **I6** | **`systemctl openwrt@NAME` 服务桥接** | `systemd`（补丁 `001-openwrt-service-controls.patch`）、`systemd-openwrt-services` (`openwrt-service-bridge` + `service-kinds`) | `systemctl start|stop|restart|reload|enable|disable|status openwrt@NAME.service` 映射至 `/etc/init.d/NAME`，保持 procd 生命周期与 UCI 触发器，`ubusd` 崩溃重启后自动重连不杀服务，非 root 用户仅可查状态不可执行变更。 |
| **I7** | **统一 Journald 主日志与兼容 `logd` + 并行内核保护** | `ubox` (`logd` 开启 `-DOPENWRT_SYSTEMD=ON`，写 `journal-reader-v1`)、`systemd-openwrt` (`journal.mount` 持久化至 `/srv/journal`、`openwrt-journal-rotate.timer`、`20-kmod-depmod` APK 钩子)、`openwrt-kernel-upgrade` (`kernelctl` + `openwrt-kernel-boot.service`) | `journald` 作为系统唯一主日志（持久化到 `/srv/journal`），`logd`/`logread` 只读对接 journal；`kernelctl` 管理平行内核代际与 GRUB 3 次启动计数。 |

---

<a id="feature-parity-map"></a>

## 4. 共享契约 C：纯路由功能对齐矩阵（对标 `configs/x86-64-systemd-router.config`）

下表列出 M4 验收范围内各功能域的原生落位。

| 功能域 | 旧交叉纯路由包集合 | M4 通用 x64 原生落位 | 所属阶段 |
| --- | --- | --- | :---: |
| **Linux 7.3 内核、驱动与并行内核管理** | Linux 7.3 + 65 `kmod-*` + `bnx2/r8169-firmware` + `grub2*` + `openwrt-kernel-upgrade` + `kmod` + `e2fsprogs` + `mkf2fs` + `python3-*` (20 包) | 轨道 1 一次性构建 Linux 7.3 + 65 `kmod-*` + `kernel-bundle` + `grub2`/`grub2-efi` 资产 + 固件；轨道 2 原生 `kmod`/`e2fsprogs`/`f2fs-tools`/`grub2-editenv`/`grub2-bios-setup`/`openwrt-kernel-upgrade` + 复用 M3 单包 `python3` | **M4.0** |
| **Preinit、Systemd PID 1、udev 与 Procd 交互** | `base-files` + `fstools` + `systemd*` + `procd*` + `ubus*` + `uci` + `ucode*` + `ubox`/`logd`/`getrandom` + `libubox*` + `jsonfilter` + `systemd-openwrt*` + `busybox` (PAM) + `netifd` + `dbus` | 全量原生编译并保留共享契约 B 的交互。`systemd-openwrt` 解耦 `polkit`/`openssh` 强依赖后在 M4.0 完成冷启动验证。 | **M4.0** |
| **目标端 APK 包管理器与事务恢复** | `apk-mbedtls` + `libmbedtls` + `libustream-mbedtls` + `libuclient` + `uclient-fetch` | 原生 **`apk-openssl`**（统一 OpenSSL 3.5.9）+ **`libustream-openssl`** + `libuclient` + `uclient-fetch`（`@wget-any`），含完整事务日志 `0108` 与内核保留补丁 | **M4.0**（M4.1 深度验收） |
| **多用户、PAM、授权、SSH 与 HTTPS 客户端** | `shadow-*` (18 包) + `sudo` + `openssh-{keygen,server-pam,sftp-server}` + `glib2-*` (5 包) + `libduktape` + `polkit` + `ca-bundle` + `libnghttp2` + `curl` (mbedtls) | 合并单包 **`shadow`**（链接支持 bcrypt 的 M3 `libcrypt-compat`）+ `sudo` + `openssh-{keygen,server-pam,sftp-server,client}` + 合并 **`glib2`** + `libduktape` + `polkit` + `ca-bundle` + `libnghttp2` + **`curl` (OpenSSL)** | **M4.1** |
| **防火墙、NAT、DNS/DHCP、IPv6、PPPoE 与诊断** | `firewall4` + `nftables-json` + `libnftnl` + `libmnl` + `jansson` + `dnsmasq-full` + `libnettle` + `libnetfilter-conntrack` + `libnfnetlink` + `odhcpd-ipv6only` + `odhcp6c` + `ppp` + `ppp-mod-pppoe` + `libpcap` + `tcpdump` | 全量原生编译，保留 Full Cone NAT、LAN 发现 `notrack`、`dnsmasq` `nftset` netlink 与非特权 `ujail` `pppd`。新增 `ip-full`、`ss` 和 `libbpf`。`rp-pppoe` 留仓供 VM 的 PPPoE AC 验证。见 [M4.2 依赖与内核复用方案](native-userspace-m4/m4.2-router-datapath.md#m42-dependencies)。 | **M4.2** |
| **LuCI Web 管理界面与 RPC** | `uhttpd` + `uhttpd-mod-ubus` + `rpcd` + `rpcd-mod-{file,iwinfo,ucode,luci,rrdns}` + `libiwinfo*` + `cgi-io` + `liblucihttp*` + `ucode-mod-html` + `luci*` + `zh-cn` i18n | 以 `luci-build-tools`、`csstidy` 和现有原生 `ucode` 消除 `luci.mk` 的宿主双编。`luci-build-tools` 和 `csstidy` 留仓，`ucode` 同时提供目标运行时。保留 Full Cone NAT UI 和简体中文。见 [M4.3 依赖与迁移方案](native-userspace-m4/m4.3-luci-web-rpc.md#m43-dependencies)。 | **M4.3** |

---

<a id="m4-boundaries"></a>

## 5. 共享契约 D：M4 明确排除项与交接边界

以下内容明确**不在 M4 实施范围内**：

1. **绝不纳入 BlueZ / Bluetooth 及任何图形栈**：不含 `bluez`、`kmod-bluetooth`、`video-support`、`kmod-drm-*`、`mesa`、`wayland`、`xorg`、`qt6`、`gtk`、`gnome`、`plasma`（全量 277 kmod 驱动从 M5 接入，图形用户态底座从 M6 开始）。M3 已交付的 `python3` 已关闭蓝牙支持。
2. **不做 LAN APK Feed 正式发布与离线安装 ISO**：不执行 `scripts/publish-changed-feeds.sh`、`scripts/build-and-publish.sh` 或 `CONFIG_INSTALLER_ISO_IMAGES=y`（统一留待 M10 正式发行阶段）。M4 只产出供 QEMU/KVM 直接验证的 `*-combined-efi.img.gz` 与本地签名仓 `build_dir/native-m4/image-repo/`。
3. **使用原生入口与独立输出**：M4 用户态经 `native.mk` 构建，顶层默认 `Makefile` 收敛与 `native.mk` 退役在 M5.0 接入。M4 期间保留根工作 `.config`。主仓和改动的 feed 在各自 `openwrt_native_build` 分支提交纯原生用户态配方。共享扫描、Track 1 与宿主打包工具继续使用各自的现有构建入口。
4. **构建依赖留在签名仓。** `seed-root-m3` 保持方案 A 的构建工具底座。M4 新增的编译期工具（如 `lua`、`luci-build-tools`、`csstidy`）与开发包通过 `NATIVE_TOOL_DEPENDS` / `NATIVE_DEV_DEPENDS` 按需只读叠装。
5. **Systemd cgroup BPF 留待 [后续独立任务](native-userspace-build-redo-plan.md#post-m4-bpf)。** M4 沿用 `CONFIG_BPF_TOOLCHAIN_NONE=y` 和已有 `systemd` APK。继续复用 M4.2 的 `libbpf`、`libbpf-dev` 和 Track 1 内核能力。

---

## 6. M4 最终交付产物与放行条件总览

当 M4.0（**V0-1–V0-7**）→ M4.1（**V1-1–V1-6**）→ M4.2（**V2-1–V2-5**）→ M4.3（**V3-1–V3-4**）逐关通过，且 M4.4 对最终单批纯路由镜像完成 **R1–R7** 全项实测闭环后，正式放行进入 **M5**：

1. **双轨混合组装基础设施**：扩展后的 `native.mk`、`scripts/native-root.py`、`scripts/native-image.py` 与 `feeds/luci/luci.mk` 原生适配，包含从 M4.0 起可运行的隔离 Kconfig、按配置构建与装配入口；
2. **原生纯路由配方与配置**：约 67 个纯原生路由配方，按实际依赖拆出标准 `*-dev`（主仓、`feeds/packages`、`feeds/luci` 独立提交并记录可恢复的精确提交），以及定型的 `configs/x86-64-native-router.config`；
3. **可追溯产物与双闭包账本**：`build_dir/native-m4/images/openwrt-m4-router-combined-efi.img.gz`、`build_dir/native-m4/image-repo/` 签名仓与 `m4-manifest.json`（构建闭包、镜像实装集、旧→新包迁移映射、内核代际与逐包 SHA-256）；
4. **实测证据**：[docs/native-userspace-build-validation.md](native-userspace-build-validation.md) 中的 M4.0–M4.4 验证矩阵与 `/srv/openwrt-validation/native-userspace-m4-YYYYMMDD/` 外部原始日志（串口、journal、VM 验收 JSON 与包溯源报告）。
