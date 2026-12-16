# x86_64 OpenWrt 原生用户态构建验证记录

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

> 本文件记录 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md) 逐阶段重做批次的冻结输入、入口命令、实测结果、产物摘要与外部原始证据路径。源码/包检查、沙箱/VM 结果与物理设备验证分栏记录。

---

## M1 重做批次（阶段 0 临时基本组件与只读 `seed-root-m1`）

- **验证日期**：2026-12-01（UTC `2026-12-01T16:05:52Z`）
- **实施细化方案**：[native-userspace-m1-plan.md](native-userspace-m1-plan.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m1-20261201/`
- **冻结临时根路径**：`build_dir/native-seed/seed-root-m1`（严格隔离在正式发行仓之外）
- **生成代际 ID**：`m1-af2c64300509ebdd`
- **验证范围说明**：
  - **源码与宿主包构建/审计**：已执行（独立种子 `TOPDIR` 空输出冷构建、`defconfig`、宿主单测、`audit-feed-mirrors.py`、`git diff --check`）。
  - **沙箱运行期探针（`bwrap` 非特权内核只读 / OverlayFS）**：已执行（A2–A7 全部探针）。
  - **VM 与物理设备验证**：本阶段不适用（M1 为一次性阶段 0 临时自举底座，不产出固件镜像，也不进入正式发行包仓；首次 VM 冷启动验收位于 M4）。

### 1. 冻结输入与配置摘要

| 项目 | 标识 / SHA-256 |
| --- | --- |
| 宿主机内核与 `bwrap` | `Linux 7.3.6+deb14-amd64` / `bubblewrap 0.13.1` |
| 主仓基线 commit | `b2fbe61765d01c563056c4c5b1975bc69fd063e6`（含本批次 M1 工作区改动） |
| `feeds/packages` 独立提交 | `1ae4cb1040818a6b99f17741610a90b310987acb`（树哈希 `8f...` 经 `audit-feed-mirrors.py` 校验匹配 `patches/feeds/0056-packages-local-snapshot.patch`） |
| 内核 UAPI 源码冻结版本 | `7.3.7`（[target/linux/generic/kernel-7.3](../../../target/linux/generic/kernel-7.3)，SHA-256 `27e5d05f01ffecd8db8c6a42d98fd6b186ec214d9a0996bb2a932e13ad8b273f`） |
| M1 种子源配置 `configs/native-seed.config` | `efb0e50eea8efb4cf99caf84df1af19786c639834b5e4f82ef0841916ed58542` |
| M1 归一化有效配置 `effective-native-seed.config` | `36b14bd483d292426aaa3aff6058e091cc30460051c029fb427df042ba4f27e8` |
| 桌面归一化有效配置 `effective-desktop.config` | `258898e6f7086419080880b626908abed76fa6352319a2eb05acfea6f82dc47a` |
| 纯路由归一化有效配置 `effective-router.config` | `ea352f363e62307aea5f1e6d2ccd296c8fa043d58b470db3c08dc5f04d6a7f0c` |

> **实际校准说明**：
> 1. 仓库 `configs/apk-elf-rebuilds.mk` 已为历史 ELF 元数据迁移保留了 `gcc 15.3.0-r16`（`ELF_REBUILD_gcc_15.3.0-r15:=15.3.0-r16`）与 `libzstd/zstd 1.6.0-r2`（`ELF_REBUILD_*zstd_1.6.0-r1:=1.6.0-r2`），因此在 `feeds/packages` 中分别将修订号提升至 `gcc 15.3.0-r17` 与 `zstd 1.6.0-r3`（`python3 3.14.10-r4` 无冲突）。
> 2. 为满足 M1 禁止拉入 `gdbm` 的黑名单门禁，同步在 `feeds/packages/lang/perl/{Makefile,perlbase.mk}` 为未选中 `perlbase-gdbm-file` 时屏蔽 `libgdbm` 依赖及 `GDBM_File` 扩展。

### 2. 冻结产物与索引摘要

| 产物 | SHA-256 / 统计 |
| --- | --- |
| 自签索引 `build_dir/native-seed/repo/packages.adb` | `b0e53959322f03e2c7446f5162b97336ab9bd1e558c1b779257ac4e9156a2f01` |
| 本批公钥 `build_dir/native-seed/topdir/public-key.pem` | `6625009a64292a4ca1f7bd60815ed7b8e13ab39bd101d7abe0120a440a567eec` |
| `seed-root-m1` 全目录树摘要 `root_tree_sha256` | `87c733eda57e92d6a898d07ef18641050bc28f16ba3e87ac4910046a3ec6c8f1` |
| M1 签名 APK 总数 / 装根总大小 | `163` 个 APK / `233.4 MiB`（零禁入包） |
| 修复前基线 `gcc-15.3.0-r15.apk`（`20261127T061203Z` 快照） | `24ed9fda2ce37f75c115f1655b2a9c3706349bd0d980f828eb986173810a487b` |
| 修复后 `gcc-15.3.0-r17.apk` | `bf94dbb9fdb5b8e5bda6238b8bf911048aa4a132d51363e4a8a09982778aeeb3` |
| `libzstd-1.6.0-r3.apk` | `23451ea82faae48914484d62e87014c355ce664703e74a960fb7ae47f98bbb42` |
| `libzstd-dev-1.6.0-r3.apk` | `d405209a000d9043e4641f0ce3bac7b83f2f0934b142eff19b873cd380cdc8ea` |
| `zlib-dev-2.3.3-r4.apk` | `5761b7f799b6ab7bf296b1430ac2be6213b0383ee6fc59543a5331f7276ab204` |
| `python3-base-3.14.10-r4.apk` | `e5d43691d659cde6c4a9e1355d224791215cc813f3c23ad9841e831b3acce16f` |
| `python3-light-3.14.10-r4.apk` | `e9b185c8b60b6492ee4144156f266821f7a4fa5f26e0ece589c01b6ceb73` |
| `perl-5.44.0-r3.apk` | `a5b6e13d189be0375a2d46a28104b70c678ae3c103647fef625f526876a6b4d8` |
| `bash-5.3-r9.apk` | `b135cbabd27f7dbc7d080a58f73b61cd45a2845c42a7a2aac5fae14e22771ae0` |

### 3. A1–A7 验收结果矩阵

| Check | Result | 关键实测输出与退出码 | 原始证据文件 |
| --- | --- | --- | --- |
| **A1** 冻结输入与交叉构建范围 | **PASS** | `make native-seed NATIVE_JOBS=16` 从空种子 `TOPDIR` 退出码 `0`；`package/system/apk/host/compile` 成功（1 次），目标 `package/system/apk/compile` 为 `0` 次；目标包编译日志与 `163` 个产包黑名单扫描均为 `0` 违规；三份归一化有效配置及 SHA-256 已归档 | `a1-scope-check.log`, `a1-effective-configs.sha256`, `top-level-requests.txt`, `seed-manifest.json` |
| **A2** 离线验签装根与宿主审计 | **PASS** | `native-seed.py --verify` 退出码 `0`；仅信任本批 `public-key.pem` 运行 `apk verify`（索引 + 全部 163 个 APK）退出码 `0`；`apk audit` 与 `apk audit --full`（于 `unshare --user --map-root-user --net` 下）退出码 `0`；根内无 `/usr/bin/apk`、无 `/etc/apk/repositories*`、无私钥，`/etc/apk` 仅含 `arch`/`keys`/`world`；merged-`/usr` 软链完整；`readlink -f /bin/sh` 为 `/usr/bin/bash` | `a2-audit-check.log`, `build_dir/native-seed/logs/09..12-*.log` |
| **A3** 跨库 `std::string` ABI 基线与修复对照 | **PASS** | 修复前旧 `gcc-15.3.0-r15` 输出 `#define _GLIBCXX_USE_CXX11_ABI 0`，默认链接 `libsample.so` 报 `undefined reference to message()`（退出码 `1`）；修复后 `gcc-15.3.0-r17` 默认输出 `#define _GLIBCXX_USE_CXX11_ABI 1`，显式与默认链接均输出 `cross-library OK`，显式 `-D_GLIBCXX_USE_CXX11_ABI=0` 编译运行输出 `explicit-abi-0 OK`（整体退出码 `0`） | `wp0-gcc-r15-abi-baseline.log`, `a3-abi-probe.log` |
| **A4** UAPI、架构、硬化与 LTO 探针 | **PASS** | `uapi.c` 输出 `7.3.7`（匹配冻结 `kernel-7.3`）；`gcc -dumpmachine` 为 `x86_64-openwrt-linux-gnu`；`readelf` 命中 `DYN`（PIE）、`Advanced Micro Devices X86-64`、`GNU_RELRO`、`BIND_NOW`、`RELR`、`__stack_chk_fail`；`-flto` 探针输出 `LTO=42`（退出码 `0`） | `a4-uapi-hardening-lto.log` |
| **A5** M2 必需工具与临时头文件可用性 | **PASS** | `bash 5.3.20`、`gawk 5.4.1`、`bison 3.8.2`、`diff/cmp 3.10`、`m4 1.4.19`、`sed 4.10`、`grep 3.12`、`find/xargs 4.10.0`、`tar 1.35`、`gzip 1.15`、`make 4.4.1`、`perl v5.44.0`、`python3 3.14.10`（标准库导入通过）全部正常；`<zlib.h>`/`-lz` 与 `<zstd.h>`/`-lzstd` 压缩解压探针均输出 OK（退出码 `0`） | `a5-tools-headers.log` |
| **A6** 内核只读、断网、无私钥与 OverlayFS 零写入 | **PASS** | `--ro-bind` 与 `--ro-overlay` 下写 `/`、`/etc`、`/usr` 全部触发内核 `errno=30 (EROFS)`，`/work` 可写，外联 `1.1.1.1:80` 返回 `errno=101 (Network is unreachable)`，`/proc/net/route` 仅表头行，无私钥；`--apk-overlay-install` 安装 `zlib-dev` 成功（`OK: 233.4 MiB in 163 packages`），操作前后 `seed-root-m1` 全目录树 SHA-256 均为 `87c733eda57e92d6a898d07ef18641050bc28f16ba3e87ac4910046a3ec6c8f1`（零字节变化） | `a6-isolation-overlay.log` |
| **A7** 门禁、幂等、锁互斥与宿主单测 | **PASS** | `NATIVE_ROOT` 与 `--root` 均被拒绝（退出码 `2`）；重复执行 `make native-seed` 幂等跳过（退出码 `0`）；`NATIVE_REBUILD`/`NATIVE_SEED_FORCE` 非 `1` 值（`0`/`2`/`true`/`yes`）全部拒绝（退出码 `2`）；`make -n native-seed` 与 `make -n native-shell` 严格零写入；`test-native-seed.py`（7/7）、`test-native-run.py`（6/6，含并发 `checkout-lock.py` 互斥）、`audit-feed-mirrors.py` 与 `git diff --check` 全部通过 | `a7-gates-tests.log` |

### 4. M1 放行结论

A1–A7 全部通过且原始证据完整归档，**M1 已达标并冻结停下**，等待人工放行后再进入 M2 编码。

---

## M1 审查缺陷修复与重验批次（2026-12-02）

- **验证日期**：2026-12-02
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m1-20261202/`
- **冻结临时根路径**：`build_dir/native-seed/seed-root-m1`
- **生成代际 ID**：`m1-18240cc73e9e7d60`
- **`feeds/packages` 独立提交**：`2e1c8c48d`（经 `audit-feed-mirrors.py` 校验精确匹配 `patches/feeds/0056-packages-local-snapshot.patch`）
- **验证范围说明**：
  - **源码与宿主包构建/审计**：已执行（`NATIVE_REBUILD=1 make native-seed NATIVE_JOBS=16` 空输出冷重建、`test-native-seed.py` 8/8、`test-native-run.py` 6/6、`test-custom-package-updates.py` 59/59、`audit-feed-mirrors.py`、`git diff --check`）。
  - **沙箱运行期探针（`bwrap` 非特权内核只读 / 真覆写 OverlayFS）**：已执行（A1–A7 及 6 项审查缺陷专项回归）。
  - **VM 与物理设备验证**：本阶段不适用（M1 为一次性阶段 0 临时自举底座，不产出固件镜像，也不进入正式发行包仓）。

### 1. 本次修复的 6 项审查缺陷

1. **`--ro-overlay` 叠层顺序**：[scripts/native-run.py](../../../scripts/native-run.py) 及计划文档修正为 `--overlay-src <seed-root> --overlay-src <overlay_upper> --ro-overlay /`（`bwrap 0.13.1` 自底向上叠加，使增量层覆盖底层）。
2. **宿主验签门禁**：[scripts/native-seed.py](../../../scripts/native-seed.py) 在缺失 `topdir/staging_dir/host/bin/apk` 时强制报错不再静默跳过；[scripts/native-run.py](../../../scripts/native-run.py) 强制传入 `check_apk_verify=True`。
3. **glibc 2.44 链接桩**：`feeds/packages/devel/gcc/Makefile`（升至 `15.3.0-r18`）在 `CONFIG_LIBC_USE_GLIBC=y` 时同步拷贝 8 字节空归档桩 `libpthread.a`、`libdl.a`、`librt.a`、`libutil.a`、`libanl.a` 至 GCC 库目录，解决 `-pthread`/`-lpthread`/`-ldl`/`-lrt` 链接失败且不与 `glibc-distro-compat` 冲突。
4. **`python3` 模块化 `=m` 守卫**：`feeds/packages/lang/python/python3/Makefile`（升至 `3.14.10-r5`）将 8 个可选子包条件由 `ifneq (...,y)` 改为 `ifeq (...,)`，与 `$(if ...)` 及 `files/python3-package-*.mk` 对齐。
5. **APK 不可变性与文件归属**：`feeds/packages/lang/perl/Makefile` 补充 `PKG_CONFIG_DEPENDS:=CONFIG_PACKAGE_perlbase-gdbm-file` 并避开已保留的 `r2`/`r3` 升至 `5.44.0-r4`；[package/custom/native-libs-dev/Makefile](../../../package/custom/native-libs-dev/Makefile) 移出 `zstd.h`/`zstd_errors.h`/`libzstd.pc`、改依赖 `+libzstd-dev` 并避开已发布的 `1-r16` 升至 `1-r17`。
6. **交叉/宿主路径泄漏校验**：[scripts/native_flags.py](../../../scripts/native_flags.py) 将 `-isysroot` 纳入 `FORBIDDEN_FLAG_PATTERNS`，并按 `shlex` token 拦截 `/home/`、`/root/`、`/srv/`、`/opt/`、`/usr/local/`、`/lib/x86_64-linux-gnu`、`/usr/lib/x86_64-linux-gnu` 及路径标志中的 `/tmp/`、`/var/`。

### 2. 新批次冻结产物摘要

| 产物 | SHA-256 / 统计 |
| --- | --- |
| 自签索引 `build_dir/native-seed/repo/packages.adb` | `8fd46b1182f436af985df6eab2275fbe30c1b1d412e71e811f4c35df2832f4b2` |
| 本批公钥 `build_dir/native-seed/topdir/public-key.pem` | `e201d940876a324e2fbeae97842eec5eccd1a8115e01441be73033ea8809d4d8` |
| `seed-root-m1` 全目录树摘要 `root_tree_sha256` | `619219c12fd3d493cfa3caa4a8cca0eec11401653e8c98af2f1dfcf200724b60` |
| M1 签名 APK 总数 / 装根总大小 | `163` 个 APK / `233.4 MiB`（零禁入包） |
| `gcc-15.3.0-r18.apk` | `9544f83987e6e4fe91063335be4220d407ae0bd0e75e60d16c0c9f4f53b3889c` |
| `libzstd-dev-1.6.0-r3.apk` | `76b47a94f4f8512109eecee54ec6d9dbaf45a8539fce186ba74861a7065f389e` |
| `zlib-dev-2.3.3-r4.apk` | `53db453c4f9834a1f48ddb43bde26b3940456487044ca649e264cec18173d821` |
| `python3-light-3.14.10-r5.apk` | `51db613d518b77e0a97de51294895a4403cbb35563851e00b6344c4b2578c059` |
| `perl-5.44.0-r4.apk` | `8c8070a25fc2a407080157cb9ac0f5471ac3478bd601685186368d4e45678698` |
| `perlbase-config-5.44.0-r4.apk` | `2ba154c8d040531077f0a30f69b83d312bbf17fea58c8c03a26329c4e64251ff` |
| `bash-5.3-r9.apk` | `531d9bb478205f540409736e02d8310b75cd08c1e60b00b2a65c143f87bc9c68` |

### 3. 重验与回归矩阵

| Check | Result | 关键实测输出与退出码 | 原始证据文件 |
| --- | --- | --- | --- |
| **A1–A4** 构建范围、审计、ABI、UAPI/硬化/LTO | **PASS** | 冷重建退出码 `0`（163 个签名 APK，0 禁入包，0 次目标 `apk` 编译）；`--verify` 与 `apk verify` 全通过；`gcc-15.3.0-r18` 默认 `_GLIBCXX_USE_CXX11_ABI 1`、`cross-library OK` 与 `explicit-abi-0 OK`；UAPI `7.3.7`、PIE/SSP/RELRO/BIND_NOW/RELR 与 `LTO=42` 全通过 | `a1-scope-check.log`, `a2-audit-check.log`, `a3-abi-probe.log`, `a4-uapi-hardening-lto.log` |
| **A5 + 缺陷 3 回归** 工具、头文件与 `-pthread/-ldl/-lrt` 链接 | **PASS** | 15 个 M2 工具、`zlib`/`zstd` 探针全部通过；`-pthread`、`-lpthread`、`-ldl`、`-lrt`、`-lutil -lanl` 及 `g++ -pthread`（`std::thread`）全部编译运行通过（`LINK_C_OK` × 5、`LINK_CXX_OK`） | `a5-tools-headers.log` |
| **A6 + 缺陷 1 回归** 真覆写 OverlayFS 升级与内核只读 | **PASS** | 用本批私钥自签 `zlib-dev=2.3.3-r99`（覆写 `/usr/include/zlib.h` 为 `/* UPGRADED_ZLIB_HEADER_PROBE */`），经 `--apk-overlay-install` 升级成功（`Upgrading zlib-dev (2.3.3-r4 -> 2.3.3-r99)`）；随后 `--overlay-upper` 挂载后读出新内容且写 `/ro_probe` 与 `/usr/include/zlib.h` 均返回内核 `EROFS (errno=30)`；操作前后 `seed-root-m1` 全目录树 SHA-256 均为 `619219c12fd3d493cfa3caa4a8cca0eec11401653e8c98af2f1dfcf200724b60`（零字节变化） | `a6-isolation-overlay.log` |
| **A7 + 缺陷 2/4/5/6 回归** 验签门禁、`=m`、APK 身份与路径校验 | **PASS** | 伪造无签名 `--seed-dir`（无/有 `host_apk`）均被 `verify_seed_root()` 与 `native-run.py` 拒绝；`python3` 8 处守卫已改为 `ifeq (...,)`；`perl`/`perlbase-config` 为 `5.44.0-r4`，`native-libs-dev` 为 `1-r17` 且无 zstd 归属冲突；8 组宿主/交叉路径泄漏样本全部拦截；`test-native-seed.py`（8/8）、`test-native-run.py`（6/6）、`test-custom-package-updates.py`（59/59）、`audit-feed-mirrors.py`、`git diff --check` 与幂等 `make native-seed` 全通过 | `a7-gates-tests.log` |

**放行状态（2026-12-02 最终放行）**：
- 已完成独立对抗审查后的宿主侧收口加固（零重编 `seed-root-m1`）：
  1. **F4（计划文档叠层顺序）**：[docs/native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md) 中 M2.2、M2.3、M3 残留的 3 处 `--overlay-src` 顺序已更正为 `--overlay-src <base> --overlay-src <upper> --ro-overlay /`。
  2. **F5（只读/`0200` 目录清理）**：[scripts/native-seed.py](../../../scripts/native-seed.py) 的 `make_tree_writable()` 改为迭代式先 `chmod | 0o700` 再 `os.scandir()`，支持解锁 OverlayFS `0200` `ovl_work/work` 与 `0555` copy-up 目录；[include/toplevel.mk](../../../include/toplevel.mk) 的 `distclean` 在删除前对 `build_dir/native-seed` 补加 `u+rwX`。
  3. **F2 + F6（种子根一致性校验）**：[scripts/native-seed.py](../../../scripts/native-seed.py) 的 `verify_seed_root()` 新增校验 `/etc/apk/keys == ['public-key.pem']`、`/usr/lib/apk/db/installed` 存在，以及 `topdir/.config` SHA-256 匹配 `manifest['config_effective_sha256']`。
  4. **F3（编译环境变量与路径泄漏加固）**：[scripts/native_flags.py](../../../scripts/native_flags.py) 补全 `PKG_CONFIG_LIBDIR`/`LD_RUN_PATH`/`C_INCLUDE_PATH`/`CPLUS_INCLUDE_PATH`/`CPATH`/`LIBRARY_PATH`/`COMPILER_PATH`/`GCC_EXEC_PREFIX` 与 `/usr/include/x86_64-linux-gnu`，统一拦截紧贴/空格/`=` 路径形参（含 `/var/`、`-include`/`-imacros`、`-specs`）、`-Wl,-L`/`-rpath`/`-rpath-link`/`--dynamic-linker`（含拆段 `-Wl,-rpath -Wl,...`）与 `-f*-prefix-map=` 路径泄漏，并同步校验 `CFLAGS`/`CXXFLAGS` 通用 `x86-64` 基线与禁止非基线 `-march=`/`-mtune=` 覆盖。
- **收口验证（宿主单测与沙箱探针；VM/真机本阶段不适用）**：
  - `python3 scripts/tests/test-native-seed.py -v`：**9/9 PASS**
  - `python3 scripts/tests/test-native-run.py -v`：**6/6 PASS**
  - `python3 scripts/native-seed.py --output-dir build_dir/native-seed --verify`：**PASS**（冻结根 `m1-18240cc73e9e7d60`、`root_tree_sha256=619219c12fd3d493cfa3caa4a8cca0eec11401653e8c98af2f1dfcf200724b60` 零字节变化）
  - `python3 scripts/native-run.py --nonblocking -- /usr/bin/bash -c 'echo "CFLAGS=$CFLAGS"; echo "CXXFLAGS=$CXXFLAGS"'`：**PASS**
  - `git diff --check`：**PASS**
- **记账备忘（不阻断 M2）**：`feeds/packages/utils/zstd/Makefile` 中 `libzstd-dev` 的 `DEPENDS:=libzstd` 缺 `+`（且 `configs/x86-64-systemd-desktop.config` 尚未显式同步 `CONFIG_PACKAGE_libzstd-dev=y`），于 M3/M4 或下次主仓发布前补齐。
- **里程碑结论**：`seed-root-m1`（`m1-18240cc73e9e7d60`）正式**冻结只读**，**M1 验收关闭，正式放行进入 M2**。

---

## M2 重做批次（单次 3 阶段 GCC 15.3.0 自举 + 基础工具链直出 + 零-M1 只读 `m2-toolchain-root`）

- **验证日期**：2026-12-02（UTC `2026-12-02T12:42:50Z`）
- **实施细化方案**：[native-userspace-m2-plan.md](native-userspace-m2-plan.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m2-20261202/`
- **冻结产物路径**：`build_dir/native-m2/m2-toolchain-root`（273 MiB，27 个已装包，0 个 M1 包）与 `build_dir/native-m2/repo`（96 MiB，32 个正式签名 APK）
- **生成代际 ID**：`m2-966a74e5d0c4df72`
- **验证范围说明**：
  - **源码与宿主包构建/审计**：已执行（空 `build_dir/native-m2` 冷构建 `make native-m2 NATIVE_JOBS=16` 耗时 `1194s` / `19m54s`、独立 `stage2 == stage3` 逐文件比对、32 个 APK 全量解包 ELF/RPATH/`PT_INTERP`/SONAME/硬化/`.comment` 扫描、宿主 `apk verify`/`apk audit --system`/`apk audit --full`、110 项宿主单测、`elf-abi.py` 跨 staging 隔离负例、交叉 `make defconfig` 零冲突回归、`audit-feed-mirrors.py`、`git diff --check`）。
  - **沙箱运行期探针（纯零-M1 `bwrap` 非特权内核只读 / 方案 A 增量 OverlayFS，严禁挂载 `seed-root-m1`）**：已执行（B6–B8 全部探针 + 跨库交叉 `libsample_cross.so` 链接探针 + `ENETUNREACH` 断网探针）。
  - **VM 与物理设备验证**：本阶段不适用（M2 仅交付冻结只读原生工具链底座 `m2-toolchain-root` 与签名仓 `m2-toolchain-repo`，不产出固件镜像，也不进入正式发行包仓；首次 VM 冷启动验收位于 M4）。

### 1. 冻结输入与配置摘要

| 项目 | 标识 / SHA-256 |
| --- | --- |
| 宿主机内核与 `bwrap` | `Linux 7.3.6+deb14-amd64` / `bubblewrap 0.13.1` |
| 主仓冷构建提交 | `95535d2baa8bcb661e5c75f20d9a64486b8b1274`（工作区干净） |
| `feeds/packages` 独立提交 | `73038e1e665f2f4c8943fc4d433b279d38da3ef4`（经 `audit-feed-mirrors.py` 校验精确匹配 `patches/feeds/0056-packages-local-snapshot.patch`） |
| 内核 UAPI 源码冻结版本 | `7.3.7`（[target/linux/generic/kernel-7.3](../../../target/linux/generic/kernel-7.3)，SHA-256 `27e5d05f01ffecd8db8c6a42d98fd6b186ec214d9a0996bb2a932e13ad8b273f`） |
| 依赖 M1 只读底座 | `seed-root-m1`（代际 `m1-f39c238aa3b9d4eb`，`root_tree_sha256=aeee88c2833ced45f1df2eddd7e04f84a27ee1c2d7dcbc6e7c87dc080dcb2cde`，M2 全程零字节变化） |
| 冻结源码包 `dl/`（11 份） | `linux-7.3.7`、`glibc-2.44`、`gcc-15.3.0`、`gmp-6.3.0`、`mpfr-4.2.2`、`mpc-1.3.1`、`binutils-2.46.0`、`zlib-2.3.3`、`zstd-1.6.0`、`make-4.4.1`、`pkgconf-1.8.0`（完整 SHA-256 归档于 `b1-prebuild-inputs.log`） |

> **关键校准与修复记录**：
> 1. **精简收敛拓扑**：收束为 **M2.1 单次标准 3 阶段 GCC 自举（3 遍 GCC）→ M2.2 Stage 3 GCC 直接构建全部 26 个基础工具链包 → `m2-assemble` 组装冻结**；不再引入冗余 GCC 构建轮次，也不因 Stage 3 GCC 链接 M1 `crt*.o`/`libc_nonshared.a` 与 post-compare `fixincl` 产生的历史 `.comment` 触发重编。
> 2. **GCC `850-use_shared_libgcc.patch` 修复（`73038e1e6`）**：在 `gcc/config/linux.h` 改为定义 `REAL_LIBGCC_SPEC`（含 `%{static|static-libgcc|static-pie:-lgcc -lgcc_eh}`），同时解决 `--enable-bootstrap` Stage 2/3 `-static-libstdc++ -static-libgcc` 缺失 `_Unwind_Resume` 与 `gcc/gcc.cc:init_gcc_specs()` 误将 `-lgcc_eh` 展开为 `-lgcc_eh_eh` 的双 Bug。
> 3. **审计与发布加固**：收紧 `apk audit --system` / `--full` 精确 stdout 解析；新增单 staging bundle 预检 + 原子发布回滚（兼容冻结 `0o555` 目录跨父目录重命名）；`audit_gcc_bootstrap_compare()` 实施双向 `.o` 比对、ELF/大小检查、21 项 Stage 3 产物 SHA-256 溯源，并仅跳过空 `prev-fixincludes/`（GCC 默认 `bootstrap_fixincludes=no`）。

### 2. 冻结产物与索引摘要

| 产物 | SHA-256 / 统计 |
| --- | --- |
| 自签索引 `build_dir/native-m2/repo/packages.adb` | `b8a440193749bd695d78b94cac14e8cbf9f339eab75fffa7cd5058de15527ae7` |
| 本批公钥 `m2-toolchain-root/etc/apk/keys/public-key.pem` | `e201d940876a324e2fbeae97842eec5eccd1a8115e01441be73033ea8809d4d8` |
| `m2-toolchain-root` 全目录树摘要 `root_tree_sha256` | `e476d76214de34be559392bab141cb19a239df8049aef23ccf4be496074f28de` |
| Compare 报告 `build_dir/native-m2/stage2-stage3-compare.json` | `1e19fe4d52ab2136c9aed87f7f77dbbfda66286dbf76df07148c6a005ed70136` |
| 正式签名 APK 总数 / 装根数量 / 仅留仓数量 | `32` 个 APK（`96 MiB`） / `27` 个装根（`273 MiB`，0 个 M1 包） / `5` 个仅留仓（`libc-static`、`glibc-locale-utf8`、`glibc-extra-libs`、`zlib-dev`、`libzstd-dev`） |
| `gcc-15.3.0-r19.apk` | `35bf6ed66ab56b70f85a2d32594f4dfc511bd2b70a7f2c726607f98d2c1d69fc` |
| `libgcc1-15.3.0-r19.apk` | `28386795364c9e15b4c2e731fd8f05818ff544effabdbc1c31b781478684e18d` |
| `libstdcpp6-15.3.0-r19.apk` | `a4ecbad88d02f6a62d2f343e36eac52d8c46d47d7cf35e0d4ec580e68b181dbb` |
| `libatomic1-15.3.0-r19.apk` | `120436de402e0be751ad0cddab4d8f6e04e9442a9896861f221145eb92c0d988` |
| `libquadmath1-15.3.0-r19.apk` | `84629bb40ad9c359323b27691d758a0f009816c85a8b89d54827c55ae3bb9a63` |
| `libgomp1-15.3.0-r19.apk` | `ea12a0f552447d20f2f5ca12ef094a2fabaffa6bf72be3ae0f84cccb93b3d8a4` |
| `libc-2.44-r8.apk` | `402bfa42282de41c78134159ad5bb23363a5ba28c7cbae41580b18ab5d7107a4` |
| `libc-dev-2.44-r8.apk` | `e3d9df86c38510423bccd721ace9b00accbf0d216f59cff749ff868e44f8ae2a` |
| `linux-uapi-headers-7.3.7-r1.apk` | `bdef64181614292d59a06907483a5dc6c771e8136e29e7292f35c59d4d41a932` |
| `binutils-2.46.0-r6.apk` | `6943ad79eedb99efaa22d85873b8410cb94a9aa78b58383d4bbe7e022f5aa2a9` |
| `zlib-2.3.3-r7.apk` / `zlib-dev-2.3.3-r7.apk` | `63c6a8fafb715eed1d6ebc4096d24a6251ff4cac79d9dff3a706cf52878f6849` / `2136fe18271e5c39c14668450f43e14d69e5e4672094f8cb1a2b2db77582f866` |
| `libzstd-1.6.0-r4.apk` / `libzstd-dev-1.6.0-r4.apk` | `042b412f817e920d1309c06e5c8152009691ef8c312e705617444858e78eae62` / `ab7f41c32c884481e302cdf196463138b4e960836c9a61ee265b319d87880668` |
| `pkgconf-1.8.0-r7.apk` / `make-4.4.1-r7.apk` | `770fe3a15bb3906d1ff9b45d99af7ac9c804b928746a287aa91171faaccea486` / `72efdd149a574a572b08c2217859f3ea3927cba5d6293b3e4e868cd6fb50925a` |

### 3. B1–B9 验收结果矩阵

| Check | Result | 关键实测输出与退出码 | 原始证据文件 |
| --- | --- | --- | --- |
| **B1** 冻结输入与 `seed-root-m1` 不变性 | **PASS** | 从空 `build_dir/native-m2` 冷构建 `make native-m2 NATIVE_JOBS=16` 退出码 `0`（耗时 `1194s`）；构建与全套验收前后 `seed-root-m1` 的 `root_tree_sha256` 均为 `aeee88c2833ced45f1df2eddd7e04f84a27ee1c2d7dcbc6e7c87dc080dcb2cde`（零字节变化）；主仓、`feeds/packages` 提交、`audit-feed-mirrors.py` 与 11 份 `dl/` 源码哈希完整归档 | `b1-prebuild-inputs.log`, `b1-cold-build.log`, `m2-manifest.json` |
| **B2** GCC 15.3.0 严格三阶段自举实证 | **PASS** | Out-of-tree、三元组全等 `x86_64-openwrt-linux-gnu`、`--enable-bootstrap`、`BUILD_CONFIG=''`；`stage_current == stage_final == stage_last == stage3`、`compare` 存在、无 `.bad_compare`/`stage2-lean`、日志含 `Comparing stages 2 and 3` → `Comparison successful.`；独立二次双向比对 11 个组件共 **`2504`** 个 `.o` 文件：**`0` 差异、`0` 缺失**（仅跳过空 `prev-fixincludes` 与 3 个 post-compare target 目录）；21 项入包编译器/插件/运行库 SHA-256 100% 匹配 `stage3` | `stage2-stage3-compare.json`, `b2-b8-audit.log`, `m2-audit.json` |
| **B3** 全仓 ELF 来源审计与路径净化 | **PASS** | 解包全部 `32` 个 APK，扫描 `352` 个 ELF 与 `17` 个 `.a`（共 `4253` 条 `.comment`）：**`0` 处宿主机 GCC 残留**；全部 26 个非 GCC 基础工具链包 100% 归属 Stage 3 `OpenWrt GCC 15.3.0 native-m2`（共 `4225` 条）；6 个 GCC 家族包均实证含 `native-m2`（仅含 `28` 条历史 M1 `crt*.o`/`fixincl` 标记）；`0` 条非法/空 `RPATH`/`RUNPATH`、`0` 处 `PT_INTERP` 违规（全为 `/lib64/ld-linux-x86-64.so.2`）、`0` 处硬化违规；43 个 SONAME 齐全 | `b2-b8-audit.log`, `m2-audit.json` |
| **B4** 包身份、文件归属与方案 A 洁净度 | **PASS** | 全部 32 个包版本避开 `configs/apk-elf-rebuilds.mk` 保留位且与 M1 零冲突（`libquadmath1` 一致）；`m2-toolchain-root` 仅装入精确 27 个包（`0` 个 M1 包、`0` 个文件冲突）；方案 A 负例：纯 `--ro-bind m2-toolchain-root /` 下 `#include <zlib.h>` 与 `<zstd.h>` 均编译失败（`rc=1`） | `b2-b8-audit.log`, `m2-audit.json` |
| **B5** 离线验签装根与宿主审计 | **PASS** | `native-m2.py --verify` 退出码 `0`；仅信任本批 `public-key.pem` 运行 `apk verify`（索引 + 32 APK）、`apk audit --system`（空 stdout）、`apk audit --full`（仅命中 8 条白名单骨架项）全部通过；根内无 `/usr/bin/apk`、无 `/usr/bin/bash`、无私钥，`/etc/apk` 仅含 `arch`/`keys`/`world`，merged-`/usr` 与 `/usr/bin/strings -> /usr/bin/binutils-strings` 软链完整 | `b9-idempotent-lock.log`, `logs/m2-assemble/*.log`, `m2-audit.json` |
| **B6** C++ ABI、关键运行库与补丁回归（零-M1 沙箱） | **PASS** | 纯零-M1 `--ro-bind m2-toolchain-root /` 下：默认 `_GLIBCXX_USE_CXX11_ABI=1` 链接原生 `libsample_abi1.so` 及 M1 交叉编译 `libsample_cross.so` 均输出 `cross-library OK`（对照 M1 归档 `wp0-gcc-r15-abi-baseline.log` 旧 `r15` 失败基线）；显式 `-D_GLIBCXX_USE_CXX11_ABI=0` 通过；共享库 `std::ostringstream` 输出 `oss=990`（990 补丁）；`std::locale`/`std::thread`/`-latomic`/`-lquadmath`/`-fopenmp`/`-pthread/-ldl/-lrt/-lutil/-lanl/-lm`/`iconv(GB18030→UTF-8)` 输出 `RUNTIME_OK loc=C sum=55 q=4.0` | `m2-audit.json`, `b6-b8-extra-probes.log` |
| **B7** UAPI、架构、硬化、LTO 与 Binutils zstd（零-M1 沙箱） | **PASS** | `uapi_probe` 输出 `7.3.7`；`gcc -dumpmachine` 为 `x86_64-openwrt-linux-gnu`、`gcc -v` 含 `OpenWrt GCC 15.3.0 native-m2` 与 `Supported LTO compression algorithms: zlib zstd` 且无 `/home/` 泄漏；输出 ELF 全命中 `x86-64`、PIE、SSP、RELRO、BIND_NOW、DT_RELR、Build-ID；直连 `-flto=auto`、`ar` 自动加载 `liblto_plugin.so`、`gcc-ranlib` slim LTO 均输出 `LTO=42`；`as --compress-debug-sections=zstd` 产出的目标文件含 `COMPRESSED` 节且链接运行退出码 `0` | `m2-audit.json`, `b2-b8-audit.log` |
| **B8** 零-M1 内核只读挂载与增量 OverlayFS | **PASS** | 全程不挂载 `seed-root-m1`：直接 `--ro-bind m2-toolchain-root /` 写 `/`、`/usr`、`/etc` 全部返回内核 `EROFS (errno=30)`，`/proc/net/route` 0 条外部路由，外联 `1.1.1.1:80` 返回 `errno=101 (ENETUNREACH)`；经 `--apk-overlay-install` 从 `m2-toolchain-repo` 叠装 `zlib-dev`/`libzstd-dev` 后 `pkg-config --exists zlib libzstd` 退出码 `0`、压缩解压探针输出 `ZLIB_ZSTD_OK`；全部探针前后 `m2-toolchain-root`（`e476d762...`）与 `seed-root-m1`（`aeee88c2...`）摘要均零字节变化 | `m2-audit.json`, `b6-b8-extra-probes.log` |
| **B9** 门禁、隔离负例、单测与交叉回归 | **PASS** | 空输出下 `make -n native-m2` 与 `--dry-run` 严格零写入；`NATIVE_REBUILD=0|2|true|yes` 与 `NATIVE_ROOT`/`--root` 均返回退出码 `2`；重复执行 `make native-m2` 6s 幂等跳过；并发 `--nonblocking` 锁互斥返回 `rc=1`（`checkout lock busy`）；实测 `elf-abi.py` 跨 staging 隔离负例非零报错缺失 `libc.so.6`；宿主单测 `test-native-m2.py`（23/23）、`test-native-pkg.py`（11/11）、`test-native-seed.py`（11/11）、`test-native-run.py`（6/6）、`test-custom-package-updates.py`（59/59, 1 skipped）全通过；普通交叉 `make defconfig` 退出码 `0` 零包名冲突；`audit-feed-mirrors.py` 与 `git diff --check` 全通过 | `b9-prebuild-gates.log`, `b9-idempotent-lock.log`, `b9-tests-and-regressions.log` |

### 4. 独立复核两项发现的根因核查与基线校准（`openwrt-m2-review.rmxhVGTm`）

对冻结代际 `m2-966a74e5d0c4df72` 的独立复核验证了索引与 32 个 APK 签名、空目录离线装根、Stage 2/3 2,504 个对象零差异、零宿主泄漏及全部核心运行期探针，并提出两项兼容性差异。逐项源码与对照组核查结果如下：

| 复核项 | 源码根因与对照实测 | 处置结论 |
| --- | --- | --- |
| **`libstdcpp6-15.3.0-r19` 相比 M1 少 13 个版本化符号** | M1 在 `toolchain/gcc/common.mk` 使用 `--enable-target-optspace`（`-Os`），导致 4 组 `libstdc++-v3` 目标文件未内联 13 个内部 `inline`/模板辅助函数并经 `gnu.ver` 通配规则意外导出为 `WEAK` 符号；M2 采用上游标准 `-O2` 将其正常内联消除。实测对照 GCC 15.3.0 官方 `libstdc++-v3/config/abi/post/x86_64-linux-gnu/baseline_symbols.txt`（6,095 项）：**M2 缺失 `0` 项**；这 13 个符号 **`0/13` 在官方基线中、`0/13` 在宿主机 Debian `/usr/lib/x86_64-linux-gnu/libstdc++.so.6` 中**，且扫描 `seed-root-m1`（288 个 ELF）及 `native-seed` staging（447 个 ELF）命中 **`0` 处引用**；两份复核探针（内部 `__find_public_src` 与人为 `extern template` 抑制实例化的 `basic_string::compare<string_view>`）在宿主机 Debian `g++ 16.2.0` 下同样无法链接。 | **保持冻结产物不重编**（不退回 `-Os`）；校准 B6 以 GCC 官方 `x86_64-linux-gnu/baseline_symbols.txt` 为导出兼容基线。 |
| **默认分区 LTO 链接 zlib 编码 LTO 对象报 `original not compressed with zstd`** | 上游 `gcc/lto-streamer-out.cc` 在 `--with-zstd` 下，`produce_lto_section()` 无条件将 `.ltrans*.o` 压缩头标为 `ZSTD`，而 `copy_function_or_variable()` 直接对输入函数体做原始字节拷贝（不检查/不转码），LTRANS 按 `ZSTD` 解压 zlib 负载触发 `gcc/lto-compress.cc:163` ICE；`-flto-partition=none` 跳过 WPA 分区拷贝故通过。实测**现有 OpenWrt 交叉 GCC 15.3.0** 与 **宿主机 Debian GCC 16.2.0** 均原样复现相同 ICE（`rc=1`），且交叉与 M2 原生工具链默认均只产出 zstd LTO 对象（复核通过 `recode-lto.py` 人工改写构造）。 | **保持冻结产物不重编**（不引入非上游 GCC 补丁）；校准 B7 口径为默认 `zstd` 分区 LTO + `zlib`/`libzstd` 系统库链接验证（zlib LTO 仅在单分区 `-flto-partition=none` 下读取兼容）。 |

### 5. M2 放行状态

- **验收结论**：B1–B9 全部通过，独立复核（`openwrt-m2-review.rmxhVGTm`）两项发现均已查明为上游标准 `-O2` / `--with-zstd` 既定行为并完成文档基线校准，保留原冻结产物不变。
- **冻结资产（只读不可变）**：
  - `build_dir/native-m2/m2-toolchain-root`（代际 `m2-966a74e5d0c4df72`，`root_tree_sha256=e476d76214de34be559392bab141cb19a239df8049aef23ccf4be496074f28de`）
  - `build_dir/native-m2/repo`（32 个正式签名 APK，`packages.adb` SHA-256 `b8a440193749bd695d78b94cac14e8cbf9f339eab75fffa7cd5058de15527ae7`）
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m2-20261202/`
- **交接边界**：M3 Wave 1 严禁将 `m2-toolchain-root` 直接叠在 `seed-root-m1` 之上，必须从空目录经宿主 `apk` 按 `m2-toolchain-repo` + 白名单 M1 工具拼装过渡根并在 M3 完成时彻底退场 M1。
- **里程碑结论（2026-12-02）**：`m2-toolchain-root` 与 `m2-toolchain-repo`（`m2-966a74e5d0c4df72`）正式**冻结只读**，**M2 验收关闭，正式放行进入 M3**。

---

## M3.0 生产线贯通验证批次（5 试点包 × OpenWrt Make `-j16` × 原生 APK）

- **验证日期**：2026-12-03（UTC `2026-12-02T16:48Z`）
- **实施细化方案**：[native-userspace-m3-plan.md](native-userspace-m3-plan.md) · [m3.0-pipeline-validation.md](native-userspace-m3/m3.0-pipeline-validation.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m3-20261203/`
- **过渡根路径**：`build_dir/native-m3/m3-wave1-bootstrap-root`（130 个包 = 28 个钉死 M2 包 + 102 个 M1 纯 Shell/GNU 脚手架，`root_tree_sha256=a18a38ad0b26d6fffbbdae1137c789a6f0938bc6b64c8f22073b0186b7cf582a`，留待 M3.1 完成后销毁）
- **验证范围说明**：
  - **源码与宿主包构建/审计**：已执行（空 `build_dir/native-m3` 经 `make -f native.mk` 驱动 P1 串行依赖链与 P2 `-j16` 并行冷构建、P3 增量零重编、P4 4 组局部与传递 `-dev` 重编、P6 单包配置/flags 切换、55 项宿主单测、`audit-feed-mirrors.py`、`git diff --check`）。
  - **沙箱运行期探针（`bwrap --unshare-user --uid 1000 --gid 1000 --unshare-net` 只读 / 私有 OverlayFS）**：已执行（P2 POSIX FIFO jobserver 透传与并发度采样、P5 全根白名单审计 + `pcre2`/`acl` 正反编译链接运行对照 + 私有叠层隔离、P7 零-M1 消费根离线装包执行 `grep -P` 与 `sed -E`）。
  - **VM 与物理设备验证**：本阶段不适用（M3.0 仅验证 OpenWrt Make 依赖图 × 原生 APK 生产线，不产出固件镜像，也不进入正式发行包仓；首次 VM 冷启动验收位于 M4）。

### 1. 输入基线与关键实现摘要

| 项目 | 标识 / SHA-256 |
| --- | --- |
| 宿主机内核与 `bwrap` | `Linux 7.3.6+deb14-amd64` / `bubblewrap 0.13.1` |
| `feeds/packages` 独立提交 | `0365ab691de019cf9f887aea0b2bc6b7695405e3`（`tree=53c851b1b767225f63f686636d3c72c07a719fc4`，经 `audit-feed-mirrors.py` 精确匹配 `patches/feeds/0056-packages-local-snapshot.patch`） |
| 依赖 M2 冻结底座（零修改） | `m2-toolchain-root`（代际 `m2-966a74e5d0c4df72`，`root_tree_sha256=e476d76214de34be559392bab141cb19a239df8049aef23ccf4be496074f28de`） |
| 过渡根 `m3-wave1-bootstrap-root` | `root_tree_sha256=a18a38ad0b26d6fffbbdae1137c789a6f0938bc6b64c8f22073b0186b7cf582a`（已移除 7 个 M1 遗留未版本化 `.so`，16 个 `/usr/lib/lib*.so` 严格落入冻结 M2 白名单） |

> **关键实测校准**：
> 1. **M1 脚手架 `/etc/apk/world` 解钉与兄弟运行库精确锁版本**：过渡根装包验真后保持 28 个 M2 包版本钉死，解除 102 个临时 M1 脚手架包在 `/etc/apk/world` 中的版本钉死，并在 `libattr-dev`/`libacl-dev`/`libpcre2-dev` 声明 `EXTRA_DEPENDS` 锁定同版运行库，使私有叠层安装新编 `-dev` 时自动将对应 M1 运行库平滑升级至 M3 原生版（彻底消除 `trying to overwrite usr/lib/libattr.so owned by libattr-2.6.0-r5` 冲突）。
> 2. **`sed --enable-acl` 运行时依赖补齐**：严格以冻结 `m2-toolchain-root` 作为 `NATIVE_ELF_ABI_BOOTSTRAP_ROOT`（杜绝 M1 `libattr`/`libacl`/`libpcre2` 漏检）时，实证 `sed` 同时链接 `libacl.so.1` 与 `libattr.so.1`，已在 `feeds/packages/utils/sed/Makefile` 原生段声明 `DEPENDS:=+libacl +libattr`（`NATIVE_DEV_DEPENDS` 仍仅声明 `libacl-dev`，保持 `libattr-dev` 经传递闭包与 `dev-closure.d` 自动追踪）。
> 3. **修复 `include/package.mk` 同配方兄弟 `.sonames` 自依赖**：`find_library_dependency_names` 过滤同 `Makefile` 已定义 `Package/<d>/install` 的兄弟子包，消除 `BuildPackage` 调用顺序（如 `attr` 在 `libattr` 之前）在冷构建后首次增量触发多余重编的缺陷。

### 2. M3.0 试点产物与索引摘要（12 个签名 APK + `packages.adb`）

| 产物 | SHA-256 |
| --- | --- |
| `build_dir/native-m3/stages/m3/packages/packages.adb` | `f9c6f467083b694c78555774ed9b972970f9f46cef867d6c4653cdbbf78ed48e` |
| `attr-2.6.0-r6.apk` / `libattr-2.6.0-r6.apk` / `libattr-dev-2.6.0-r6.apk` | `444fbc06...` / `5ef68c8f...` / `57152d01...` |
| `acl-2.4.0-r6.apk` / `libacl-2.4.0-r6.apk` / `libacl-dev-2.4.0-r6.apk` | `0d815fd8...` / `5205aa49...` / `237380d7...` |
| `sed-4.10-r7.apk` | `9216ace17991d67f3af48bad9fd6e408deaefa8a06eecfdea8fc66915486a63d` |
| `libpcre2-10.49-r8.apk` / `libpcre2-16-10.49-r8.apk` / `libpcre2-32-10.49-r8.apk` / `libpcre2-dev-10.49-r8.apk` | `f5c58df6...` / `ded78624...` / `d13886b0...` / `e3b5a59e...` |
| `grep-3.12-r7.apk` | `1efed29121af1cf127dc5a142674c06874d5d7c9246d9be38c0e8b4135f3e2e2` |

### 3. P1–P7 验收结果矩阵

| Check | Result | 关键实测输出与退出码 | 原始证据文件 |
| --- | --- | --- | --- |
| **P1** 依赖调度 | **PASS** | 从空 `build_dir/native-m3` 仅执行 `make -f native.mk package/feeds/packages/sed/compile V=s`（退出码 `0`）：自动装配过渡根、预置 M2 基线、扫描隔离 `.packagedeps`，按 `attr → acl → sed` 依次调度并自动叠装 `-dev`，产出 7 个签名 APK + `packages.adb`；`sed` 的 `dev-closure.d` 自动记录 `libacl-dev.dev-hash` 与传递 `libattr-dev.dev-hash` | `p1-sed-chain.log` |
| **P2** 并行构建与 FIFO Jobserver | **PASS** | 从空 `build_dir/native-m3` 执行 `make -f native.mk -j16 V=s package/feeds/packages/sed/compile package/feeds/packages/grep/compile`（退出码 `0`，总计 `80.34s` 含首次全树扫描，5 包实际构建 `42.5s`）：`BUILD_TIME_LOG` 实证 `attr ∥ pcre2`、`acl ∥ pcre2`、`sed ∥ grep` 重叠并行，`.repo-index.flock` 并发刷新零竞态；实测峰值 `peak_cc1=14`、`peak_gcc=14`（严格受顶层 `-j16` 约束，0 超卖）；探针实证沙箱内 `MAKEFLAGS` 命中 `--jobserver-auth=fifo:/work/.jobserver-fifo` | `p2-parallel.log`, `p2-build-time.log`, `p2-concurrency.log`, `p2-jobserver-probe.log` |
| **P3** 增量构建 | **PASS** | 紧接再次执行同一 `-j16` 命令：退出码 `0`、耗时 `2.20s`、`build_time_events=0`、`repacks=0`（5 包均 0 prepare / 0 configure / 0 compile / 0 repack） | `p3-incremental.log`, `p3-build-time.log` |
| **P4** 局部与传递 `-dev` 更新 | **PASS** | ① 修改叶子 `grep` → `compiled=['grep']`（其余 4 包 0 重编）；② 修改 `libacl-dev` 头文件 → `compiled=['acl', 'sed']`、`dev-hash changed=True`（`attr`/`pcre2`/`grep` 0 重编）；③ 传递更新：修改 `libattr-dev` 头文件且 `libacl-dev` 自身文件不变 → `compiled=['acl', 'attr', 'sed']`、`libattr-dev changed=True`、`libacl-dev unchanged=True`（`pcre2`/`grep` 0 重编）；④ 修改 `pcre2` 内部 `.c` → `compiled=['pcre2']`、`libpcre2-dev.dev-hash` 与 `libpcre2.sonames` mtime 均不变（`grep` 0 重编） | `p4-summary.log`, `p4-*.log` |
| **P5** 开发包管理与方案 A 洁净度 | **PASS** | ① `native-root.py verify-bootstrap` 通过，16 个 `/usr/lib/lib*.so` 与全部 `/usr/include`、`/usr/lib/{pkgconfig,cmake,*.a}` 100% 落入冻结 M2 白名单（0 个 M1 遗留 `.so`、0 个非 libc 头文件）；② 成对正反探针：`pcre2`/`acl` 裸根编译均 `rc=1` 且报 `No such file or directory`，叠装对应 `-dev` 后编译链接运行均 `rc=0`（`PCRE2_JIT=1` / `ACL_OK`）；③ 私有叠层核查：`grep` 仅含 `['libpcre2-dev']`、`sed` 仅含 `['libacl-dev', 'libattr-dev']`、`acl` 仅含 `['libattr-dev']` | `p5-dev-isolation.log`, `m3-wave1-bootstrap-manifest.json` |
| **P6** 配置与 Flags 变化 | **PASS** | 切换 `CONFIG_PCRE2_JIT_ENABLED=` + `NATIVE_EXTRA_CFLAGS_pcre2=-DP6_CUSTOM_FLAG=1` → 日志实证 `Enable JIT compiling support : no` 与 `-DP6_CUSTOM_FLAG=1`，运行探针输出 `PCRE2_JIT=0`，且无关分支 `attr`/`acl`/`sed` 0 重编；纯单包 `NATIVE_EXTRA_CFLAGS_pcre2=-DP6_CFLAGS_ONLY=1` 仅触发 `['pcre2']` 重编（`grep`/`attr`/`acl`/`sed` 全 0 重编）；恢复默认 JIT 后实证 `Enable JIT compiling support : yes` | `p6-config-change.log`, `p6-*.log` |
| **P7** 产物交付闭环与单测 | **PASS** | 宿主 `apk verify` 验证全部 12 个签名 APK + `packages.adb` 通过；仅从 `m2-toolchain-repo` + 本批 `packages.adb`（0 个 M1 仓）离线安装 `grep` 与 `sed` 至一次性消费根（7 包 / `5480 KiB`），在 `bwrap --uid 1000 --gid 1000 --ro-bind` 沙箱执行 `grep -P 'foo\d+'` 输出 `'foo123'`（`rc=0`）、`sed -E 's/a/b/'` 输出 `'blpha'`（`rc=0`）；宿主单测 `test-native-seed.py`（11/11）、`test-native-run.py`（6/6）、`test-native-pkg.py`（11/11）、`test-native-m2.py`（23/23）、`test-native-m3-pipeline.py`（4/4）及 `audit-feed-mirrors.py`、`git diff --check` 全通过 | `p7-delivery.log`, `m3.0-artifacts.sha256` |

### 4. M3.0 初次验收结论

初次验收 **P1–P7 七项全绿**（主仓 `d43afe3faf`，`feeds/packages` `0365ab691`），随后经独立复审检出 P7 索引失败重试缺口与 P6 配置来源分叉并完成第 5 节修复复测。

### 5. 独立复审阻塞项修复与千包扩展性加固（2026-12-03）

针对独立复审发现的 P7 索引刷新失败重试缺口、P6 Make/沙箱配置来源分叉，以及千包规模下锁内全仓扫描与重复索引问题，已完成以下修复并复测闭环（证据同存 `/srv/openwrt-validation/native-userspace-m3-20261203/reverify-*.log`）：

1. **P7 原子批量发布 + 增量 SHA-256 + `apk mkndx -x`**：
   - `include/package-pack.mk` 在 `NATIVE_BUILD=1` 下将每个子包的 `apk mkpkg` 输出至隔离暂存路径 `$(ADIR_$(1))/pkg.apk`（全程不持锁、不修改 `$(PACKAGE_DIR)`）；同一源码包的全部子包汇总由单一 `$(NATIVE_PUBLISH_STAMP)` 目标调用 `scripts/native-root.py publish-apks` 批量提交。
   - `publish-apks` 将新 APK SHA-256、`.dev-hash` 计算及暂存拷贝全部移出 `LOCK_EX`；锁内基于 `.repo-index.manifest` 仅增量更新变更项（未变 APK 0 次 SHA-256 重读），并调用 `apk mkndx -x packages.adb` 复用旧索引条目；新发布 APK 以 `.staged` 后缀传给 `mkndx` 确保同版本同大小同秒重建绝不误复用旧记录；仅在 `mkndx` 成功后原子替换最终 APK、`packages.adb`、清理旧版 APK 并写入 `.dev-hash`。
2. **P6 统一 `NATIVE_CONFIG` 来源与全局编译标志重建键**：
   - `rules.mk` 将 `DOTCONFIG` 规范化为绝对路径；`include/native-package.mk` 的 `NATIVE_PKG_RUN` 显式传递 `--config "$(DOTCONFIG)"`，`scripts/native-pkg.py` 与 `scripts/native-run.py` 均新增 `--config` 并对缺失文件快速失败（`exit 2`），消除回退读取 M1 `.config` 的分叉。
   - `scripts/native_flags.py` 导出 `CONFIG_FLAG_KEYS`，`include/native-package.mk` 将其全部 13 个全局优化/硬化 `CONFIG_*` 变量纳入 `NATIVE_FLAGS_KEY_VALUE`（单测强制校验两者同步）。

| 复测项 | Result | 关键实测输出 | 原始证据文件 |
| --- | --- | --- | --- |
| 干净 `-j16` 重建与批量发布 | **PASS** | 5 源码包产出全部 12 个签名 APK + `packages.adb`，`publish-apks` 仅调用 **5 次**（非 12 次）；全量 `apk verify` 均 `OK`；紧接复跑 P3 `events=0`、`publish-apks=0` | `reverify-p2.log`, `reverify-p3.log` |
| P7 索引故障注入与同路径重试 | **PASS** | 注入标记并重编 `sed`，以缺失 `NATIVE_KEY_APK_PUB` 触发失败（`rc=2`）：`sed-4.10-r7.apk` 与 `packages.adb` SHA-256 保持原样，空消费根即时离线装包通过（`rc=0`，无标记）；恢复正确公钥以同命令重试（`rc=0`）：APK 与索引同步更新，空消费根离线安装新 `sed` 通过且检出新标记；还原后复测通过 | `reverify-p7-fail.log`, `reverify-p7-retry.log`, `reverify-p7-restore.log` |
| P6 `NATIVE_CONFIG` `-O0` 切换与恢复 | **PASS** | 仅将临时 `NATIVE_CONFIG` 的 `CONFIG_TARGET_OPTIMIZATION` 改为 `"-O0 -pipe"`：5 包自动重配重编，编译器实际实参命中 `-O0 -pipe` 且 `-Os` 命中为 0（装包体积 `5480 KiB → 5988 KiB`）；恢复默认配置后 5 包自动编回 `-Os -pipe`，紧接复跑 `events=0`、`publish-apks=0` | `reverify-p6-o0.log`, `reverify-p6-o0.events`, `reverify-p6-restore.log`, `reverify-p6-inc.log` |
| 宿主单测与仓库一致性 | **PASS** | 57 项宿主单测全绿（含 `test-native-m3-pipeline.py` 6/6：覆盖批发布回滚重试、未变 APK 0 次 SHA-256 重读、`apk mkndx -x` 同版同秒重建防误复用、`demo-16` 兄弟包不被误删、`--config` 透传与 13 项 `CONFIG_FLAG_KEYS` 同步）；`audit-feed-mirrors.py` 4 仓精确匹配；`git diff --check` 通过 | `scripts/tests/test-native-m3-pipeline.py` |

### 6. M3.0 放行状态

- **放行日期**：2026-12-03
- **放行基线提交**：
  - 主仓 `openwrt_native_build`：`d43afe3faf`（M3.0 生产线桥接与 5 试点包初版）+ `6ced4d418f`（批量增量 `publish-apks` / `apk mkndx -x` / 统一 `NATIVE_CONFIG` 复审闭环）
  - `feeds/packages` `master`：`0365ab691de019cf9f887aea0b2bc6b7695405e3`（`tree=53c851b1b767225f63f686636d3c72c07a719fc4`，已同步至 `patches/feeds/0056-packages-local-snapshot.patch` 与 `configs/feed-mirrors-snapshot.json`）
- **保留交接资产**：
  - 过渡根：`build_dir/native-m3/m3-wave1-bootstrap-root`（130 包，`root_tree_sha256=a18a38ad0b26d6fffbbdae1137c789a6f0938bc6b64c8f22073b0186b7cf582a`，保留供 M3.1 Wave 1 复用并在 `m3-wave1-root` 完成后销毁）
  - 试点签名仓：`build_dir/native-m3/stages/m3/packages/`（12 个已验签试点 APK + `packages.adb`）
  - 依赖冻结 M2 底座零变更：`m2-toolchain-root`（`m2-966a74e5d0c4df72`）
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m3-20261203/`
- **里程碑结论（2026-12-03）**：P1–P7 全项及独立复审 P6/P7 阻塞项与千包扩展性加固均已复测通过，**M3.0 验收关闭，正式放行进入 M3.1**（生产线不冻结，后续按需演进）。

---

## M3 重做批次（无-M1 退场复验 + G1–G7 朴素工程验收 + 可演化 `seed-root-m3`）

- **验证日期**：2026-12-03（UTC `2026-12-03T03:58Z`–`04:44Z`）
- **实施细化方案**：[native-userspace-m3-plan.md](native-userspace-m3-plan.md) · [m3.3-retire-m1-and-gates.md](native-userspace-m3/m3.3-retire-m1-and-gates.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m3-20261203/`
- **可演化基础根与签名仓**：
  - `build_dir/native-m3/seed-root-m3`（`508 MiB`，`121` 个已装包 = `28` M2 + `63` Wave 1 + `30` Wave 2，`0` 个 M1 包，磁盘可经 `make native-m3-refresh` 演化，沙箱运行期内核只读挂载）
  - `build_dir/native-m3/repo`（`m3-tools-repo`，`127 MiB`，`174` 个正式签名 APK + `packages.adb`）
  - `build_dir/native-host/`（独立于 M1 的宿主最小打包工具、M2 同源签名密钥与基线配置）
- **生成代际 ID**：`m3-ddad208197fc9e8a`
- **验证范围说明**：
  - **源码与宿主包构建/审计**：已执行（M1 物理退场与三方公钥一致性核对、`native-host.py --verify`、`native-m2.py --verify`、`native-root.py verify-wave1`/`verify-m3`、M2 32 APK + M3 174 APK 离线 `apk verify`、`unshare` 下 `apk audit --system`/`--full`、无-M1 现场端到端构建 `which`、方案 A 全根白名单审计、从 `m3-wave1-root` 空输出 `-j16` 冷构建 `package/libs/libxml2/compile` 及兄弟并发/失败批次隔离/重试、G5 零风暴与直接/传递 `-dev` 精准重编、G6 全仓 174 APK / 434 ELF / `libgmp10` 无 AVX / 43 `.pc` + 6 `/usr/lib/cmake/*.cmake` + `_sysconfigdata` + `Config.pm` + 65 可执行脚本 shebang 审计、`elf-abi.py` 原生 staging 隔离负例、G7 两次 `make native-m3-refresh` 代际演进与热增包/改 flag、61 项宿主单测、`audit-feed-mirrors.py`、`git diff --check`）。
  - **沙箱运行期探针（纯无-M1 `bwrap --unshare-user --uid 1000 --gid 1000 --unshare-net --ro-bind` / `--ro-overlay`）**：已执行（G2 内核 `EROFS`/`ENETUNREACH`/`make native-shell` PTY 交互/未补丁 Ninja `src/inline.sh` 及全部 GNU 工具探针、G3 Autotools + 宏生态 + 多线程 Perl + Bison/Flex/gperf + gettext XML/ITS 直连 glibc + CMake 4.4.3 OpenSSL + Meson 1.11.2/Ninja 1.13.2 + 完整 Python 3 标准库/模板链/PEP 517 `flit-core` & `setuptools` 闭环及离线缺后端负例、G4 `zlib`/`pcre2`/`libxml2` 成对正反对照与第二空 `DESTDIR` 重装一致性、G7 新代际沙箱实测）。
  - **VM 与物理设备验证**：本阶段不适用（M3 交付可演化用户态原生构建基础根 `seed-root-m3` 与工具仓 `m3-tools-repo`，不产出固件镜像，也不发布至正式发行包仓；首次 VM 冷启动验收位于 M4）。

### 1. 输入基线与最终产物摘要

| 项目 / 产物 | 标识 / SHA-256 / 统计 |
| --- | --- |
| 宿主机内核与 `bwrap` | `Linux 7.3.6+deb14-amd64` / `bubblewrap 0.13.1` |
| 主仓验证提交（`openwrt_native_build`） | `35ff0f2acd7cfa4cfb0506ded51ca87ad6a691a5`（工作区干净） |
| `feeds/packages` 独立提交（`master`） | `0e1923d1f86817b898b7c9cb8de778eadc20baca`（`tree=e8fd7e777baacca1fe2b62166c2f5e39ee074402`，经 `audit-feed-mirrors.py` 精确匹配 `patches/feeds/0056-packages-local-snapshot.patch`） |
| 继承冻结 M2 底座（零修改） | `m2-toolchain-root`（代际 `m2-966a74e5d0c4df72`，`root_tree_sha256=e476d76214de34be559392bab141cb19a239df8049aef23ccf4be496074f28de`，32/32 APK SHA-256 精确匹配） |
| 三方同源公钥 SHA-256 | `e201d940876a324e2fbeae97842eec5eccd1a8115e01441be73033ea8809d4d8`（`native-host` / `m2-toolchain-root` / `seed-root-m3` 严格一致） |
| `seed-root-m3` 全目录树摘要 `root_tree_sha256` | `ddad208197fc9e8a46714a8c4da79f1e0ba0758c5849474be62267084fb65444`（代际 `m3-ddad208197fc9e8a`，`121` 装根包、`116` 条 GNU alternatives、`0` M1 包） |
| `build_dir/native-m3/repo/packages.adb` | `b13e17c52419c4167f77acd82128cf7cc246777bd204d34df1c6775ca65584db`（`174` 个签名 APK，完整列表见 `m3-repo-artifacts.sha256`） |
| `bash-5.3-r10.apk` / `coreutils-9.12-r3.apk` / `gawk-5.4.2-r2.apk` | `1268f567...` / `f3bccab5...` / `9c6b0ba2...` |
| `perl-5.44.0-r6.apk` / `python3-3.14.10-r7.apk` / `libopenssl3-3.5.9-r9.apk` | `d05ff34d...` / `2d32da42...` / `a0e00d5b...` |
| `cmake-4.4.3-r4.apk` / `meson-1.11.2-r1.apk` / `ninja-1.13.2-r2.apk` | `71664dc8...` / `1a0f43b5...` / `bc8fb206...` |
| `automake-1.18.1-r1.apk` / `libtool-2.5.4-r6.apk` / `gettext-tools-0.24.2-r9.apk` / `libxml2-16-2.15.4-r7.apk` | `8a14e7e4...` / `7bd0ed11...` / `598e3d61...` / `d3e2fbf2...` |

### 2. G1–G7 验收结果矩阵（无-M1 状态实测）

| Check | Result | 关键实测输出与退出码 | 原始证据文件 |
| --- | --- | --- | --- |
| **G1** M1 彻底退场 | **PASS** | ① `build_dir/native-seed`、`build_dir/.native-seed.retire-quarantine`、`build_dir/native-m3/m3-wave1-bootstrap-root` 均物理不存在（`m1-retirement-evidence.json` 记录 `all_passed=true`, `deleted_m1=true`, `deleted_bootstrap_root=true`），三方公钥 SHA-256 严格一致；<br>② 无 M1 下 `native-host.py --verify`、`native-m2.py --verify`、`native-root.py verify-wave1`、`native-root.py verify-m3` 均 `rc=0`；`apk verify` 验证 M2（32 APK + 索引）与 M3（174 APK + 索引）均 `rc=0`；userns uid 0 下 `apk audit --system` `rc=0` 且 **0 行 stdout**，`apk audit --full` `rc=0` 且 `122` 行全落预期白名单（`full_unexpected_lines=0`）；`m1_packages_count=0`；<br>③ 现场在 `NATIVE_STAGE=g1-e2e NATIVE_ROOT_STAGE=m3` 下完整构建 `which`（含 `010-gcc15.patch` `quilt` 补丁、`bwrap` 编译、`merge-usr.py`、`elf-abi.py`、`fakeroot`/`apk mkpkg` 签名与 `publish-apks` 索引），`rc=0`，`apk verify` `rc=0`，日志含 **`0` 次** `native-seed` 引用 | `g1-verify-and-audit.log`, `g1-e2e-build.log`, `m1-retirement-evidence.json`, `m3-manifest.json`, `native-host-manifest.json` |
| **G2** 完整原生 Shell 与 GNU 工具环境 | **PASS** | ① 纯 `--ro-bind seed-root-m3 /` 下写 `/`、`/usr`、`/etc` 全触发内核 `errno=30 (EROFS)`，`/work` 可写，外联 `1.1.1.1:80` 返回 `errno=101 (ENETUNREACH)`，无 `/usr/bin/apk`、无 BusyBox、无私钥，`/etc/apk` 仅含 `['arch', 'keys', 'world']`；<br>② `readlink -f /bin/sh=/usr/bin/bash`，`whoami=builder (1000:1000)`，`LC_ALL=C.UTF-8` 与 `xterm-256color` (`256` colors) 正常；PTY 交互 `make native-shell` 出现 `[native-m3 ~]$ ` 提示符并验证 `SHELL_OK builder 1000:1000 /usr/bin/bash`（`rc=0`）；<br>③ 从 `dl/ninja-1.13.2.tar.zst` 解出的未补丁 `src/inline.sh` 真实调用 `coreutils od` + `sed` 通过；`diffutils 3.10`/`egrep`、`grep 3.12 -P`、`find`/`xargs`、`coreutils 9.12`（`sort`/`install`/`mktemp`/`realpath`/`stat`）、`gawk 5.4.2`（数组拼接 + `-M` `2^100`）、`m4 1.4.19`、`patch 2.8`、`bc 1.08.2`、`less 710`、`getopt`/`flock`/`hexdump`、`eu-readelf`、`tar`（`gz`/`bz2`/`xz`/`zstd`/`lz4` 五格式）、`which`、`file`（`magic.mgc` 识别 ELF）、`nasm 2.16.01 -f elf64` 全通过；116 条 GNU alternatives 归属清晰，0 BusyBox | `g2-shell-and-gnu.log` |
| **G3** 主流构建体系闭环 | **PASS** | ① **Autotools + 代码生成 + 翻译**：`automake 1.18.1` + `libtool 2.5.4` + `autoconf 2.72` 实测展开 `autoconf-archive` (`AX_CHECK_COMPILE_FLAG`)、`missing-macros` (`AS_AC_EXPAND`) 与 `pkg.m4` (`PKG_CHECK_MODULES([ZLIB])`) 构建运行共享库（`AUTOTOOLS_CRC=bab1e2f2`）；多线程 `perl`（`threads`/`Thread::Queue`/`FindBin`/`Digest::SHA`/`JSON::PP`/`GDBM_File`）输出 `PERL_OK`；`bison 3.8.2` + `flex 2.6.4`（`CALC=42`）、`gperf 3.3`（`GPERF=gamma:42`）通过；`autopoint` + `xgettext --its=.../metainfo.its` + `msgmerge` + `msgfmt` 在 `en_US.utf8` + `LANGUAGE=fr` 下输出 `GETTEXT=Bonjour depuis XML ITS`，且 `gt_test` 与 `xgettext` 均无 `libintl` 动态依赖（直连 glibc）；<br>② **CMake + Meson + Ninja**：`cmake 4.4.3` 已链接 `libssl.so.3`/`libcrypto.so.3`，`-G Ninja` 构建运行 C++ OpenSSL+zlib 程序（`CMAKE_OK zlib=1.3.1.zlib-ng`）；`meson 1.11.2` + `ninja 1.13.2` 执行 `python3` 生成脚本并经 `pkg-config` 查询叠层 `zlib.pc`（`MESON_OK magic=42`）；<br>③ **完整 Python 3 + PEP 517**：验证全部标准库原生扩展（`ssl`/`hashlib`/`sqlite3`/`dbm.gnu`/`uuid`/`_uuid`/`_decimal`/`ctypes`/`xml`/`lzma`/`bz2`/`compression.zstd`/`urllib`/`email`/`venv`）及 `packaging`/`markupsafe`/`jinja2`；以 `flit-core` 与 `setuptools` 后端离线产出 2 个 wheel，经 `wheel` 检视、`installer` 装入空 `DESTDIR`、签名打 APK 装入新消费根导入并校验 `.dist-info`（`FLIT_OK 0.1.0 SETUPTOOLS_OK 0.2.0`）；缺 `flit-core` 消费根离线构建返回 `rc=1`（`Backend 'flit_core.buildapi' is not available.`） | `g3-build-systems-and-python.log` |
| **G4** APK 依赖管理与自动构建调度 | **PASS** | ① **方案 A 审计 + 成对对照**：`seed-root-m3` 实查 `usr_include=2343`（与 M2 差 `0`）、`.pc=0`、`/usr/lib/cmake/*.cmake=0`、`usr_lib_static_a=20`（差 `0`）、`usr_lib_unversioned_so=16`（全落冻结 M2 白名单，0 M1 遗留、0 M3 新增）；`zlib`/`pcre2`/`libxml2` 纯 `--ro-bind` 均 `rc=1` 报 `No such file or directory`，仅传顶层 `-dev` 经 `--apk-overlay-install` 自动求解传递闭包后同源码编译运行全通过，`seed-root-m3` 树摘要前后均为 `ddad2081...` 零变化；<br>② **Make `-j16` 跨波次自动调度与原子性**：以 `m3-wave1-root` 为基线、空 stage `g4-cold` 仅请求 `make -f native.mk -j16 package/libs/libxml2/compile`（`rc=0`，`599.49s`），自动编齐全部 `16` 个签名 APK（`libcrypt-compat`/`perl`/`openssl`/`python3`/`ninja`/`cmake`/`libxml2`），峰值 `peak_cc1_cc1plus=16`（受 `-j16` 精确约束）、FIFO jobserver 生效、`apk verify` `rc=0`；兄弟批（`gperf`/`bison`/`flex`）实证 `max_parallel_pkgs=5`（14 组重叠并行对）+ `.repo-index.flock` 无竞态；注入缺失依赖失败批返回 `rc=2`、`packages.adb` 与 `seed-root-m3` 摘要零变化，修复后同入口重试 `rc=0`；<br>③ **包管理边界**：构建全程零修改 `seed-root-m3`；破坏消费根内 `which` 后 `apk fix --reinstall which` 恢复精确 SHA-256；从已编 `libxml2` 向第二空 `DESTDIR` 重装得到 `66` 文件 `diff_keys=0, diff_vals=0` 一致拆包 | `g4-plan-a-and-paired.log`, `g4-make-scheduling-and-boundaries.log`, `g4-cold-libxml2.log`, `g4-cold-build-time.log`, `g4-sibling-build-time.log`, `g4-fail-batch.log`, `g4-retry-batch.log` |
| **G5** 增量构建零重编风暴 | **PASS** | 于隔离 btrfs-reflink 克隆 `build_dir/native-m3-g5g7` 实测：<br>① **行为等价工具升级零级联**：基线构建 `ninja`/`cmake`/`m4`/`sed`（空重跑 `events=0`），通过原生入口升级 `coreutils`（`9.12-r3 → 9.12-r4`）并 `make native-m3-refresh` 切换新代际，保留构建目录与 stamp 重跑 `ninja`/`cmake`：**`rc=0`、`events=0`、`ninja`/`cmake` APK SHA-256 零变化**；另在空 stage `g5-fresh-ninja` 验证新编 `ninja` 实际运行于 `coreutils 9.12-r4` (`od`) 底座；<br>② **声明式/传递 `-dev` 精准重编**：不变字节重打 `xz` 时 `liblzma-dev.dev-hash` 值与 `mtime` 均不变、`cmake`/`m4` `0` 重编；修改 `liblzma-dev` 头文件 `version.h` 后仅 `cmake` 自动触发重编并消费新头标记（`m4` `0` 重编）；修改传递 `libattr-dev` 头文件 `attributes.h` 后由 `dev-closure.d` 驱动仅 `sed` 自动重编并消费新头标记（`m4` `0` 重编） | `g5-g7-incremental-and-refresh.log`, `g5-*.log`, `g5-*.bt` |
| **G6** 产物无非预期宿主依赖 | **PASS** | ① **ELF 动态依赖与硬化**：冻结 M2 32/32 APK SHA-256 匹配 `m2-manifest.json`；解包扫描全部 `174` 个 M3 repo APK 共 `434` 个非 REL ELF：**`DT_NEEDED` 100% 由 M2/M3 仓满足（0 缺失）**、**`0` 条 `PT_INTERP` 违规**（全为 `/lib64/ld-linux-x86-64.so.2`）、**434/434 命中 PIE/DYN + `GNU_RELRO` + `BIND_NOW`**；仅 `perl`/`perl5.44.0` 含合法目标内部私有库路径 `RPATH=[/usr/lib/perl5/5.44.0/CORE]`（`0` 条宿主/交叉/空 RPATH）；`objdump -d` 扫描 `libgmp.so.10.5.0` 命中 **`0` 条** AVX/AVX2/AVX-512（`ymm`/`zmm`）指令；<br>② **宿主机路径泄漏检查**：扫描全部 `43` 个 `.pc`、`6` 个 `/usr/lib/cmake/*.cmake`、`_sysconfigdata__linux_x86_64-linux-gnu.py`、`Config.pm`/`Config_heavy.pl` 与 `65` 个可执行脚本 shebang：**0 处** `/home/`、`/root/`、`/srv/`、`staging_dir`、`toolchain-`、`/usr/lib/x86_64-linux-gnu` 泄漏（仅 `Config_heavy.pl` 保留 Perl 上游硬编码探测默认值 `glibpth`/`locincpth`/`loclibpth`；运行期活跃 `Config.pm` `prefix=/usr`、`libpth=/usr/lib`、`incpth=/usr/include` 零宿主机路径）；<br>③ **打包边界**：确认 `include/package-pack.mk` 仅向 `elf-abi.py` 传入原生 `STAGING_DIR_ROOT` + `m2-toolchain-root`，空原生 `staging_root` 负例按预期报错（`rc=1`）绝不回退宿主或交叉目录 | `g6-elf-and-host-leak-audit.log`, `g6-detailed-leaks-and-elfabi.log` |
| **G7** 基础环境持续升级与热补充 | **PASS** | ① **原地演化升级**：经 `make native-m3-refresh` 将 `coreutils` 从 `9.12-r3` 升至 `9.12-r4`，代际演进 `m3-ddad208197fc9e8a → m3-0f4dc992d82f72dd`，`verify-m3` `rc=0`，既有 `ninja`/`cmake` `0` 重编；备份回滚逻辑由 `test-native-m3-pipeline.py` 中 `test_m3_refresh_rollback_preserves_previous_root_on_failure` 与 `test_m3_refresh_rolls_back_snapshot_and_retries` 双单测覆盖通过；<br>② **热增包与改 flag 增量刷新**：在不清空 M3 前提下，单独以 `NATIVE_EXTRA_CFLAGS_m4=-DG7_FLAG_PROBE=1` 重编 `m4-1.4.19-r7.apk`（仅编 `m4`），经 `make native-m3-refresh NATIVE_REFRESH_PKGS=acl` 合并新包并热补充 `acl`（同时验证禁入包 `libxml2-utils` 与同版本不同字节 `libattr-dev` 冲突均被门禁拒绝），代际演进 `m3-0f4dc992d82f72dd → m3-0e561b700dfd0a92`（122 包），`verify-m3` `rc=0`，新代际沙箱内 `getfacl 2.4.0` 立即可用；<br>③ **全量宿主单测与仓库一致性**：`test-native-m3-pipeline.py`（10/10）、`test-native-m2.py`（23/23）、`test-native-pkg.py`（10/11，1 skipped：`seed-root-m1` 已物理退场）、`test-native-run.py`（6/6）、`test-native-seed.py`（11/11）、`audit-feed-mirrors.py`（4 仓精确匹配）与 `git diff --check` 全通过；清理临时测试目录后主产出 `native-host`/`native-m2`/`seed-root-m3` 复验全部 `OK` | `g5-g7-incremental-and-refresh.log`, `g7-hotadd-and-tests.log`, `g7-host-tests-and-consistency.log`, `g7-2-hotadd-m4.log` |

### 3. M3 放行结论与交接清单

- **验收结论**：M3.0（P1–P7）与 M3.1–M3.3 全部完成，无-M1 状态下 **G1–G7 七项集中验收全部通过**，最终交付产物清单（`build_dir/native-host/`、`native.mk` 与构建器薄适配、主仓与 `feeds/packages` 配方及镜像同步、可演化 `seed-root-m3` / `m3-tools-repo` / `m3-manifest.json`、验收记录与原始证据）已核对齐备。
- **交接资产**：
  - 独立宿主打包工具与密钥：`build_dir/native-host/`
  - 冻结工具链底座：`build_dir/native-m2/m2-toolchain-root`（`m2-966a74e5d0c4df72`）与 `build_dir/native-m2/repo`（32 个签名 APK）
  - 可演化 M3 基础构建根与工具仓：`build_dir/native-m3/seed-root-m3`（`m3-ddad208197fc9e8a`，121 装根包，0 M1）与 `build_dir/native-m3/repo`（174 个签名 APK）
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m3-20261203/`
- **里程碑结论（2026-12-03）**：**M3 验收正式关闭，放行进入 M4**。

---

## M4.0 阶段验收（首张可冷启动 QEMU UEFI 混合镜像 + `procd + systemd` 闭环 + V0-1–V0-7）

- **验证日期**：2026-12-03（UTC `2026-12-03T12:31Z`–`12:45Z`）
- **实施细化方案**：[native-userspace-m4-plan.md](native-userspace-m4-plan.md) · [m4.0-bootable-vm-image.md](native-userspace-m4/m4.0-bootable-vm-image.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m4-20261203/m4.0/`
- **候选镜像与合并签名仓**：
  - 镜像路径：`build_dir/native-m4/images/openwrt-m4.0-boot-combined-efi.img.gz`
  - 镜像 SHA-256：`c6ae5af00ba8a25533ec9fe0d4cdfaade584e22accf4d481553a9b041b2aae1e`
  - 镜像账本：`build_dir/native-m4/images/openwrt-m4.0-boot-combined-efi.manifest.json`
  - 合并签名仓：`build_dir/native-m4/image-repo/`（`packages.adb` SHA-256 `f91a78c752c6f029d30d5fdd6763dc0046a405d2efdef50b98beb9c12a1b96ee`）
- **验证范围说明**：
  - **源码与宿主包构建/装配检查**：已执行（`scripts/native-image.py` 多仓合并、严格公钥验签、轨道 1 ELF 载荷审计、离线装根、`merge-usr.py --aliases`、`post-install` 与 `rc.common enable`、LZ4 SquashFS + sparse GPT + GRUB EFI/BIOS 装配；`test-native-image.py`、`test-native-m3-pipeline.py`、`test-package-metadata-kconfig.py`、`test-kernel-upgrade.py` 与 `git diff --check`；V0-7 空输出冷 `udebug` → 全量 `m4.0` 与真实 `menuconfig`/`defconfig` 控制 `dbus-utils` `y`/`m`/`n` 三态对照及运行库/`-dev`/禁用项/PAM BusyBox 审计；操作前后仓库根 `.config` 均不存在）。
  - **一次性 QEMU/KVM OVMF 虚拟机验证**：已执行（以 `-machine q35,accel=kvm -cpu host -m 1024 -smp 2`、全新 `OVMF_VARS_4M.fd`、一次性 `qcow2` 叠加盘、隔离有载波 virtio 网卡、QMP PCIe 热插拔端口与串口控制台完成 **V0-1–V0-6** 全项冷启动、服务桥接重连、virtio 块设备热插拔转发、内核采用、正常重启与 `owrt-rescue-failsafe` 恢复验证）。
  - **物理路由器与正式 Feed 发布验证**：不在 M4.0 范围内（本阶段仅交付供 QEMU/KVM 验收的 M4.0 最小启动镜像与本地签名仓，不触碰物理设备、不执行 LAN Feed 发布，也不构建 `installer.iso`）。

### 1. 产物摘要与实测修正项

| 项目 / 产物 | 标识 / SHA-256 / 统计 |
| --- | --- |
| 轨道 1 内核代际与 vermagic | `7.3.7-1-openwrt` / `kernel=7.3.7~b2f83c88aa151760f4a709f84782e381-r1` / `vermagic=b2f83c88aa151760f4a709f84782e381` |
| `bzImage` 与 ESP `/boot/vmlinuz` SHA-256 | `0f043c18e94a1e0409f42448895de52566aa6dc0afd4d02f89bb5e82df719244`（严格一致） |
| 有效配置 `build_dir/native-m4/configs/m4.0.config` SHA-256 | `b61538359a5c8cbe715ea2b4b09870111000155d73aa2ac93f6259c92deacf7d`（`CONFIG_PACKAGE_dbus-utils=m`） |
| 镜像实装包分布 | 共 `157` 包：`m2=9`、`m3=30`、`m4=60`、`kernel=58`；`0` 个 `-dev` 包、`0` 个 mbedtls/BlueZ/图形栈包 |
| 分区与 GPT 校验 | `p1=128 MiB` FAT ESP、`p2=1024 MiB` LZ4 SquashFS（`PARTUUID=<root-partition-uuid>` 与 `grub.cfg` 精确匹配）、sparse GPT |
| 装配与首启实测暴露的 2 项真实问题（已正向修复） | ① `feeds/packages/utils/coreutils/Makefile` 原生安装将 `[` 直接写入 `/usr/bin/[` 与 `busybox` 冲突，已迁至 `/usr/libexec/[-coreutils` 并纳入 prio 300 `ALTERNATIVES`（`coreutils-9.12-r4`，在 M4 覆盖构建，零侵入 `seed-root-m3`）；② `package/system/systemd/Makefile` 在 glibc 下启用了 `ldconfig.service`（`ExecStart=ldconfig -X`）但未声明 `+USE_GLIBC:ldconfig`，已补齐依赖（`systemd-262-r20`）并在 `configs/native-router/m4.0.config` 显式启用 `CONFIG_PACKAGE_ldconfig=y` |

### 2. V0-1–V0-7 验收结果矩阵

| Check | Result | 关键实测输出与通过依据 | 原始证据文件 |
| --- | --- | --- | --- |
| **V0-1** UEFI 冷启动与持久 `/overlay` | **PASS** | UEFI GRUB2 冷启动 Linux `7.3.7-1-openwrt`（`/sys/firmware/efi` 存在），`mount_root` 自动格式化并挂载 `/overlay`（`/dev/loop0 f2fs`，非 `tmpfs`），`/boot` 挂载为 `vfat`（`/dev/vda1` + `/dev/vda1[/boot]`）；`/usr/bin/[` 指向 `/usr/libexec/[-coreutils`；`/etc/m40-v01-marker` 读写正常 | `vm-gates/vm-gates-receipt.json`, `vm-gates/serial.log` |
| **V0-2** Systemd PID 1 与零失败单元 | **PASS** | `/proc/1/comm == systemd` 且 `/proc/1/exe == /usr/lib/systemd/systemd`；`systemctl is-system-running == running`，`systemctl --failed` 为 **0**；`/srv/journal/.../system.journal` 持久落盘，`/usr/share/logd/journal-reader == journal-reader-v1` 且 `logread` 正常输出 | `vm-gates/vm-gates-receipt.json`, `vm-gates/journal-boot1.log` |
| **V0-3** `procd + systemd` 核心交互闭环 | **PASS** | `openwrt-ubusd`、`openwrt-procd`、`openwrt-services`、`openwrt-service-bridge`、`systemd-udevd`、`dbus`、`systemd-logind` 全部 `active`；`ubus call system board` / `service list` / `network.interface dump` 正常；`uci set/commit/get` 与 `ucode` 调用 `uci`/`ubus` 模块返回 `v03-ok\|7.3.7-1-openwrt` | `vm-gates/vm-gates-receipt.json`, `vm-gates/commands.log` |
| **V0-4** 服务桥接与瞬态 Unit 实测 | **PASS** | `scripts/tests/systemd-service-bridge-guest.py --disposable` 与独立子测试 `--disposable --reconnect` 均通过：实证瞬态单元、启停、自定义 restart、UCI reload 触发、崩退与非 root 鉴权；`ubusd` 被 `SIGKILL` 重启且 PID 变更后，ubus 对象恢复，桥接/`procd`/业务进程 PID 保持，重连后 `systemctl reload`/`restart openwrt@bridge-smoke` 控制成功 | `vm-gates/vm-gates-receipt.json`, `vm-gates/commands.log` |
| **V0-5** `systemd-udevd` 与热插拔转发 | **PASS** | 核对开机 `eth0`/`vda` 的 `udevadm info` 记录；通过 QEMU QMP 热插拔额外 `virtio-blk-pci` (`vdb`)，同一次事件 `SEQNUM=1391` 从 `90-openwrt-hotplug.rules` 经 `/usr/libexec/openwrt-udev-forward`、`procd.udev` ubus 对象完整转发至来宾临时 `/etc/hotplug.d/block/99-m40-v05-probe` 钩子并记录动作与路径，随后清理钩子并热拔除设备 | `vm-gates/vm-gates-receipt.json`, `vm-gates/commands.log` |
| **V0-6** 内核采用、重启与 Failsafe | **PASS** | `openwrt-kernel-boot.service` 完成首启采用（`Result=success`），`kernelctl status` 显示 `default/known_good/rescue=7.3.7-1-openwrt`、`phase=ready`、`ssh_service=null`，`kernelctl check` 退出码 `0`；`/usr/bin/apk` 归属 `apk-openssl-3.0.5-r22`；正常重启后 `boot_id` 变更（`<first-boot-id> → <new-boot-id>`），`systemd` PID 1 `running`/0 失败单元，`/overlay`、UCI 与 `bridge-smoke --after-reboot` 持久；设置 `next_entry=owrt-rescue-failsafe` 重启实测进入 `failsafe=true`、`PID 1=init`，手工 `mount_root` 写 `/etc/m40-failsafe-marker` 并重启恢复正常 `systemd`（`boot_id=<new-boot-id>`），标记持久且 `kernelctl check` 通过 | `vm-gates/vm-gates-receipt.json`, `vm-gates/serial.log`, `vm-gates/journal-boot3.log` |
| **V0-7** Kconfig 选包、冷调度与产物来源 | **PASS** | ① 空输出冷请求 `package/libs/udebug/compile` 自动编齐真实开发包依赖（25 APK 含 `libjson-c-dev`/`libubox-dev`/`libubus-dev`/`libuci-dev`/`libucode-dev`/`libudebug`/`libudebug-dev`），同输出续编 `m4.0` 并装配 `m` 镜像，`.packagedeps` 确认 `apk` 仅启用 `openssl` 变体且 `procd` 依赖闭包无后续阶段包；<br>② 在独立副本上经真实 PTY `menuconfig`（`mconf`）+ `defconfig` 切换 `dbus-utils` 三态并验证：`y` 态仓有 APK 且镜像请求/实装均有 `dbus-utils`；`m` 态仓有 APK 而镜像请求/实装均无；`n` 态仓无 `dbus-utils` APK（`dbus` 仍正常产出）且请求/实装均无，三态共用同一 `7.3.7-1-openwrt` 内核与 `bzImage` 摘要；<br>③ 验证 `libfstools.so`（`fstools`）、`libuclient.so`（`libuclient20201210`）、`libustream-ssl.so`（`libustream-openssl20201210`）、40 个 PAM 模块（`libpam`）与 6 个 ucode 模块均由运行包提供，`-dev` 仅留仓；镜像与候选仓 0 个 mbedtls/wolfssl/BlueZ/图形栈包；BusyBox 确认 `CONFIG_BUSYBOX_DEFAULT_PAM=y` 且 `DT_NEEDED` 含 `libpam.so.0`/`libpam_misc.so.0`；操作前后仓库根 `.config` 均不存在 | `v07/v07-receipt.json`, `v07/config-state-{y,m,n}.config`, `v07/manifest-state-{y,m,n}.json`, `v07/state-*-menuconfig.log` |

### 3. 独立复审两项整改与复测证据（2026-12-03）

针对独立复审复现的两项实测缺陷，已完成最小修改并逐项复测闭环（原始证据归档于 `/srv/openwrt-validation/native-userspace-m4-20261203/m4.0/remediation/`）：

- **整改后正式 IMG**：`build_dir/native-m4/images/openwrt-m4.0-boot-combined-efi.img.gz`
  - **新 IMG SHA-256**：`b414b683dbfd3806114098b89958da87c45afc22cfedd5d24f4a9c0d7ebb888d`
  - **新合并仓 `packages.adb` SHA-256**：`789fa93ad13401ec79404cb600333dfb9ef37f15fc1e09cd25b64f791992d0f3`（`361` APK，镜像实装 `157` 包：`m2=9`、`m3=30`、`m4=60`、`kernel=58`，含 `systemd-openwrt-18`）
  - *注：上表第 2 节的 V0-1–V0-7 证据绑定整改前镜像 `c6ae5af00ba8a25533ec9fe0d4cdfaade584e22accf4d481553a9b041b2aae1e`；本节两项整改复测绑定新镜像 `b414b683dbfd3806114098b89958da87c45afc22cfedd5d24f4a9c0d7ebb888d`。*

| 整改项 | 修改内容 | Result | 关键实测输出与退出码 | 原始证据文件 |
| --- | --- | --- | --- | --- |
| **1. 默认 journal 轮转/重启丢日志** | [package/system/systemd-openwrt/files/journald.conf](../../../package/system/systemd-openwrt/files/journald.conf) 将 `SystemKeepFree=1G` 改为 `SystemKeepFree=64M`；[package/system/systemd-openwrt/Makefile](../../../package/system/systemd-openwrt/Makefile) 原生 `PKG_RELEASE` 升为 `18` 并重装正式 IMG | **PASS** | 全新一次性 QEMU/KVM OVMF 冷启动新 IMG（`7.3.7-1-openwrt`、`systemd-openwrt-18`、`/overlay` `884M` 可用、默认配置生效 `SystemKeepFree=64M`）：首启 `boot_id=<first-boot-id>` 写入 `M40-JOURNAL-PERSIST-<nonce>` 并 `journalctl --sync`，直接从 `/srv/journal/<machine-id>/system.journal` 读回；执行 `journalctl --rotate` 后归档文件 `system@<journal-id>.journal` 完整保留且按首启 `boot_id` 查回同一标记；正常 `systemctl reboot` 后（`boot_id=<second-boot-id>`、`running`/0 失败单元、`--list-boots` 列出两次启动），`journalctl -b <first-boot-id> -t m40-journal-check` 仍精确查回同一标记 | `remediation/vm-journal/journal-remediation-receipt.json`, `remediation/vm-journal/serial.log`, `remediation/vm-journal/commands.log` |
| **2. 双轨合并漏检同字节 APK** | [scripts/native-image.py](../../../scripts/native-image.py) `merge_repos()` 改为先登记 `track_by_name` 与轨道 1 清单，再执行同字节去重，保留 M2/M3/M4 复用与高版本覆盖；[scripts/tests/test-native-image.py](../../../scripts/tests/test-native-image.py) 新增跨轨同字节负例单测 | **PASS** | ① 复用独立复审目录 `/srv/openwrt-validation/m4.0-independent-review.LnB1oa/repro/`（同一真实签名 `kmod-fs-vfat` 同放轨道 1 与 M4 仓）运行 `merge-repos`：**`exit_code=1`**，报错 `RuntimeError: Cross-track package ownership collision for kmod-fs-vfat: ['kernel', 'm4']`；<br>② `python3 scripts/tests/test-native-image.py` **6/6** 通过；<br>③ 正式四仓 `merge-repos` 与 `build` 正常通过并产出上述新 IMG（轨道 1 ELF 审计 `kmod_ko_elf=79, grub_mod_elf=541`） | `remediation/dual-track-repro.log`, `remediation/merge-manifest.json`, `remediation/openwrt-m4.0-boot-combined-efi.manifest.json` |

### 4. M4.0 放行结论

- **放行日期**：2026-12-03
- **配套 `feeds/packages` 提交**：`ab6cef0377f0809a609238c243838a73ccfdd399`（`tree=70776d4749b079ff330b27c761d5e75b199a9c75`，已同步至 `patches/feeds/0056-packages-local-snapshot.patch` 与 `configs/feed-mirrors-snapshot.json` 并通过 `audit-feed-mirrors.py`）
- **保留交接资产**：
  - 轨道 1 只读内核与引导资产：`build_dir/native-m4/kernel-tree/`（`7.3.7-1-openwrt`，72 个签名 APK + `kernel-manifest.json`，M4.1–M4.4 全程复用）
  - 正式有效配置快照：`build_dir/native-m4/configs/m4.0.config`（`CONFIG_PACKAGE_dbus-utils=m`，保留 `dbus-utils` 在仓内供后续目标端离线实装）
  - 合并签名仓与正式 QEMU UEFI 镜像：`build_dir/native-m4/image-repo/`（`361` APK）与 `build_dir/native-m4/images/openwrt-m4.0-boot-combined-efi.img.gz`（SHA-256 `b414b683dbfd3806114098b89958da87c45afc22cfedd5d24f4a9c0d7ebb888d`）
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m4-20261203/m4.0/`
- **里程碑结论（2026-12-03）**：M4.0 **V0-1–V0-7 与独立复审两项整改全部通过**，首张双轨混合 QEMU UEFI 镜像与 `procd + systemd` 闭环已实证可用，**M4.0 验收正式关闭，放行进入 M4.1**。

## M4.0 后的原生配方收敛回归（2026-12-03）

本批基于主仓 `cee4bd5e07` 和 `feeds/packages` 的 `ab6cef037`，收敛前源码由
`native-m4.0-dual-baseline` 和其中的 feed 快照清单记录。回归复用已验收的 M2/M3
和 Track 1 产物，使用独立输出重新构建 M4.0 用户态。

| 验证 | 结果 |
| --- | --- |
| Kconfig 与 M4.0 用户态构建 | **PASS**。有效配置 SHA-256 与 M4.0 基线一致，从空输出完成 `native.mk m4.0`，重装候选含同样的 157 个包名。 |
| 同版本 APK | **PASS**。两个阶段签发相同版本、不同内容的测试包及其传递依赖。合仓选取后阶段 APK，使用签名索引从空根装入新内容，替换输入仓文件后已生成的签名仓仍可装入这批字节。M3 刷新合仓也通过同版本重装测试。 |
| 宿主工具入口 | **PASS**。从空输出执行 `native-host` 源码构建，实际构建宿主 APK 和 Lua 依赖，验证 19 个宿主工具。 |
| Track 1 入口 | **PASS**。独立冷建 Linux `7.3.7-1-openwrt`、固件及 GRUB PC/EFI，复验包含 65 个 kmod 的 72 个签名 APK、索引和引导资产。 |
| 宿主单测 | **66 通过，1 跳过**。M1 根已退场，跳过依赖该根的锁继承用例。主仓和 Packages 的 `git diff --check` 通过。 |
| QEMU/KVM UEFI | **PASS**。最终镜像实测 systemd PID 1、零失败单元、BusyBox 与 coreutils 的 `[` 路径、`ldconfig.service`、`kernelctl check`、ubus 和 `apk-openssl` 所有权。 |

最终镜像 SHA-256 为 `b1826aff9ae69057ecc77f11b3df7566cf892c1f58b19a4b227a193840eb933d`。
构建、签名仓、镜像清单、串口证据及两份工作树差异位于 `/srv/openwrt-validation/native-m4-recipe-cleanup.S2ZuNl/`。

---

## M4.1 阶段验收（通用 x64 认证授权、PAM OpenSSH、Polkit、HTTPS 客户端与 V1-1–V1-6）

- **验证日期**：2026-12-04（UTC `2026-12-04T03:45Z`–`04:28Z`）
- **实施细化方案**：[native-userspace-m4-plan.md](native-userspace-m4-plan.md) · [m4.1-auth-apk-kernelctl.md](native-userspace-m4/m4.1-auth-apk-kernelctl.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.1/`
- **工作目录与候选产物**：
  - `m4_base`：`build_dir/native-m4/m4.1-work`
  - 刷新版 `m3_seed`：`build_dir/native-m4/m4.1-work/m3`（代际 `m3-a9d0480cfb7ec897`，`root_tree_sha256=a9d0480cfb7ec897d9a0ed4a020a423c8c41eac4d4673131b38a96ac86f404f5`，121 包，含启用 bcrypt 的 `libcrypt-compat-4.4.38-r6.apk` SHA-256 `5b5f73a4c5ca0de2f6abc17f62f5dce9e19ced6eb62a1d372bae83747d9912ce` 及 `umask 022` 重编的 `util-linux`/`ncurses`）
  - 有效配置：`build_dir/native-m4/m4.1-work/configs/m4.1.config`（SHA-256 `8b678b044fa7a1598c46a7e1ba3291cdcf30e54e872ae417f8866dda6c140d6e`，源自 `m4.0.config` + `configs/native-router/m4.1.config` 经 `defconfig` 归一化）
  - 复用内核账本：`build_dir/native-m4/kernel-tree/kernel-manifest.json`（`7.3.7-1-openwrt`，0 次重编内核）
  - 合并签名仓：`build_dir/native-m4/m4.1-work/image-repo/`（`packages.adb` SHA-256 `5ca86759c31117d7768bd77fd4d3e5b43064f5bf44147789ec5ac8a3538af3cb`，380 APK）
  - 镜像路径：`build_dir/native-m4/m4.1-work/images/openwrt-m4.1-base-combined-efi.img.gz`
  - 镜像 SHA-256：`dcd2a9b477e30cc96dd43ca45e7564343086d832d0d6054c0468e9a6b3a5a120`
  - 镜像账本：`build_dir/native-m4/m4.1-work/images/openwrt-m4.1-base-combined-efi.manifest.json`
- **验证范围说明**：
  - **源码、构建与宿主单测检查**：已执行（`libcrypt-compat` bcrypt 启用与只读种子根 `$2b$`/`$6$` `crypt()` 探针；9 个 M4.1 原生配方编译、签名验签、ELF `DT_NEEDED` 与 `.pc` 宿主路径泄漏审计；170 个镜像实装 APK 系统目录 `0755` 权限审计 0 违例；`test-native-image.py` 7/7、`test-native-m3-pipeline.py` 10/10、`test-package-metadata-kconfig.py` 4/4、`test-merge-usr.py` 9/9、`test-kernel-upgrade.py` 43/43（5 skipped）、`native-kernel-track.py --verify-only` 及主仓与 `feeds/packages` `git diff --check`；仓库根 `.config` 不存在）。
  - **一次性 QEMU/KVM OVMF 虚拟机验证**：已执行（两台独立一次性 QEMU/KVM OVMF UEFI 来宾，`-machine q35,accel=kvm -cpu host -m 1024 -smp 2`、全新 `OVMF_VARS_4M.fd`、一次性 `qcow2` 叠加盘与隔离 `user,restrict=on` LAN 端口转发，完整通过 **V1-1–V1-6**，含重启持久性及独立干净来宾的未受信密钥负例）。
  - **物理路由器与正式 Feed 发布验证**：不在 M4.1 范围内（不触碰物理设备、不执行 LAN Feed 发布，也不构建 `installer.iso`）。

### 1. 产物摘要与正向修复项

| 项目 / 产物 | 标识 / SHA-256 / 统计 |
| --- | --- |
| 镜像实装包分布 | 共 `170` 包：`m2=9`、`m3=30`、`m4=73`、`kernel=58`；`0` 个 `-dev` 包、`0` 个 `libmbedtls`/`apk-mbedtls`/`libustream-mbedtls`/`libxcrypt`/`glib2-core`/`shadow-common` 残留 |
| 留仓包与开发包（`image-repo` 380 APK） | `dbus-utils`、`glib2-utils`、`glib2-dev`、`libduktape-dev`、`libnghttp2-dev`、`polkit-dev`、`libcurl-dev` 均经签名入仓且未装入镜像 |
| 实施与实测暴露的 3 项根因缺陷（均正向修复，零 shim） | ① `package/libs/zlib/Makefile` 中 `Package/zlib-dev` 声明 `DEPENDS:=zlib`（缺 `+`）导致条件依赖 `+LIBCURL_ZLIB:zlib-dev` 在 Kconfig `--fatalrecursive` 下触发循环依赖，已修正为 `DEPENDS:=+zlib`；<br>② `scripts/native-image.py` 未区分显式 `Build-Variant` 与同配方无变体共享子包（如 `openssh.with-pam.install` 产出的 `openssh-client`/`openssh-keygen`/`openssh-sftp-server`），已补齐 `has_variant` 判定并新增单测；<br>③ V1-3 `systemd-access grant` 实测发现 `/usr/lib` 为 `0775`（宿主机 `umask 0002` 透传至 `native.mk`/`merge-usr.py`/`elf-abi.py` 及 `base-files`/`netifd` 拷贝的源码目录），已按 `include/toplevel.mk` 规范在 `native.mk`、`scripts/elf-abi.py`、`scripts/merge-usr.py`、`scripts/native-image.py` 强制 `umask 022`，并在 `base-files`/`netifd` 去除非粘滞目录组/其他写位；重编受影响的 M3/M4 APK 后 170/170 实装 APK 系统目录权限严格 `0755` |

### 2. V1-1–V1-6 验收结果矩阵

| Check | Result | 关键实测输出与通过依据 | 原始证据文件 |
| --- | --- | --- | --- |
| **V1-1** Shadow 用户管理与 PAM 串口登录 | **PASS** | `useradd -m -s /bin/sh m41user`、`chpasswd` 与交互式 Shadow `passwd` 两次写入 `/etc/shadow` 均为 `$2b$13$` bcrypt 哈希且变更；`readlink -f /usr/bin/passwd == /usr/libexec/passwd-shadow`（归属 `shadow-4.20.2-r1`），`/usr/bin/login` 归属 `busybox-1.38.0-r20`；开启 `ttylogin=1` 后串口错密返回 `Login incorrect`，正确密码登录成功并由 `pam_systemd` 在 `loginctl list-sessions` 创建 `ttyS0` 会话 | `vm-gates/vm-gates-receipt.json`, `vm-gates/serial-vm1.log` |
| **V1-2** PAM 版 OpenSSH、User Manager 与 Sudo | **PASS** | `systemctl is-active sshd.service == active` 且 `/usr/sbin/sshd -t` 通过；从隔离 LAN 以 `m41user` 密码登录 SSH，`loginctl`、`user@1000.service`（`active`）与 `/run/user/1000/bus` 均就绪，`busctl --user status` 成功返回用户总线信息；安装 `0440` `/etc/sudoers.d/m41-test` 并经 `visudo -c` 校验，SSH 内输入密码执行 `sudo -k id -u` 返回 `0` | `vm-gates/vm-gates-receipt.json`, `vm-gates/commands.log` |
| **V1-3** 系统 D-Bus 与 Polkit 授权边界 | **PASS** | `polkit.service` 为 `active`，`busctl --system call` 成功调用 `org.freedesktop.login1`（`ListSessions`）与 `org.freedesktop.PolicyKit1`（`EnumerateActions`）；普通用户无交互执行 `systemctl --no-ask-password restart sshd.service` 与 `pkcheck` 均被拒绝返回非零；`systemd-access grant m41user sshd.service restart` 授权后同一命令执行成功且 `sshd.service` 保持 `active` | `vm-gates/vm-gates-receipt.json`, `vm-gates/commands.log` |
| **V1-4** 目标端 `apk-openssl` 离线签名安装与负例 | **PASS** | `/usr/bin/apk` 归属 `apk-openssl-3.0.5-r22`，`ldd /usr/bin/apk` 链接 M3 `libcrypto.so.3` 且无 `mbedtls`；离线注入 `dbus-utils` 与签名 `packages.adb` 经镜像公钥验签 `apk add --no-network` 实装成功，`dbus-send` 正常返回总线 ID，事务后 `/usr/bin/passwd` 仍指向 `/usr/libexec/passwd-shadow`；正常重启后（`boot_id`: `<first-boot-id> → <new-boot-id>`）`dbus-utils` 持久保留；独立干净来宾（`vm2-untrusted`）加载独立测试密钥签发的索引被明确拒绝（`UNTRUSTED signature`，`rc=1`），前后已装包清单 `cmp -s` 严格一致 | `vm-gates/vm-gates-receipt.json`, `vm-gates/serial-vm2-untrusted.log` |
| **V1-5** 并行内核 `kernelctl` 与 Python Socket 复验 | **PASS** | `sshd.service` `active`，`openwrt-kernel-boot.service` `Result=success`，`kernelctl status` 报告 `phase=ready`、`ssh_service=systemd`、`7.3.7-1-openwrt` 已采用，`kernelctl check` 退出码 `0`；`python3` 创建真实 IPv4 (`AF_INET`) 与 IPv6 (`AF_INET6`) loopback 双向 socket 通信通过，蓝牙探测符合无 BlueZ 契约（`bt=no_attr`） | `vm-gates/vm-gates-receipt.json`, `vm-gates/commands.log` |
| **V1-6** OpenSSL 统一与 HTTPS 客户端 | **PASS** | `curl --version` 显示 `libcurl/8.23.0 OpenSSL/3.5.9 zlib/1.3.1.zlib-ng zstd/1.6.0 nghttp2/1.70.0`（含 `HTTP2`/`IPv6`/`AsynchDNS`/`UnixSockets`）；对测试 CA 签发、SAN 匹配 `m41-https.local` 的 HTTPS 端点，`curl --cacert` 与 `uclient-fetch --ca-certificate` 均通过证书校验返回 `M41-HTTPS-VERIFIED-OK`（未指定测试 CA 时双客户端均拒绝）；实装清单与镜像账本 **0** 个 `libmbedtls`/`apk-mbedtls`/`libustream-mbedtls`/`libxcrypt`/`glib2-core`/`shadow-common`，`systemctl --failed` 为 **0**，`is-system-running == running` | `vm-gates/vm-gates-receipt.json`, `vm-gates/journal-vm1-boot2.log` |

### 3. M4.1 放行结论与 M4.2 交接输入

- **放行日期**：2026-12-04
- **配套 `feeds/packages` 提交**：`5f716348357e0523b43e198d72dc63700f776c53`（分支 `openwrt_native_build`）
- **M4.2 续编交接输入**：
  - `NATIVE_BASE_DIR` / `--base-dir`：`build_dir/native-m4/m4.1-work`（或基于其 `stages/m4` 副本）
  - `NATIVE_SEED_DIR` / `--m3-dir`：`build_dir/native-m4/m4.1-work/m3`（代际 `m3-a9d0480cfb7ec897`）
  - 有效配置基线：`build_dir/native-m4/m4.1-work/configs/m4.1.config`（SHA-256 `8b678b044fa7a1598c46a7e1ba3291cdcf30e54e872ae417f8866dda6c140d6e`）
  - 复用内核账本：`build_dir/native-m4/kernel-tree/kernel-manifest.json`（`7.3.7-1-openwrt`）
  - 合并签名仓：`build_dir/native-m4/m4.1-work/image-repo/`（`packages.adb` SHA-256 `5ca86759c31117d7768bd77fd4d3e5b43064f5bf44147789ec5ac8a3538af3cb`）
  - 镜像与账本：`build_dir/native-m4/m4.1-work/images/openwrt-m4.1-base-combined-efi.img.gz`（SHA-256 `dcd2a9b477e30cc96dd43ca45e7564343086d832d0d6054c0468e9a6b3a5a120`）及同名 `.manifest.json`
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.1/`
- **里程碑结论（2026-12-04）**：M4.1 **V1-1–V1-6 全部通过**，主仓与 `feeds/packages` 分别提交，**M4.1 验收正式关闭，放行进入 M4.2**。

---

## M4.2 阶段验收（核心路由数据面：Full Cone NAT、dnsmasq-full、IPv6、非特权 PPPoE 与诊断工具，V2-1–V2-5）

- **验证日期**：2026-12-04（UTC `2026-12-04T05:20Z`–`06:01Z`）
- **实施细化方案**：[native-userspace-m4-plan.md](native-userspace-m4-plan.md) · [m4.2-router-datapath.md](native-userspace-m4/m4.2-router-datapath.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.2/`
- **工作目录与候选产物**：
  - `m4_base`：`build_dir/native-m4/m4.1-work`
  - 复用 `m3_seed`：`build_dir/native-m4/m4.1-work/m3`（代际 `m3-a9d0480cfb7ec897`）
  - 有效配置：`build_dir/native-m4/m4.1-work/configs/m4.2.config`（SHA-256 `8bb5fe57804c851f59266d1d5ab69a9b16552339a6dc6590e624dc6c97c20c1b`，源自 `m4.1.config` + `configs/native-router/m4.2.config` 经 `defconfig` 归一化）
  - 复用内核账本：`build_dir/native-m4/kernel-tree/kernel-manifest.json`（`7.3.7-1-openwrt`，0 次重编内核）
  - 合并签名仓：`build_dir/native-m4/m4.2-image-repo/`（`packages.adb` SHA-256 `2992b0241ba24d443367738259daa03ae4917db051d860b0e78e4142500ebdd5`，410 APK）
  - 镜像路径：`build_dir/native-m4/images/openwrt-m4.2-datapath-combined-efi.img.gz`
  - 镜像 SHA-256：`a74c2bb98c9967deaf086819b98909aea7ebefeb1b4311efe0e3c6ac4ca5cff1`
  - 镜像账本：`build_dir/native-m4/images/openwrt-m4.2-datapath-combined-efi.manifest.json`（SHA-256 `63d17e6edd11d4ad12ef637a82841a6a76546af5c2196a46c9308929ded30da3`）
- **验证范围说明**：
  - **源码、构建与宿主单测检查**：已执行（17 个 M4.2 原生配方编译与签名入仓，30 个 M4.2 产出 APK 全量 ELF `DT_NEEDED`、`.pc`/`pcap-config` 宿主路径零泄漏与目录 `0755` 权限审计；`test-native-image.py` 7/7、`test-native-m3-pipeline.py` 10/10、`test-package-metadata-kconfig.py` 4/4、`test-systemd-service-bridge.py` 1 skipped、`native-kernel-track.py --verify-only` 及主仓与 `feeds/packages` `git diff --check`；仓库根 `.config` 不存在）。
  - **多机隔离 QEMU/KVM OVMF 虚拟机验证**：已执行（针对最终镜像 `a74c2bb98c99...`，在多台隔离 `-netdev socket` KVM OVMF 来宾拓扑中实测通过 **V2-1–V2-5** 及冷启动/failsafe 回归）。
  - **物理路由器与正式 Feed 发布验证**：不在 M4.2 范围内（不触碰物理设备、不执行 LAN Feed 发布，也不构建 `installer.iso`）。

### 1. 产物摘要与正向修复项

| 项目 / 产物 | 标识 / SHA-256 / 统计 |
| --- | --- |
| 镜像实装包分布 | 共 `195` 包：`m2=9`、`m3=30`、`m4=91`、`kernel=65`；新增 18 个 M4.2 数据面运行包（`jansson4`、`libmnl0`、`libnftnl11`、`libnfnetlink0`、`libnetfilter-conntrack3`、`libnettle8`、`libpcap1`、`libbpf1`、`nftables-json`、`firewall4`、`dnsmasq-full`、`odhcpd-ipv6only`、`odhcp6c`、`ppp`、`ppp-mod-pppoe`、`ip-full`、`ss`、`tcpdump`），`0` 个 `-dev`/`rp-pppoe-*`/`libmbedtls`/`iptables`/`kmod-netlink-diag`/`ip-tiny` 残留 |
| 留仓开发与测试包（`m4.2-image-repo` 410 APK） | 新增 10 个签名开发包（`jansson-dev`、`libmnl-dev`、`libnftnl-dev`、`libnfnetlink-dev`、`libnetfilter-conntrack-dev`、`libnettle-dev`、`libpcap-dev`、`libbpf-dev`、`libnftables-dev`、`ppp-dev`）及 2 个隔离 AC 测试包（`rp-pppoe-common`、`rp-pppoe-server`），全部留在签名仓 |
| 实施与实测暴露的正向修复项（零 shim） | ① `scripts/native-root.py` + `include/native-package.mk`：在 `seed_kernel_baseline()` 验签通过后记录 `.kernel-packages-dir` 并经 `--extra-repo-dir` 透传给 `overlay-install`（缺失索引直接报错），正向打通 `libnftables-dev`/`libnetfilter-conntrack-dev`/`ppp-dev` 叠装闭包的轨道 1 kmod 求解；<br>② `package/network/utils/iproute2/Makefile` & `package/network/services/ppp/Makefile` & `feeds/packages/net/rp-pppoe/Makefile`：按真实构建用法收窄 `PKG_BUILD_DEPENDS:=PACKAGE_tc-full:iptables`、移除 `ss` 对 `kmod-netlink-diag` 的硬依赖、移除 `ppp` 禁用 pcap 后的冗余 `libpcap`/`--with-static-pcap` 边，并移除 `rp-pppoe` 针对 musl 的 `missing-headers/net/ppp_defs.h` 垫片（直用 glibc 原生 `<net/ppp_defs.h>`）；<br>③ **V2-1/V2-2 实测暴露的 `procd-ujail` 合并 `/usr` 库路径根因**：`jail/elf.c:init_library_search()` 将 `/lib` 排在 `/usr/lib` 之前且未规范化符号链接，在 `/lib -> usr/lib` 的原生 glibc 2.44 根下把共享库挂载到沙箱 `/lib/` 而 `ld-linux-x86-64.so.2` 仅搜 `/usr/lib/`，导致 `dnsmasq` 与 `sysntpd` 在 `ujail` 中退出 `127`。新增 [170-ujail-canonicalize-library-paths.patch](../../../package/system/procd/patches/170-ujail-canonicalize-library-paths.patch) 使用 `realpath()` 规范化并去重库搜索路径（`procd` 升至 `r16`），彻底根治；<br>④ [systemd-service-bridge-guest.py](../../../scripts/tests/systemd-service-bridge-guest.py) 新增 `--skip-rpcd` 选项，并在纯路由无 `CONFIG_VETH` 内核下回落使用 `dummy` + 同级 `macvlan mode bridge`（匹配 `br-lan` MAC）完成 `ip netns` DHCP/DNS 实测；[test-systemd-router-pppoe-vm.py](../../../scripts/tests/test-systemd-router-pppoe-vm.py) 显式核对 `/proc/$pid/exe == /usr/sbin/pppd`、`Uid == 454` 与父进程 `/usr/sbin/ujail` |

### 2. V2-1–V2-5 验收结果矩阵

| Check | Result | 关键实测输出与通过依据 | 原始证据文件 |
| --- | --- | --- | --- |
| **V2-1** LAN DHCP/DNS、WAN NAT、阻断与 Full Cone | **PASS** | 3 台隔离 VM（`v21-wan` + `v21-router` + `v21-lan`）：LAN 端自 `dnsmasq-full` 获取租约 `192.168.42.147/24` 并经 `192.168.42.1` 解析 `wan.m42.lab -> 203.0.113.1`，经 Router NAT 取回随机 HTTP token；`netifd` `lan`/`wan` 均 `up: true`、`ip -4 route` 与 `nft list table inet fw4` 计数正常；WAN→LAN 非请求 TCP 探针被拒（`tcp_rc=111`）且 UDP 探针 `0` 命中；切换 `firewall.@defaults[0].fullcone='2'` 并重启防火墙零报错，`nft list chain inet fw4 srcnat_wan` 精确加载 `meta nfproto ipv4 masquerade fullcone`，NAT 取回 token 复验通过 | `v2-gates/v2-gates-receipt.json`, `v2-gates/v21-router.commands.log`, `v2-gates/v21-lan.commands.log`, `v2-gates/v21-wan.commands.log` |
| **V2-2** PPPoE 拨号、非特权 `ujail` 与断线重拨 | **PASS** | 直接运行 `scripts/tests/test-systemd-router-pppoe-vm.py`（使用本批镜像与 `m4.2-image-repo/rp-pppoe-{common,server}-4.0-r3.apk`）：`coldboot_and_failsafe` 通过（`installed_package_count=195`、`7.3.7-1-openwrt`、`failsafe_reboot=plain_reboot`）；3 台隔离 VM（`pppoe-ac` + `pppoe-router` + `pppoe-client`）实证 PPPoE 建链、LAN→WAN NAT 连通、断线后自动重拨恢复连通且 `srcnat_wan` `masquerade` 有效；重拨前后均实证 `/usr/sbin/pppd` 以非特权 `uid=454` 运行于 `/usr/sbin/ujail` 下 | `v2-2-pppoe/validation.json`, `v2-2-pppoe/pppoe-router.commands.log`, `v2-2-pppoe/pppoe-ac.commands.log`, `v2-2-pppoe/pppoe-client.commands.log` |
| **V2-3** IPv6（`odhcpd` + `odhcp6c`）实测 | **PASS** | 3 台隔离 VM（`v23-wan6` + `v23-router` + `v23-lan6`）：`odhcp6c` 取得 WAN6 地址与委派前缀 `2001:db8:4210:4::/62`，`odhcpd-ipv6only` 向 LAN 分配 `2001:db8:4210:4::1/62` 并下发 RA/DHCPv6，LAN 端取得 `2001:db8:4210:4:5054:ff:fe23:301` 与默认路由并经 Router 完成 `curl -6` HTTPv6 取回随机 token；WAN6→LAN6 非请求 TCPv6 探针被 `fw4` 阻断（`tcp6_rc=111`、`0` 命中） | `v2-gates/v2-gates-receipt.json`, `v2-gates/v23-router.commands.log`, `v2-gates/v23-lan6.commands.log`, `v2-gates/v23-wan6.commands.log` |
| **V2-4** 网络服务桥接 | **PASS** | 一次性隔离来宾写入测试 crontab 触发 `cron-config.path` 拉起 `cron.service` 后运行 `systemd-service-bridge-guest.py --disposable --network --skip-rpcd` 退出码 `0`：通过 `sshd.service`、`cron.service`、`openwrt@{network,firewall,dnsmasq,odhcpd}` 状态/重载/重启、`ip netns` 隔离 DHCP/DNS 以及全部 procd 桥接生命周期/权限/重启测试 | `v2-gates/v2-gates-receipt.json`, `v2-gates/v24-bridge.commands.log` |
| **V2-5** DNS `nftset` 快速路径与抓包诊断 | **PASS** | `readlink -f /usr/sbin/ip == /usr/libexec/ip-full`、`ip -j addr show lo` 合法 JSON、`systemctl is-system-running == running` 且 `0` 失败单元；经 UCI `config ipset` 配置 `dnsmasq-full` 并解析测试域名，netlink 快速路径集 `dns_fast` 写入 `198.51.100.77`、`libnftables` 区间回退集 `dns_interval` 写入 `198.51.100.88` 且日志零报错；`tcpdump -c 2 -i lo -nn -l icmp` 精确捕获 2 个 ICMP 回环包（`0 dropped`）；`ss -tulpn` 经 `/proc` 回退完整显示 TCP `127.0.0.1:18421`、UDP `127.0.0.1:18422` 及 `users:(("python3",...))` | `v2-gates/v2-gates-receipt.json`, `v2-gates/v25-diag.commands.log` |

<a id="m42-handoff"></a>

### 3. M4.2 放行结论与 M4.3 交接输入

- **放行日期**：2026-12-04
- **配套 `feeds/packages` 提交**：`c3d7c53ee9ddbe7a9b752833aba4a2d131ce27db`（分支 `openwrt_native_build`）
- **M4.3 续编交接输入**：
  - `NATIVE_BASE_DIR` / `--base-dir`：`build_dir/native-m4/m4.1-work`
  - `NATIVE_SEED_DIR` / `--m3-dir`：`build_dir/native-m4/m4.1-work/m3`（代际 `m3-a9d0480cfb7ec897`）
  - 有效配置基线：`build_dir/native-m4/m4.1-work/configs/m4.2.config`（SHA-256 `8bb5fe57804c851f59266d1d5ab69a9b16552339a6dc6590e624dc6c97c20c1b`）
  - 复用内核账本：`build_dir/native-m4/kernel-tree/kernel-manifest.json`（`7.3.7-1-openwrt`）
  - 合并签名仓：`build_dir/native-m4/m4.2-image-repo/`（`packages.adb` SHA-256 `2992b0241ba24d443367738259daa03ae4917db051d860b0e78e4142500ebdd5`，410 APK）
  - 镜像与账本：`build_dir/native-m4/images/openwrt-m4.2-datapath-combined-efi.img.gz`（SHA-256 `a74c2bb98c9967deaf086819b98909aea7ebefeb1b4311efe0e3c6ac4ca5cff1`）及同名 `.manifest.json`
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.2/`
- **里程碑结论（2026-12-04）**：M4.2 **V2-1–V2-5 全部通过**，主仓与 `feeds/packages` 分别提交，**M4.2 验收正式关闭，放行进入 M4.3**。

---

## M4.3 阶段验收（Web 管理与 RPC 层：uHTTPd + rpcd + 原生 `luci.mk` 与完整纯路由 LuCI，V3-1–V3-4）

- **验证日期**：2026-12-04（UTC `2026-12-04T06:20Z`–`06:57Z`）
- **实施细化方案**：[native-userspace-m4-plan.md](native-userspace-m4-plan.md) · [m4.3-luci-web-rpc.md](native-userspace-m4/m4.3-luci-web-rpc.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.3/`
- **工作目录与候选产物**：
  - `m4_base`：`build_dir/native-m4/m4.1-work`
  - 复用 `m3_seed`：`build_dir/native-m4/m4.1-work/m3`（代际 `m3-a9d0480cfb7ec897`）
  - 有效配置：`build_dir/native-m4/m4.1-work/configs/m4.3.config`（SHA-256 `26f85455e6d04d3bb7a61df3b065ef0eb82902f44d264a48711accce676878d7`，源自 `m4.2.config` + `configs/native-router/m4.3.config` 经 `defconfig` 归一化）
  - 复用内核账本：`build_dir/native-m4/kernel-tree/kernel-manifest.json`（`7.3.7-1-openwrt`，`bzImage` SHA-256 `0f043c18e94a1e0409f42448895de52566aa6dc0afd4d02f89bb5e82df719244`，0 次重编内核，65 个内核包与 M4.2 逐包一致）
  - 合并签名仓：`build_dir/native-m4/m4.3-image-repo/`（`packages.adb` SHA-256 `4d2b3a7d942e4352aa99d2e485c7e552bf7bde318a638d814024354ea9cbba04`，445 APK）
  - 镜像路径：`build_dir/native-m4/images/openwrt-m4.3-luci-combined-efi.img.gz`
  - 镜像 SHA-256：`8319b8d949565b70ab4286376b0537d7b5d13c48173d33a8b1e7183903c00492`
  - 镜像账本：`build_dir/native-m4/images/openwrt-m4.3-luci-combined-efi.manifest.json`（SHA-256 `1c63320f1baf652b322d7dcf9788f5fe6efb283b6cab78628dc2fc359b3b338f`）
- **验证范围说明**：
  - **源码、构建与宿主单测检查**：已执行（22 个 M4.3 原生配方全部在沙箱内编译/打包并签名入仓，35 个 M4.3 产包全量 `apk verify` 验签、ELF `DT_NEEDED`、权限 `0755`/0 组写违例与 `/www/cgi-bin/luci` `0755` 审计、11 个预编译 `.ut` 字节码与 3 个 `.zh-cn.lmo` 校验、`.packagedeps` 116 个活动配方 0 条 `/host/compile` 边审计；`test-native-image.py` 7/7、`test-native-m3-pipeline.py` 10/10、`test-package-metadata-kconfig.py` 4/4、`test-systemd-service-bridge.py` 1 skipped、`test-luci-firewall-fullcone.js` PASS、`native-kernel-track.py --verify-only` PASS，主仓与 `feeds/packages`、`feeds/luci` `git diff --check` 均通过；仓库根 `.config` 不存在）。
  - **一次性 QEMU/KVM OVMF 虚拟机验证**：已执行（针对最终镜像 `8319b8d94956...`，通过 `test-image-network.py` 双机隔离网络实测 **V3-1**，并在两台独立一次性 OVMF 来宾分别完成 **V3-2**、**V3-3** 目标端 `ucode` 模板加载与 **V3-4** 完整服务桥接含 `rpcd` 和 `uhttpd` 重载）。
  - **首次启动 HTTPS、物理路由器与正式 Feed 发布验证**：按既有纯路由配置未选入 `openssl-util`（`uhttpd` 保留 `-DTLS_SUPPORT=ON` 且镜像已含 `libustream-openssl`，M3 仓保留已签名 `openssl-util`）；不触碰物理设备、不执行 LAN Feed 发布，也不构建 `installer.iso`。

### 1. 产物摘要与正向修复项

| 项目 / 产物 | 标识 / SHA-256 / 统计 |
| --- | --- |
| 镜像实装包分布 | 共 `225` 包：`m2=9`、`m3=30`、`m4=121`、`kernel=65`；较 M4.2 新增 `30` 个运行包（`cgi-io`、`libiwinfo20230701`、`libiwinfo-data`、`liblucihttp0`、`liblucihttp-ucode`、`ucode-mod-html`、`rpcd`、`rpcd-mod-{file,iwinfo,luci,rrdns,ucode}`、`uhttpd`、`uhttpd-mod-ubus`、`luci`、`luci-light`、`luci-base`、`luci-lib-uqr`、`luci-theme-bootstrap`、`luci-mod-{admin-full,network,status,system}`、`luci-app-{firewall,package-manager}`、`luci-proto-{ipv6,ppp}`、`luci-i18n-{base,firewall,package-manager}-zh-cn`），`0` 个 `-dev`/`luci-build-tools`/`csstidy`/`libmbedtls`/`rp-pppoe-*` 残留 |
| 留仓开发与原生工具包（`m4.3-image-repo` 445 APK） | 新增 5 个签名留仓包：`libiwinfo-dev`、`rpcd-dev`、`liblucihttp-dev`、`luci-build-tools`（`/usr/bin/jsmin` + `/usr/bin/po2lmo`）、`csstidy`，全部留在签名仓且未入镜像 |
| 实施暴露的正向修复项（零 shim） | ① `include/scan.mk` + `native.mk`：当 `SCAN_DIR=package` 扫描 feed 软链配方时，`include/scan.mk` 原仅检查 `$(call feedname,$(SCAN_DIR))`（恒空），导致修改 `feeds/luci/luci.mk` 后未改动自身 `Makefile` 的纯数据 LuCI 配方沿用旧缓存 `.packageinfo-*`。已在 `include/scan.mk:PackageDir` 按 `$(call feedname,$(2))` 依赖 `$(TOPDIR)/feeds/<feed>/*.mk`，并在 `native.mk:NATIVE_SCAN_DEPS` 加入 `feeds/*/*.mk`，正向根治；<br>② `feeds/luci/luci.mk`：`PKG_BUILD_DIR` 改为延迟求值 `=$(BUILD_DIR)/$(PKG_NAME)` 避免在 `include/package.mk` 重定向 `BUILD_DIR` 前锁死到交叉目录；移除 `lua/host`、`luci-base/host`、`csstidy/host`、`luasrcdiet/host`、`ucode/host` 宿主边与 `HostBuild`，改为按 `htdocs`/`ucode`/`po` 实际资源声明 `NATIVE_TOOL_DEPENDS`（`luci-base` 自身使用工作目录编出的 `/work/src/src/{jsmin,po2lmo}`，下游使用签名 `luci-build-tools`、`csstidy`、`ucode`）；通过 `NATIVE_PKG_RUN` 在沙箱内运行 `JsMin`/`CssTidy`/`UtMin`/`po2lmo`，移除并行竞争的 `clean compile` 与重复 `Build/Install/Default`，并对打包目录去除 `go-w` 防止 git checkout 组写权限透传至系统目录与 ACL 文件；<br>③ 11 个编译配方全部收敛为单一原生实现并显式补齐依赖（`iwinfo` 补 `+libubox` 与 `libiwinfo-dev`、`rpcd` 保留 `-DOPENWRT_SYSTEMD` 与 `rpcd-dev`、`uhttpd` 保留 TLS/`ubus` 并按选包关闭 Lua/ucode、`rpcd-mod-luci` 补 `+libuci`、`csstidy` 透传 `NATIVE_EXTRA_CPPFLAGS:=-Icsstidy`、`luci-base` 补 `+USE_GLIBC:libcrypt-compat` 并签出 `luci-build-tools`） |

### 2. V3-1–V3-4 验收结果矩阵

| Check | Result | 关键实测输出与通过依据 | 原始证据文件 |
| --- | --- | --- | --- |
| **V3-1** 端到端网络和 LuCI HTTP 登录 | **PASS** | 对最终 M4.3 镜像运行 `scripts/test-image-network.py`（隔离双机 KVM OVMF：`router` + `client`）：`native-init`、`router-services`、`wan-dhcp`、`lan-dhcp`、`dns`、`routing-nat`、`luci-http`、`luci-auth`、`ubus-board` **9/9 全绿**（`status=passed`，来宾内核 `7.3.7-1-openwrt`） | `v3-1-network.run.log`, `v3-1-network/router.serial.log`, `v3-1-network/client.serial.log` |
| **V3-2** 防火墙、APK 管理和简体中文 | **PASS** | 一次性 KVM OVMF 来宾实测：经 `/ubus` `session.login` 与 `/cgi-bin/luci/` 认证登录；`luci.getFeatures` 返回 `apk=true`；`/cgi-bin/luci/admin/network/firewall` HTTP 200 且 `/luci-static/resources/view/firewall/zones.js` 含 Full Cone NAT UI，经 `/ubus` `uci.set` + `uci.apply` 设置 `firewall.@defaults[0].fullcone='2'` 后 `uci.get` 返回 `'2'` 且 `nft list chain inet fw4 srcnat_wan` 精确加载 `masquerade fullcone`；`/cgi-bin/luci/admin/system/package-manager` HTTP 200，经 `rpcd` 会话 ACL + `cgi-io` (`/cgi-bin/cgi-exec`) 调用 `/usr/libexec/package-manager-call list-installed`（底层 `/usr/bin/apk` 归属 `apk-openssl-3.0.5-r22`）返回全部 `225` 个已装包 JSON；切换 `luci.main.lang=zh_cn` 后，`/usr/lib/lua/luci/i18n/{base,firewall,package-manager}.zh-cn.lmo` 逐个经 `luci.core` `load_catalog`/`translate` 验证加载成功，且 `/cgi-bin/luci/admin/network/firewall`、`/cgi-bin/luci/admin/system/package-manager` 返回 `lang="zh-cn"` 与 `/cgi-bin/luci/admin/translations/zh-cn` 完整中文目录 | `v3-2-v3-4/v3-2-v3-4-receipt.json`, `v3-2-v3-4/v32-luci.serial.log`, `v3-2-v3-4.run.log` |
| **V3-3** 原生构建、签名与内核复用 | **PASS** | `.packagedeps` 116 个活动配方 17/17 关键工具与 `-dev` 调度边完整、0 条 `/host/compile` 边，构建日志 0 次用户态 `*/host/compile`；`apk verify` 严格验签 `m4.3-image-repo/packages.adb` 与全部 35 个 M4.3 产包；镜像 `0` 个 `-dev`/`luci-build-tools`/`csstidy`，权限审计 0 组写违例，`/www/cgi-bin/luci` 为 `0755`；11 个 `.ut` 模板均为 ucode 字节码（魔数 `0x1b756362`）且在目标来宾经 `/usr/bin/ucode` `loadfile()` **11/11** 加载成功；65 个内核包与 `bzImage`/`esp_vmlinuz` 摘要与 M4.2 字节一致且 `native-kernel-track.py --verify-only` 通过 | `v3-3-audit.json`, `m4.3-build.log`, `m4.3-image-build.log`, `v3-2-v3-4/v3-2-v3-4-receipt.json` |
| **V3-4** RPC 和 Web 服务桥接 | **PASS** | 独立一次性 KVM OVMF 来宾启用测试 crontab 拉起 `cron.service` 后运行 `systemd-service-bridge-guest.py --disposable --network`（不跳 `rpcd`，全覆盖 `rpcd`、`network`、`firewall`、`dnsmasq`、`odhcpd`、`sshd`、`cron`）退出码 `0`；`systemctl reload openwrt@uhttpd` 成功且 `openwrt@uhttpd` 保持 `active`，HTTP `/` 返回 `200`、`/cgi-bin/luci/` 返回 LuCI 登录页（`403` 含 `luci_username`）；`systemctl is-system-running == running` 且 `systemctl --failed` 为 **0** | `v3-2-v3-4/v3-2-v3-4-receipt.json`, `v3-2-v3-4/v34-bridge.serial.log`, `v3-2-v3-4.run.log` |

<a id="m43-handoff"></a>

### 3. M4.3 放行结论与 M4.4 交接输入

- **放行日期**：2026-12-04
- **配套 `feeds/packages` 提交**：`c9516c2d4aa0be6a9e7a02ff487afc04c81cbb6a`（分支 `openwrt_native_build`）
- **配套 `feeds/luci` 提交**：`d5739d0f843e81c1f5ddf2f8c5814404f636cda4`（分支 `openwrt_native_build`，基于 `51bc79ca02993bf2b2b0e475cff0be6e37b7b3dc`）
- **M4.4 总验收交接输入**：
  - `NATIVE_BASE_DIR` / `--base-dir`：`build_dir/native-m4/m4.1-work`
  - `NATIVE_SEED_DIR` / `--m3-dir`：`build_dir/native-m4/m4.1-work/m3`（代际 `m3-a9d0480cfb7ec897`）
  - 有效配置基线：`build_dir/native-m4/m4.1-work/configs/m4.3.config`（SHA-256 `26f85455e6d04d3bb7a61df3b065ef0eb82902f44d264a48711accce676878d7`）
  - 复用内核账本：`build_dir/native-m4/kernel-tree/kernel-manifest.json`（`7.3.7-1-openwrt`，`bzImage` SHA-256 `0f043c18e94a1e0409f42448895de52566aa6dc0afd4d02f89bb5e82df719244`）
  - 合并签名仓：`build_dir/native-m4/m4.3-image-repo/`（`packages.adb` SHA-256 `4d2b3a7d942e4352aa99d2e485c7e552bf7bde318a638d814024354ea9cbba04`，445 APK）
  - 镜像与账本：`build_dir/native-m4/images/openwrt-m4.3-luci-combined-efi.img.gz`（SHA-256 `8319b8d949565b70ab4286376b0537d7b5d13c48173d33a8b1e7183903c00492`）及同名 `.manifest.json`（SHA-256 `1c63320f1baf652b322d7dcf9788f5fe6efb283b6cab78628dc2fc359b3b338f`）
  - 原始证据归档：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.3/`
- **里程碑结论（2026-12-04）**：M4.3 **V3-1–V3-4 全部通过**，主仓、`feeds/packages` 与 `feeds/luci` 分别提交，**M4.3 验收正式关闭，放行进入 M4.4**。

---

<a id="m44-validation"></a>

## M4.4 纯路由配置定型与 M4 总验收（R1–R7，放行 M5）

- **验证日期**：2026-12-04（UTC `2026-12-04T08:42Z`–`09:02Z`）
- **实施细化方案**：[native-userspace-m4-plan.md](native-userspace-m4-plan.md) · [m4.4-router-profile-and-gates.md](native-userspace-m4/m4.4-router-profile-and-gates.md)
- **外部原始证据目录**：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.4/`
- **最终单批候选镜像与签名产物**：
  - 正式配置：[configs/x86-64-native-router.config](../../../configs/x86-64-native-router.config)（SHA-256 `26f85455e6d04d3bb7a61df3b065ef0eb82902f44d264a48711accce676878d7`，与 M4.3 交接配置字节一致，保留 `CONFIG_BPF_TOOLCHAIN_NONE=y`、`libbpf`/`libbpf-dev` 与关闭 BPF 框架的 `systemd` APK）
  - 最终镜像：`build_dir/native-m4/images/openwrt-m4-router-combined-efi.img.gz`（SHA-256 `800934b5d96dfc5afae4ceb9ac2e4cd3af24a5b8695237f358df42abad78f230`，解压后原始镜像 SHA-256 `decbad0b5685c82dbf97edc09427e6f62ab6c7764737177c11a0abf8bbe38d65`）
  - 镜像账本：`build_dir/native-m4/images/openwrt-m4-router-combined-efi.manifest.json`（SHA-256 `8476af5bd06ec901f148e947298829b6dfe4608847987d33943c64d5437d7715`）
  - 双闭包总账本：`build_dir/native-m4/m4-manifest.json`（SHA-256 `b624a8d625e64a3f3f352d7d3e9df486473d19ba0087c15439b4f1b3c5a13231`）
  - 合并签名仓：`build_dir/native-m4/image-repo/`（`packages.adb` SHA-256 `4d2b3a7d942e4352aa99d2e485c7e552bf7bde318a638d814024354ea9cbba04`，`445` APK，与 M4.3 交接索引字节一致）
  - 复用内核与底座：Track 1 `7.3.7-1-openwrt`（`bzImage` / ESP `/boot/vmlinuz` SHA-256 `0f043c18e94a1e0409f42448895de52566aa6dc0afd4d02f89bb5e82df719244`，`vermagic=b2f83c88aa151760f4a709f84782e381`）；`seed-root-m3` 代际 `m3-a9d0480cfb7ec897`；`m2-toolchain-root` 代际 `m2-966a74e5d0c4df72`；唯一信任公钥 `build_dir/native-host/keys/public-key.pem`（SHA-256 `e201d940876a324e2fbeae97842eec5eccd1a8115e01441be73033ea8809d4d8`）
- **验证范围说明**：
  - **源码与宿主包/产物检查**：已执行（`scripts/native-image.py build` 仅信任 `native-host/keys/public-key.pem` 离线合仓验签与装配；全量 `445` 个 APK + `packages.adb` 宿主 `apk verify` 验签通过；225/225 镜像实装 APK 版本/轨道/SHA-256 与 M4.3 交接零差异；38 个 M4 `*-dev` 包、6 个构建工具包与 3 个测试包 `dbus-utils`/`rp-pppoe-{common,server}` 全部留在签名仓；解包扫描全部 `160` 个实装用户态 APK 共 `529` 个 ELF：`0` 处交叉/宿主 GCC 残留、`0` 处 `PT_INTERP` 违规、`0` 处宿主 RPATH/RUNPATH 泄漏；活动构建图 `.packagedeps`、候选仓与镜像清单 `0` 个 BlueZ/Bluetooth/图形栈、`0` 个 `libmbedtls`/`wolfssl`、`0` 条 `*/host/compile` 边；`native-kernel-track.py --verify-only`、`test-native-image.py` 7/7、`test-native-m3-pipeline.py` 10/10、`test-package-metadata-kconfig.py` 4/4、`test-kernel-upgrade.py` 48/48（5 skipped）、`test-merge-usr.py` 9/9、`test-luci-firewall-fullcone.js` 与三仓 `git diff --check` 全部通过；仓库根 `.config` 不存在）。
  - **一次性 QEMU/KVM OVMF 虚拟机验证**：已执行（使用**同一张最终镜像 `openwrt-m4-router-combined-efi.img.gz`**，SHA-256 `800934b5d96d...`，全部采用 `-machine q35,accel=kvm -cpu host -m 1024/1536 -smp 2`、全新 `OVMF_VARS_4M.fd`、一次性 `qcow2` 与隔离网段，完成 **R1–R7** 全部强制门禁实测，验证前后镜像 SHA-256 零变化）。
  - **物理设备与正式 Feed 发布**：不适用 / 未执行（M4.4 放行依据隔离 VM 实测证据；LAN APK Feed 正式发布与离线安装 ISO 留待 M10）。

### 1. 双闭包与镜像实装摘要

| 项目 / 产物 | 实测统计 / 标识 |
| --- | --- |
| 镜像实装包分布（与 M4.3 逐包精确一致） | 共 `225` 包：`m2=9`、`m3=30`、`m4=121`、`kernel=65`；`0` 个差异包、`0` 个 `-dev`/构建工具/测试包进入镜像 |
| 留仓开发与构建工具包（`image-repo` 共 `445` APK） | 38 个 M4 `*-dev` 包（含 `libbpf-dev`/`glib2-dev`/`libcurl-dev`/`polkit-dev`/`libnftables-dev`/`libiwinfo-dev`/`rpcd-dev`/`liblucihttp-dev` 等）、构建工具（`csstidy`、`glib2-utils`、`lua`、`liblua5.1.5`、`luci-build-tools`、`scmp_sys_resolver`）与测试包（`dbus-utils`、`rp-pppoe-common`、`rp-pppoe-server`）均经签名保留在仓 |
| 轨道 1 ELF 载荷审计 | `kmod_ko_elf=79`、`grub_mod_elf=541`，0 违规 |
| 实装用户态 ELF 来源审计（160 个用户态 APK） | 共 `529` 个 ELF：`0` 个交叉/宿主机 GCC 产物、`0` 个非 `/lib64/ld-linux-x86-64.so.2` 解释器、`0` 条非法 RPATH/RUNPATH |

### 2. R1–R7 最终强制放行门禁实测矩阵（单批同一镜像 `800934b5d96d...`）

| 编号 | 放行项目 | Result | 关键实测输出与通过依据 | 原始证据文件 |
| :---: | --- | :---: | --- | --- |
| **R1** | **安装集与产物来源** | **PASS** | 宿主仅信任 `native-host/keys/public-key.pem` 验签 `packages.adb` 与全部 `445` 个 APK 并离线装配镜像；来宾核对全部 `78` 项关键文件（含 `/proc/1/exe`、`systemctl`、`systemd-udevd`、`shadow` 工具、`polkitd`/`pkcheck`、`dbus-daemon`、`libglib-2.0`/`libgio-2.0`、`procd`、`openwrt-service-bridge`、`ubusd`、`uci`、`ucode` + 9 个 ucode 模块、41 个 PAM 模块、`netifd`、`fw4`、`nft`、`/usr/bin/apk`、`busybox`/`login`、`sshd`、`uhttpd`、`rpcd`、`kernelctl`、`python3`）的包归属、软链目标与实际 SHA-256，**78/78** 精确匹配已验签 APK；来宾运行内核 `7.3.7-1-openwrt`，**73/73** 已加载 kmod `vermagic` 匹配 `7.3.7`；构建图/仓/镜像 **0** BlueZ/Bluetooth/图形栈、**0** `libmbedtls`、**0** 交叉用户态 ELF；`kernelctl check` 退出码 `0`（`phase=ready`、`ssh_service=systemd`）；`python3` IPv4/IPv6 loopback socket 收发通过（`v4ok`/`v6ok`）且 `has_AF_BLUETOOTH=false` | `r1-host-audit.json`, `r1-expected-files.json`, `vm-gates/r1-guest-provenance.json`, `vm-gates/m44-suite1-receipt.json` |
| **R2** | **冷启动、设备与服务** | **PASS** | UEFI（`/sys/firmware/efi`）冷启动正常 preinit、可写持久 `/overlay`（`/dev/loop0 f2fs rw`）、`/boot` (`vfat`) 与 `/srv/journal` 持久化，`/proc/1/exe == /usr/lib/systemd/systemd`，`systemctl is-system-running == running` 且 **0 失败单元**；`udevadm info` 核对 `eth0`/`eth1`/`vda` 记录，QMP 热插拔 `virtio-blk-pci` (`vdb`) 经 `openwrt-udev-forward` → `procd.udev` 触发 OpenWrt 热插拔钩子（`ACTION=add DEVNAME=vdb SEQNUM=1421 SUBSYSTEM=block`）；`systemctl` 管理 `openwrt@{network,firewall,dnsmasq,odhcpd,rpcd,uhttpd}`（状态/重载/重启均正常），`ubus call service list` 实证 5 项常驻服务的 procd 瞬态 `openwrt-*@*.service` 单元归属（`systemd_placement=unit`）；独立干净来宾完整通过 `systemd-service-bridge-guest.py`（`--disposable --network`、`--disposable --reconnect`、`systemctl reboot` + `--disposable --after-reboot`，`running`/0 失败单元） | `vm-gates/m44-suite1-receipt.json`, `vm-gates/m44-suite2-receipt.json`, `vm-gates/systemd-service-bridge-guest.json`, `vm-gates/main.serial.log`, `vm-gates/main-journal-boot1.log`, `vm-gates/bridge.serial.log` |
| **R3** | **用户、认证与授权** | **PASS** | 合并版 `shadow`（`useradd`/`chpasswd`，`/usr/bin/passwd -> /usr/libexec/passwd-shadow`）创建 `m44user`（`$2b$13$` bcrypt）；独立一次性来宾开启 `ttylogin=1` 实测串口错密返回 `Login incorrect` 拒绝、正确密码登录 `m44tty:1000` 并经 `pam_systemd` 建立 `ttyS0` `logind` 会话；经隔离 LAN 通过 PAM 版 OpenSSH 实际密码登录 `m44user`（`rc=0`），核对 `loginctl` 会话（`c3`/`c4`）、`user@1000.service == active` 与 `sudo -k -S id -u == 0`；Polkit 实测普通用户无交互执行 `systemctl --no-ask-password restart sshd.service`（`rc=1`）与 `pkcheck`（`rc=2`）均被拒，经 `systemd-access grant m44user sshd.service restart` 授权后同一命令返回 `rc=0` 且 `sshd.service` 保持 `active` | `vm-gates/m44-suite1-receipt.json`, `vm-gates/m44-suite3-receipt.json`, `vm-gates/untrusted-tty.serial.log`, `vm-gates/main.commands.log` |
| **R4** | **两条 IPC 与配置** | **PASS** | 系统 D-Bus 完成 `org.freedesktop.login1`（`ListSessions`）与 `org.freedesktop.PolicyKit1`（`EnumerateActions`，返回 49 条动作）真实调用；普通用户 SSH 会话内验证 `/run/user/1000/bus` 存在且 `busctl --user status` 与 `ListNames` 正常；`ubus` 查询 `system board`（`7.3.7-1-openwrt`）、`service list` 与 `network.interface dump`（4 接口）正常；`uci` 写入/提交/读回 `system.m44_probe.val=r4-ok`，`ucode` 同时导入 `uci` 与 `ubus` 模块读回 `r4-ok\|7.3.7-1-openwrt` | `vm-gates/m44-suite1-receipt.json`, `vm-gates/main.commands.log` |
| **R5** | **网络、防火墙、PPPoE、IPv6 与 LuCI** | **PASS** | ① `scripts/test-image-network.py` **9/9 全绿**（`native-init`/`router-services`/`wan-dhcp`/`lan-dhcp`/`dns`/`routing-nat`/`luci-http`/`luci-auth`/`ubus-board`，`7.3.7-1-openwrt`）；<br>② `scripts/tests/test-systemd-router-pppoe-vm.py` 全通（`coldboot_and_failsafe` 225 包 + `plain_reboot`；`pppoe_ac_and_lan_nat` 拨号、非特权 `ujail` `pppd` `uid=454`、LAN NAT、断线重拨恢复）；<br>③ 3 机隔离拓扑（`r5-wan` + `r5-router` + `r5-lan`）实测：WAN→LAN 非请求 TCPv4（`rc=111`）/UDPv4 与 WAN6→LAN6 非请求 TCPv6（`rc=111`）全部被拒（`hits=0,0,0`）；经 LuCI `/ubus` `uci.set` + `uci.apply` 启用 `fullcone='2'` 后 `fw4 srcnat_wan` 加载 `meta nfproto ipv4 masquerade fullcone` 且实流 NAT 取回 token 时 `srcnat_wan` 与 `accept_to_wan` 计数均非零；`odhcp6c` + `odhcpd-ipv6only` 委派 `2001:db8:4410::/56` → LAN6 `2001:db8:4410:8:5054:ff:fe44:421` 并完成 `curl -6` HTTPv6 取回 token；LuCI 防火墙（HTTP 200、`zones.js` Full Cone UI）、APK 包管理（HTTP 200、`apk=true`、`cgi-exec list-installed` 返回 225 包）与简体中文界面（`lang="zh-cn"`、109 KiB 中文目录与 3 个 `.zh-cn.lmo` 加载返回 `防火墙\|软件包`）全部通过 | `r5-network/validation.json`, `r5-pppoe/validation.json`, `vm-gates/m44-suite4-receipt.json`, `r5-network/*.serial.log`, `r5-pppoe/*.serial.log`, `vm-gates/r5-*.serial.log` |
| **R6** | **目标端 APK** | **PASS** | 来宾核对 `apk info --who-owns /usr/bin/apk == apk-openssl-3.0.5-r22` 且实际 SHA-256（`f73c5d25...`）匹配已验签 APK、`/etc/apk/keys/public-key.pem` 匹配 `native-host` 公钥；仅提供本批 `image-repo/packages.adb` 与公钥离线安装初始未装的 `dbus-utils-1.16.2-r14`（`rc=0`，226 包），验证 `/usr/bin/dbus-send` 归属并成功执行 `GetId`；独立未装探针包的一次性来宾加载独立未受信 ECDSA 密钥签发的索引，目标 `apk` 明确拒绝（`rc=1`，`UNTRUSTED signature`）且 `cmp -s` 确认安装集零变化 | `vm-gates/m44-suite1-receipt.json`, `vm-gates/m44-suite3-receipt.json`, `vm-gates/untrusted-tty.commands.log` |
| **R7** | **正常重启与 Failsafe 恢复** | **PASS** | 经正常 `systemctl reboot` 重启，记录新 `boot_id`（`<first-boot-id> → <new-boot-id>`）、`systemd` PID 1 `running`/0 失败单元、相同内核 `7.3.7-1-openwrt`、全部关键路由服务恢复、UCI (`r4-ok`) 与 `dbus-utils` 状态持久、LAN SSH 登录与 WAN 连通均恢复；设置 `next_entry=owrt-rescue-failsafe` 重启实测进入原生 `failsafe=true`（PID 1 `init`）、成功 `mount_root` 挂载 `/overlay` 写入 `/etc/m44-failsafe-marker`，重启恢复正常 `systemd`（`boot_id=<new-boot-id>`，`running`/0 失败单元，标记持久，`kernelctl check` 退出码 `0`） | `vm-gates/m44-suite1-receipt.json`, `vm-gates/main.serial.log`, `vm-gates/main-journal-boot2.log`, `vm-gates/main-journal-boot3.log` |

### 3. M4.0–M4.4 全阶段三栏验证汇总

| 阶段 | 源码 / 包与宿主检查 | 一次性 QEMU/KVM OVMF VM 验证 | 物理设备（不适用 / 未执行） |
| :---: | --- | --- | --- |
| **M4.0** | Track 1 Linux `7.3.7-1-openwrt`（72 APK / 65 kmod）与原生用户态装配；V0-7 `udebug` 冷调度、`menuconfig`/`defconfig` `y`/`m`/`n` 三态对照、PAM BusyBox 与双轨同字节合仓审计通过 | **V0-1–V0-6** + journal 持久化整改复测全通（`procd + systemd`、QMP 热插拔、service-bridge 重连、`kernelctl`、重启与 failsafe） | 不适用（隔离 VM 验收阶段） |
| **M4.1** | `libcrypt-compat` bcrypt 启用与 `seed-root-m3` 刷新（`m3-a9d0480cfb7ec897`）；9 配方编译验签、0 宿主泄漏、170 APK 系统目录 `0755` 权限审计与宿主单测全通 | **V1-1–V1-6** 全通（合并 `shadow`、PAM `ttylogin=1`、OpenSSH、`sudo`、Polkit、`apk-openssl` 离线正反验签、OpenSSL `curl`/`uclient-fetch`） | 不适用（隔离 VM 验收阶段） |
| **M4.2** | 17 数据面与测试配方编译验签（0 宿主泄漏/0 组写）、内核零重编复用、`procd-ujail` 合并 `/usr` 库路径修复（`r16`）与宿主单测全通 | **V2-1–V2-5** 多机隔离拓扑全通（DHCP/DNS、WAN→LAN 阻断、Full Cone NAT、非特权 `ujail` PPPoE 拨号/重拨、IPv6 PD、网络服务桥接、`nftset`/tcpdump/ss） | 不适用（隔离 VM 验收阶段） |
| **M4.3** | 22 个 Web/RPC/LuCI 配方收敛为单一原生实现、`.packagedeps` 0 条 `*/host/compile` 边、11 个 `.ut` 字节码与 3 个 `.zh-cn.lmo` 校验、内核零重编复用与宿主/JS 单测全通 | **V3-1–V3-4** 全通（`test-image-network.py` 9/9、LuCI 防火墙/APK 包管理/简体中文、`.ut` 目标加载、完整服务桥接含 `rpcd`/`uhttpd`） | 不适用（隔离 VM 验收阶段） |
| **M4.4** | 固化 [configs/x86-64-native-router.config](../../../configs/x86-64-native-router.config) 与 `m4-manifest.json`（225/225 与 M4.3 逐包精确一致）；全仓 `445` APK 严签、529 用户态 ELF 零交叉/宿主泄漏、0 BlueZ/图形栈/`libmbedtls`、全部宿主/JS 单测与 `git diff --check` 全通 | 单批最终镜像 `openwrt-m4-router-combined-efi.img.gz`（`800934b5d96d...`）完成 **R1–R7** 全项实测闭环（含 `test-image-network.py` 9/9、`test-systemd-router-pppoe-vm.py`、`systemd-service-bridge-guest.py` 及 4 组综合 VM 套件） | 不适用 / 未执行（M4 放行依据隔离 VM 实测；正式 LAN Feed 发布与真机部署留待 M10） |

### 4. M4 正式关闭与 M5 放行交接

- **放行日期**：2026-12-04
- **精确仓库基线提交**：
  - 主仓 `openwrt_native_build`：见本次 M4.4 定型与验收记录提交（基于 `998d2bbce6ed2148668dcb73b97dce1a55da97d2`）
  - 沿用 `feeds/packages`（分支 `openwrt_native_build`）：`c9516c2d4aa0be6a9e7a02ff487afc04c81cbb6a`
  - 沿用 `feeds/luci`（分支 `openwrt_native_build`）：`d5739d0f843e81c1f5ddf2f8c5814404f636cda4`
- **最终交付资产**：
  - 正式纯路由配置：[configs/x86-64-native-router.config](../../../configs/x86-64-native-router.config)（SHA-256 `26f85455e6d04d3bb7a61df3b065ef0eb82902f44d264a48711accce676878d7`）
  - 最终候选镜像与账本：`build_dir/native-m4/images/openwrt-m4-router-combined-efi.img.gz`（SHA-256 `800934b5d96dfc5afae4ceb9ac2e4cd3af24a5b8695237f358df42abad78f230`）与 `build_dir/native-m4/m4-manifest.json`（SHA-256 `b624a8d625e64a3f3f352d7d3e9df486473d19ba0087c15439b4f1b3c5a13231`）
  - 本地合并签名仓：`build_dir/native-m4/image-repo/`（`packages.adb` SHA-256 `4d2b3a7d942e4352aa99d2e485c7e552bf7bde318a638d814024354ea9cbba04`，445 APK）
  - 外部原始证据目录：`/srv/openwrt-validation/native-userspace-m4-20261204/m4.4/`
- **里程碑结论（2026-12-04）**：M4.0–M4.4 全阶段及最终强制门禁 **R1–R7 全部通过**，**正式关闭 M4（结束实验阶段）并放行进入 [M5（最终 6 组件架构收敛、顶层 `make -j16`、全量内核与原生开发工具链）](native-userspace-m5-plan.md)**。Systemd cgroup BPF 及其工具链接入保持列入 [M4 后续任务](native-userspace-build-redo-plan.md#post-m4-bpf)。

---

## M5.0 停点一复审

- 任务范围为 [M5.0 第 1–3 节](native-userspace-m5/m5.0-architecture-convergence.md)。原始主仓变更为 `7a4018eb58d52de46be01cf151932b24ac08c849`。配套 `feeds/packages` 为 `88365fae6cbb04dc65c87f82bdd62b039cdbf22e`，`feeds/luci` 为 `d5739d0f843e81c1f5ddf2f8c5814404f636cda4`。修复保存在独立提交。
- 复验输出位于 `/srv/openwrt-validation/native-m5-cp1-fix.udgGhi/logs/`。Kconfig 和用户态编译使用隔离 checkout，内核重建、统一仓写入、根缺失和 M2 实验均使用隔离输出。
- 干净 checkout 的 `make defconfig` 和 `make oldconfig` 保留正式纯路由 profile 的选项，仅增加未启用的 UML 项。原生 Kconfig 用 `native-host` 的宿主 C++ 编译器，准备宿主工具之前使用宿主 `PATH` 上的 `g++`。扫描输出在 `build_dir/native/tmp/`。
- 构建前校验 `native-root` 内容摘要。保持 APK DB 不变、仅删除 `/usr/bin/perl` 后，顶层 `make package/libs/xcrypt/libcrypt-compat/compile`、直接叠装和直接沙箱入口都在校验阶段拒绝该根。使用已验收构建根时，`libcrypt-compat` 消费根内 Perl，正式 Perl 消费本批 `libcrypt-compat-dev`。
- 统一仓在写锁内最后提交签名索引。对用户态发布和轨道导入分别注入索引替换失败，验证仓内文件和账本恢复，空根离线安装仍使用旧 APK。正常重试后空根安装使用新 APK。重复导入和跨轨冲突检查也已复验。
- Track 1 迁移保留原始输入摘要。复用检查覆盖当前内核系列的补丁、overlay 和配方文件。旧账本仍可验签，缺少匹配输入摘要时由 `make kernel-tree` 重新建立账本。修改活动补丁会拒绝复用，修改非活动内核系列的补丁不会影响复用。
- 冻结 M2 配方默认由基线满足。实验重编须显式请求配方，并同时设置 `NATIVE_ALLOW_M2_EXPERIMENTAL=1`、独立的 `NATIVE_WORK_DIR` 和 `NATIVE_REPO_DIR`。重复准备实验仓时保留该仓的实验产物。暂存 APK 使用包含版本的目标名，入仓前核对文件名和 APK 内部包名及版本，覆盖热构建中变更版本的情形。
- 隔离 Track 1 重建并验签 65 个 APK（58 个 kmod），再次运行命中零重编复用。修改活动补丁使复用失效，还原后重新命中。候选内核账本位于同一证据目录的上一级 `kernel-tree/kernel-manifest.json`。
- Perl 和 jsonfilter 从空包状态构建通过，隔离仓 203 个 APK 与索引一致。jsonfilter 在同一份源码上复现缺头文件失败与补齐后编译成功，两个挂载模式写根均返回 `EROFS`，根代际 `root-8d2a6c8e36e5f7a2` 保持不变。实验仓的 zlib 从 `r7` 切到 `r8` 后，在空根按版本离线装包成功，热重试保持索引和 APK 摘要。活动仓与冻结 M2 的 32 个 APK 摘要一致。
- 整体镜像、VM、物理设备和正式发布属于后续验收。M3 流水线测试中的两项历史断言仍绑定已删除的固定分波列表，随第 6 节迁移旧入口时更新。

## M5.0 合并实施验证

- 实施基线为主仓 `56cf7b4867d5515cd570b1e45ea667d72785ac29`。配套 `packages=33108e222451dd5cff96c1ecdad0ab5b82e330b3`、`luci=d5739d0f843e81c1f5ddf2f8c5814404f636cda4`。当前的四个 mirrored feeds 按清单重放均与准确的 Git tree 一致。从独立 checkout 重建历史 M1 时，四个历史 feed tree 也通过校验。
- 从空构建输出的 checkout 重新生成 feeds 索引，`make defconfig` 成功并选中 binutils `2.46.1`。随后从正式 `make -j16 V=s` 入口完成历史 M1 宿主工具、交叉工具链及隔离签名密钥生成，进入 M1 种子包构建。日志位于 `/srv/openwrt-validation/native-m50-cold.kr4qnzbn/world.log`。
- 已有放行批次通过新增的签名、ABI 与宿主污染审计。M2 的 32 个 APK 中核查了 374 个 ELF/归档及 2,005 条动态库版本引用。M3 的 116 个 APK 中核查了 375 个 ELF/归档及 2,876 条版本引用。GCC 官方基线的 6,095 个符号齐全。旧代 C++ 双 ABI、M3 工具、Autotools、CMake/Ninja、Meson、Perl 和 Python 探针通过。M2 的 zstd LTO、归档插件和单分区 zlib 输入通过。宿主目录注入和污染负例生效。证据位于 `/srv/openwrt-validation/native-m50-audit.U9ocEfwy/report.json` 和 `/srv/openwrt-validation/native-m50-audit.bmWNmn/probes.json`。
- 隔离仓完成普通 UAPI 同版本签名替换并离线装根。随后用历史源码输入构建 `7.3.6-r1 → 7.3.7-r1`，用实际安装的 `linux/version.h` 验证版本，M2 私有账本维持原代。证据位于 `/srv/openwrt-validation/native-m50-uapi.vg7imxt6/` 和 `/srv/openwrt-validation/native-m50-uapi-versions.JxFeP6Ga/upgrade.log`。
- 在已签名的 binutils `2.46.0` 隔离副本上补录输入摘要，复测准备阶段。第二次输入相同的运行复用 M2 和普通 UAPI 的构建状态。单独以当前配方编出 binutils `2.46.1-r6` 的六个签名 APK，并在 M2 沙箱离线叠装确认 `ld --version`。记录位于 `/srv/openwrt-validation/native-m50-warm.h82V3E87/fixed-hot.log` 和 `/srv/openwrt-validation/native-m50-binutils.lIETjpi7/runtime.log`。
- 重编的 zstd CLI 依赖实际写入 `libzstd=1.6.0-r4`，使用签名 APK 装根后完成压缩解压。在隔离构建根实测临时无 crypt Perl 产出签名 APK，并以该 APK 局部叠装构建 `libcrypt-compat`。M2 切换及镜像清单写入的故障注入用例通过，验证旧资产恢复和正常重试。构建根缺失时也从签名仓重新装配并通过 `verify-root`。证据位于 `/srv/openwrt-validation/native-m50-zstd.3SksNg/`、`/srv/openwrt-validation/native-m50-perl.BaPMeAIs/`、`/srv/openwrt-validation/native-m50-crypt.dxWBCbqB/` 和 `/srv/openwrt-validation/native-m50-warm.h82V3E87/recovery/`。
- 在匹配的已验签内核与用户态资产上用顶层 `make images` 生成 225 包路由镜像。镜像 SHA-256 为 `8db4f22893224597f4e15196381ac43213b761fd3f78828d2255074c9e162145`。镜像与清单位于 `/srv/openwrt-validation/native-m50-image.IUU2YlQc/`。
- 该镜像的 KVM 验证通过 systemd、procd、`kernelctl check`、failsafe、PPPoE 拨号和重拨以及 LAN NAT。LuCI 认证页可从 LAN 地址加载。目标机离线安装了受信 APK，拒绝了另一签名密钥签出的 APK，重启后包与测试文件均保留。结果位于同一目录的 `router-vm/validation.json` 和 `signed-vm/signed.commands.log`。

以上记录属于实施验证。源码冷构建及其镜像 VM 回归、自动工具链换代与整机 Linux 升级按统一门禁另行记录。 [M5.0 统一验收](native-userspace-m5/m5.0-architecture-convergence.md#统一验收)

- 首次源码冷跑完成 M1 签名建仓及验证。M2 `m2-43af44d2cdd80bb5` 完成 GCC Stage 2/3 比较、32 个签名 APK 验证和离线装根。首次进入 M3 时，准备阶段的 `NATIVE_PREP_MODE=1` 泄漏到编包的子 Make，导致 `acl/compile` 规则未注册。修复后在同一隔离 checkout 复验该目标，并使用同一份已验签 M2 候选继续。另一次使用独立 M2 基线构建的 M3 两批工具已产出 174 个签名 APK。冷跑和续跑分别见 `world.log` 和 `world-resume.log`。
- 续跑完成 M3、内核和路由用户态，并由顶层 `make -j16 V=s` 出镜。候选 M2 的 32 个 APK 和同轮 M3 的 174 个 APK 通过批次审计，构建根安装 121 个包。Linux `7.3.7-1-openwrt` 产出 65 个 Track 1 APK，其中 58 个是 kmod。镜像包含 225 个包，实算 SHA-256 与清单一致，为 `898ca76eafe764b30da024a0096dae46668c953f8b2f50e7bbf40ec0f17e6021`。镜像副本、VM 验收和热跑日志位于同一证据目录的 `cold-acceptance/` 和 `world-hot.log`。
- 同一份冷跑镜像的 KVM 测试通过冷启、failsafe、PPPoE 重拨和重拨后的 LAN NAT。回执为 `cold-acceptance/router-vm/validation.json`。同一 checkout 上的热跑复用了 M2 及 Track 1，日志关于重新配置、编译和打包的检查均为零，签名索引摘要及 225 个已安装包的清单与冷跑完全一致。
- 对该镜像追加的 KVM 检查通过 LuCI 登录页、受信 APK 离线安装、异钥 APK 拒绝及重启持久化。回执为 `cold-acceptance/signature-vm.log`。修复后的完整空环境单命令验收已在 `/srv/openwrt-validation/native-m50-final-cold.5PWBSf6w/` 启动。
- 按用户最终指定的范围，以正常启动和路由功能为验收标准。SHA-256 为 `898ca76eafe764b30da024a0096dae46668c953f8b2f50e7bbf40ec0f17e6021` 的镜像已通过 KVM 冷启动、系统服务、`kernelctl check`、LuCI、PPPoE 重拨与重拨后的 LAN NAT，重启后保留已安装 APK 和测试文件。额外冷跑和工具链对照重编已终止，隔离目录及日志已保留。

## M5.0 放行决定

2026-12-05，用户根据上述镜像的正常启动和路由功能实测授权放行 M5.0，可进入 M5.1。放行对应 Linux `7.3.7-1-openwrt` 的 225 包镜像，SHA-256 为 `898ca76eafe764b30da024a0096dae46668c953f8b2f50e7bbf40ec0f17e6021`。原验收表中的空环境单命令复验、自动 M2 换代和整机 Linux 升级保留各自的实测状态。

- 验收使用主仓 `56cf7b4867d5515cd570b1e45ea667d72785ac29` 上的隔离实施快照。M2 账本中的 packages feed HEAD 为 `88365fae6cbb04dc65c87f82bdd62b039cdbf22e`，实编配方及新增的 `utils/zstd/bootstrap.mk` 与交接提交 `33108e222451dd5cff96c1ecdad0ab5b82e330b3` 一致。四个镜像 feed 的交接提交及 tree 由 [feed 快照](../../../configs/feed-mirrors-snapshot.json) 记录。其余配置中的 feed 位于 `passwall_packages=81f9884353e2be0dffe3acf11c4f38cb3c3fc0b8`、`passwall_luci=d81273f6030998904b273b2efbcb3f838c5a78e2`、`routing=ea8633da9c461a9bdc62a0323439d31180762e03`、`telephony=fa3a5f0dc9ad04de19533f50de368a0a9c15ceab`。
- 放行镜像清单记录有效配置 SHA-256 `07b0e892cefd7f8b233d541254778c137a219fcecadece6bd7c52e632e79488c`、签名索引 SHA-256 `981d71a95f56465feca4abb96ff18718da67e4647b1f2e4ec61c84e9cca239f8` 及 M2 代际 `m2-43af44d2cdd80bb5`。原始清单与对应 KVM 回执保存在 `/srv/openwrt-validation/native-m50-cold.kr4qnzbn/cold-acceptance/`。

## M5.1 全量内核、模块和开发头文件

2026-12-05 使用 [原生路由配置](../../../configs/x86-64-native-router.config) 和 `build_dir/m5.1/` 下的独立构建目录验证 [M5.1](native-userspace-m5/m5.1-full-kernel-and-kmods.md)。归一化配置的 277 个 kmod 与参考配置逐名一致，路由镜像原有的入镜选包继续为 `y`，新增模块及其用户态依赖以 `m` 入仓。三个 7.3 内核配置与参考树逐字节一致。两项 DMA-BUF heap 已进入包元数据，参考配置及本次验收配置均未选中这两项。

- Track 1 调度保留了 `mac80211` 同代内核及 regdb、`grub2/host`、`iucode-tool/host` 的先后关系。无线和硬件支持包由原生图根据签名 APK 运行依赖调度。头文件配方在构建时将 Kbuild 树暂存到同代 bundle，元包及 bundle 分别检查各自交付的文件。
- 统一验收仓使用当前工作区的 `native-host` 公钥。M5.0 签名工具所在的隔离目录在初次核验后已不可用。验收复用了提前保留的 32 个 M2 和 342 个用户态 APK 的已验签副本，核对重签前后的 APK 元数据及文件摘要，并从当前单一密钥的索引重新离线装配原生构建根。已核对的 M2 源码哈希和配方输入补入隔离账本，顶层构建日志确认复用已编译的工具链。记录见 `m2-fingerprint-migration.log` 和 `rekey-validation-baseline.log`。
- 验收使用的 feeds HEAD 与 M5.0 交接记录一致。镜像相关的 `packages`、`luci`、`video` 与 `taskplan` 分别为 `33108e222451dd5cff96c1ecdad0ab5b82e330b3`、`d5739d0f843e81c1f5ddf2f8c5814404f636cda4`、`149e3d4d9973f697ec7fbe7f0034eae4187e1ed9` 与 `036806752781ab8e70e9bf1c5d25f82ac5de5269`。

| 门禁 | 实测状态 | 证据（相对 `build_dir/m5.1/`） |
| --- | --- | --- |
| V5.1-1 | 隔离的 `make -j16 kernel-tree` 成功产出 303 个签名 APK，包含 277 个 kmod、19 个固件、裸机 GRUB PC/EFI 与头文件包。合入的 `mac80211` 补丁栈应用后编译通过。 | `kernel-tree-local-signing.log`、`initial-kernel-logs/04-target-linux.log`、`kernel-tree/logs/05-kmods-and-firmware.log`、`kernel-tree/kernel-manifest.json` |
| V5.1-2 | Linux `7.3.7-1-openwrt` 的 `bzImage` 与 APK 内 `vmlinuz` 的 SHA-256 均为 `74e22af4ef65e777dc8372106bb3dc1f7913a1b2ad12b812f38fbf3bffeab134`。独立解包计数为 387 个 `.ko`，与 `image.json` 一致。277 个 kmod 均匹配该代并依赖 `linux-image-openwrt>=1`。 | `kernel-image.json`、`kernel-bundle-evidence.log` |
| V5.1-3 | Track 1 APK、统一仓全部 APK 和索引通过单公钥验签。仅将 `dbus-utils` 从 `m` 改为 `y` 后重跑顶层 `make -j16`，日志显示 Track 1 命中复用并生成 226 包镜像。内核账本摘要和各构建阶段日志时间戳完全一致，内核与 kmod 重编次数为 0。对照目录中分别改动 `mac80211` 补丁和 regdb 配方均因构建输入变化而拒绝复用。 | `track1-payload-audit.log`、`track1-reuse-negative.log`、`world-hot.log`、`kernel-reuse-before.txt`、`kernel-reuse-after.txt` |
| V5.1-4 | 签名头文件中的 12 个 Kbuild ELF 通过解释器、所需动态库、glibc 符号版本及宿主路径审计。在只读挂载的 glibc 2.44 原生构建根运行 `fixdep`、`modpost` 和 `objtool`，生成的 `hello.ko` 显示同代 vermagic。此探针使用准备好的头文件树，Kbuild 按现有行为跳过依赖 `vmlinux` 的 BTF 生成。 | `signed-kbuild-audit.log`、`world-headers-probe.log` |
| V5.1-5 | 统一签名仓离线装根生成 225 包纯路由镜像，SHA-256 为 `24af4c47379ef4d2ef091bce539a18ad22b38be7feff51a86c0000369ef00c3a`。用全新的 OVMF 变量盘和 qcow2 写入层启动 KVM 来宾。来宾报告同代内核、同一 `vmlinuz` 摘要及 387 个 `.ko`，`kernelctl check` 返回 0。virtio 块设备和网卡已绑定驱动，`veth` 和 `virtiofs` 可加载，防火墙表已加载，systemd 失败单元数为 0。 | `images/openwrt-x86-64-generic-squashfs-combined-efi.manifest.json`、`vm/validation.json`、`vm/m51-router.serial.log` |

在另一空根中固定 Track 1 全部 303 个 APK 到账本版本，以同一公钥验签并离线装入 403 个包。此检查覆盖路由镜像中保留为 `m` 的模块及其直接和传递依赖，包括无线脚本、四个硬件支持包与开发头文件。记录见 `offline-closure.log` 和 `offline-installed.txt`。

## M5.2 开发工具链与开发版镜像

2026-12-05 使用 [纯路由配置](../../../configs/x86-64-native-router.config) 和 [开发版配置](../../../configs/x86-64-native-router-dev.config) 完成 [M5.2](native-userspace-m5/m5.2-devtools-kconfig-and-rootfs.md)。构建沿用正常的 `build_dir/native-root/`、`build_dir/kernel-tree/` 和 `bin/systemd/packages/x86_64/`。开发版使用现有 `NATIVE_IMAGE_OUTPUT` 参数单独命名，保留原纯路由镜像和工作区 `.config`。

```sh
make NATIVE_CONFIG=configs/x86-64-native-router.config defconfig
make NATIVE_CONFIG=configs/x86-64-native-router-dev.config defconfig
make -j16 NATIVE_CONFIG=configs/x86-64-native-router-dev.config \
  NATIVE_IMAGE_OUTPUT="$PWD/bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-dev-squashfs-combined-efi.img.gz"
```

| 门禁 | 实测结果 | 证据（位于 `logs/`） |
| --- | --- | --- |
| V5.2-1 | 两份配置归一化通过。155 个包符号可独立选择，涵盖 121 个 seed APK、31 个基础开发包、`kernel-dev-headers`、zsh 和 Node.js。两份配置的 277 个 kmod 逐项一致，其中 58 个入镜、219 个入仓。开发版选入 19 个 Track 1 固件包。依赖图包含 `mpfr → libmpc-dev` 的构建先后关系。冻结 M2 和内核的账本 SHA-256 一致，M2 重编次数为 0。 | `m52-*-defconfig.log`、`m52-kconfig-audit.log`、`m52-kconfig-final.log`、`m52-world-final.log` |
| V5.2-2 | Bash、zsh、Node.js、两个开发元包及索引验签通过。两个元包交付 0 文件，APK 保留通用目录项。zsh 5.9.2 与 Node.js 26.13.1 均使用 glibc 解释器，动态库由镜像提供，RPATH/RUNPATH 为 0。三个 zsh 默认配置文件与跟踪输入逐字节一致。 | `m52-final-artifacts.log`、`m52-final-elf.log` |
| V5.2-3 | 标准制镜离线装入 366 个签名 APK，31,143 个文件路径的重复所有权为 0。安装后运行 `apk audit --system`，退出码为 0 且输出为空。脚本运行后实查 138 条 alternatives，链接均存在。复查审计中的 73 条变更均为 BusyBox alternatives，另有制镜清理的 `tmp/run`。目标 `/bin/sh` 由 BusyBox 提供，Bash 和 zsh 均可独立运行。 | `m52-world-final.log`、`m52-image-root-final.log`、`m52-final-artifacts.log` |
| V5.2-4 | 修正 Bash 后执行 `make native-root-refresh`。最终构建根与索引的 Bash APK 摘要一致。`/bin/sh` 解析到 `/usr/bin/bash`，安装的开发包只有 `libc-dev`。方案 A 的文件白名单与 APK 审计、冻结 M2 复验均通过。 | `m52-root-refresh.log`、`m52-native-root-audit.log`、`m52-frozen-m2.log` |
| V5.2-5 | GPT 校验通过，分区 1 为 128 MiB FAT ESP，分区 2 为 1024 MiB 根分区。SquashFS 实测 517,354,015 字节（493.39 MiB）。最终镜像在 KVM/OVMF 首启后，`/overlay` 可用 461 MiB。root 和新建用户均实际登录 zsh，skel 配置正确。Node.js `v26.13.1`、npm 与 npx `11.20.0` 及本地 JavaScript 均运行成功。 | `m52-vm.log`、`m52-vm-serial.log`、镜像旁的 `.manifest.json` |

开发镜像 SHA-256 为 `de6fa162a412bc67c42b3de9730861d86f0f8db07b66c3b4b3d20dc2de7160f2`。统一索引 SHA-256 为 `5acfb26a9af5c621fefe9b59b18e05e54564b8abbda278b5b87d28f4c1693974`。配方变更记录在 `feeds/packages` 的 `openwrt_native_build` 本地提交 `1a378d1b6b5f0fed8947de046b4248994bae14a3`。

来宾的 shadow 在读取默认组 1000 和创建邮件箱时打印提示。测试用户创建、skel 复制和 zsh 登录均成功。M5.2 的 V5.2-1–V5.2-5 全部通过，可交接 M5.3。

## M5.3 快速验收（2026-12-05）

主仓 `d7a7af96242132523beecb1fb692cb152b43b5cf`，`feeds/packages` 为 `1a378d1b6b5f0fed8947de046b4248994bae14a3`。依据 [C1–C7 门禁](native-userspace-m5/m5.3-end-to-end-and-gates.md) 增量复验。通过 `NATIVE_CONFIG` 和镜像输出参数使用验收配置副本，保留工作区 `.config` 和原有镜像。两轮构建共用本地签名仓，期间更新了该仓。配置、构建日志、镜像、清单、SHA-256 和独立 OVMF/KVM 来宾记录保存在 `/srv/openwrt-validation/native-userspace-m5-20261205-quick.tk5vK1/`。物理设备未执行。

| 门禁 | 快速验收结果 | 原始证据 |
| --- | --- | --- |
| C1 | 顶层 `defconfig`、`menuconfig`、`package/utils/jsonfilter/compile` 和两轮 `make -j16` 均成功。开发版 366 包、约 88 秒，纯路由版 225 包、约 108 秒。643 个 APK 与索引只用 `native-host` 公钥验签通过。`make images` 文件访问跟踪未发现对 `kernel-tree/staging_dir/host/bin` 的访问。配置切换仍触发 PCRE2 重编，其 JIT 配置一致且两张镜像中的 PCRE2 APK 字节一致。`base-files` 随配置生成不同内容，两轮使用同一路径的两个索引快照。零多余用户态重编门槛未满足，默认 `.config` 零覆盖参数路径待正式复验。 | `*-world.log`、`*-time.txt`、`menuconfig-final.log`、`single-package.log`、`router-signatures.log`、`image-file-access.log`、`images/*.manifest.json` |
| C2 | `verify-root` 前后通过，构建根与 M2 账本摘要一致。原生沙箱中无开发依赖时编译因缺 `zlib.h` 失败，叠装已签名 `zlib-dev` 后编译、链接及执行成功，写 `/` 返回 `EROFS`。真实配方删去及恢复 `NATIVE_DEV_DEPENDS` 的重编流程待复验。 | `root-audit*.log`、`sandbox-*.log`、`before.txt`、`after-*.txt` |
| C3 | 快速项通过。两个配置与参考树的 277 个 kmod 逐名匹配，Track 1 包含 19 个固件与同代内核、头文件及元包。两轮命中 Track 1 复用，账本与分阶段日志时间戳一致。两张镜像的同代内核 APK 摘要一致。两个来宾的 `kernelctl check`、`veth`/`virtiofs` 加载及 387 个 `.ko` 计数通过，实际 `/boot/vmlinuz` 摘要与 Track 1 一致。 | `kernel-inventory.log`、`kernel-verify.log`、`kernel-manifest.json`、`final-{dev,router}/checks.json` |
| C4 | 快速项通过。开发版来宾完成 C/C++11 ABI、显式 PIE/SSP/RELRO、`pkg-config` 链接 OpenSSL/zlib/PCRE2、CMake/Ninja、Meson/Ninja、Autotools/Bison/Flex/m4、Perl、flit-core 与 setuptools 的离线 PEP 517 构建。 | `final-dev/checks.json`、`final-dev/dev.commands.log` |
| C5 | 快速项通过。从来宾的 `/lib/modules/$(uname -r)/build` 编译 `m5_probe.ko`，完成 `modpost`/`objtool`、`insmod` 与 `rmmod`，`dmesg` 有加载和卸载标记。 | `final-dev/checks.json`、`final-dev/dev.commands.log` |
| C6 | 开发版来宾的 BusyBox `/bin/sh`、独立 Bash、zsh 默认账户及 skel、普通用户本地 zsh、`sudo` 与 polkit 单元通过。开发版 root 与普通测试用户经 SSH 实测均进入 zsh 5.9.2。普通用户串口登录、polkit 授权动作及 alternatives 全量复点待验收。 | `final-dev/checks.json`、`ssh-retest-dev/checks.json` |
| C7 | 两张新镜像均为 systemd PID 1、`procd --systemd=units`，初次启动检查未见失败单元。标准网络/LuCI 套件各 9/9，Full Cone nft 规则成功加载。目标 `apk-openssl` 使用临时缓存通过受信离线安装及异钥拒绝，正常重启后探针包与标记持久。两张镜像均进入 `failsafe=true` 并恢复，恢复标记持久。Full Cone 专项流量仍待复验。 | `final-net-{dev,router}/validation.json`、`final-{dev,router}/checks.json`、`offline-retest-{dev,router}/checks.json` |

本次为快速验收。M5.0 的正式放行采用上文的用户决定，原记录保留当时未完成的实测项。M5.3 保持待验收，M6 暂不放行。

### M5.3 双配置增量复验

PCRE2 的原生构建戳保留 JIT 开关。SQLite 的原生编译继续采用固定的功能和 readline 参数。LZ4 的原生 Make 构建沿用既有参数。三者的构建戳已排除未被对应原生编译路径使用的配置值。`base-files` 按配置生成能力说明，依 M5.3 验收约定排除在多余重编统计之外。

使用现有已签名的构建资产、两份独立配置副本和独立镜像输出，依次执行 `make defconfig` 与顶层 `make -j16`。开发版在约 164 秒内生成 366 包镜像。切换纯路由版后约 85 秒生成 225 包镜像，仅 `base-files` 的编译戳更新。PCRE2、SQLite 和 LZ4 的构建戳与编译戳均保持原样，内核和 M2 及构建根账本摘要一致。与前次 KVM 验证相比，两版镜像各自的配置、已安装 APK 清单及摘要、签名索引和 `vmlinuz` 均一致。本次复验范围为源码、APK 和镜像装配。

独立工作目录与签名仓中，顶层 `make package/libs/pcre2/compile` 分别实编 JIT 开启和关闭两种配置。切换后重跑了配置和编译，配置报告由 `yes` 变为 `no`，签名 APK 摘要发生变化。常规仓的 643 个 APK 和索引均通过单公钥验签。

证据归档于 `/srv/openwrt-validation/native-userspace-m5-20261205-stamps.S11fuQ/`，包含 `profile-switch-verification.log`、两轮 `*-world.log`、`resolved-inputs.json`、`jit-*.log`、`jit-*.sha256` 及 `compare-prior-vm-manifests.log`。双配置零多余重编项通过，其余 M5.3 门禁状态沿用上文记录。

## M5.3 总验收与 M5 放行（2026-12-05）

**C1–C7 全部通过，正式关闭 M5，放行进入 M6。** M5.0 沿用此前经用户批准的验收范围及放行决定，M5.1 和 M5.2 沿用上文实测记录。最终验收从 `d7a7af96242132523beecb1fb692cb152b43b5cf` 加本次原生配方修复构建。主仓通过本次提交记录，`feeds/packages` 交接提交为 `c8056051f1c6a9972d7fc458933e1fbfbf1bb785`。四个镜像 feed 的源树已由 `scripts/audit-feed-mirrors.py` 从仓库补丁逐字节重放验证。

证据位于 `/srv/openwrt-validation/native-userspace-m5-20261205-final.PbcaBD/`。在构建锁下使用默认 `.config` 和默认镜像目录，两轮均只运行标准 `make defconfig` 与 `make -j16`。把两次产物分别归档，恢复原配置文件和原镜像目录。以归档镜像的实际 SHA-256 对应独立 KVM/OVMF 来宾回执。完整校验入口为 `verify-release-evidence.py`，结果见 `release-evidence.json`，镜像和配置摘要见 `final-artifacts.sha256`，各 feed 的精确交接提交及 tree 见 `feed-snapshot.json`。

| 配置 | 入镜包数 | 标准构建耗时 | 归档镜像 SHA-256 |
| --- | --- | --- | --- |
| 开发版 | 366 | 141.37 秒 | `ca5a7732723bba0a40fc9fda5da511402fe12b5331f00f6ff866c0d2bba978e9` |
| 纯路由 | 225 | 82.87 秒 | `88d979dca4e9a64accd08bd97ad8f8e680b10877a9fd63508bca6c66200f9940` |

| 门禁 | 源码、包和构建实测 | 独立 KVM/OVMF 实测与证据 |
| --- | --- | --- |
| C1 | 顶层默认 `defconfig`、`menuconfig`、`make -j16` 及 `package/utils/jsonfilter/compile` 成功。643 个 APK 和索引经单公钥验签。镜像组装文件访问跟踪未见读取内核轨道的宿主工具目录。双配置零多余重编。 | `*-world.log`、`menuconfig-standard.log`、`jsonfilter-standard.log`、`repository-signatures.log`、`image-file-access.log` |
| C2 | 方案 A 构建根审计通过，账本和冻结 M2 构建前后一致。隔离仓对真实 `libbpf` 配方传入空 `NATIVE_DEV_DEPENDS` 后因缺 `libelf.h` 失败。恢复后从签名仓装入依赖，编译并签名产包通过。挂载根写入返回 `EROFS`。 | `c2-missing.log`、`c2-restored.log`、`c2-recover.log`、`root-verify.log`、`sandbox-declared-dev.log` |
| C3 | 277 个 kmod 与参考配置逐名一致。同代内核镜像 APK 和实际 `vmlinuz` 摘要一致。切换配置复用 Track 1，账本与阶段日志时间戳一致。 | 双镜像 `kernelctl check` 通过，内核均为 `7.3.7-1-openwrt`，各有 387 个 `.ko`，`veth` 与 `virtiofs` 可加载。见 `kernel-verify.log`、`current-{dev,router}/checks.json`。 |
| C4 | 开发版从归档的签名包集合装配。 | 在开发版来宾完成 C、C++11 ABI、PIE/SSP/RELRO、OpenSSL/zlib/PCRE2 链接、CMake/Ninja、Meson/Ninja、Autotools/Bison/Flex/m4 和 Perl、两种离线 PEP 517 构建。见 `current-dev/checks.json`。 |
| C5 | 内核头文件与镜像内核绑定同代。 | 来宾以原生 GCC/Make 通过 `modpost` 和 `objtool`，成功构建、加载和卸载 `m5_probe.ko`，`dmesg` 有对应标记。见 `current-dev/dev.commands.log`。 |
| C6 | 366 个签名 APK 的 31,143 个文件路径重复归属为零。 | BusyBox `ash` 和独立 Bash 共存，138 个 alternatives 的链接正确。root 与普通测试用户经串口及交互式 SSH 使用 zsh 并加载全局和用户配置。`sudo` 成功。Polkit 对未授权动作拒绝，使用 `systemd-access` 委派后同一动作成功。见 `apk-ownership.log`、`current-dev/checks.json`、`current-auth/checks.json`、`current-ssh/checks.json`。 |
| C7 | 两版由同一路径的统一签名仓装配，并记录各自的索引摘要。 | 双镜像的 systemd PID 1、procd units 及失败单元检查通过。网络与 LuCI 各 9/9，启用 Full Cone 后在预期链载入规则并完成 LAN 至 WAN 的实际流量，均为 11/11。目标 `apk-openssl` 离线装入受信包并拒绝异钥包，正常重启保留状态，`failsafe=true` 入场与恢复均通过。见 `current-net-{dev,router}/validation.json`、`current-{dev,router}/checks.json`。 |

| 阶段 | 源码与包检查 | 一次性 VM 验证 | 物理设备 |
| --- | --- | --- | --- |
| M5.0 | 依前次批准的范围放行，保留原实测状态。 | 225 包镜像冷启、路由与 LuCI 回归通过。 | 未执行 |
| M5.1 | 303 个 Track 1 签名 APK，含 277 个 kmod 和 19 个固件。 | 同代内核、模块与防火墙通过。 | 未执行 |
| M5.2 | 开发工具链、归一化配置、APK 文件归属和 alternatives 通过。 | 开发版首启、账户 shell 及 Node.js 工具通过。 | 未执行 |
| M5.3 | C1–C7 源码、包与构建项目通过，Feed 交接归档完成。 | 双镜像及开发版自编译的运行时项目通过。 | 未执行 |

<a id="m65-release"></a>

## M6.5 总验收与 M6 放行（2026-12-05）

**G6-1–G6-8 通过，M6 桌面基线放行至 [M7（虚拟化、容器与应用运行环境）](native-userspace-m7-plan.md)。** 按 [M6 总纲](native-userspace-m6-plan.md#m6-final-gates) 验收，复用子阶段实测，只补最终镜像尚缺的覆盖。验收使用主仓源码提交 `c218ee3d01` 对应的工作树内容。

顶层 `make -j16` 同配置增量构建耗时 202.96 秒，LLVM、Rust、Mesa 与 systemd 复用已构建产物。Track 1 复用 `7.3.7-92-openwrt`，签名索引、配置和原始镜像摘要与 M6.4 一致。新压缩产物为 `openwrt-m65-desktop.img.gz`，SHA-256 为 `cc22abefbd332ef6b901899d1df60369650410f8738eb0244b0413b268de5a30`。两个压缩产物解压后的 SHA-256 均为 `c7172a05ca8dfd1e5bbf769d7d7abfc045a891e455a5f16f4936f99c0289f71f`。来宾实测覆盖同一原始镜像。

| 门禁 | 实测证据 |
| --- | --- |
| G6-1 | 当前有效配置与桌面配置逐字节一致。复用 M6.1–M6.4 的 Kconfig 正反例，核对最终关键选项。来宾 `kernelctl check` 通过，277 个 kmod 和 Kbuild 开发头均为同代。基础构建根方案 A 校验通过，树摘要为 `a3e9f086d3591a8919874a6730d0eeb2d2a042b625f009c905c3e4043cae306b`。隔离仓改写同版本 `xorgproto` 头文件后，真实消费者 `libXau` 重新配置、编译，叠装取得新头文件。 |
| G6-2 | 补测来宾 Clang/LLD/LLVM 23.1.6、四个后端、RTTI、C 和 C++11 ABI、PIE/SSP/RELRO、LLD 链接、带 BTF 的 BPF ELF，以及 SPIR-V 汇编、校验、转换和 Glslang 着色器编译。 |
| G6-3 | 最终来宾的 VirtIO DRM、VKMS、udev 权限、llvmpipe 像素 `17,204,51,255` 和 Lavapipe 通过。i915、VKMS、MIPI DSI、HDMI 与 i915 固件已入镜。iHD、VA-API、EDID 和 IGT 的归属及 ELF 依赖通过。VirGL、Venus 复用 [M6.2 阶段记录](native-userspace-m6/m6.2-graphics-mesa.md#m62-results)，该阶段的外部原始日志目录在本次工作区不可用。本机 GPU 为 AMD，Intel VA-API 实机初始化未覆盖。 |
| G6-4 | 补测已启动来宾中的 Rust/Cargo 1.99.1、Clippy、rustfmt、Cargo 离线编译和测试、本地路径依赖与 zlib C FFI、bindgen、cbindgen、cargo-c、Corrosion，以及 `virtiofsd` 和 `ssserver`。来宾 `virtiofsd` 引用本批动态 `libstd`。静态对照沿用 M6.3 签名装根证据。 |
| G6-5 | 复用同一原始镜像的 M6.4 串口及探针日志。地址和接口策略阻断隔离对端时连接超时，均保留回环连接。端口策略对 TCP 18080 返回 `EPERM` 并允许 TCP 18081。观测到实际 cgroup BPF 挂载，五个子包冒烟和失败单元检查通过。 |
| G6-6 | 单公钥验签全仓 764 个 APK 和索引。镜像的 686 个 APK 共 40,744 条文件归属记录，无重复。镜像及其余签名 APK 合计审计 1,349 个 ELF 和 4,348 项 `DT_NEEDED`，加载器和依赖全部解析。Cython 自带单元测试中的三处 `/work/dir` 为测试输入，运行元数据和 ELF 未发现宿主或沙箱路径泄漏。SquashFS 为 1,092,861,109 字节，8192 MiB 根分区的来宾 `/overlay` 可用约 6.8 GiB。 |
| G6-7 | 来宾 systemd PID 1、procd units、BusyBox ash、普通用户 zsh、GNU alternatives、GCC、CMake、Meson/Ninja 和同代开发头通过。网络与 LuCI 9/9，受信 APK 离线安装通过，异钥 APK 安装被拒绝。正常重启保留文件和包状态，`failsafe=true` 挂载可写 overlay 后恢复至 systemd。 |
| G6-8 | 本次新增自定义配方均已登记。主仓采用独立的 LLVM 复用和 M6.4 实施提交，Feed 快照重放的五个 tree 均精确匹配。构建日志、配置、签名索引、镜像清单和来宾输出归档在 `/srv/openwrt-validation/native-userspace-m6-20261205/`。 |

| Feed | 交接提交 |
| --- | --- |
| `packages` | `368572c2c1a7a5f5099c565160a4c190c9d0dd3f` |
| `video` | `18a29bada99d543ce6233298cc6cac04ca157577` |
| `passwall_packages` | `9aa81bd1ffdf1c37714605a710ad3f445769e71a` |

全树元数据扫描仍报告未迁移配方的旧依赖，以及 Rust、cargo-c 的 `libopenssl3` 名称告警。有效构建图连接 `libs/openssl`，实际签名 `libopenssl3` 已入镜并通过 ELF 解析。方案 A 树摘要保持一致，构建流程重新写入了根清单。实测没有出现 Ninja 或 Cargo 编译步骤。

| 源码与包检查 | 一次性 QEMU/KVM VM 验证 | 物理设备 |
| --- | --- | --- |
| 配置、同版本开发包重编触发、全仓签名、ELF、文件归属及 Feed 重放通过。 | 补测 LLVM、Rust、DRM、网络、离线 APK、重启和预启动 failsafe，复用同镜像 BPF 证据。 | 未执行。 |

<a id="m7-in-progress"></a>

## M7 整机验收与放行（2026-12-05）

M7 使用 M6.5 的 8 GiB 桌面基线、原生构建根和 Track 1 内核代际。顶层 `make -j16` 以归一化的 `logs/m7-desktop-final.config` 产出 `bin/systemd/targets/x86/64-glibc/openwrt-m7-desktop-final.img.gz`。镜像安装 857 个 APK，复用 `7.3.7-92-openwrt`。构建日志为 `logs/m7-world-final3.log`，镜像清单为 `logs/m7-image-final-manifest.json`。 [M7 计划和门槛](native-userspace-m7-plan.md)

| 输入或输出 | SHA-256 |
| --- | --- |
| 构建配置 | `2635bd9f2e7a1bf0041e95b861c65ae8c62af795409805f9bc0f824107cea1ab` |
| 签名索引 `packages.adb` | `9f1b8debba5600fad6deab9556b994298608d091417839b7ff8ba640e92974ca` |
| 压缩镜像 | `709ca3622a45483c4b7a7294e1c321459f9484c7c05edf7b2d965cebb115c38f` |
| 原始磁盘镜像 | `b3ac598f64733f7cddae22cd9116315e4b882e7b99b3daed86512f1cd7827095` |

| 范围 | 实测证据 |
| --- | --- |
| 原生 Go | 在原生沙箱中从固定摘要的 Go 1.24.13 工具引导，生成 Go 1.27.4 工具与源码签名 APK。由签名包叠装的 Go 在断网沙箱编译并运行 CGO，输出 glibc 2.44，ELF 加载器为 `/lib64/ld-linux-x86-64.so.2`。见 `logs/m71-golang.log`、`logs/m71-go-probe-locked.log`。 |
| Rootless Podman | 以 M6.5 原始镜像为只读底盘，从开发签名仓离线安装 Podman 与 helper。普通用户经 SSH/PAM 建立 systemd 用户总线，subuid/subgid 映射长度 65,536，默认使用 pasta 与 systemd cgroup v2。运行固定摘要的 Alpine 3.23，正常 reboot 后同一容器恢复为 `running`，卷内容读回，`podman.socket` 状态为 `active`。复跑为一次性来宾执行标准内核代际接管，继续使用 `7.3.7-92-openwrt`。额外挂载 ext4 后，新账号的容器实际挂载内核 OverlayFS；另一账号显式配置 FUSE 后备后，容器实际挂载 `fuse.fuse-overlayfs`。默认 pasta 解析 `example.com` 并访问宿主回环测试 HTTP 服务。Distrobox 用同一镜像创建容器，LuCI 的账户级 `luci.podman list` RPC 返回重启后恢复的 `m71-restart`。见 `logs/m71-vm-sixth.log`、`logs/m71-vm-acceptance3.log`。 |
| 静态与单元检查 | 原生包沙箱测试通过 12 项，跳过 1 项。Podman 存储脚本 7 项、LuCI Podman 与 QEMU 前端测试、Flatpak 用户链接 6 项通过。 |
| QEMU、libvirt 与 swtpm | QEMU 11.1.3、libvirt/virsh 12.9.0、OVMF、swtpm、SPICE 服务端与 VirGL 渲染器已生成签名 APK，所选包和仓索引通过单公钥验签。在一次性来宾中，授权的普通用户通过 `qemu:///system` 启停 qcow2 客体，另一普通用户被拒绝。嵌套 QMP 确认 KVM 已启用，实测 virtiofs 读写。选用 OVMF Secure Boot 固件及空密钥变量模板，从客体内 `/dev/tpmrm0` 读到 SHA-256 PCR 0，正常关机后保留 NVRAM 和 `tpm2-00.permall`，再次启动读回同一 PCR 值。在后续隔离来宾中过滤 SLIRP 的 DHCP 应答，由 OpenWrt dnsmasq 从 `192.0.2.1` 发放租约。启用 vTPM 的再次启动超过 LuCI 原 5 秒限制；启动等待上限改为 20 秒，复验 LuCI QEMU RPC 查看、启动和关机均通过。见 `logs/m72-swtpm-vm.log`、`logs/m72-libvirt-nested-vm4.log`、`logs/m72-libvirt-luci-dhcp3.log`。 |
| Flatpak 的用户安装链 | 从签名 APK 安装 Flatpak 1.18.6。普通用户从本地 GPG 签名 remote 安装探针和运行时，更新至第二个提交。沙箱内探针读不到宿主用户目录中的对照文件，实例重启后仍能启动并读回数据。最小 Weston 会话中，普通用户通过 GTK 保存对话框授权，沙箱经 `/run/user/1000/doc` 的 `fuse.portal` 写回宿主文件；同一账号通过系统 D-Bus 激活 Flatpak SystemHelper。见 `logs/m74-flatpak-signed-vm.log`、`logs/m74-flatpak-gtk-portal6.log`。 |
| AppImage 的 FUSE 运行链 | 一次性来宾用签名 FUSE 2/3 APK 验证两个固定摘要的 x86_64 Type 2 探针。普通用户的带空格参数、实际 FUSE 挂载、退出卸载及提取启动均通过。固定摘要的 GTK AppImage 在实际 Weston DRM 会话中启动了 Xwayland 并接收键盘输入，应用写出匹配的输入标记。Weston 报告 VirGL 和 AMD Radeon RX 6600 XT。见 `logs/m74-appimage-fuse-vm.log`、`logs/m74-appimage-xwayland4.log`。 |
| Flatpak 系统安装 | 在候选镜像内用普通 `sudo` 组成员交互安装签名测试应用。Polkit 使用该用户的 PAM 认证并完成授权，系统 D-Bus 激活的 helper 实际安装了运行时和应用。见 `logs/m74-flatpak-system-candidate.log`、`logs/m71-vm-fixture/flatpak-system-candidate/flatpak-system-tty.log`。候选镜像上的 Wayland 文件选择器和文件回写复验见 `logs/m74-flatpak-portal-candidate.log`。 |
| 签名与整机回归 | 宿主仅信任本批公钥，复验 1,042 个 APK 和索引均通过。候选镜像经 UEFI 在一次性 KVM 来宾冷启动并正常重启，核对 systemd、LAN `br-lan`、SSH、libvirt 和 LuCI QEMU RPC，重启后持久化标记存在且无失败 unit。首次启动的 `/overlay` 可用约 6.7 GiB。见 `logs/m7-verify-repo.log`、`logs/m7-final-image-vm2.log`。 |
| 物理设备 | 尚未在生产设备安装此镜像，物理 PCI/USB 直通未验收。 |

### 同批镜像复验与交接

首次图形窗口检查发现 libosinfo 缺少硬件 ID 数据。修正后从 `pciids` 和 `usbids` 读取 `/usr/share/hwdata/` 下的文件。最后两次镜像清单逐包比较只有重新签名的 libosinfo 和新增装入的 usbids 两项变化。Podman、Flatpak、AppImage、QEMU 和 SPICE APK 的摘要与各自的运行证据一致。见 `logs/m7-image-package-delta.log`。

| 门槛 | 同批签名镜像证据 |
| --- | --- |
| G7-1 构建、配置与签名 | 断网空根实际安装开发和运行依赖，共 376 个包。核对关键 ELF 的 glibc 加载器、GTK/SPICE GIR 和 typelib、APK 文件归属及四个 `4755` helper。共享桌面配置的 SHA-256 与最终镜像清单一致。主仓实施提交为 `643d6f9181`，独立 feed 提交为 `e5acf262080223d869797099e33eb218a8b15efb`（packages）和 `86d686d3412c437ee71b6069c4ab728bac8aa282`（video）。五个 feed 的仓库补丁均可重放到记录的源树，最终签名索引与 1,042 个 APK 使用单一公钥复验通过。见 `logs/m7-empty-root-solver.log`、`logs/m7-abi-files.log`、`logs/m7-feed-replay.log`、`logs/m7-verify-final-repo.log`。 |
| G7-2 Rootless Podman | 候选镜像复跑普通账号登录、UID/GID 映射、pasta DNS 和 HTTP、两种 OverlayFS、Distrobox 及 LuCI Podman RPC。系统重启后容器自动恢复，卷数据仍可读。见 `logs/m71-podman-candidate2.log`。 |
| G7-3 libvirt、KVM、UEFI 与 vTPM | 候选镜像复跑授权账号、未授权拒绝、KVM、`br-lan` DHCP、virtiofs、两次 PCR 读取和 NVRAM/TPM 状态持久化。LuCI QEMU RPC 正常启停。见 `logs/m72-libvirt-candidate.log`。 |
| G7-4 SPICE VirtIO 3D | 普通授权用户在最终镜像的 Weston 会话中打开 virt-manager。实际窗口显示来宾的 GRUB 菜单，日志显示 SPICE display、cursor 和 inputs 通道已连接，`virt-install --osinfo list` 也能列出 Debian。使用 SPICE Listen None、`renderD128`、VirtIO 3D 和本批默认 GL scanout。嵌套客体同时启用 UEFI、vTPM 和 virtiofs。GPU 后端为 AMD Radeon RX 6600 XT，VirGL 着色器读回 `17,204,51,255`。同批 SPICE GTK 客户端探针收到初次连接及两次被动重连的 scanout，捕获非空画面，在来宾 evdev 读到 `KEY_A` 和 `BTN_LEFT`。探针在显示初始化和重连时记录过 `d->ready` 警告，随后成功渲染。见 `logs/m73-virt-manager-final-window.log`、`logs/m73-spice-candidate7.log`。 |
| G7-5 Flatpak | 普通用户从签名 remote 安装、更新，关机后复用原虚拟磁盘仍可启动并读回第二版数据，Bubblewrap 沙箱遮蔽宿主对照文件。GTK 文件选择器显示并成功经 document portal 回写，系统 helper 经普通用户 PAM 认证完成安装。见 `logs/m74-flatpak-user-candidate.log`、`logs/m74-flatpak-user-persist-candidate.log`、`logs/m74-flatpak-portal-candidate.log`、`logs/m74-flatpak-system-candidate.log`。KDE portal 在 [M8](native-userspace-m8-plan.md) 验证，GNOME portal 在 M9 验证。 |
| G7-6 AppImage | 候选镜像复跑两种固定 Type 2 runtime。GTK AppImage（SHA-256 `74c8820af05412fd3d8c84d8a4d703b095e2e4a2b658e135d10507f14f5a3def`）在实际 Xwayland 窗口显示键盘输入并收到左键点击，Weston 截图核对通过。见 `logs/m74-appimage-pointer-candidate3.log`。 |
| G7-7 整机 | 最终镜像在 KVM 来宾完成 UEFI 冷启动、正常重启、LAN、SSH、libvirt、LuCI QEMU RPC 和持久化检查，重启后无失败单元。见 `logs/m7-final-v2-image-vm.log`。镜像、签名仓、配置、清单和验收证据见 `logs/m7-handoff-final/`。 |

## M8 原生 Qt 6 与 Plasma 实施记录

实施依据为 [M8 计划](native-userspace-m8-plan.md)。候选配置用 M7 的原生桌面基线合并 `qt6-dev.config` 与 `plasma.config`，归一化结果保存在 `logs/m8-world.config`。构建在本工作区使用顶层 Make 和统一签名仓，Track 1 预检确认复用 `7.3.7-92-openwrt`。

| 范围 | 当前证据 |
| --- | --- |
| Qt Base 原生构建 | `logs/m8-world-dependencies.log` 记录 Qt Base 在原生沙箱完成配置与 1,953 项 Ninja 构建，启用了 GLib、ICU、ES2、SQLite、Wayland 和 xcb。构建树内的 `qtwaylandscanner` 执行协议生成，安装后的 scanner 经 ELF 检查无 RPATH/RUNPATH。 |
| 中间签名产物 | 更新后的 Qt Base、Wayland Client、ShaderTools 和 SVG 共 25 个 APK 经同一公钥验签通过。后续对 Qt、KF6 及抽检依赖的 186 个中间 APK 复验通过。见 `logs/m8-qt-signed-intermediate.log`、`logs/m8-qt-kf6-apk-verify.log`。 |
| Qt Base 开发探针 | 重编后在断网空根安装 `qt6base-dev`、offscreen 与通用 Shell/Make，成功自动解析 GLVND 开发依赖。CMake 和 `qmake6` 各自从源码编译、链接并运行 SQLite/Widgets 探针，取得 `QT_BASE_CMAKE_QMAKE_SQLITE_OK`。Qt Base 拆包的 3,900 条文件路径无重复归属。见 `logs/m81-qtbase-sdk-retest.log`。 |
| Qt Base 缺失依赖探针 | 在一次性根中分别移出 QtSql 公共头、`moc` 和 SQLite 插件，编译、CMake 工具导入及 SQL 运行各自失败。恢复文件后，使用新 CMake 目录重新构建和运行通过。见 `logs/m81-qtbase-negative-probes-retry.log`。 |
| 依赖包 | double-conversion、XCB cursor、FFmpeg、FreeRDP、GTK 4 和 TDB 的开发 APK 抽检验签通过。整机依赖诊断与复验分别见 `logs/m8-world-dependencies.log` 和 `logs/m8-dependency-recheck.log`。 |
| Qt ShaderTools 与 SVG | 断网空根从统一签名仓安装 195 个包，解析 `Qt6Svg` 与 `Qt6ShaderTools` 的 `.pc`，CMake 调用本批 `qsb` 把 GLSL 编成资源，程序成功读取嵌入资源与 SVG。见 `logs/m8-qt-svg-shader-retest-2.log`。 |
| Qt Declarative | 原生沙箱完成 3,455 个 Ninja 构建步骤并生成 Qt Quick 拆包。断网空根安装本批 Qt Quick 和 Wayland 开发包，自动解析 `libwayland-dev`。以 `qt_add_qml_module` 生成、加载和渲染新类型，同时通过 CMake、`qmake6` 和 pkg-config 的 Widgets/SQLite 探针。见 `logs/m8-qt-quick-retest-final-closure.log`。 |
| Qt Linguist 与 UiTools | 断网空根从本批签名 `qt6tools` 运行 `lrelease`，把中文 TS 编成 QM，见 `logs/m8-qt-linguist-probe.log`。新版 `qt6tools-dev` 补齐 CMake 导入所需的工具和 UiPlugin 开发文件后，空根解析 Linguist、LinguistTools 和 UiTools，运行 `Qt6::lrelease`，并链接 `QUiLoader`。见 `logs/m8-linguist-uitools-probe.log`。 |
| Qt 开发环境 | 断网空根安装 284 个签名 APK，解析 Qt Base、Quick、SVG、Charts、Multimedia、TextToSpeech、Wayland Client 和 Linguist/UiTools 的开发接口，离屏完成 CMake、`qmake6` 和 pkg-config 编译运行，验证 SQLite、QML、中文 QM、JPEG 写入读回和 GIF 解码。见 `logs/m8-full-qt-sdk-probe2.log`。 |
| 生成器归属 | Qt Base、ShaderTools、SVG 和 Qt Declarative 的 7,217 条文件路径中无重复归属，见 `logs/m8-qt-file-owners.log`。另核对包含 `lrelease` 的九种生成器的 `DT_NEEDED`，均无 RPATH/RUNPATH，见 `logs/m8-qt-tool-elf.log`。 |
| KF6 起始构建 | 重新构建的 Linguist 开发 APK 解除了初始框架的 CMake 配置阻塞，KCoreAddons、KI18n、KDBusAddons、KArchive 等已生成 APK。断网空根安装签名 `kf6-kconfig-dev` 和 `qt6quick-dev`，CMake 调用本批 `kconfig_compiler_kf6` 生成代码并成功编译、读回配置默认值。见 `logs/m8-world-integration.log`、`logs/m8-kconfig-probe-retest2.log`。 |
| Plasma 与应用拆包 | LibPlasma、Konsole、Dolphin、Breeze、KScreenLocker、KScreen、Plasma 音量组件、KDE Portal 和 KRdp 已通过包构建。FreeRDP 开发包补齐 WinPR CMake 导出的工具，断网空根解析 FreeRDP、WinPR 与 FreeRDP-Server，并编译运行链接探针。见 `logs/m8-world-desktop-retry.log`、`logs/m8-world-session-retry.log`、`logs/m8-freerdp-sdk-retest.log`。 |
| KWin | 原生 KWin 完成编译与签名打包。构建沙箱安装阶段的 `setcap` 因权限失败，`kwin_wayland` 的 APK 文件未带 `CAP_SYS_NICE`。见 `logs/m8-world-session-retry.log`。 |
| 普通顶层构建 | 本目录的 `make -j16` 生成修正后的 `bin/systemd/targets/x86/64-glibc/openwrt-m8-plasma-r3.img.gz`，使用 `7.3.7-92-openwrt`，装入 1,169 个 APK，8 GiB 根分区，`apk audit --system` 无差异。统一仓中的索引和 1,471 个 APK 经同一公钥验签。见 `logs/m8-world-image-r3.log`、`logs/m8-image-r3-manifest.json`、`logs/m8-image-r3-artifacts.sha256`、`logs/m8-image-r3-key-apks.sha256`、`logs/m8-image-r3-repository-verify.log`。 |
| 冷启动 | 首个候选镜像在 KVM/OVMF 启动至 systemd 控制台，实际运行 `desktop-setup` 定位到 keyring 的 D-Bus 验证依赖缺少 `gdbus`。GLib 新增独立的 `gdbus` APK，共享密钥环配方声明依赖，修正后的候选镜像再次冷启动至 systemd 控制台并确认 `/usr/bin/gdbus` 已入镜。 |
| Qt 与 KDE 功能开关 | 核对实际构建的 CMake 缓存，KIO 关闭 Qt Designer 插件并开启 X11、Wayland，KWin 与 Konsole 保留 X11 支持，Plasma Workspace 的 X11 会话关闭。见 `logs/m8-desktop-cmake-options.log`。 |
| 普通用户会话 | 修正后的镜像在 KVM 中执行 `desktop-setup alice` 成功，用户 keyring 初始化单元正常退出，`desktop-ctl --json status` 返回 `plasma`、`keyring_unlocked=true` 与 `session_ready=true`。来宾日志记录 Xwayland 启动和 KDE portal D-Bus 服务激活。见 `logs/m8-plasma-vm-r2-display/`。 |
| KIO 对照配置 | 临时根安装 288 个签名 APK。当 Qt6 UiPlugin 可用或禁用时，关闭 Designer 均不生成 `kio6widgets.so` 目标，X11 和 Wayland 开关及生成头一致。启用 Designer 的阳性对照生成目标。见 `logs/m8-kio-option-probe.log` 和 `logs/m8-kio-uiplugin-probe.log`。 |
| 来宾 Qt 开发 | R3 镜像的普通用户从镜像内 APK 使用 CMake、`qmake6` 和 pkg-config + `g++` 编译并运行，验证 Widgets、QML、SQLite、Linguist、JPEG/GIF、Wayland 按键和 Xwayland/xcb。在没有可用样式时，Union 的 Widgets 工厂交回 Qt 自带样式，消除了 R2 在 `minimal` 平台的崩溃。见 `logs/m8-plasma-vm-r3-final/qt-sdk.log` 与 `qml.png`。 |
| 来宾日用 | R3 已确认普通用户 Konsole 从 `/dev/pts/0` 写回实际键盘输入，真实窗口显示 Dolphin 和系统设置，锁屏解锁、Fcitx5 Pinyin 写回「你好」、LuCI HTTPS 重启恢复及 PipeWire 播放通过。AppImage 以普通用户在 Wayland 打开，使用 FUSE 并从窗口接收按键、写回计算结果 `12`。见 `logs/m8-plasma-vm-r3-final/`。 |
| KDE 对话框与虚拟化 | 同一 R3 镜像在独立来宾复验 Konsole「获取新内容」的动态 QML 窗口。M7 Flatpak 探针通过 KDE 文件选择器授权，由 document portal 写回 `Documents/flatpak-authorized.txt`，未授权文件始终不可见。普通用户经 `virt-manager-setup` 授权并重新登录后，连接本机 `qemu:///system`，实际点击新建向导进入第 2 步。见 `logs/m8-plasma-vm-r3-dialogs/` 中的截图和日志。 |
| KRdp | 同一 R3 镜像经 `desktop-audio-setup` 与 `desktop-rdp-setup` 配置，监听 `192.168.1.1:3389`。FreeRDP 初连与断开重连均捕获画面、传送键盘随机串并接收 RDPSND PCM 包。附带剪贴板探针初连通过，重连一次得到空值。见 `logs/m8-plasma-vm-r3-dialogs/rdp-results.json` 与 `rdp-initial/`、`rdp-reconnect/`。 |
| G8 放行 | G8-1 至 G8-5 通过。已将 R3 有效选包固化到 `configs/x86-64-native-desktop.config`。冷启动后的根挂载报告 6.0 GiB 可用。 `logs/m8-handoff/` 保留同批签名仓、公钥、镜像、有效配置、验收证据和可恢复的三个源码工作树差异。运行验证覆盖 KVM/OVMF 来宾，物理设备和正式发布属后续阶段。 |

M8 源码交接使用 `openwrt_native_build` 分支。主仓实施提交为 `9fad091da6dab068889d361b3f123065b4bcfa5d`，`feeds/packages` 为 `acae63566504b95bf80ab43b83c19dab8cd38312`，`feeds/video` 为 `9f9c45b27227c60acf605befe3169263fced5084`。主仓的 `configs/feed-mirrors-snapshot.json` 与 `patches/feeds/` 记录了可重放的 feed 源树。

M8 启动复测在两次已配置自动登录的启动中均复现 `plasmashell` 首次连接 Wayland 失败并以 `SIGABRT` 退出，随后自动重试成功。`openwrt-desktop-plasma-core` 为 `plasma-plasmashell.service` 增加 `After=plasma-kwin_wayland.service`，复用 KWin 导入 `WAYLAND_DISPLAY` 后注册的 D-Bus 就绪信号。用原 M8 配置和内核重新组装的签名测试镜像共安装 1,169 个 APK，仅 Plasma Core 的 APK 内容有变化。KVM/OVMF 下首次配置桌面、正常重启和关机后冷启动均确认 KWin 先进入 active、`plasmashell` 一次启动成功，三次 `NRestarts=0`。冷启动后验证了锁屏密码解锁和 Konsole 接收 QEMU 注入的键盘输入。镜像清单和来宾回执见 `logs/m8-plasma-boot-fix.MnnzUT/`。

## M9 原生 GNOME 与双桌面实施记录

2026-12-06 按 [M9 计划](native-userspace-m9-plan.md) 从 M8 R3 交接配置合并 GNOME 完整片段及 Firefox ESR、Chrome 片段。候选配置为 `logs/m9/desktop.config`，原 `.config` 的 SHA-256 校验一致。隔离元数据扫描将新增入镜选包映射到 71 个配方，两个桌面和 Sunshine 均选入，Samba 服务端保持关闭。M8 交接目录在构建期间缺失。使用 M8 放行提交恢复基线配置，并与开工时记录的摘要核对一致。顶层 Make 复用通过指纹和签名检查的 Track 1，内核为 `7.3.7-92-openwrt`，包含 277 个 kmod。

| 门槛 | 当前证据 |
| --- | --- |
| G9-1 构建与签名闭包 | 通过。R3 正常 `make -j16` 生成镜像，SHA-256 为 `94267d78ead3f91fdf40d493d103bc15dbb001de13c22171759b2e285ed3c508`。镜像安装 1,255 个 APK，根分区 8 GiB，`apk audit --system` 无差异。同批索引和 1,615 个 APK 通过签名校验。空根离线安装双桌面、两个浏览器和 Sunshine 所需的 606 个 APK，核对关键文件归属。Firefox 递归检查 103 个 ELF，Chrome 由目标加载器解析依赖。最终新增选包映射到 71 个配方，生成图没有遗留的 `/host/compile` 边。R3 完整签名、有效配置及文件归属回执见 `logs/m9/handoff-r3/release-verification.log`。 |
| G9-2 生成器与基础功能 | 用 M8 R3 签名 GTK4、IBus 和 GI SDK 实编 C 扩展，生成并加载 `M9IBus-1.0.typelib`。Python 成功导入 `gi`、`cairo` 与 `libxml2`，归属分别为 `python3-gobject`、`python3-cairo` 与 `python3-libxml2`。本批签名 Blueprint 编译并实例化 GTK4 和 libadwaita 对象。Vala 和 vapigen 由同一签名工具 APK 提供，Vala 探针编译并运行通过。GNOME Desktop 的三个开发接口在干净根中求解通过，编译链接及 SDK 文件归属校验通过。GIO 通过 GnuTLS 与本地 HTTPS 测试端点完成 TLS 及 HTTP 200 请求。签名 SDK 探针创建 Pulse GLib 主循环、找到 H.264 VA-API 和 libx264，并实际装载 Qt Multimedia FFmpeg 后端。本批签名 GJS 运行 Gtk、Adw、IBus 和 GLib 的 GI 类，确认 SpiderMonkey 库和 libatomic1 文件归属。四份离线 Cargo 输入的锁文件与上游归档一致。签名 SDK 解析 Mutter 的四组 pkg-config 接口，并用 GJS 加载 Mutter、Shell、St 和 Gvc，读取 GNOME Shell 与 RDP 的设置 schema。libsmbclient 在干净根中完成编译链接与上下文初始化，核对 GVfs 的 SMB 和 DNS-SD 后端 ELF。 |
| G9-3 GNOME 会话与应用 | 通过。R3 的普通用户在 GNOME Wayland 的 Terminal 和 Xwayland GTK 窗口写回随机标记，Fcitx5 写回「你好」。按现有 `desktop-audio-setup` 流程启用音频后，PipeWire 播放通过，Shell 保存 PNG 截图和 WebM 录屏。Settings、Nautilus、Loupe SVG、Text Editor、File Roller ZIP 解包和 Evince PDF 已验证。Firefox ESR 和 Chrome 接收键盘标记并实际解码 160×90 测试视频。见 `logs/m9/vm-image-r3-retry/results.json` 和应用截图。 |
| G9-4 LuCI 双向切换 | 通过。R3 以同一个 `alice` 账号经真实 LuCI HTTPS RPC 触发 Plasma → GNOME → Plasma，旧 compositor 和对应 RDP 进程退出，两个会话的环境和 VT7 状态由 `desktop-ctl`、`loginctl`、`active.env`、用户 unit 及 D-Bus 共同记录。共享文件和 Secret Service 数据保留，GNOME 重登后能够继续输入，来宾重启保持 Plasma 并再次接收 Konsole 输入。来宾根挂载约 5.4 GiB 可用。见 `logs/m9/vm-image-r3/results.json` 和各阶段 `*-state.log`。 |
| G9-5 Portal、应用运行环境与远程 | 通过。R3 普通用户通过 virt-manager 连接 `qemu:///system` 并打开新建向导。AppImage 通过 FUSE 在 Wayland 接收按键并写回 `12`。同一个来宾的 Flatpak 先后调用 GNOME 与 KDE 的 FileChooser 后端，从 document portal 写回文件，未授权文件保持不可见。FreeRDP 验证 GNOME RDP 的 LAN 监听、画面、键盘、剪贴板与 RDPSND，初连和重连均通过。切回 Plasma 后同一 LAN 监听由 KRdp 接管，客户端初连和重连均通过。Sunshine 在 GNOME 授权捕获和远程操作后完成 Moonlight 配对。LuCI 切回 Plasma 后 Sunshine 进程换代，KDE 首次授权后复用原配对。两边各实测两次连接，每次解码 359–360 帧 1280×800 H.264、收到超过 105 万个 PCM 样本并将七次输入交给来宾应用。见 `logs/m9/vm-r3-portal/results.json`、`logs/m9/vm-image-r3/results.json` 和 `logs/m9/vm-r3-sunshine-switch-final/results.json`。 |

首轮来宾发现 `glib2-cache-update` 的图像加载器命令路径错误。修正版在干净签名根复现旧脚本漏注册 SVG，修正后实测解码得到预期的 17×13 像素图像。后续来宾定位到 Avahi 误用 `/usr/var/run`，从 Plasma 初次切入 GNOME 时漏装该用户的会话服务，以及 Plasma 退出时发起的 Portal 请求碰到未激活的图形目标，致使 D-Bus 把后续调用挂起至 120 秒。实施将 Avahi 的状态目录和运行目录显式设为 `/var` 与 `/run`，在登录时安装当前桌面的用户服务并重载，以及在新会话的共享服务就绪后启动 Portal 前端。运行时复现分别见 `logs/m9/svg-cache-probe-final.log`、`logs/m9/diagnose-avahi.log`、`logs/m9/vm-image-r2/gnome_input-user-journal.log`。

G9-2 通过。R3 来宾中 Avahi 正常启动，GIO 经 GVfs DNS-SD 后端枚举本地域，SMB 后端实际尝试连接回环地址并得到预期的拒绝。镜像选包保持 `samba4-server` 关闭。见 `logs/m9/vm-r3-gvfs/results.json`。签名消费、生成器与媒体回执在 `logs/m9/`，包括 `m8-gi-consumer-retry4.log`、`blueprint-adwaita-retry.log`、`vala-tool.log`、`gnome-desktop-sdk.log`、`gnome-sdk-shell-gvfs.log`、`gio-https-retry2.log`、`media-sdk-retry2.log`、`browser-abi.log` 和 `cargo-locks.log`。Sunshine 的前端使用签名 Node/npm 及预存输入完成离线构建，签名 APK 在干净根中执行版本命令。见 `logs/m9/sunshine-installed-version.log`。

M9 通过 G9-1 至 G9-5。放行配置已固化至 `configs/x86-64-native-desktop.config`，重新运行 `defconfig` 后与镜像清单中的有效配置摘要一致。M10 交接目录 `logs/m9/handoff-r3/` 包含签名仓、公钥、R3 镜像、配置、生产者清单、摘要、验收回执和可恢复的主仓及 feed 差异。来宾使用 KVM/OVMF 及 H.264 软件编码。物理 TPM2 密封、Intel/NVIDIA 硬件编解码和实机端口尚待验证。正式发布归 M10。

M9 的 `feeds/packages` 提交为 `bee48d5465448c18648d373fe32364287b36a106`，tree 为 `8a01f2eba920b1cba6fe7a9fe1a6ddcb3c8c027f`。[Feed 快照](../../../configs/feed-mirrors-snapshot.json)可按记录的基线重放。

<a id="m10-completion"></a>

## M10 首个原生正式批次

**M10 已完成。** 2026-12-07 发布 `7.3.8-92-openwrt`（批次 `native-tnr4jpwi`）。
冻结介质的离线空盘安装与首次启动在 KVM/OVMF 中通过，实装 1,526 个 APK。
实体路由器通过 DHCP/DNS 接入 Fedora 发布源，升级预检为零变更，
随后单独下载并安装 `colrm`。本机的原生单包重编与 Make 清单验证通过，
部署后的同批 dry-run 保持正式指针。全量 rolling 冷编和跨代实际升级
随适用的后续候选记录。后续观察 OpenWrt 主仓及各 feed 能否持续稳定合并上游，
以实际合并、构建和发布预检结果为依据。 [发布记录](../release/native-publications.md#native-first-release-validation) ·
[里程碑状态](native-userspace-build-redo-plan.md#m10-status) ·
[介质验证](../../installer-iso-validation.md#native-m10-installer-build--2026-12-07)
