# x86_64 OpenWrt 原生用户态构建 M1 实施细化方案

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

当前冷启动使用宿主 GCC/G++ 启动 M2 自举，由 M1 为 M3 提供临时目标工具。下文保留历史 M1 的复现方案。实施步骤与验收标准见[宿主 GCC 自举方案](native-userspace-m1-host-gcc-bootstrap.md)。

> 本文档是 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md) 中 **M1（阶段 0 临时基本组件与只读 `seed-root-m1`）** 的细化实施方案、依赖清单与验收标准。
>
> **基线核对日期**：2026-12-01（主仓 `b2fbe61765`，`feeds/packages` `c9f5d1369`，宿主内核 `Linux 7.3.6+deb14-amd64`，`bubblewrap 0.13.1`）。

## 1. 定位、边界与实查前置校准

M1 定位为**纯一次性临时自举跳板**（类比 LFS 第 5–6 章 Temporary Tools）：在独立种子 `TOPDIR` 中复用 OpenWrt 现有交叉工具链一次性编译出 M2 自举所需的全部临时基本组件，离线验签装入 merged-`/usr` 的 `seed-root-m1` 并冻结只读。**M1 产出的任何目标 APK 均不进入正式发行包仓，M3 完成后彻底退场。**

严格执行里程碑隔离：**本阶段不提前实现 M2 的 `include/native-package.mk`、`NATIVE_STAGE` 分阶段编译或原生 GCC/glibc/binutils 配方。**

对照当前仓库代码实查，实施 M1 前有 **4 项必须纳入设计的真实偏差/阻断点**：

1. **内核 UAPI 实际版本为 `7.3.7`（非总计划文本中的 `7.3.6`）**
   - [target/linux/generic/kernel-7.3](../../../target/linux/generic/kernel-7.3) 已锁定 `LINUX_VERSION-7.3 = .7`（`LINUX_KERNEL_HASH-7.3.7`）。
   - **处理**：M1 UAPI 探针与 `seed-manifest.json` 不硬编码 `7.3.6`，统一以冻结源码树 `target/linux/generic/kernel-7.3` 的实际版本（当前 `7.3.7`）为准，并在验证记录中注明。
2. **`python3` 配方经 `tmp/.packagedeps` 会无条件拉入 `bluez`（`glib2`/`dbus`）与 `openssl` 等禁入包**
   - [feeds/packages/lang/python/python3/Makefile](../../../feeds/packages/lang/python/python3/Makefile) 存在无条件 `PKG_BUILD_DEPENDS:=bluez ...`，且 [scripts/package-metadata.pl](../../../scripts/package-metadata.pl) 会将同源全部子包（`python3-openssl`、`python3-sqlite3`、`python3-dbm`、`python3-ctypes`、`python3-uuid`、`python3-lzma` 等）的无条件 `DEPENDS` 汇总进 `python3/compile` 的 Make 编译依赖。
   - **处理**：在 WP1 中为 `python3` 增加蓝牙与重型扩展子包的条件守卫，否则会直接触犯 M1 禁止拉入 OpenSSL/蓝牙/GLib/D-Bus 的门禁。
3. **`OPENWRT_SYSTEMD` 在 Kconfig 中无条件 `select BUSYBOX_*_PAM`**
   - [config/Config-build.in](../../../config/Config-build.in) 在 `TARGET_x86_64 && USE_GLIBC && USE_APK` 下默认开启 `OPENWRT_SYSTEMD=y`（M1 必须保留以触发 [scripts/merge-usr.py](../../../scripts/merge-usr.py)），但它无条件 `select BUSYBOX_CONFIG_PAM if BUSYBOX_CUSTOM` 与 `select BUSYBOX_DEFAULT_PAM if !BUSYBOX_CUSTOM`。
   - **处理**：M1 `seed-root-m1` 已完整提供 `bash` + GNU `coreutils`/`sed`/`grep`/`gawk`/`diffutils`/`findutils`/`tar`/`gzip`，**不将 `busybox` 列入 M1 顶层编译请求与装根集合**（在 `configs/native-seed.config` 中关闭 `CONFIG_PACKAGE_busybox`）；必要时可同时为 `select BUSYBOX_*_PAM` 增加 `&& PACKAGE_busybox` 条件守卫，从根源杜绝拉入 `libpam`。
4. **`zstd` 尚未拆出 `libzstd-dev` 子包**
   - [package/libs/zlib/Makefile](../../../package/libs/zlib/Makefile) 已有 `Package/zlib-dev`（含头文件、`libz.a`、`zlib.pc`），但 [feeds/packages/utils/zstd/Makefile](../../../feeds/packages/utils/zstd/Makefile) 仅有 `libzstd` 和 `zstd`，头文件仅写入 `Build/InstallDev`。
   - **处理**：M2.1 破环轮编译 GCC LTO 需要 `<zstd.h>` 与 `-lzstd`，需在 WP1 中为 `zstd` 补齐 `Package/libzstd-dev` 子包。

---

## 2. 相关依赖全景

### 2.1 宿主机与基础设施依赖

| 类别 | 要求 | 当前基线 / 源码位置 |
| --- | --- | --- |
| 内核与非特权 OverlayFS | Linux 内核支持 unprivileged userns + overlayfs | 实测 `7.3.6+deb14-amd64` |
| 沙箱运行器 | `bubblewrap` 支持 `--ro-bind`、`--overlay-src`、`--overlay`、`--ro-overlay` | 实测 `bubblewrap 0.13.1` |
| 宿主构建前提 | `python3` 与 OpenWrt `make prereq` | [include/prereq-build.mk](../../../include/prereq-build.mk) |
| 下载缓存 | 仅共享主工作区已校验 `dl/`，不共享 `tmp`/`build_dir`/`staging_dir`/`bin` | [rules.mk](../../../rules.mk) |
| 互斥锁 | 复用顶层 checkout 排他锁 | [scripts/checkout-lock.py](../../../scripts/checkout-lock.py)、[include/toplevel.mk](../../../include/toplevel.mk) |
| 宿主打包与审计脚本 | merged-`/usr`、ELF/ucode 检查、APK 合并索引与宿主签名 | [scripts/merge-usr.py](../../../scripts/merge-usr.py)、[scripts/elf-abi.py](../../../scripts/elf-abi.py)、[scripts/ucode-abi.py](../../../scripts/ucode-abi.py)、[scripts/apk-index.py](../../../scripts/apk-index.py) |

### 2.2 独立种子 `TOPDIR` 内构建的宿主/交叉前置组件

- OpenWrt `tools/compile`（含 `cmake/host`、`meson/host`、`ninja/host`、`pkgconf/host`、`zstd/host`、`quilt/host`、`openssl/host`、`zlib/host` 等常规宿主机工具）
- OpenWrt `toolchain/compile`（`kernel-headers` 7.3.7、`binutils` 2.46.1、`gcc` 15.3.0、`glibc` 2.44）
- `package/system/apk/host/compile`（[package/system/apk/Makefile](../../../package/system/apk/Makefile)：依赖 `lua/host` 及宿主 OpenSSL/zlib，**不触发**目标 `package/system/apk/compile`）
- 宿主签名密钥对：`$(SEED_TOPDIR)/private-key.pem` 与 `$(SEED_TOPDIR)/public-key.pem`（ECDSA `prime256v1`，由 [package/Makefile](../../../package/Makefile) 自动生成于独立种子 `TOPDIR`，私钥留在宿主，严禁进入 `seed-root-m1`）

### 2.3 M1 顶层编译目标与传递依赖闭包

| 分组 | 顶层编译请求 | 核心产包（M1 临时 APK） | 传递依赖（全部无禁入链） | M2 消费用途 |
| --- | --- | --- | --- | --- |
| **宿主打包工具** | `package/system/apk/host/compile` | 宿主 `staging_dir/host/bin/apk`（无目标 APK） | `lua/host` | 全程宿主侧离线验签、装根、审计与 overlay 增量装包 |
| **核心运行库** | `package/libs/toolchain/compile` | `libc`、`libpthread`、`librt`、`libgcc1`、`libstdcpp6`、`libatomic1`（按需 `libquadmath0`） | 无外部包 | `seed-root-m1` 运行时与动态链接器 |
| **临时交叉工具链** | `package/devel/binutils/compile`、`package/feeds/packages/gcc/compile`、`package/feeds/packages/make/compile` | `binutils`、`ar`、`objdump`、`libbfd`、`libctf`、`libopcodes`、`gcc`（r16）、`make` | `zlib`、`libzstd`、`libstdcpp6` | M2.1 破环轮编译第一版原生 GCC 15.3.0 |
| **临时编译头与库** | `package/libs/zlib/compile`、`package/feeds/packages/zstd/compile` | `zlib`、`zlib-dev`、`libzstd`、`libzstd-dev` | 无外部包 | M2.1 破环轮 GCC LTO 与 binutils 链接 |
| **Shell 与文本/文件工具** | `bash`、`coreutils`、`sed`、`grep`、`gawk`、`diffutils`、`findutils`（`find`/`xargs`）、`m4`、`tar`、`gzip` | 对应 GNU 包与 alternatives 链接 | `terminfo`、`libncurses`/`libncursesw`、`libreadline`、`libpcre2`、`libattr`、`libacl`、`libcap`、`libgmp`、`bzip2`、`xz`（`tar` 若启用） | GCC/glibc configure、stage2/stage3 `cmp`/`diff` 比对、GMP/MPFR/MPC 宏展开与源码解包 |
| **解析器与解释器** | `bison`、`perl`、`python3`（仅 `python3-base` + `python3-light`） | `bison`、`perl`（含 M2 必需 `perlbase-*`）、`libpython3`、`python3-base`、`python3-light` | `m4`、`perl/host`、`python3/host`（及 `python-build/host`/`python-installer/host`/`python-wheel/host`）、`libmd`、`libbsd`、`libcrypt-compat`、`libbz2`、`zlib`、`libzstd` | `glibc 2.44` 构建强制需要 `gawk`、`bison`、`perl`、`python3` |

### 2.4 禁止拉入的依赖（黑名单门禁）

M1 种子有效配置、冷构建日志与产物仓中**严禁出现**：
- 目标端 `package/system/apk/compile`、`apk-mbedtls`、`apk-openssl`
- `libpam`、`shadow`、带 PAM 的 `busybox`
- 目标端 `openssl`（`libopenssl`）、`mbedtls`（`libmbedtls`）、`lua`、`libubox`、`ubus`、`uci`、`ucode`、`procd`、`netifd`、`firewall4`、`systemd`
- `bluez`、`glib2`、`dbus`、`sqlite3`、`gdbm`、`libical`、桌面 `llvm`、`mesa`、`qt6*`、`gtk*`

---

## 3. 细化实施方案（WP0–WP5）

### WP0：输入冻结与修复前基线留证

1. **冻结输入清单**：
   - 记录主仓 commit、各 feed 仓库 commit 与 `git diff`；
   - 归一化并记录三份有效配置（`configs/x86-64-systemd-desktop.config`、`configs/x86-64-systemd-router.config` 与新建的 `configs/native-seed.config`）及其 SHA-256；
   - 建立本次批次外部原始证据目录（例如 `/srv/openwrt-validation/native-userspace-m1-YYYYMMDD/`）。
2. **采集修复前旧 `gcc-15.3.0-r15` 失败基线**：
   - 在修改 `gcc` 配方前，按 [native-userspace-build-redo-plan.md 附录](native-userspace-build-redo-plan.md#appendix-abi-probe) 对旧 `gcc-15.3.0-r15` 运行 C++11 ABI 复现探针，保存原始输出与非零退出码作为修复前对照。

### WP1：最小配方修复与 Feed 镜像同步

仅实施 M1 有真实消费者的 3 处配方改动：

1. **修正目标 GCC 默认 libstdc++ ABI**（[feeds/packages/devel/gcc/Makefile](../../../feeds/packages/devel/gcc/Makefile)）：
   - `PKG_RELEASE` 由 `15` 提升为 `16`；
   - 将原硬编码 `--with-default-libstdcxx-abi=gcc4-compatible` 改为：
     ```makefile
     --enable-libstdcxx-dual-abi \
     --with-default-libstdcxx-abi=$(if $(CONFIG_LIBC_USE_GLIBC),new,gcc4-compatible) \
     ```
   - 保留既有 `$(if $(CONFIG_LIBC_USE_GLIBC),--enable-default-pie)` 及 dual ABI（允许显式 `-D_GLIBCXX_USE_CXX11_ABI=0`）。
2. **补齐 `libzstd-dev` 子包**（[feeds/packages/utils/zstd/Makefile](../../../feeds/packages/utils/zstd/Makefile)）：
   - 提升 `PKG_RELEASE`（`1` → `2`）；
   - 新增 `Package/libzstd-dev`（`DEPENDS:=libzstd`），打包 `/usr/include/{zstd,zdict,zstd_errors}.h` 与 `/usr/lib/pkgconfig/libzstd.pc`，确保与 `Package/libzstd` 的 `/usr/lib/libzstd.so*` 无文件归属冲突。
3. **为 `python3` 增加最小构建与去蓝牙条件守卫**（[feeds/packages/lang/python/python3/Makefile](../../../feeds/packages/lang/python/python3/Makefile) 及 `files/python3-package-*.mk`）：
   - 增加 Kconfig 开关（如 `PYTHON3_BLUETOOTH`），未启用时从 `PKG_BUILD_DEPENDS` 条件排除 `bluez` 并在 `CONFIGURE_VARS` 显式置 `ac_cv_header_bluetooth_bluetooth_h=no`（该改动后续可直接服务 M4 纯路由移除 BlueZ 依赖）；
   - 将可选重型扩展子包（`python3-openssl`、`python3-sqlite3`、`python3-dbm`、`python3-lzma`、`python3-ctypes`、`python3-uuid`、`python3-ncurses`、`python3-readline`）的外部库 `DEPENDS` 改为受子包选中条件守卫（如 `+PACKAGE_python3-openssl:libopenssl`），并在对应子包未选中时经 `CONFIGURE_VARS` 设置 `py_cv_module_*=n/a`，避免触发 `PYTHONSTRICTEXTENSIONBUILD=1` 编译失败；
   - 提升 `PKG_RELEASE`（`3` → `4`），并核对全量 `python3` 配置行为不变。
4. **独立提交并同步 Feed 镜像**：
   - 在 `feeds/packages` 独立提交上述改动；
   - 同步刷新 `patches/feeds/0056-packages-local-snapshot.patch` 与 [configs/feed-mirrors-snapshot.json](../../../configs/feed-mirrors-snapshot.json)。

### WP2：阶段 0 种子配置 `configs/native-seed.config`

新建 `configs/native-seed.config`，锁定 M1 最小自举配置：

- **架构、库与格式**：`CONFIG_TARGET_x86=y`、`CONFIG_TARGET_x86_64=y`、`CONFIG_TARGET_x86_64_DEVICE_generic=y`、`CONFIG_LINUX_7_3=y`、`CONFIG_LIBC_USE_GLIBC=y`、`CONFIG_USE_GLIBC=y`、`CONFIG_USE_APK=y`、`CONFIG_SIGNED_PACKAGES=y`、`CONFIG_SIGN_EACH_PACKAGE=y`、`CONFIG_OPENWRT_SYSTEMD=y`（启用 merged-`/usr`）。
- **工具链与硬化基线**：`CONFIG_GCC_VERSION="15.3.0"`、`CONFIG_BINUTILS_VERSION_2_46=y`、`CONFIG_TARGET_OPTIMIZATION="-Os -pipe"`、`CONFIG_PKG_CHECK_FORMAT_SECURITY=y`、`CONFIG_PKG_ASLR_PIE_REGULAR=y`、`CONFIG_PKG_CC_STACKPROTECTOR_REGULAR=y`、`CONFIG_PKG_FORTIFY_SOURCE_1=y`、`CONFIG_PKG_RELRO_FULL=y`、`CONFIG_PKG_DT_RELR=y`。
- **显式关闭项**：
  - `# CONFIG_PACKAGE_apk-mbedtls is not set`、`# CONFIG_PACKAGE_apk-openssl is not set`
  - `# CONFIG_PACKAGE_busybox is not set`（不参与 M1 顶层编译与装根；若需 Kconfig 无 `libpam` 选中警告，可同步为 [config/Config-build.in](../../../config/Config-build.in) 的 `select BUSYBOX_*_PAM` 加 `&& PACKAGE_busybox` 守卫）
  - `# CONFIG_PYTHON3_BLUETOOTH is not set`、`# CONFIG_PACKAGE_python3 is not set`（仅选 `python3-base` 与 `python3-light`）
  - 关闭 `OPENWRT_SYSTEMD_SERVICE_BRIDGE`、`OPENWRT_KERNEL_UPGRADE`。
- **显式选中项**：第 2.3 节所列全部 M1 目标包及其最小传递依赖。

### WP3：`make native-seed` 与 `scripts/native-seed.py`

1. **独立种子 `TOPDIR` 隔离**：
   - 种子构建工作树位于独立目录（如 `$(TOPDIR)/build_dir/native-seed` 或可指定独立输出根），拥有独立的 `.config`、`tmp/`、`build_dir/`、`staging_dir/`、`bin/`、`repo/`、`seed-root-m1/` 与签名密钥；
   - 仅以只读方式引用主工作区的源码、`feeds/` 与已校验 `dl/`，绝不修改主工作区 `.config`、`build_dir/`、`staging_dir/`、`bin/`。
2. **`scripts/native-seed.py` 功能与门禁**：
   - **子模式**：默认构建、`--verify`（纯只读审计，零写入）、`--dry-run`（供 `make -n` 调用，严格零写入）。
   - **精确等值重建门禁**：若已存在有效且通过 `--verify` 的 `seed-root-m1`，普通调用直接幂等复用；仅当 `NATIVE_REBUILD == "1"` 或 `NATIVE_SEED_FORCE == "1"` 时执行清理重建；其他非空值（如 `0`、`2`、`true`、`yes`）一律报错拒绝。
   - **冷构建调度**：从空输出依次执行 `defconfig` → `tools/compile` → `toolchain/compile` → `package/system/apk/host/compile` + 签名密钥生成 → 显式逐项编译 M1 目标包清单（不调用 `world` / `package/compile`），保存完整顶层请求与日志。
   - **索引与黑名单校验**：复用 [scripts/apk-index.py](../../../scripts/apk-index.py) 汇聚本批签名 APK 生成自签 `packages.adb`，同时校验包清单无禁入包、无命名冲突。
   - **离线验签装根（merged-`/usr`）**：
     - 在临时 staging 目录建立 merged-`/usr` 骨架（`/bin -> usr/bin`、`/sbin -> usr/sbin`、`/lib -> usr/lib`、`/lib64 -> usr/lib`、`/usr/lib64 -> lib`、`/etc/apk/keys`、`/dev`、`/proc`、`/tmp`、`/work`）；
     - 仅安装本批 `public-key.pem` 至 `/etc/apk/keys/`，用本批宿主 `apk verify --keys-dir ...` 校验 `packages.adb` 与全部 M1 APK；
     - 在 `unshare --user --map-root-user --net` 下以宿主 `apk --root <staging> --initdb --arch x86_64 --keys-dir <keys> --no-network --no-cache --no-logfile --repositories-file /dev/null --repository file://<index> add --no-scripts ...` 离线安装全部 M1 集合；
     - 应用 OpenWrt alternatives 并设置 `/usr/bin/sh -> bash`（使 `/bin/sh` 最终解析到 `/usr/bin/bash`），确认无 `/usr/bin/apk` 与 `/etc/apk/repositories*`，`/etc/apk` 仅保留 `arch`、`world`、`keys`；
     - 执行宿主 `apk audit` 与 `apk audit --full`，生成 `seed-manifest.json`（含 `generation_id`、源码/配置 SHA-256、APK 及索引 SHA-256、公钥指纹、根目录树校验摘要），原子切换至 `seed-root-m1` 并附加目录只读权限。
3. **顶层 Makefile 接入**（[Makefile](../../../Makefile) / [include/toplevel.mk](../../../include/toplevel.mk)）：
   - 增加 `native-seed` 与 `native-shell` 目标，统一经过 `$(CHECKOUT_LOCK)` 排他锁；
   - 保证 `make -n native-seed` 与 `make -n native-shell` 不产生任何目录、文件或锁副作用。

### WP4：内核只读运行器与编译参数导出

1. **`scripts/native_flags.py`**：
   - 从有效 `.config` 与 [include/hardening.mk](../../../include/hardening.mk)、[rules.mk](../../../rules.mk) 导出原生编译环境并提供自检：
     - 工具变量：`CC=gcc`、`CXX=g++`、`AR=ar`、`NM=nm`、`RANLIB=ranlib`、`READELF=readelf`、`STRIP=strip`
     - CPU 基线：`-march=x86-64 -mtune=generic`
     - 优化与硬化：继承 `TARGET_OPTIMIZATION`（`-Os -pipe`）、`-Wformat -Werror=format-security`、`-fPIE`/`-fPIC`、SSP（`-fstack-protector` 等对应配置项）、`-D_FORTIFY_SOURCE=1`、`-Wl,-z,relro -Wl,-z,now`、`-Wl,-z,pack-relative-relocs`；
     - 显式剥离并拒绝宿主 sysroot、交叉 specs 路径（`-specs=...`）、`STAGING_DIR`、`PKG_CONFIG_PATH`、`TARGET_CROSS` 等交叉变量泄漏。
2. **`scripts/native-run.py`（与 `make native-shell`）**：
   - **只读根审计与覆盖拒绝**：默认仅挂载通过 `native-seed.py --verify` 的冻结根；**明确拒绝** `NATIVE_ROOT` 环境变量或未经审计的任意 `--root` 参数（非零退出）；接入 [scripts/checkout-lock.py](../../../scripts/checkout-lock.py) 实现并发互斥。
   - **三种内核隔离模式**：
     1. **纯只读根模式**（默认 / `make native-shell`）：
        `bwrap --unshare-user --unshare-net --ro-bind <seed-root> / --dev /dev --proc /proc --tmpfs /tmp --bind <work> /work --chdir /work --clearenv ...`
     2. **只读叠层编译模式**（`--overlay-upper <upper>`）：
        `bwrap --unshare-user --unshare-net --overlay-src <seed-root> --overlay-src <upper> --ro-overlay / --dev /dev --proc /proc --tmpfs /tmp --bind <work> /work --chdir /work --clearenv ...`
     3. **增量装包写入层模式**（`--apk-overlay-install`，仅用于宿主 `apk` 向临时 `<upper>` 写入增量依赖）：
        `bwrap --unshare-user --uid 0 --gid 0 --unshare-net --overlay-src <seed-root> --overlay <upper> <ovl-work> /target ...`（`<seed-root>` 为只读 `lowerdir`，零写入）。
   - **环境净化**：`--clearenv` 后仅注入白名单变量（`PATH=/usr/bin:/usr/sbin`、`HOME=/work`、`LANG=C`、`LC_ALL=C`、`TZ=UTC` 及 `native_flags.py` 导出参数），杜绝宿主动态库路径与私钥暴露。

### WP5：宿主单测、探针与验证文档归档

1. **宿主单元测试**（`scripts/tests/test-native-seed.py`、`scripts/tests/test-native-run.py`）：
   - `native_flags.py` 标志推导与交叉/宿主路径泄漏拒绝；
   - `NATIVE_ROOT` 与未审计 `--root` 拒绝；
   - `NATIVE_REBUILD` / `NATIVE_SEED_FORCE` 精确等值 `1` 门禁（覆盖 `0`/`2`/`true`/`yes` 等非 `1` 值拒绝）；
   - `make -n native-seed` / `--dry-run` 严格零写入；
   - 并发 `checkout-lock.py` 互斥冲突检测；
   - `seed-manifest.json` 校验失败负例。
2. **验证记录归档**：
   - 新建 `docs/native-userspace-build-validation.md`，按 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md) 第 7 条登记 M1 重做批次的全部冻结摘要、命令、实测结果、退出码、APK/索引摘要及原始证据目录路径。

---

## 4. 可量化验收标准（Pass/Fail 矩阵）

所有条目必须在**同一冻结输入与空输出冷构建产物**上实测通过；任意一项失败、跳过或缺原始证据均保持待验收：

| 编号 | 验收维度 | 验证方式 | 量化通过条件 |
| --- | --- | --- | --- |
| **A1** | **冻结输入与交叉构建范围** | 从空种子 `TOPDIR` 执行 `make native-seed`，核对三份配置摘要、顶层请求、构建日志与 APK 清单 | 保存 M1/桌面/纯路由三份归一化有效配置及 SHA-256；日志确认 `package/system/apk/host/compile` 成功、**0 次** `package/system/apk/compile`；日志与产物仓中**零出现** `libpam`、`openssl`/`libopenssl`、`mbedtls`/`libmbedtls`、`lua`、`ubus`、`uci`、`ucode`、`bluez`、`llvm`、`mesa`、`qt6*` |
| **A2** | **离线验签装根与宿主审计** | 仅信任本批 `public-key.pem` 运行 `apk verify`、`apk audit`、`apk audit --full`、`native-seed.py --verify` | 所有命令退出码 `0`；根内无 `/usr/bin/apk`、无 `/etc/apk/repositories*`、无私钥；`/etc/apk` 仅含 `arch`、`world`、`keys`；merged-`/usr` 符号链接完整；`readlink -f /bin/sh` 为 `/usr/bin/bash` |
| **A3** | **跨库 `std::string` ABI 基线与修复对照** | 保留旧 `gcc-15.3.0-r15` 失败基线日志；在 `--ro-bind seed-root-m1 /` 内执行[附录探针](native-userspace-build-redo-plan.md#appendix-abi-probe)（不装 `apk-mbedtls`）及显式 ABI `0` 对照 | 旧 `r15` 基线输出 ABI `0` 且默认链接失败；修复后 `gcc-15.3.0-r16` 默认输出 `_GLIBCXX_USE_CXX11_ABI 1`，不加宏链接交叉 GCC 生成的 `libsample.so` 运行输出 `cross-library OK`（退出码 `0`），显式 `-D_GLIBCXX_USE_CXX11_ABI=0` 亦可编译运行成功（退出码 `0`） |
| **A4** | **UAPI、架构、硬化与 LTO 探针** | 在 `--ro-bind seed-root-m1 /` 内使用 `native_flags.py` 导出参数编译运行 UAPI、硬化与 `-flto` 探针，并用 `readelf`/`objdump` 审计 ELF | `uapi.c` 输出匹配冻结 [target/linux/generic/kernel-7.3](../../../target/linux/generic/kernel-7.3) 版本（当前 `7.3.7`）；`gcc -dumpmachine` 为 `x86_64-openwrt-linux-gnu`；目标架构通用 `x86-64`；输出 ELF 同时命中 `DYN`（PIE）、`__stack_chk_fail`（SSP）、`GNU_RELRO`、`BIND_NOW`、`DT_RELR`；LTO 探针编译运行通过 |
| **A5** | **M2 必需工具与临时头文件可用性** | 在 `--ro-bind seed-root-m1 /` 内执行命令冒烟与头文件编译链接探针 | `bash`、`gawk`、`bison`、`diff`、`cmp`、`m4`、`sed`、`grep`、`find`、`xargs`、`tar`、`gzip`、`make`、`perl`、`python3`（验证标准库导入）全部正常执行；`<zlib.h>`/`-lz` 与 `<zstd.h>`/`-lzstd` 编译链接并运行成功 |
| **A6** | **内核只读、断网、无私钥与 OverlayFS 零写入** | 分别在 `--ro-bind`、`--overlay-src ... --ro-overlay /` 及 `--apk-overlay-install` 下运行隔离探针 | 断网无外部路由且外联失败；沙箱内写入 `/`、`/etc`、`/usr` 均返回内核 `EROFS`；`/work` 可正常读写；根内无任何私钥文件；overlay 装包与只读叠层编译前后 `seed-root-m1` 全目录树摘要**零字节变化** |
| **A7** | **门禁、幂等、锁互斥与宿主单测** | 执行负例检查与宿主单元测试 | `NATIVE_ROOT` 与未审计 `--root` 均被拒绝（非零退出）；重复执行 `make native-seed` 幂等跳过；`NATIVE_REBUILD`/`NATIVE_SEED_FORCE` 非精确 `1` 值（`0`/`2`/`true`/`yes`）被拒绝；`make -n native-seed` 与 `make -n native-shell` 零写入；并发 checkout 锁互斥验证通过；宿主单测与 `git diff --check` 全部通过 |

---

## 5. 交付产物与放行门禁

M1 完成后停下验收，放行前不进入 M2 编码，需交付：

1. **代码与配置**：`configs/native-seed.config`、`scripts/native-seed.py`、`scripts/native-run.py`、`scripts/native_flags.py`、顶层 Makefile 目标、宿主单测脚本，以及 `feeds/packages` 独立提交（`gcc` r16、`zstd` `libzstd-dev`、`python3` 条件守卫）与同步后的 feed 镜像补丁/清单。
2. **冻结临时产物**：独立种子输出目录下的不可变 `seed-root-m1`、自签 `packages.adb` 索引、全部 M1 临时 APK 与 `seed-manifest.json`（严格隔离在正式发行仓之外）。
3. **审计与验证记录**：`docs/native-userspace-build-validation.md` 中的 M1 重做批次实测记录及外部原始证据目录。
