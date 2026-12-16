# x86_64 OpenWrt 原生用户态构建 M3 实施总纲（索引与共享契约）

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

> 本文档是 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md#m3-build-tools) 中 **M3（原生构建完整构建环境、建立完整 Shell 环境、彻底退场 M1，并交付可演化基础根 `seed-root-m3`）** 的总纲与跨阶段共享契约。为便于多 Agent 分波次精准执行、避免上下文噪音与越界修改，各阶段详细包表、实施步骤与验收细则已按 **1 总纲 + 4 分册** 拆分至 `docs/native-userspace-m3/`，**内容 0 删减**。
>
> **基线核对日期**：2026-12-02（主仓 `72dc6b1a68`，`feeds/packages` `73038e1e6`，宿主机内核 `Linux 7.3.6+deb14-amd64`，`bubblewrap 0.13.1`，已放行 M2 工具链底座 `m2-toolchain-root` 代际 `m2-966a74e5d0c4df72`、`root_tree_sha256=e476d76214de34be559392bab141cb19a239df8049aef23ccf4be496074f28de`）。
>
> **状态**：**M3（M3.0–M3.3）已全部验收通过并正式放行进入 M4（2026-12-03，主仓 `35ff0f2acd`，`feeds/packages` `0e1923d1f`，`seed-root-m3` 代际 `m3-ddad208197fc9e8a`）**——M1 已物理退场（0 M1 包），P1–P7 与无-M1 状态下 **G1–G7** 全项实测通过，完整实测矩阵与证据索引见 [native-userspace-build-validation.md](native-userspace-build-validation.md) 与 `/srv/openwrt-validation/native-userspace-m3-20261203/`。

---

## 分阶段执行路由表（各波次 Agent 按此只读本阶段分册）

| 执行阶段 | 独立分册（本阶段唯一主任务书） | 必读总纲锚点 | 本阶段核心目标与交接门禁 |
| :---: | --- | --- | --- |
| **M3.0**（已放行） | [m3.0-pipeline-validation.md](native-userspace-m3/m3.0-pipeline-validation.md) | [契约 A](native-userspace-m3-plan.md#shell-contract) · [契约 B](native-userspace-m3-plan.md#make-apk-bridge) | 过渡根装配 + `native.mk` 桥接 + 5 个试点包（`attr`/`acl`/`sed`/`pcre2`/`grep`），**P1–P7 与复审闭环已通过（`6ced4d418f` / `0365ab691`），放行进入 M3.1**。 |
| **M3.1**（已放行） | [m3.1-host-and-wave1.md](native-userspace-m3/m3.1-host-and-wave1.md) | [策略](native-userspace-m3-plan.md#global-policies) · [契约 A](native-userspace-m3-plan.md#shell-contract) · [契约 C](native-userspace-m3-plan.md#scope-boundaries) | 剥离 `build_dir/native-host/` + Wave 1a/1b 全部 37 配方 → 装零-M1 `m3-wave1-root` → **`make native-retire-m1` 先隔离实证再物理删除 M1（~20.3 GiB）与过渡根**（`61cf034520` / `ef36e7f8b`）。 |
| **M3.2**（已放行） | [m3.2-builders-and-wave2.md](native-userspace-m3/m3.2-builders-and-wave2.md) | [策略](native-userspace-m3-plan.md#global-policies) · [契约 B](native-userspace-m3-plan.md#make-apk-bridge) | 在 M1 物理不存在的环境中完成 4 大构建器薄适配 + Wave 2a–2d 全 27 配方 → 装可演化 `seed-root-m3` 与 `make native-m3-refresh`（`35ff0f2acd` / `0e1923d1f`）。 |
| **M3.3**（已放行） | [m3.3-retire-m1-and-gates.md](native-userspace-m3/m3.3-retire-m1-and-gates.md) | [契约 A](native-userspace-m3-plan.md#shell-contract) · [契约 C](native-userspace-m3-plan.md#scope-boundaries) | 无-M1 退场复验 + 用现有命令跑通 **G1–G7** 朴素验收 + 证据归档至 `/srv/openwrt-validation/native-userspace-m3-20261203/`，**正式放行进入 M4**。 |

---

<a id="global-policies"></a>

## 1. 定位与已定稿四项核心策略

M3 承接已放行的零-M1 原生工具链 `m2-toolchain-root`（GCC 15.3.0 Stage 3 + glibc 2.44 + binutils 2.46.0 + Linux 7.3.7 UAPI + zlib + libzstd + make + pkgconf），达成 5 项核心工程目标：

1. 建立完整的原生 GNU/Bash Shell 环境与确定性 `builder (1000:1000)` 非特权沙箱契约；
2. 一次性原生构建通盘支撑 M4–M8（实查覆盖 710 个目标配方 / 1,351 个包闭包）所需的全部基础库、GNU 工具、解释器、代码生成器、Autotools 宏生态、CMake/Meson/Ninja 与 PEP 517 打包链；
3. 将宿主侧最小打包工具、签名密钥与基线配置从 `build_dir/native-seed` 彻底剥离独立至 `build_dir/native-host/`，实现 **M1 资产 100% 物理退场（回收 ~20.3 GiB）**；
4. 直接复用 OpenWrt 原有 Make 依赖图（`include/scan.mk` + `scripts/package-metadata.pl` + `package/Makefile` + `make -j16`），打通其与原生签名 APK 仓、包级只读 OverlayFS 叠装（含 `dev-closure.d` 完整 `-dev` 闭包与顶层 FIFO jobserver 透传）及精准增量重编（`.dev-hash` / `flags.stamp`）的衔接（**先以 M3.0 5 个真实包跑通整条生产线，再批量铺开数百个包**）；
5. 交付 **可维护升级、不冻结的基础构建根 `seed-root-m3`**（方案 A：严格不预装非 libc `-dev` 头文件；磁盘目录可经 `make native-m3-refresh` 持续演化，仅在单包编译进入 `bwrap` 沙箱时以只读视图挂载防并发污染）。

### 1.1 四项核心策略

1. **M3 起不冻结基础环境（`seed-root-m3` 本身可维护可升级，仅包编译沙箱内以只读视图挂载）**：
   - **磁盘目录可维护演化（不冻结、不锁只读权限）**：`seed-root-m3` 不像 M1/M2 那样冻结或 `chmod a-w` 锁死；后续 M4–M8 若发现缺少构建工具、宏、库或编译 flag，可直接修改对应配方或新增条目，通过 `make native-m3-refresh`（宿主 `apk`）增量升级或增补包并原子切换新代际 `seed-root-m3`（支持失败回滚），且不引发已有下游全仓重编；
   - **沙箱运行期只读视图挂载（并发与单包隔离）**：在 `make -j16` 编译任何下游软件包时，`bwrap` 仍以 `--ro-bind` / `--ro-overlay` 方式将 `seed-root-m3` 挂载为只读视图（沙箱内写 `/` 返回内核 `EROFS`），防止包构建写脏公共根，同时保持方案 A 洁净边界（不预装非 libc `-dev` 头，杜绝 M4–M8 静默探测未声明库依赖）。
2. **Native Build 为全新版本，不再背负 OpenWrt 交叉编译兼容包袱**：
   - 用户态原生版本不再保留交叉 `Build/InstallDev`、全局 `STAGING_DIR` 拷贝、`*/host` 双编、交叉 `ac_cv_*` 猜值、`hostperl-wrapper`、宿主机 `autoreconf` 钩子、大杂烩 `native-libs-dev` 或预编译 `cmake-bin`；
   - 保留既有边界：Linux 7.3 内核、外部 kmod、`kernel-dev-headers`、内核/BPF 宿主工具（`llvm-bpf` + `bpftool/host`）、宿主 APK 签名与镜像/ISO 组装沿用既有路径。
3. **包粒度合理合并与彻底按库拆分（直接更新 `DEPENDS` 与纯路由/桌面 `.config`，不堆砌大量历史虚拟 `PROVIDES`）**：
   - **合并过度碎裂的历史小包**：

     | 原 OpenWrt 碎包形态 | Native 新版本合并形态 | 合并理由 |
     | --- | --- | --- |
     | `coreutils` + **103 个** `coreutils-<applet>` | **1 个 `coreutils`**（完整 GNU 工具 + `libstdbuf.so`，保留 prio `300` `ALTERNATIVES`） | 桌面配置已全选 103 个；保留 alternatives 优先级后仍与纯路由 BusyBox 和平共存；直接更新 `.config` 与配方 `DEPENDS`。 |
     | `perl` + **111 个** `perlbase-*` | **`perl`**（完整标准库含 `GDBM_File`，不含 `DB_File`/`NDBM_File`/`ODBM_File`）+ **`perl-dev`**（仅留 repo） | 彻底消灭 Autoconf/Automake/OpenSSL/libX11/KF6/libvirt/Samba4 频繁缺 `perlbase-*` 的问题。 |
     | `python3` + **22 个** `python3-*` + **21 个** `*-src`（44 包） | **`libpython3`** + **`python3`**（解释器 + 完整标准库含 `_ssl`/`_hashlib`/`_sqlite3`/`_dbm`/`_gdbm`/`_uuid`/`_decimal`，保留 `.py`+`.pyc` 不拆 `-src`）+ **`python3-dev`**（仅留 repo） | 纯路由与桌面均已整套选择 `python3`；M3 提前备齐 OpenSSL/SQLite/GDBM/`libuuid` 后一步到位编出完整标准库 Python（仅关闭 `bluez`/`_tkinter`/`nis`），M4 不必拆包或重编 Python；保留 `.py` 彻底消除跨宿主字节码剥离脆弱性与 21 个 `-src` 碎包。 |
     | `findutils` + `findutils-{find,xargs,locate}` | **`findutils`**（含 `find` + `xargs`，prio `300` alternatives）；`findutils-locate` 独立可选留 repo | 去掉空壳 meta 包，`locate` 不入底座。 |
     | `xz-utils` + `liblzma` + `xz` | **`liblzma`** + **`liblzma-dev`** + **`xz`** | 去掉空壳 `xz-utils`，补齐标准 `-dev`。 |
     | `bzip2` + `libbz2` | **`libbz2`** + **`libbz2-dev`** + **`bzip2`**（补齐 `bunzip2`/`bzcat`） | 补齐标准 `-dev` 与常规解压软链。 |
     | `package/libs/libtool` (`2.5.4`) 与 `libtool-bin` (`2.4.6`) 分裂 | 统一 **`libtool 2.5.4`** 单配方产出 **`libtool`**（`libtoolize`/`*.m4`/`build-aux`）+ **`libltdl`** + **`libltdl-dev`** | 淘汰过时 2.4.6，一套源码对齐 `tools/libtool`。 |
     | `feeds/packages/devel/automake` (`1.16.5`) | 直接采用 `dl/` 已锁定的 **`automake 1.18.1`** | 对齐当前宿主工具版本，避免新上游包拒绝 1.16.5。 |
     | `package/custom/cmake-bin` (`4.5.1`) | 从 `dl/cmake-4.4.3.tar.gz` 源码自举正式 **`cmake`** | 全链路源码原生可控，取代预编译二进制包。 |

   - **彻底按库拆分 runtime / `-dev` / CLI（逐步淘汰 `native-libs-dev`）**：
     - 每个库运行包仅包含带 SOVERSION 的 `lib*.so.<N>*`（修正 `libreadline`/`libattr`/`libacl`/`libcap` 原配方用 `*.so*` 把未版本化 `.so` 打入运行包的缺陷）；
     - 独立 `<lib>-dev` 独占 `/usr/include/*`、未版本化 `lib*.so`、`/usr/lib/pkgconfig/*.pc`、CMake `*Config.cmake` 与必要静态库，**仅留签名仓、严禁装入 `seed-root-m3`**。
4. **纯 glibc 原生减负（已确认）**：
   - 不纳入 musl 专用 `libxcrypt` 静态包（使用 `libcrypt-compat` + `libcrypt-compat-dev`）；
   - 不纳入 `libiconv-full`（glibc `libc.so.6` 与 `libc-dev` 已完整提供 `iconv()` 与 `/usr/include/iconv.h`）；
   - **`gettext` 直连 glibc（`--without-included-gettext`），不再产出 `libintl-full`**，直接消费 `libc.so.6` 与 `/usr/include/libintl.h`，彻底消除双头冲突。

---

<a id="shell-contract"></a>

## 2. 共享契约 A：正式原生 Shell 与确定性沙箱规范

当前 `m2-toolchain-root` 仅含 27 个工具链包（无 `/bin/sh`、无 `bash`、无 GNU 工具、无 `/etc/passwd`/`/etc/group`/`/etc/shells`、无 `terminfo`）。过渡根装配细节见 [M3.0 分册 §1](native-userspace-m3/m3.0-pipeline-validation.md#bootstrap-root)；`m3-wave1-root` 与最终 `seed-root-m3` 统一执行以下契约：

| 契约项 | 具体落地规范 | 解决的问题 |
| --- | --- | --- |
| **Shell 入口** | 原生 `bash 5.3`（`--enable-readline --with-curses --enable-job-control --enable-direxpand-default --without-bash-malloc`）；`/usr/bin/sh -> bash`（merged-`/usr` 下 `/bin/sh`、`/bin/bash` 均指向 `/usr/bin/bash`）；`/etc/shells` 登记 4 条路径。 | 完整 POSIX/Bash 行为，0 BusyBox 依赖。 |
| **GNU Alternatives** | 装根时解析 `/usr/lib/apk/packages/*.alternatives`（prio 300：`coreutils`、`sed`、`grep`/`egrep`/`fgrep`、`find`/`xargs`、`tar`、`gzip`/`gunzip`/`zcat`、`xz`/`unxz`/`xzcat`、`which`、`patch`、`less`；prio 200：`diff`/`cmp`、`awk -> gawk`、`strings -> binutils-strings`）；补齐 `bzip2`/`bunzip2`/`bzcat`。 | 全部标准 GNU 命令位于 `/usr/bin` 且 APK 归属清晰。 |
| **确定性 `builder` 身份** | 编译与 Shell 沙箱统一使用 **`bwrap --unshare-user --uid 1000 --gid 1000 --unshare-net`**；根内固化静态 `/etc/passwd`（`root:0:0`、`builder:1000:1000:OpenWrt Native Builder:/work:/usr/bin/bash`、`nobody:65534:65534`）与 `/etc/group`（`root:0`、`builder:1000`、`nogroup:65534`）。宿主侧 `scripts/native-run.py --apk-overlay-install`（调用宿主 `apk`）保持 `--uid 0 --gid 0` 以保证包文件 `root:root` 属主。 | 零宿主机 UID/用户名泄漏；`whoami`/`id`/`getpwuid()` 正常；非 root UID 自动满足 GNU `configure` 检查无需 `FORCE_UNSAFE_CONFIGURE=1`；`/work` 映射宿主当前用户全可写，`/` 仍由内核强制 `EROFS` 只读。 |
| **静态名称解析与 Locale** | 继承 M2 `libc` 的 `/etc/nsswitch.conf`，写入 `/etc/hosts`（`127.0.0.1 localhost`、`::1 localhost`）；装入 M2 `glibc-locale-utf8`（`C.utf8`/`en_US.utf8`/`zh_CN.utf8`）与 M3 `terminfo`。非交互默认 `LANG=C`、`LC_ALL=C`、`TZ=UTC`、`TERM=dumb`、清空 `ENV`/`BASH_ENV`；按需支持 `LC_ALL=C.UTF-8`。 | 满足 Python 3.14 PEP 538、Meson、gettext UTF-8/ITS 与回环测试，同时保持 `--unshare-net` 断网。 |
| **交互 `make native-shell`** | [include/toplevel.mk](../../../include/toplevel.mk) 与 [scripts/native-run.py](../../../scripts/native-run.py) 扩展 `--stage m1\|m2\|m3`（M3 就绪后默认 `m3`），支持 `--overlay-pkg <pkg>` 临时叠装 `-dev` 包排障、`PS1='[native-m3 \w]$ '` 及白名单 `TERM` 透传。 | 日常交互排障、验证 `.pc`/头文件与单包复现。 |

---

<a id="make-apk-bridge"></a>

## 3. 共享契约 B：OpenWrt Make 依赖图与原生 APK/OverlayFS 衔接架构

**核心原则：绝不另造一套 Python 调度器替代 Make。** 直接复用 OpenWrt 既有的 `include/scan.mk` → `scripts/package-metadata.pl mk`（`tmp/.packagedeps`）→ `package/Makefile` + `include/subdir.mk` → **GNU Make `-j16` + jobserver** 驱动全部包依赖排序与并行构建，只在“包编译产出 → 本地签名 APK 仓 → 下游 `-dev` / 本波工具只读叠装”这一衔接面做最薄的桥接：

```mermaid
flowchart LR
  subgraph MK["OpenWrt 原生 Make 依赖图 (make -f native.mk -j16)"]
    SCAN["include/scan.mk (隔离 TMP_DIR, DUMP=1 NATIVE_BUILD=1)"] --> DEPS["package-metadata.pl mk -> tmp/.packagedeps"]
    DEPS --> SUB["package/Makefile + include/subdir.mk (GNU Make -j16 调度)"]
  end

  subgraph SEAM["每包薄衔接层 (include/native-package.mk, 状态目录独立于 PKG_BUILD_DIR)"]
    direction TB
    OVL["NATIVE_PKG_STATE_DIR/overlay/.installed<br/>(LOCK_SH 读 packages.adb, native-run.py --apk-overlay-install 调用宿主 apk 统一叠装 NATIVE_DEV_DEPENDS + NATIVE_TOOL_DEPENDS 并生成 dev-closure.d)"]
    FLG["NATIVE_PKG_STATE_DIR/flags.stamp<br/>(内容寻址单包 flags/profile)"]
    DEV["PKG_INFO_DIR/dep.dev-hash<br/>(内容寻址 -dev 闭包摘要)"]
    ABI["PKG_INFO_DIR/dep.{version,sonames,private}<br/>(OpenWrt 既有 ABI/SONAME 机制)"]
    IDX["原子刷新 packages.adb (LOCK_EX .repo-index.flock)"]
  end

  SUB -->|"先编 B/compile + 透传 FIFO jobserver"| IDX
  DEV -->|"直接 + dev-closure.d 传递闭包"| OVL
  OVL --> CFG["STAMP_CONFIGURED"]
  FLG --> CFG
  ABI --> PREP["STAMP_PREPARED"]
  PREP --> CFG --> BUILT["STAMP_BUILT (bwrap --ro-overlay / + FIFO jobserver)"] --> PACK["PACK_pkg (apk mkpkg 签名) + 写 .dev-hash"] --> IDX
```

### 3.1 OpenWrt 现有 Make 图与原生 APK 环境的 5 处衔接点

1. **隔离原生元数据的薄入口（`native.mk`）**：
   - 新增顶层薄入口 `native.mk`（由 `make -f native.mk -j16 package/<X>/compile` 或包装目标 `make native-build` 调用），持有一把顶层 `checkout-lock.py`（所有 `-j16` 子进程经 `OPENWRT_CHECKOUT_LOCK_FD` 继承复用，零自锁）；
   - 将 `TMP_DIR` 隔离至 `$(NATIVE_STAGE_DIR)/tmp`（不污染现有交叉 `tmp/`）：放行 `include/scan.mk`（将 `TMP_DIR:=$(TOPDIR)/tmp` 改为 `TMP_DIR?=$(TOPDIR)/tmp` 并在 `TMP_DIR != $(TOPDIR)/tmp` 时允许 `NATIVE_BUILD=1`）以 `DUMP=1 NATIVE_BUILD=1` 扫描配方生成隔离的 `.packageinfo` 与 `.packagedeps`，再直接复用 `$(TMP_DIR)/.packagedeps` + `include/subdir.mk`（或在加载 `package/Makefile` 时显式屏蔽交叉 `$(curdir)//compile` 边，避免拉起 `package/system/apk/host/compile`）展开所有 `package/<path>/compile` 目标；
   - **屏蔽 M2 已供给基线与交叉 `*/host` 边**：`m2-toolchain-repo` 已提供的 32 个包（`libc`/`gcc`/`binutils`/`zlib`/`libzstd`/`make`/`pkgconf`/`linux-uapi-headers` 等）由初始化脚本预写入原生 `$(PKG_INFO_DIR)/*.{version,sonames,provides,dev-hash}` 与 `$(STAGING_DIR_ROOT)`，并在 `native.mk` 中标记为已满足（不触发交叉 `package/libs/toolchain/compile`）；原生配方中 `*/host` 构建依赖按 `ifneq ($(NATIVE_BUILD),1)` 屏蔽（仅保留内核/BPF 等确需宿主的显式工具）。
2. **包编译完成 → 原子刷新本地签名索引（`.repo-index.flock`）**：
   - 每个包完成 `apk mkpkg` 签名产出后，仅当新旧 APK 列表或内容有变化时，在 `$(NATIVE_STAGE_DIR)/.repo-index.flock`（`LOCK_EX`）保护下向 `packages.adb.tmp` 生成签名索引并 `os.replace` 原子切换至 `$(PACKAGE_DIR)/packages.adb`；
   - 下游消费者装配叠层时以共享锁（`LOCK_SH`）读取 `packages.adb` 与不可变 `.apk` 文件，保证 `make -j16` 多路并发读写零竞态、零半成品索引暴露。
3. **独立包状态目录、`-dev`/本波构建工具统一叠装与传递 `-dev` 闭包跟踪**：
   - **彻底避开 `STAMP_PREPARED` 删目录竞态**：[include/package.mk:273-286](../../../include/package.mk#L273-L286) 中 `$(STAMP_PREPARED)` 会执行 `rm -rf $(PKG_BUILD_DIR)` 且在 `-j16` 下与 `$(STAMP_CONFIGURED_DEPENDS)` 并发执行。因此**严禁**把 `.installed` 或 `flags.stamp` 放入 `$(PKG_BUILD_DIR)`，统一放在平级独立状态目录 **`$(NATIVE_PKG_STATE_DIR)`**（`$(NATIVE_STAGE_DIR)/pkg-state/$(PKG_NAME)$(if $(BUILD_VARIANT),-$(BUILD_VARIANT))`，由 `clean` 显式清理），与源码解压目录完全正交；
   - **统一叠装 `-dev` 与本波构建工具（解决 Wave 2 工具进沙箱）**：
     - 打包任何 `-dev` APK 后，按 `IDIR_<pkg>` 内已安装文件的确定性 `(路径, 权限/软链目标, SHA-256)` 列表经 `cmp -s` 原子写入 `$(PKG_INFO_DIR)/<pkg>.dev-hash`（忽略时间戳与重签字节）；
     - 配方中声明 `NATIVE_DEV_DEPENDS`（开发库，如 `acl` 声明 `libattr-dev`、`sed` 声明 `libacl-dev`）与 `NATIVE_TOOL_DEPENDS`（尚未进入底座的本波新产构建工具，如 Wave 2 中 `ninja` 声明 `python3`、`cmake` 声明 `ninja`、`libxml2` 声明 `cmake ninja`），两者合并为 `NATIVE_OVERLAY_PACKAGES := $(sort $(NATIVE_DEV_DEPENDS) $(NATIVE_TOOL_DEPENDS))` 交给同一个 `scripts/native-run.py --apk-overlay-install`（内部调用宿主 `apk`）入口装入 `$(NATIVE_PKG_STATE_DIR)/overlay/upper`；
   - **自动跟踪实际装入的完整 `-dev` 传递闭包（防漏掉传递头文件变更）**：
     - 叠装完成后，脚本读取叠层 APK DB（`lib/apk/db/installed`）中实际装入的**全部 `-dev` 包闭包**（例如 `sed` 直接声明 `libacl-dev`，APK 传递装入 `libattr-dev`，闭包即 `{libacl-dev, libattr-dev}`），生成标准 Make 依赖文件 **`$(NATIVE_PKG_STATE_DIR)/overlay/dev-closure.d`** 并由 `include/native-package.mk` 自动 `-include`（同 `gcc -MMD` 机制；工具就绪标志使用 `include/package-pack.mk` 对所有打包目标必生成且含别名的 `$(PKG_INFO_DIR)/<t>.provides`，而非仅在设置 `ABI_VERSION` 时才生成的 `.version`）：
       ```makefile
       NATIVE_PKG_STATE_DIR := $(NATIVE_STAGE_DIR)/pkg-state/$(PKG_NAME)$(if $(BUILD_VARIANT),-$(BUILD_VARIANT))
       NATIVE_OVERLAY_INSTALLED := $(NATIVE_PKG_STATE_DIR)/overlay/.installed
       NATIVE_OVERLAY_DEPS_FILE := $(NATIVE_PKG_STATE_DIR)/overlay/dev-closure.d
       NATIVE_DEV_HASHES := $(foreach d,$(NATIVE_DEV_DEPENDS),$(PKG_INFO_DIR)/$(d).dev-hash)
       NATIVE_TOOL_STAMP_REQS := $(foreach t,$(NATIVE_TOOL_DEPENDS),$(PKG_INFO_DIR)/$(t).provides)
       -include $(NATIVE_OVERLAY_DEPS_FILE)
       $(NATIVE_OVERLAY_INSTALLED): $(NATIVE_DEV_HASHES) | $(NATIVE_TOOL_STAMP_REQS)
           # LOCK_SH 下用 scripts/native-run.py --apk-overlay-install（调用宿主 apk）装入 NATIVE_OVERLAY_PACKAGES 传递闭包
           # 写出 dev-closure.d：$(NATIVE_OVERLAY_INSTALLED): $(foreach d,<实际装入的全部 -dev 闭包>,$(PKG_INFO_DIR)/$(d).dev-hash)
           # 仅当合并闭包内容摘要变化（或首次/叠层包列表变化）时刷新 .installed mtime
       STAMP_CONFIGURED_DEPENDS += $(if $(NATIVE_OVERLAY_PACKAGES),$(NATIVE_OVERLAY_INSTALLED))
       ```
     - 编译期间以 `bwrap --overlay-src <基础根> --overlay-src $(NATIVE_PKG_STATE_DIR)/overlay/upper --ro-overlay /` 以只读视图挂载，**不把所有 `-dev` 预装进基础根**；每个包独享私有叠层，互相零污染。
4. **单包配置/Flags 变化与工具升级零风暴（4 层精准重编边界）**：
   - **行为等价的基础工具维护性升级（`NATIVE_TOOL_DEPENDS` / 底座工具）**：对 `NATIVE_TOOL_DEPENDS` 仅使用 order-only `|` 控制冷构建就绪顺序（并在 `overlay-spec.stamp` 仅记录包名列表而非工具版本），**严禁把 `seed-root-m3` 摘要、`packages.adb` 摘要或通用工具版本写入任何下游 stamp 或 `.pack-key`** → 行为等价地升级 `coreutils` 或向底座补充无关工具时，已有产物 **0 级联重编**；若某工具升级确实改变了生成代码语义或 ABI（如代码生成器/编译器行为变化），仍可通过显式清理或按需触发受影响消费者重编；
   - **运行时 ABI 变更**：100% 原样复用 [include/package.mk:118-131,374](../../../include/package.mk#L118-L131)（`$(PKG_INFO_DIR)/<dep>.{version,sonames}`）与 [include/package-pack.mk:411,521](../../../include/package-pack.mk#L411)（`.private`）；
   - **编译期 `-dev` 变更（含传递 `-dev`）**：无论直接声明的 `-dev` 还是经 APK 传递装入的 `-dev`（通过 `dev-closure.d` 追踪）发生内容变化，其 `.dev-hash` 刷新后自动触发受影响消费者重建叠层 → `STAMP_CONFIGURED` → `STAMP_BUILT` → `PACK_*`，未消费包 **0 重编**；
   - **单包 Flags / 配置变化**：`include/native-package.mk` 将本包有效 flags（`NATIVE_FLAGS_PROFILE`、`NATIVE_EXTRA_{CFLAGS,CXXFLAGS,CPPFLAGS,LDFLAGS}`、`NATIVE_CONFIGURE_ARGS`、`NATIVE_MAKE_FLAGS` 与 `PKG_CONFIG_DEPENDS`）经 `cmp -s` 写入内容寻址 **`$(NATIVE_PKG_STATE_DIR)/flags.stamp`** 并接入 `STAMP_CONFIGURED_DEPENDS` → 无论修改 `Makefile`、`CONFIG_*` 还是命令行单包覆盖 flags，均准确触发该包重配置、重编译与重打包，不影响无关包。
5. **顶层 `-j16` 与沙箱内编译并发统一调度（FIFO jobserver + 显式预算回退）**：
   - 宿主机 GNU Make `4.4.1` 与 M2 沙箱内 GNU Make `4.4.1`（及 Wave 2 `ninja 1.13.2`）均原生支持 POSIX 命名管道 jobserver（`--jobserver-auth=fifo:<path>`）；`include/subdir.mk:43` 已通过 `+$(SUBMAKE)` 将外层 `MAKEFLAGS` 传给各包 Make；
   - 在 [include/native-package.mk:168](../../../include/native-package.mk#L168) 的 `Build/Compile/Default` 行首增加 `+`，并在 `scripts/native-pkg.py` / `scripts/native-run.py` 中解析外层 `MAKEFLAGS` 中的 `--jobserver-auth=fifo:<host_fifo>`：
     - **命中 FIFO jobserver 时**：保持 `--clearenv` 白名单隔离不变，仅单文件 `--bind <host_fifo> /work/.jobserver-fifo`（绝不暴露宿主 `/tmp` 目录），并向沙箱白名单注入 `MAKEFLAGS=-j --jobserver-auth=fifo:/work/.jobserver-fifo`；沙箱内 `/usr/bin/make`（及 Wave 2 `/usr/bin/ninja`）**不再硬传 `-j$(NATIVE_JOBS)`**，包间与包内编译统一共享顶层 `-j16` 全局 token 池；
     - **无 FIFO jobserver 或非 jobserver 命令回退**：单包手动独立运行时默认按 `NATIVE_JOBS` 执行；顶层多包并行下若遇到不识别 GNU Make jobserver 的个别步骤（如 CMake `./bootstrap --parallel=...`），使用显式有界并发预算 `NATIVE_PKG_JOBS`（默认 `4` 或按需显式指定），杜绝 `并行包数 × NPROC` 的乘法并发爆炸。

---

<a id="scope-boundaries"></a>

## 4. 共享契约 C：M4–M8 排除边界与继承 M2 底座组件

通盘普查 `configs/x86-64-systemd-router.config`（108 配方 / 209 包）、`configs/x86-64-systemd-desktop.config` + `plasma*.config` + `installer-components.json`（710 配方 / 1,351 包）与全部 `dl/` 源码树后，明确 M3 范围与后续里程碑边界：

### 4.1 明确不进 M3 的组件（克制边界，不为追求“M4 零重编”无限扩大 M3）

- **宿主专属（永不进沙箱）**：`apk/host`、`fakeroot`、`mkhash`、`quilt`、`patch`（宿主机侧继续使用 `native-host` 内的 `patch`，同时沙箱内另由 M3 交付完整原生 `patch` 供开发/构建使用）、`patchelf`、`flock`、`squashfs4`、`dosfstools`、`e2fsprogs`、`erofs-utils`、`grub2/host`、`mtools`、`xorriso`、`cpio`、`pahole`、`llvm-bpf`、`bpftool/host`、`unzip`、`zip`、`git`、`rsync`。
- **M3 内已有包的显式功能边界（不提前拉入 M4 重服务/网络依赖）**：
  - **`util-linux`**：M3 提供 `libuuid`/`libblkid`/`libmount`/`libsmartcols`/`libfdisk` 及基础工具（`getopt`/`flock`/`hexdump`/`mount`/`umount`/`blkid`/`lsblk`/`fdisk`/`findmnt`/`setsid`/`taskset`/`logger` 等），关闭 PAM 与 systemd 集成；PAM/systemd 相关功能允许在 M4 按需增量开启；
  - **`elfutils`**：M3 提供 `libelf`/`libdw` 及 `eu-*` ELF 分析工具（开启完整压缩支持），关闭 `debuginfod`/`libdebuginfod`（不提前引入 `curl`/`libmicrohttpd` 等网络服务依赖）；
  - **`mpfr` / `mpc`**：作为通用系统基础共享库纳入 M3 Wave 1a（`gmp → mpfr → mpc`），**绝不修改或重新链接已冻结放行的 M2 GCC**；
  - **`coreutils`**：在 Wave 1b 使用内置完整哈希算法实现（`--without-openssl` 永久保持），不等待 OpenSSL，Wave 1b 编完立即丢弃 M1。
- **M4 路由与基础系统运行环境**：`mbedtls`、`lua` 5.1（`apk-mbedtls`+LuCI）、`ucode`/`luci-base`/`csstidy`/`luasrcdiet`、`libpam`/Shadow/带 PAM `busybox`/GLib/D-Bus/Polkit/`systemd`/`kmod`/`iproute2`/`procps-ng`/`psmisc`/`e2fsprogs`/`grub`/`curl`/`ca-certificates`。
- **M5 图形底座**：`python3-mako`、`python3-pycparser`、`python3-cython`+`libyaml`+`python3-yaml`、`spirv-headers`、`spirv-tools`、`llvm`/`clang`、`spirv-llvm-translator`、`glslang`、`wayland`（`wayland-scanner`）、`mesa`。
- **M6 Qt6/KF6**：`util-macros`、`xcb-proto`、`extra-cmake-modules`、`icu`、`qt6*`、`kf6*`、`konsole`。
- **M7 桌面全量**：`gobject-introspection`、`pygobject`、`blueprint-compiler`、`vala`、`libxslt`（`xsltproc`）、`libxcvt`、`python3-pyparsing`、`python3-docutils`、`python3-hatchling`/`setuptools-scm` 家族、`python3-pip`/`distlib`（QEMU 11）、`perl-xml-parser`、`perl-parse-yapp`、`rpcsvc-proto`、`protobuf`、`rustc`/`cargo`/`cargo-c-bin`/`cbindgen-bin`、`golang1.27`、`node`/`npm`。
- **实查全程不需要 / 后置**：`libxcrypt`（musl 静态）、`libiconv-full`、`libintl-full`（glibc 内置）、独立外部 `mpdecimal`（Python 3.14.10 源码内置完整 `Modules/_decimal/libmpdec/`）、`re2c`、`sassc`、`ragel`、`itstool`/`xmlto`/`docbook`/`gi-docgen`/`doxygen`/`texinfo`/`groff`/`man-db`/`intltool`/`yasm`/`swig`/`mold`/`ccache`、`tcl`/`expect`/`dejagnu`（工具链测试套件后置）。

### 4.2 继承自 M2 的底座组件（28 包入 `seed-root-m3`，4 包留 `m2-toolchain-repo`）

- **入 `seed-root-m3`**：M2 原有 27 包 + **`glibc-locale-utf8` (`2.44_p2-r8`)**；
- **仅留 `m2-toolchain-repo`（方案 A）**：`libc-static`、`glibc-extra-libs`、`zlib-dev`、`libzstd-dev`。

---

<a id="final-deliverables"></a>

## 5. 最终交付产物与放行总览

M3.0（[P1–P7](native-userspace-m3/m3.0-pipeline-validation.md#acceptance-p1-p7)）与 M3.1–M3.3 全部完成且 [G1–G7](native-userspace-m3/m3.3-retire-m1-and-gates.md#gates-g1-g7) 全项通过后放行进入 **M4**：

1. **宿主基础设施**：`build_dir/native-host/`（独立于 M1 的最小宿主打包工具、M2 同源签名密钥、基线配置）与 `scripts/native-host.py`；
2. **OpenWrt Make × 原生 APK 桥接与适配代码**：`native.mk`、`include/native-package.mk`、`include/{scan,package,autotools,cmake,meson,toplevel}.mk`、`feeds/packages/lang/python/python3-package.mk`、`scripts/native-{run,pkg,root}.py`、`scripts/native_flags.py`；
3. **配方与镜像同步**：主仓 `package/devel/{autoconf-archive,missing-macros,ninja,cmake,meson,gperf}` 与基础库/系统库/工具原生配方；`feeds/packages` 独立提交（含既有 `feeds/packages/libs/libmpc` 等）与同步的 `patches/feeds/0056-packages-local-snapshot.patch` / `configs/feed-mirrors-snapshot.json`；
4. **可演化基础根与签名仓**：`build_dir/native-m3/seed-root-m3`、`build_dir/native-m3/repo`（`m3-tools-repo`）与 `m3-manifest.json`（含旧→新包名合并/拆分映射清单）；
5. **验收证据**：[docs/native-userspace-build-validation.md](native-userspace-build-validation.md) 中的 M3.0（P1–P7）与 M3（G1–G7）实测矩阵及外部原始证据目录 `/srv/openwrt-validation/native-userspace-m3-YYYYMMDD/`。
