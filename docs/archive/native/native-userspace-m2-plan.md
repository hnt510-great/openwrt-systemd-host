# x86_64 OpenWrt 原生用户态构建 M2 实施细化方案

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

> 本文档是 [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md#m2-gcc-bootstrap) 中 **M2（只读挂载 M1 完成 GCC 15.3.0 严格三阶段自举、核心工具链收敛与冻结只读 `m2-toolchain-root`）** 的细化实施方案、包清单、编译参数、三批次执行切分、测试用例与验收标准，供执行 Agent 直接接手实施。
>
> **基线核对日期**：2026-12-02（主仓 `28b27bba09`，`feeds/packages` `2e1c8c48d`，宿主机内核 `Linux 7.3.6+deb14-amd64`，`bubblewrap 0.13.1`，已冻结放行的 M1 底座 `seed-root-m1` 代际 `m1-18240cc73e9e7d60`、`root_tree_sha256=619219c12fd3d493cfa3caa4a8cca0eec11401653e8c98af2f1dfcf200724b60`）。
>
> **状态**：**已验收通过并正式放行进入 M3（2026-12-02）**——冻结代际 `m2-966a74e5d0c4df72`（`root_tree_sha256=e476d76214de34be559392bab141cb19a239df8049aef23ccf4be496074f28de`），完整实测与独立复核基线校准记录见 [native-userspace-build-validation.md](native-userspace-build-validation.md)。

---

## 1. 定位、边界与实查前置校准

M2 全程以已放行的 **`seed-root-m1` 为不可变内核只读 `lowerdir`**（绝不修改 `seed-root-m1`），建立 OpenWrt 原生构建薄适配层（`include/native-package.mk` + `NATIVE_STAGE` 分阶段隔离），经多轮收敛完成 **GCC 15.3.0 严格三阶段自举（`--enable-bootstrap` + `stage2 == stage3` 逐字节比对）** 与全套核心工具链原生重编，产出 **100% 零交叉残留的正式签名仓 `m2-toolchain-repo`** 与**从空目录离线验签装根的不可变内核只读底座 `m2-toolchain-root`**。

严格执行里程碑隔离：**本阶段不提前实现 M3 的 Autotools/CMake/Meson/Python 原生构建规则，也不提前构建 `bash`/`coreutils`/`perl`/`python3`/`pcre2`/`ncurses`/`libcrypt-compat`/`glibc-distro-compat` 等 M3 包。**

对照当前仓库代码与实时 `seed-root-m1` 实查，实施 M2 前有 **8 项必须写死进设计的真实偏差/阻断点**：

1. **`libquadmath1` 而非 `libquadmath0`（总计划文档命名纠正）**
   - [native-userspace-build-redo-plan.md](native-userspace-build-redo-plan.md#L63) 写了 `libquadmath0`，但 [package/libs/toolchain/Makefile](../../../package/libs/toolchain/Makefile#L92-L97) 定义 `Package/libquadmath` 的 `ABI_VERSION:=1`，实际 APK 名在 `seed-root-m1`、`configs/apk-elf-rebuilds.mk` 与桌面发布仓中均为 **`libquadmath1`**（`so:libquadmath.so.0=0`，同时提供未版本化 `libquadmath`）。
   - **处理**：M2 必须沿用 `ABI_VERSION:=1` 产出 **`libquadmath1`**，保证与桌面配置和已有 APK 升级路径一致。
2. **`feeds/packages/devel/gcc` 内嵌 `gmp-6.1.0`/`mpfr-3.1.4`/`mpc-1.0.3` 会在 GCC 15 C23 下自举失败**
   - [feeds/packages/devel/gcc/Makefile](../../../feeds/packages/devel/gcc/Makefile#L103-L128) 内嵌 2015 年的 `gmp-6.1.0`，其 `configure` 中的空参数函数原型 `void g(){}` 在 GCC 15 默认 `-std=gnu23` 下直接报错。
   - 仓库 `dl/` 已存在 `gmp-6.3.0.tar.gz`、`mpfr-4.2.2.tar.gz`、`mpc-1.3.1.tar.gz`，且 [tools/gmp/patches/](../../../tools/gmp/patches) 已有两份 C23 修复补丁（`001-acinclude-m4-fix-std23.patch`、`002-acinclude-m4-add-parameter-names.patch`）。
   - **处理**：M2 `NATIVE_BUILD=1` 路径改用 `gmp-6.3.0` + `mpfr-4.2.2` + `mpc-1.3.1` 内嵌静态编入 `cc1`/`cc1plus`/`lto1`（零运行时 `libgmp`/`libmpfr`/`libmpc` 依赖），并直接修补 `gmp-6.3.0/configure` 与 `acinclude.m4` 的对应行，避免在 M2 拉入 `autoconf`。
3. **缺失关键 C++ 补丁 `990-libstdc++-ostream-disable-exceptions-inline.patch`**
   - [toolchain/gcc/patches-15.x/990-libstdc++-ostream-disable-exceptions-inline.patch](../../../toolchain/gcc/patches-15.x/990-libstdc++-ostream-disable-exceptions-inline.patch) 未同步到 `feeds/packages/devel/gcc/patches-15.x/`；缺失它会导致 M6/M7 链接 `Boost.Log` 等 C++ 共享库时报 `undefined reference to std::ostream::_Disable_exceptions::~_Disable_exceptions()`。
   - **处理**：在 M2-B 同步该补丁至 `feeds/packages/devel/gcc/patches-15.x/`，并在验收探针中实测共享库使用 `std::ostringstream`。
4. **`zlib`（`zlib-ng 2.3.3`）当前配方使用 CMake，M2 无 CMake**
   - [package/libs/zlib/Makefile](../../../package/libs/zlib/Makefile#L26) 包含 `cmake.mk`，但 `seed-root-m1` 没有 CMake（CMake 在 M3 Wave 2b 构建）。实查 `dl/zlib-2.3.3.tar.zst` 自带原生 `./configure --zlib-compat`。
   - **处理**：M2 `NATIVE_BUILD=1` 路径下，`zlib` 走纯 C `./configure --zlib-compat` + `make`，`libzstd` 走纯 C `make -C lib`（无 Meson），两者均产出与现行配方等价的 SONAME、头文件、静态库与 `.pc` 文件。
5. **M1 `glibc` 路径偏差与 M2.1→M2.2 原子所有权切换（防 whiteout 删空 `/usr/include` 与 `crt*.o`）**
   - 实测 `seed-root-m1` 中 `/usr/lib/libc.so.6`（由 `toolchain/glibc/common.mk` 的 `--prefix=` 编出）内嵌了 `/share/locale` 与 `/lib/gconv`，而 `/usr/include/*` 和 `crt*.o` 全部由 `gcc-15.3.0-r18` 拥有。
   - 若在 `linux-uapi-headers` + `libc-dev` 构建出来之前就用 `apk add` 替换 `gcc-15.3.0-r18`，`apk` 会对 `/usr/include/*` 和 `crt*.o` 生成 OverlayFS whiteout 导致 `glibc` 无法编译。
   - **处理**：
     - 原生 `glibc` 改为 `--prefix=/usr --libdir=/usr/lib --sysconfdir=/etc libc_cv_slibdir=/usr/lib libc_cv_rtlddir=/lib64`，使 `PT_INTERP` 保持标准 ABI `/lib64/ld-linux-x86-64.so.2`，同时修正 `localedir=/usr/share/locale`、`complocaledir=/usr/lib/locale`、`gconvdir=/usr/lib/gconv`、`includedir=/usr/include`；
     - **M2.1** 在只读 `m2-m1-crt-layer`（20 个指向 M1 旧目录的 `/usr/lib/` CRT/链接脚本软链）上直接跑完单次 3 阶段 GCC 自举后，仅通过宿主 `apk verify` + `apk extract --no-chown` 将 6 个 Stage 3 GCC APK 裸解压到临时只读叠层 `m2-stage3-gcc-layer`（并保留上述 20 个 CRT 软链，不执行 `apk` 升级事务，避免提前 whiteout `/usr/include/*`），专供 **M2.2** 编译最终 `linux-uapi-headers` 与全套 12 个 `glibc` 子包；
     - **`linux-uapi-headers` + `glibc` 编完后立即在 M2.2 第 3 步通过标准 `apk --apk-overlay-install` 将 `linux-uapi-headers` + `glibc` 核心 9 包 + Stage 3 `gcc` 家族 6 包一次性原子装入 `m2-final-libc-layer`**，完成文件所有权无缝交接并自动 whiteout 隐藏 M1 遗留在 `/usr/lib/gcc/.../15.3.0/` 下的全部交叉文件与旧共享库（`crt*.o`/`libc.so*`/`libgcc_s.so.1`/`libstdc++.so.6*`/`libasan*` 等）。
6. **`DUMP=1` 扫描冲突防护（保护现有交叉构建与 M1）**
   - [include/scan.mk](../../../include/scan.mk#L54) 在无 `NATIVE_BUILD=1` 时对所有含 `BuildPackage` 的 Makefile 执行 `DUMP=1`。而 `package/libs/toolchain/Makefile` 与 `package/custom/glibc-{gconv,getent,locale-utf8}/Makefile` 已注册同名包。
   - **处理**：新增 `package/libs/glibc/Makefile` 的全部 `$(eval $(call BuildPackage,...))` 及 `feeds/packages/devel/gcc/Makefile` 中拆出的 `libgcc`/`libstdcpp`/`libatomic`/`libquadmath`/`libgomp` 必须严格包裹在 `ifeq ($(NATIVE_BUILD),1)` 内，确保 `make defconfig`、`make native-seed` 与现有交叉构建零重复包冲突。
7. **禁止在 M3 将 `m2-toolchain-root` 直接叠在 `seed-root-m1` 之上（OverlayFS 目录合并透传陷阱）**
   - `m2-toolchain-root` 从空目录装成，不含对 `seed-root-m1` 旧文件的 whiteout。若直接 `--overlay-src seed-root-m1 --overlay-src m2-toolchain-root --ro-overlay /`，`seed-root-m1` 中 `/usr/lib/gcc/.../15.3.0/{crt1.o,libc.so,libc.so.6,...}` 与 `/usr/include/{zlib.h,zstd.h}` 会从底层透传复活，同时 `/usr/lib/apk/db/installed` 出现双库分裂。
   - **处理**：M2 交付 100% 纯净的 `m2-toolchain-root` 并以零-M1 `--ro-bind` 独立验证；M3 Wave 1 过渡根必须通过宿主 `apk` 从空目录按白名单拼装（详见第 6 节）。
8. **内核 UAPI 实际版本与 APK 修订号保留位避让**
   - 内核 UAPI 版本动态读取 [target/linux/generic/kernel-7.3](../../../target/linux/generic/kernel-7.4)（当前 **`7.3.7`**，不硬编码 `7.3.6`）。
   - 对照 [configs/apk-elf-rebuilds.mk](../../../configs/apk-elf-rebuilds.mk) 与 M1 产物，所有 `m2-final` 正式修订号严格避开已保留/已使用版本（详见第 2.1 节），且同步修复 M1 备忘：`feeds/packages/utils/zstd/Makefile` 中 `libzstd-dev` 的 `DEPENDS:=+libzstd`。

---

## 2. M2 包清单与文件所有权设计

严格区分**“进入 `m2-toolchain-repo` 的全部正式签名 APK”**与**“离线装入冻结只读 `m2-toolchain-root` 的最小集合”**（贯彻方案 A：非 libc 库 `-dev` 包留在签名仓，严禁预装进底座）。

### 2.1 `m2-toolchain-repo` 正式产包清单与修订号分配

| 源码配方 | 正式 APK 名 | `m2-final` 版本（已避让保留位） | 装入 `m2-toolchain-root` | 文件归属与关键依赖 |
| --- | --- | --- | :---: | --- |
| `package/devel/linux-uapi-headers`（新建） | `linux-uapi-headers` | `7.3.7-r1` | **是** | `/usr/include/{asm,asm-generic,drm,linux,misc,mtd,rdma,scsi,sound,video,xen}/...`（清理 `.install`/`..install.cmd`） |
| `package/libs/glibc`（新建，`NATIVE_BUILD=1` 激活） | `libc` | `2.44-r8` | **是** | `/usr/lib/ld-linux-x86-64.so.2`、`libc.so.6`、`libm.so.6`、**`libmvec.so.1`**、`lib{anl,dl,nsl,nss_dns,nss_files,resolv,util}.so.*`、`/etc/nsswitch.conf`（`CONFIG_OPENWRT_SYSTEMD=y` 启用 `files systemd`）；`DEPENDS:=+libgcc` |
| 同上 | `libc-dev` | `2.44-r8` | **是** | glibc `/usr/include/*`（排除 UAPI 目录、`crypt.h`、`c++/`）、`/usr/lib/{crt1,crti,crtn,Scrt1,Mcrt1,gcrt1,grcrt1,rcrt1}.o`、`libc_nonshared.a`、`libc.so`/`libm.so` 相对路径链接脚本、`libm.a`/`libm-2.44.a`/`libmvec.a`、5 个 8 字节空归档桩 `lib{pthread,dl,rt,util,anl}.a`、glibc 未版本化 `.so` 链接软链；`DEPENDS:=+libc +libpthread +librt +linux-uapi-headers`，`EXTRA_DEPENDS:=libc (=2.44-r8)` |
| 同上 | `libc-static` | `2.44-r8` | **仅留 repo** | `/usr/lib/libc.a`、`/usr/lib/libresolv.a`，供 M7/M8 `catatonit` 等静态链接消费者按需叠装；`DEPENDS:=+libc-dev`，`EXTRA_DEPENDS:=libc (=2.44-r8)` |
| 同上 | `libpthread`、`librt`、`libthread-db` | `2.44-r8` | **是** | `libpthread.so.0`、`librt.so.1`、`libthread_db.so.1`；均 `EXTRA_DEPENDS:=libc (=2.44-r8)` |
| 同上 | `glibc-gconv` | `2.44_p1-r9` | **是** | `/usr/lib/gconv/*`；`EXTRA_DEPENDS:=libc (=2.44-r8)` |
| 同上 | `ldd`、`ldconfig`、`glibc-getent` | `2.44-r8` / `2.44_p3-r9` | **是** | `/usr/bin/ldd`（保持 `#!/bin/sh`）、`/usr/sbin/ldconfig`、`/usr/bin/getent`；零额外编时产出，满足 M4/M7 `kernelctl`/`distrobox`/桌面需求 |
| 同上 | `glibc-locale-utf8` | `2.44_p2-r8` | **仅留 repo** | 用同批原生 `localedef` + `share/i18n` 在沙箱生成 `C.utf8`/`en_US.utf8`/`zh_CN.utf8` + `en_us.utf8 -> en_US.utf8`，供 M3 UTF-8 测试与 M7 桌面消费 |
| 同上 | `glibc-extra-libs` | `2.44-r8` | **仅留 repo** | `libBrokenLocale.so.1`、`libc_malloc_debug.so.0`、`libmemusage.so`、`libnss_{compat,db,hesiod}.so.2`、`libpcprofile.so`，供后续 `glibc-distro-compat` 复用 |
| `feeds/packages/devel/gcc`（`NATIVE_BUILD=1` 段） | `gcc` | `15.3.0-r19` | **是** | `/usr/bin/{x86_64-openwrt-linux-gnu-{gcc,g++,c++,gcc-15.3.0,gcc-ar,gcc-nm,gcc-ranlib},gcc,g++,c++,cc,cpp,gcov,gcov-dump,gcov-tool,lto-dump,gcc-ar,gcc-nm,gcc-ranlib}`；`/usr/lib/gcc/x86_64-openwrt-linux-gnu/15.3.0/{cc1,cc1plus,collect2,lto1,lto-wrapper,liblto_plugin.so,g++-mapper-server,crtbegin*.o,crtend*.o,crtfastmath.o,crtprec*.o,libgcc.a,libgcc_eh.a,libgcc_pic.a,libgcc.map,libgcc_s.so,libgcov.a,libstdc++.a,libsupc++.a,libstdc++exp.a,libstdc++fs.a,libgomp.a,libatomic.a,libquadmath.a,libstdc++.so,libatomic.so,libquadmath.so,libgomp.so,libgomp.spec,include/,include-fixed/,plugin/include/}`；`/usr/include/c++/15.3.0/`；软链 **`/usr/lib/bfd-plugins/liblto_plugin.so`**；`DEPENDS:=+binutils +libc-dev +linux-uapi-headers +libgcc +libstdcpp +libatomic +libquadmath +libgomp +libzstd +zlib`（无 `gcc_env.sh`，无任何交叉拷贝） |
| 同上（stage3 拆包，`NATIVE_BUILD=1`） | `libgcc1`、`libstdcpp6`、`libatomic1`、`libquadmath1`、`libgomp1` | `15.3.0-r19` | **是** | 对应 `libgcc_s.so.1`（`ABI_VERSION:=1`）、`libstdc++.so.6.0.34`（`ABI_VERSION:=6`，剔除 `*-gdb.py`）、`libatomic.so.1`（`ABI_VERSION:=1`）、**`libquadmath1`**（`libquadmath.so.0`，`ABI_VERSION:=1`）、`libgomp1`（`libgomp.so.1`，`ABI_VERSION:=1`） |
| `package/devel/binutils`（`NATIVE_BUILD=1` 段） | `binutils`、`ar`、`objdump`、`libbfd`、`libctf`、`libopcodes` | `2.46.0-r6` | **是** | 6 子包完整保留（含 `/usr/lib/ldscripts/`、`libsframe.so.*`、`ALTERNATIVES:=200:/usr/bin/strings:/usr/bin/binutils-strings`）；`libbfd` 增补 `+libzstd` |
| `package/libs/zlib`（`NATIVE_BUILD=1` 段） | `zlib` | `2.3.3-r7` | **是** | `/usr/lib/libz.so`、`/usr/lib/libz.so.1*`（`binutils`/`gcc` 运行依赖） |
| 同上 | `zlib-dev` | `2.3.3-r7` | **否（仅留 repo）** | `/usr/include/{zlib,zconf,zlib_name_mangling}.h`、`libz.a`、`zlib.pc`（方案 A） |
| `feeds/packages/utils/zstd`（`NATIVE_BUILD=1` 段） | `libzstd` | `1.6.0-r4` | **是** | `/usr/lib/libzstd.so*`（`gcc`/`binutils` 运行依赖） |
| 同上 | `libzstd-dev` | `1.6.0-r4` | **否（仅留 repo）** | `/usr/include/{zstd,zdict,zstd_errors}.h`、`libzstd.pc`（修正 `DEPENDS:=+libzstd`；方案 A） |
| `feeds/packages/devel/make`（`NATIVE_BUILD=1` 段） | `make` | `4.4.1-r7` | **是** | `/usr/bin/make` |
| `feeds/packages/devel/pkgconf`（`NATIVE_BUILD=1` 段，纯 C `./configure`） | `libpkgconf`、`pkgconf` | `1.8.0-r7` | **是** | `/usr/lib/libpkgconf.so*`、`/usr/share/aclocal/pkg.m4`、`/usr/bin/pkgconf` 与原生段软链 `/usr/bin/pkg-config -> pkgconf`（避开 `1.8.0-r6` 保留位且不与交叉 `native-libs-dev` 冲突；供 `binutils` 原生探测 `libzstd.pc` 及 M3 Wave 1 起步即用） |

> **版本号策略**：精简后的单阶段直出拓扑不再产生任何中间过渡包（仅 M2-A 冒烟阶段使用独立隔离目录 `stages/m2-smoke`）；`stages/m2-final/packages` 中全部 32 个正式 APK 均直接采用上表正式版本号，严格高于 M1 对应版本且避开 `configs/apk-elf-rebuilds.mk` 保留位。

### 2.2 明确排除在 M2 之外的包
- `glibc-distro-compat`（依赖 M3 Wave 1a 的 `libcrypt-compat`；后续迁移时从 `glibc-distro-compat` 删除已移交 `libc-dev` 的链接脚本与未版本化 `.so`）。
- 全部 M3 Shell/GNU 工具、解释器与重型构建系统（`bash`、`coreutils`、`sed`、`grep`、`gawk`、`diffutils`、`findutils`、`m4`、`tar`、`gzip`、`bison`、`perl`、`python3`、`cmake`、`meson`、`ninja`、`autoconf`、`automake`、`libtool`、`flex`、`gettext-tools`、`gperf`）。
- `libsanitizer`（`libasan`/`libtsan`/`liblsan`/`libubsan`）、`gfortran`、`gccgo`、`zstd` CLI、`binutils-dev`。

---

## 3. GCC 15.3.0 严格三阶段自举与 Stage2/Stage3 Compare 设计

### 3.1 收敛拓扑（单次 3 阶段 GCC 自举 → 直接构建正式基础工具链）

| 轮次 | `NATIVE_STAGE` | 只读挂载基线（`seed-root-m1` 永远零写入） | 构建内容与顺序 | 本轮产出与用途 |
| --- | --- | --- | --- | --- |
| **M2.1 唯一一次严格三阶段 GCC 自举** | `m2-final` | `--overlay-src seed-root-m1 --overlay-src m2-m1-crt-layer --ro-overlay /`（仅补充 20 个指向 M1 旧目录的 `/usr/lib/` CRT/链接脚本软链） | **GCC 15.3.0 `--enable-bootstrap`**（`stage1→stage2→stage3→compare`，`PKGVERSION="OpenWrt GCC 15.3.0 native-m2"`） | 在 `seed-root-m1` 上直接执行标准单次三阶段自举（全流程 GCC 仅编 3 遍），产出最终 6 个 `stage3` GCC 家族 APK 并通过独立 `stage2 == stage3` compare 审计；验签解压至临时只读叠层 `m2-stage3-gcc-layer` 供 M2.2 编出 `uapi` + `glibc` |
| **M2.2 直接构建全部 26 个正式基础工具链包** | `m2-final` | 先 `m2-stage3-gcc-layer`，编完 `uapi` + `glibc` 后立即原子切换为 `m2-final-libc-layer` / `m2-final-libs-layer` | 1. 最终 **`linux-uapi-headers`** + 全套 12 个 **`glibc 2.44`** 子包 → 原子 `apk --apk-overlay-install` 安装 `m2-final-libc-layer`（自动 whiteout M1 旧 `gcc` 拷贝的交叉 `crt*.o`/`libc.so*`/`libasan*`）<br>2. 并行构建最终 **`zlib*`** ∥ **`libzstd*`**（`-flto=auto`）∥ **`pkgconf`** → 刷新 `m2-final-libs-layer`<br>3. 并行构建最终 **`binutils 2.46.0`** ∥ **`make 4.4.1`** | 全部 26 个非 GCC 正式基础工具链 APK 一次性由 Stage 3 `native-m2` GCC 编译产出（`glibc`、`binutils` 等均只编 1 遍），与 M2.1 的 6 个 Stage 3 GCC APK 同在 `stages/m2-final/packages/`，合计 32 个正式 APK 组装 `m2-toolchain-repo` 与 `m2-toolchain-root` |

> **M2.1 → M2.2 交接叠层构造规则**：`m2-stage3-gcc-layer` **严禁**通过 `apk` 升级事务直接替换 M1 `gcc-15.3.0-r18`（否则会提前 whiteout `/usr/include/*` 与 `crt*.o`）；必须采用“验签裸解压 6 个 Stage 3 GCC APK + 保留 `m2-m1-crt-layer` 的 20 个 CRT 软链”构造只读叠层，且**仅限**用于 M2.2 第 1–2 步编译纯 C 的 `linux-uapi-headers`（编完同步解压入叠层）与 `glibc`（纯 C 仅动态按 SONAME 链接 `libgcc_s.so.1`，不向 `glibc` 静态编入旧共享库代码）；`glibc` 一旦完成，第 3 步立即通过标准 `apk --apk-overlay-install` 一次性原子切换为 `m2-final-libc-layer`（自动 whiteout 隐藏 `/usr/lib/gcc/.../15.3.0/` 下全部 M1 旧文件及共享库并通过 `apk audit --system` 审计）。

> **核心原则（零冗余自举）**：M2 仅允许**一次**标准 GCC 三阶段 bootstrap（总计 3 遍 GCC，不引入额外完整 GCC 构建轮次）；M1 布局差异由轻量只读软链叠层补齐；Stage 3 完成后直接构建全部正式基础工具链，不追求全工具链构建来源的不动点，也不因 Stage 3 GCC 链接 M1 `crt*.o`/`libc_nonshared.a` 产生的 `.comment` 历史标记触发重编。验收重点放在**依赖闭环、ABI 兼容性、零宿主机编译器污染与零-M1 独立构建能力**。每一轮均以 `seed-root-m1` 为唯一 `lowerdir`，OverlayFS 叠层深度恒为 2。

### 3.2 GCC 15.3.0 三阶段编译与 `stage2 == stage3` 比对细则

1. **Out-of-tree 与三元组锁定**：
   - 源码树位于 `/work/src/gcc-15.3.0`（含内嵌 `gmp-6.3.0`/`mpfr-4.2.2`/`mpc-1.3.1` 软链），构建目录独立为 `/work/build-gcc`；
   - `--build=x86_64-openwrt-linux-gnu --host=x86_64-openwrt-linux-gnu --target=x86_64-openwrt-linux-gnu --enable-bootstrap`；
   - 同步应用 [toolchain/gcc/common.mk](../../../toolchain/gcc/common.mk#L205-L207) 的 3 项预处理：注释 `gcc/config/*/t-*` 中的 `MULTILIB_OSDIRNAMES`、清空 `gcc/DEV-PHASE`、去掉 `gcc/genversion.cc` 中的 `DATESTAMP`，并固定 `SOURCE_DATE_EPOCH`、`LC_ALL=C`、`TZ=UTC`。
2. **禁止覆盖 stage 变量**：
   - 严禁向 GCC 顶层 `make` 命令行传递 `CC=gcc`、`CXX=g++`、`CFLAGS=...`、`CXXFLAGS=...`（会覆盖 Stage 2/3 自动切换到 `prev-gcc/xgcc` 的递归变量）；
   - 通过标准 bootstrap 变量传递优化与硬化参数：
     - `STAGE1_CFLAGS="-O2 -pipe -march=x86-64 -mtune=generic"`
     - `BOOT_CFLAGS="-O2 -pipe -march=x86-64 -mtune=generic -fPIC -fstack-protector -D_FORTIFY_SOURCE=1 -ffile-prefix-map=/work=/usr/src/gcc-15.3.0"`
     - `BOOT_LDFLAGS="-Wl,-z,relro -Wl,-z,now -Wl,-z,pack-relative-relocs"`
     - `CFLAGS_FOR_TARGET="-O2 -pipe -march=x86-64 -mtune=generic -fstack-protector -D_FORTIFY_SOURCE=1 -ffile-prefix-map=/work=/usr/src/gcc-15.3.0"`
     - `CXXFLAGS_FOR_TARGET="-O2 -pipe -march=x86-64 -mtune=generic -fstack-protector -D_FORTIFY_SOURCE=1 -ffile-prefix-map=/work=/usr/src/gcc-15.3.0"`
     - `LDFLAGS_FOR_TARGET="-Wl,-z,relro -Wl,-z,now -Wl,-z,pack-relative-relocs"`
3. **执行 `make -j$(N) bootstrap`（严禁 `bootstrap-lean`）**：
   - 选用 **`--with-build-config=no`**，使 Stage 2 与 Stage 3 使用**逐字相同的编译选项**，GCC 顶层 `configure` 自动探测到 GNU `diffutils` 的 `cmp` 并配置 `do-compare = cmp --ignore-initial=16 $$f1 $$f2`；
   - `make bootstrap` 依次执行 `all-stage1` → `all-stage2` → `all-stage3` → `compare` → `all-target`（用 Stage 3 编译 `libgcc`/`libstdc++-v3`/`libatomic`/`libquadmath`/`libgomp`）；
   - **严禁使用 `bootstrap-lean`**（会删除 `stage2-*` 并生成 `stage2-lean` 跳过事后核验）。
4. **独立二次审计（写入 `stage2-stage3-compare.json`）**：
   - 断言 `build-gcc/stage_current == stage3`、`build-gcc/stage_final == stage3`、`build-gcc/compare` 存在、`build-gcc/.bad_compare` 不存在、`build-gcc/stage2-lean` 不存在；
   - 独立遍历所有 `stage3-*/*.o`（断言总数 **`>= 500`** 防止空匹配假通过），确认对应 `stage2-*/*.o` 存在且逐一通过 `cmp --ignore-initial=16`（退出码 `0`、0 差异）；
   - 核对 `make DESTDIR=/work/destdir install` 产出的核心编译器二进制来源确为 `stage3-gcc/`。

---

## 4. 全组件 Configure / 编译 / 硬化 Flags 矩阵（防止 M3–M8 缺依赖）

### 4.1 GCC 15.3.0（`NATIVE_BUILD=1`）

```sh
../src/gcc-15.3.0/configure \
  --build=x86_64-openwrt-linux-gnu \
  --host=x86_64-openwrt-linux-gnu \
  --target=x86_64-openwrt-linux-gnu \
  --prefix=/usr --libdir=/usr/lib --libexecdir=/usr/lib \
  --enable-bootstrap --with-build-config=no \
  --enable-languages=c,c++ \
  --enable-shared --enable-threads=posix --enable-__cxa_atexit --enable-tls \
  --enable-libstdcxx-dual-abi --with-default-libstdcxx-abi=new \
  --enable-clocale=gnu --enable-libstdcxx-time=yes \
  --enable-default-pie \
  --enable-lto --enable-plugin \
  --with-system-zlib --with-zstd \
  --with-gnu-as --with-gnu-ld --with-linker-hash-style=gnu \
  --enable-linker-build-id --enable-gnu-indirect-function \
  --enable-gnu-unique-object --enable-initfini-array \
  --enable-libatomic --enable-libquadmath --enable-libgomp \
  --enable-checking=release \
  --with-arch=x86-64 --with-tune=generic \
  --with-diagnostics-color=auto-if-env \
  --with-bugurl=https://dev.openwrt.org/ \
  --with-pkgversion="$(NATIVE_GCC_PKGVERSION)" \
  --disable-multilib --disable-nls --disable-libssp \
  --disable-libsanitizer --disable-libvtv --disable-libmpx \
  --disable-libmudflap --disable-libcilkrts --disable-decimal-float \
  --disable-libstdcxx-pch --disable-werror
```

- M2 正式自举固定启用 `NATIVE_GCC_BOOTSTRAP=1`（`--enable-bootstrap --with-build-config=no`）；仅在 M2-B 配方开发冒烟阶段允许临时传入 `NATIVE_GCC_BOOTSTRAP=0`（`--disable-bootstrap`）做快速验证。
- 删除旧交叉参数：`--with-host-libstdcxx=-lstdc++`、`--with-stage1-ldflags=-lstdc++`、`ENVLDFLAGS`、`gcc_env.sh` 及全部 `$(TOOLCHAIN_ROOT_DIR)` 拷贝。
- 保留 OpenWrt 补丁 `820-libgcc_pic.patch`、`850-use_shared_libgcc.patch`（升级为定义 `REAL_LIBGCC_SPEC` 以支持 `-static-libgcc` 链接 `-lgcc -lgcc_eh` 并避免 `init_gcc_specs()` 误展开为 `-lgcc_eh_eh`）、`851-libgcc_no_compat.patch`、`920-specs_nonfatal_getenv.patch`，并新增同步 `990-libstdc++-ostream-disable-exceptions-inline.patch`。

### 4.2 glibc 2.44（`NATIVE_BUILD=1`）

```sh
CFLAGS="-O2 -pipe -march=x86-64 -mtune=generic -ffile-prefix-map=/work=/usr/src/glibc-2.44" \
LDFLAGS="-Wl,-z,pack-relative-relocs" \
libc_cv_slibdir=/usr/lib \
libc_cv_rtlddir=/lib64 \
use_ldconfig=no \
../src/glibc-2.44/configure \
  --build=x86_64-openwrt-linux-gnu \
  --host=x86_64-openwrt-linux-gnu \
  --prefix=/usr --libdir=/usr/lib --sysconfdir=/etc \
  --with-headers=/usr/include \
  --enable-kernel=6.6.0 \
  --enable-stack-protector=yes \
  --enable-bind-now \
  --enable-fortify-source=1 \
  --enable-add-ons \
  --with-fp \
  --disable-profile --disable-werror --without-gd --without-cvs
```

- 显式过滤外层 `-Os`、`-fstack-protector*`、`-D_FORTIFY_SOURCE*`、`-Werror=format-security`。
- 保留 [toolchain/glibc/patches/200-add-dl-search-paths.patch](../../../toolchain/glibc/patches/901-add-dl-search-paths.patch)（`user-defined-trusted-dirs := /usr/lib`）。
- 安装后将 `libc.so`/`libm.so` 链接脚本中的 `/usr/lib/`、`/lib/` 前缀清理为相对库名，校验 `libc.so` 含 `GROUP ( libc.so.6 libc_nonshared.a AS_NEEDED ( ld-linux-x86-64.so.2 ) )`，并在 `libc-dev` 打包 5 个 8 字节空归档桩 `lib{pthread,dl,rt,util,anl}.a`；`/etc/nsswitch.conf` 复用 [package/libs/toolchain/glibc-files/etc/nsswitch.conf](../../../package/libs/toolchain/glibc-files/etc/nsswitch.conf) 并按 `CONFIG_OPENWRT_SYSTEMD=y` 启用 `files systemd`。

### 4.3 Binutils 2.46.0（`NATIVE_BUILD=1`）

```sh
../src/binutils-2.46.0/configure \
  --build=x86_64-openwrt-linux-gnu \
  --host=x86_64-openwrt-linux-gnu \
  --target=x86_64-openwrt-linux-gnu \
  --prefix=/usr --libdir=/usr/lib --with-lib-path=/usr/lib:/lib \
  --enable-shared --enable-64-bit-bfd \
  --enable-plugins --enable-lto \
  --with-system-zlib --with-zstd \
  --enable-relro --enable-default-hash-style=gnu \
  --enable-deterministic-archives \
  --enable-dependency-tracking --enable-serial-configure --enable-obsolete \
  --enable-install-libiberty --enable-install-libbfd --enable-install-libctf \
  --disable-rpath --disable-werror --disable-gprofng --disable-nls \
  --disable-sim --disable-gdb --disable-multilib \
  --without-debuginfod --without-msgpack
```

- 保留 `001-replace-attribute_const.patch` 与 `300-001_ld_makefile_patch.patch`（`scriptdir = $(libdir)`），并核对所有二进制无 `RPATH`/`RUNPATH`（消除 M1 遗留的空 `RUNPATH: []`）。

### 4.4 `zlib-ng 2.3.3`、`libzstd 1.6.0`、`pkgconf 1.8.0`、`GNU Make 4.4.1`（`NATIVE_BUILD=1`）

- **`zlib`（无 CMake）**：`./configure --zlib-compat --prefix=/usr --libdir=/usr/lib --sharedlibdir=/usr/lib --includedir=/usr/include`，`CFLAGS="-march=x86-64 -mtune=generic -O3 -pipe -fPIC -fstack-protector -D_FORTIFY_SOURCE=1 -DNO_QUICK_STRATEGY -ffile-prefix-map=/work=/usr/src/zlib-2.3.3"`，`LDFLAGS="-Wl,-z,relro -Wl,-z,now -Wl,-z,pack-relative-relocs"`。
- **`libzstd`（无 Meson）**：`make -C lib PREFIX=/usr LIBDIR=/usr/lib INCLUDEDIR=/usr/include ZSTD_LEGACY_SUPPORT=7 MOREFLAGS="-march=x86-64 -mtune=generic -O3 -pipe -fPIC -fstack-protector -D_FORTIFY_SOURCE=1 $(if $(filter m2-final,$(NATIVE_STAGE)),-flto=auto) -Wl,-z,relro -Wl,-z,now -Wl,-z,pack-relative-relocs -ffile-prefix-map=/work=/usr/src/zstd-1.6.0" libzstd-release libzstd.pc`，安装走 `install-shared install-includes install-pc`；核对 `-DZSTD_MULTITHREAD` 与 `-pthread` 生效。
- **`pkgconf`（无 Meson，out-of-tree 纯 C `./configure`）**：`/work/src/configure --build=x86_64-openwrt-linux-gnu --host=x86_64-openwrt-linux-gnu --prefix=/usr --libdir=/usr/lib --with-pkg-config-dir=/usr/lib/pkgconfig:/usr/share/pkgconfig --with-system-libdir=/usr/lib --with-system-includedir=/usr/include --disable-static`，使用 `native_flags.py` 默认硬化基线；打包 `libpkgconf` 与 `pkgconf`（含 `/usr/bin/pkg-config -> pkgconf` 软链），供 `binutils` 探测 `libzstd.pc` 与 M3 起步即用。
- **`make`**：`./configure --build=x86_64-openwrt-linux-gnu --host=x86_64-openwrt-linux-gnu --prefix=/usr --disable-nls --without-guile ac_cv_lib_elf_elf_begin=no`，附加 `-D__GNU_LIBRARY__` 与 `native_flags.py` 默认硬化基线。

---

## 5. 依赖全景

| 依赖类别 | 具体条目 | 使用边界 |
| --- | --- | --- |
| **宿主机设施** | `Linux 7.3+`（非特权 userns + OverlayFS）、`bubblewrap 0.13.1`、`python3`、M1 宿主 `apk`（`build_dir/native-seed/topdir/staging_dir/host/bin/apk`）、`fakeroot`、`mkhash`、`quilt`、`tar`/`xz`/`zstd`、宿主只读 ELF 检查工具（`readelf`/`strip`/`nm`/`objcopy`）、宿主私钥（严禁入根）、`checkout-lock.py`/`merge-usr.py`/`elf-abi.py`/`ucode-abi.py`/`apk-index.py` | 仅在宿主执行解包/补丁/拆包/ELF 审计/APK 签名/索引/离线装根；**零读取交叉 `staging_dir/target-*` 或 `staging_dir/root-x86`** |
| **锁定源码缓存 (`dl/`)** | `linux-7.3.7.tar.xz`、`glibc-2.44-049ee6efc26ad8919ff497ef1906878d02c2ff80.tar.zst`、`gcc-15.3.0.tar.xz`、`gmp-6.3.0.tar.gz`、`mpfr-4.2.2.tar.gz`、`mpc-1.3.1.tar.gz`、`binutils-2.46.0.tar.xz`、`zlib-2.3.3.tar.zst`、`zstd-1.6.0.tar.gz`、`pkgconf-1.8.0.tar.xz`、`make-4.4.1.tar.gz` | 全部已在 `dl/` 就绪并经哈希校验，编译全程 `--unshare-net` 断网 |
| **`seed-root-m1` 只读 `lowerdir`** | M2.1 Stage 1 引导编译器与构建依赖（M1 `gcc`/`binutils`/`libc`/`zlib-dev`/`libzstd-dev`/`make`）；M2.1–M2.2 构建期纯脚手架命令（`bash`、GNU `coreutils`/`sed`/`grep`/`gawk`/`diffutils`/`findutils`/`m4`/`tar`/`gzip`/`bison`/`perl`/`python3-base`/`python3-light`） | 经 `native-seed.py --verify` 审计通过后只读挂载；全程零写入 |
| **M2 内部打包隔离** | `build_dir/native-m2/stages/$(NATIVE_STAGE)/{build_dir,staging_root,pkginfo,packages,tmp}` | `elf-abi.py` 仅扫描当前 `NATIVE_STAGE` 的 `staging_root`；仅 M2.1 首次打包 GCC 时 `--bootstrap-root` 指向 `seed-root-m1`，M2.2 全部 26 个基础工具链包均以 `bootstrap-root=None` 严格隔离打包（严禁指向交叉 `TOOLCHAIN_DIR`） |

---

## 6. 抛弃 M1 与 `m2-toolchain-root` 内核只读挂载设计

### 6.1 组装、冻结并独立只读挂载 `m2-toolchain-root`（零 M1 文件）
1. **空目录离线装根**：汇总 `stages/m2-final/packages` 中全部 32 个正式签名 APK（M2.1 的 6 个 `stage3` GCC 家族 APK + M2.2 的 26 个正式基础工具链 APK）到 `build_dir/native-m2/repo` 生成自签 `packages.adb`；在全新空 staging 目录创建 merged-`/usr` 骨架（`/bin->usr/bin`、`/sbin->usr/sbin`、`/lib->usr/lib`、`/lib64->usr/lib`、`/usr/lib64->lib`、`/etc/apk/keys`、`/dev`、`/proc`、`/tmp`、`/work`），仅放入本批 `public-key.pem`。
2. **宿主验签安装与审计**：宿主 `apk verify` 验签索引及全部 M2 APK → `unshare --user --map-root-user --net` 下执行 `apk --root <staging> --initdb --arch x86_64 --keys-dir ... --no-network --no-cache --no-logfile --repositories-file /dev/null --repository file://<m2-repo>/packages.adb add --no-scripts <第 2.1 节标记“装入=是”的包>` → 应用 `binutils-strings` alternatives → 执行 `apk audit` / `apk audit --full` → 校验无 `/usr/bin/apk`、无 `/etc/apk/repositories*`、无私钥、`/etc/apk` 仅有 `arch`/`keys`/`world` → 写入 `m2-manifest.json`（含 `stage: "m2"`、`generation_id`、`compare_evidence`、`apks` SHA-256、`root_tree_sha256`）→ 原子切换至 `build_dir/native-m2/m2-toolchain-root` 并调用 `freeze_tree_readonly()` 冻结。
3. **零-M1 只读挂载运行器扩展（[scripts/native-run.py](../../../scripts/native-run.py)）**：
   - 支持已审计的 `--stage m1|m2`（自动识别 `seed-manifest.json` / `m2-manifest.json`，**继续严格拒绝任意未审计 `--root` 与 `NATIVE_ROOT`**），挂载前强制执行 `verify_m2_root(..., check_apk_verify=True)`；
   - **纯零-M1 只读挂载**：`bwrap --unshare-user --unshare-net --ro-bind m2-toolchain-root / --dev /dev --proc /proc --tmpfs /tmp --bind <work> /work --chdir /work --clearenv ... -- /usr/bin/gcc ...`（直接 `execve` ELF 编译器/探针二进制，不依赖 `/bin/sh`）；
   - **方案 A 增量叠层模式**：宿主 `apk` 经 `--apk-overlay-install` 将 `zlib-dev`/`libzstd-dev` 写入临时 `<pkg-upper>`（`m2-toolchain-root` 零写入），编译期以 `--overlay-src m2-toolchain-root --overlay-src <pkg-upper> --ro-overlay /` 只读挂载。

### 6.2 M2 → M3 交接与彻底删除 `seed-root-m1` 的正确边界
- **M2 结束时**：`m2-toolchain-root` 本身已 100% 脱离 M1（0 个 M1 包、0 个 M1 文件），但因 `m2-toolchain-root` 按计划不含 `/bin/sh` 和 GNU 文本工具，M3 Wave 1a/1b 执行 `./configure` 前仍需临时借用 M1 的纯 Shell/文本命令。
- **严禁叠加**：M3 **禁止**直接执行 `--overlay-src seed-root-m1 --overlay-src m2-toolchain-root --ro-overlay /`（会导致 M1 交叉 `crt*.o`/`libc.so*`/`zlib.h`/`zstd.h` 透传复活且 `/usr/lib/apk/db` 分裂）。
- **M3 Wave 1 干净交接与彻底抛弃路径**：
  1. M3 Wave 1 启动时，用宿主 `apk --initdb` 从空目录拼装一次性只读过渡根 `m3-wave1-bootstrap-root`：全部工具链/libc/UAPI 取自 **`m2-toolchain-repo`**，仅从 M1 仓按白名单装入纯 Shell/文本/归档工具（`bash`/`coreutils-*`/`sed`/`grep`/`gawk`/`diffutils`/`findutils-*`/`m4`/`tar`/`gzip` 及其非工具链运行库，**严格黑名单排除 M1 的 `gcc`/`binutils`/`libc*`/`libgcc1`/`libstdcpp6`/`zlib*`/`libzstd*`/`make`**）；
  2. M3 Wave 1a/1b 原生编出新版 GNU 工具后，立即用 `m2-toolchain-repo` + Wave 1 原生仓组装纯净过渡根进入 Wave 2，**此时即可彻底删除 `m3-wave1-bootstrap-root` 与 `seed-root-m1`**，最终冻结的 `seed-root-m3` 100% 零 M1 残留。

---

## 7. 三批次分批实施方案（M2-A → M2-B → M2-C）

为控制单次 Agent 上下文复杂度、前置暴露 OpenWrt 适配层与配方风险，并避免在 50 分钟冷自举后才发现配置小错，M2 拆分为 **3 个可独立验证与审查的批次**，全部完成后统一按第 8 节 B1–B9 放行进入 M3。

### 批次 M2-A：薄适配层 + 4 个轻量原生真消费者（预计构建 ~2–3 分钟）

**交付代码与配方：**
1. 新增 `include/native-package.mk`（仅在 `NATIVE_BUILD=1` 激活）：
   - 按 `NATIVE_STAGE` 重定向 `BUILD_DIR`、`STAGING_DIR_ROOT`、`PKG_INFO_DIR`、`PACKAGE_DIR`、`TMP_DIR`、`STAGING_DIR` 到 `build_dir/native-m2/stages/$(NATIVE_STAGE)/...`；
   - 屏蔽交叉 `Build/Exports`（`STAGING_DIR`/`PKG_CONFIG_PATH`/`CONFIG_SITE`/`ACLOCAL_INCLUDE`）与全局 `Build/InstallDev`；
   - 将 `Build/Configure`/`Compile`/`Install` 经 `scripts/native-pkg.py` 切入 `bwrap` 内核只读沙箱（只读根 `/` + 可写 `/work`）；
   - 保留 OpenWrt 下载校验、`Prepare`/`Quilt`、`Package/*/install`、`merge-usr.py`、`elf-abi.py`、`ucode-abi.py`、`apk mkpkg` 与宿主签名；通过显式 `NATIVE_SELECT_PACKAGES` 机制驱动选中子包打包而不污染 `.config`；
   - 严格绑定宿主打包工具（`build_dir/native-seed/topdir/staging_dir/host/bin/{apk,fakeroot,mkhash}`）与宿主只读 ELF 工具，严禁接触交叉 target staging。
2. 新增 `scripts/native-pkg.py`（Make 与 `native-run.py` 之间的薄执行器，负责把源码树与构建/安装目录映射到 `/work/{src,build,destdir}` 并执行 `native_flags.py` 环境净化）。
3. 扩展 [scripts/native_flags.py](../../../scripts/native_flags.py)（增加 `default`/`glibc`/`gcc-bootstrap`/`opt-o3` profile 与校验）与 [scripts/native-run.py](../../../scripts/native-run.py)（增加 `--stage m1|m2`、`--ro-bind-src` 等，保持 `NATIVE_ROOT`/`--root` 拒绝）。
4. 新增/补齐 4 个轻量原生配方并在 `--ro-bind seed-root-m1 /` 上实跑打包：
   - `package/devel/linux-uapi-headers/Makefile`
   - [package/libs/zlib/Makefile](../../../package/libs/zlib/Makefile)（`NATIVE_BUILD=1` 纯 C `./configure --zlib-compat` 段）
   - [feeds/packages/utils/zstd/Makefile](../../../feeds/packages/utils/zstd/Makefile)（`NATIVE_BUILD=1` 纯 C `make -C lib` 段，并修正 `libzstd-dev` `DEPENDS:=+libzstd`）
   - [feeds/packages/devel/make/Makefile](../../../feeds/packages/devel/make/Makefile)（`NATIVE_BUILD=1` 段）

**M2-A Agent 自我验证操作清单（全部打勾并留存日志后再提交审查、进入 M2-B）：**
- [ ] **静态与基线回归**：`git diff --check` 通过；既有 `python3 scripts/tests/test-native-seed.py -v`、`python3 scripts/tests/test-native-run.py -v` 全通过；新增 M2-A 单测（`native_flags.py` 4 个 profile 与 `/home/`/`staging_dir`/`-specs=`/`-isysroot` 泄漏拒绝、`native-pkg.py` 映射校验）全通过；`linux-uapi-headers`/`zlib`/`zstd`/`make` 执行普通 `DUMP=1` 正常输出无语法错。
- [ ] **4 个真消费者冷构建与零交叉写入**：清空 `build_dir/native-m2/stages/m2-smoke` 后以 `NATIVE_BUILD=1 NATIVE_STAGE=m2-smoke` 依次构建 4 个配方；核对构建日志确认 Configure/Compile/Install 全经 `bwrap` 执行且无宿主 `/usr/bin/gcc` 或交叉 `staging_dir/toolchain-*` 编译调用；比对构建前后 `staging_dir/target-x86_64_glibc` 与 `staging_dir/root-x86` 文件清单/时间戳确认**零写入**。
- [ ] **产物验签与 ABI/头文件/`.pc` 对照**：宿主 `apk verify` 校验全部 6 个产出 APK；解包 `linux-uapi-headers` 确认 `usr/include/linux/version.h` 匹配冻结 `kernel-7.3`（当前 `7.3.7`）且 **0 个** `.install`/`..install.cmd`；解包 `zlib*`/`libzstd*` 核对 `SONAME`（`libz.so.1`/`libzstd.so.1`）、头文件列表、`libz.a`、`.pc` 中 **0 处** `/home/`/`/work`/`staging_dir` 路径且 `libzstd-dev` 元数据 `depends` 含 `libzstd`；`readelf -d` 核对 `libz.so.1`/`libzstd.so.1`/`make` 命中硬化标志且无非法 `RPATH`/`RUNPATH`。
- [ ] **必败负例、消费闭环与底座不变量**：
  - 构造 ELF 跨 staging 隔离负例：移走 `m2-smoke/staging_root` 中的 `libc.so.6`（保持交叉 `staging_dir/root-x86` 不动），重跑 `make` 打包阶段，断言 `elf-abi.py` **非零退出并报错缺失 `libc.so.6`**；
  - 用 `--apk-overlay-install` 将本批 `zlib-dev`/`libzstd-dev` 装入临时层，在 `--ro-overlay /` 下编译运行压缩/解压探针退出码 `0`；
  - 运行 `python3 scripts/native-seed.py --output-dir build_dir/native-seed --verify`，确认 `seed-root-m1` 的 `root_tree_sha256` 零变化。

---

### 批次 M2-B：重型工具链配方 + 精简拓扑前置验证（预计构建 ~8–10 分钟）

**交付代码与配方：**
1. 新建 `package/libs/glibc/Makefile`（所有 `BuildPackage` 严格置于 `ifeq ($(NATIVE_BUILD),1)` 内）：
   - 复用 `toolchain/glibc/common.mk` 源码、哈希、补丁与 `glibc-files/etc/nsswitch.conf`；
   - 按第 2.1 节与第 4.2 节拆出全部 12 个子包：`libc`、`libc-dev`、`libc-static`、`libpthread`、`librt`、`libthread-db`、`glibc-gconv`、`ldd`、`ldconfig`、`glibc-getent`、`glibc-locale-utf8`、`glibc-extra-libs`。
2. 修改 [package/devel/binutils/Makefile](../../../package/devel/binutils/Makefile)（`NATIVE_BUILD=1` 段）：按第 4.3 节开启 `--enable-plugins --enable-lto --with-zstd --enable-relro --enable-default-hash-style=gnu --disable-rpath`，`libbfd` 增补 `+libzstd`。
3. 修改 [feeds/packages/devel/pkgconf/Makefile](../../../feeds/packages/devel/pkgconf/Makefile)（`NATIVE_BUILD=1` 段）：按第 4.4 节走纯 C out-of-tree `./configure` 产出 `libpkgconf` 与 `pkgconf`（含 `/usr/bin/pkg-config -> pkgconf`），升至 `1.8.0-r7`。
4. 修改 [feeds/packages/devel/gcc/Makefile](../../../feeds/packages/devel/gcc/Makefile)（`NATIVE_BUILD=1` 段）：
   - 同步 `990-libstdc++-ostream-disable-exceptions-inline.patch`、`850-use_shared_libgcc.patch`（`REAL_LIBGCC_SPEC`）与 `MULTILIB_OSDIRNAMES`/`DEV-PHASE`/`DATESTAMP` 处理；
   - 升级内嵌 `gmp-6.3.0`（含 C23 `configure` 修复）+ `mpfr-4.2.2` + `mpc-1.3.1`；
   - 按第 2.1 节与第 4.1 节拆出 `gcc` + `libgcc1`/`libstdcpp6`/`libatomic1`/`libquadmath1`/`libgomp1`（运行库子包仅在 `NATIVE_BUILD=1` 激活），补齐 `gcc-{ar,nm,ranlib}`、`gcov-*`、`lto-dump`、`/usr/lib/bfd-plugins/liblto_plugin.so`，彻底移除 `TOOLCHAIN_ROOT_DIR` 拷贝与 `gcc_env.sh`。
5. 在 `feeds/packages` 独立提交上述改动（`gcc`、`zstd`、`pkgconf`、`make`），刷新 `patches/feeds/0056-packages-local-snapshot.patch` 与 `configs/feed-mirrors-snapshot.json`，通过 `scripts/audit-feed-mirrors.py`。
6. 编写 `scripts/native-m2.py` 的新拓扑（`m2-m1-crt-layer` → `m2-stage3-gcc-layer` → `m2-final-libc-layer` → `m2-final-libs-layer`），以 `--disable-bootstrap` 快速验证全套配方编译、原子所有权切换、whiteout 与运行期冒烟。

**M2-B Agent 自我验证操作清单（全部打勾并提交审查后再开跑 M2-C 完整三阶段自举）：**
- [ ] **镜像同步与 `DUMP=1` 零污染回归**：主仓与 `feeds/packages` 均通过 `git diff --check`；`python3 scripts/audit-feed-mirrors.py` 退出码 `0`；`make -s -C package/libs/glibc DUMP=1` **必须输出为空**；`make -s -C feeds/packages/devel/gcc DUMP=1 | grep '^Package:'` **必须只输出 `Package: gcc`**；确认产出包名为 **`libquadmath1`**（非 `libquadmath0`），`gcc` 含 `gcc-{ar,nm,ranlib}` 与 `/usr/lib/bfd-plugins/liblto_plugin.so` 且无 `gcc_env.sh`。
- [ ] **原子所有权切换与 Whiteout 实测**：在 `m2-final-libc-layer` 原子装入后宿主 `apk audit --system` 为 `0` 且安装日志 **0 文件所有权冲突**；在 `--overlay-src seed-root-m1 --overlay-src m2-final-libc-layer --ro-overlay /` 内断言：
  - 旧 M1 拷贝的 `/usr/lib/gcc/x86_64-openwrt-linux-gnu/15.3.0/{crt1.o,crti.o,crtn.o,libc.so,libc.so.6,libgcc_s.so.1,libstdc++.so.6,libm.so.6,libasan.so}` 全部 **`test ! -e`**（已被 whiteout 屏蔽）；
  - `/usr/lib/{crt1.o,crti.o,crtn.o,libc.so,libc_nonshared.a,libm.so,libmvec.so.1,libpthread.a,libdl.a,librt.a,libutil.a,libanl.a}` 与 `/usr/include/{stdio.h,linux/version.h,c++/15.3.0/string}` 全部可读；
  - `gcc -v` 显示 `Supported LTO compression algorithms: zlib zstd` 且 `Configured with:` 中无 `/home/` 宿主机路径。
- [ ] **基础工具链静态检查与运行期冒烟**：`ld.bfd`/`as`/`ar`/`objdump`/`libbfd`/`libctf`/`libopcodes` 的 `RPATH`/`RUNPATH` 为 **0 条**；`strings libc.so.6` 含 `/usr/lib/gconv`、`/usr/share/locale`、`/usr/lib/locale`，所有可执行文件 `PT_INTERP` 为 `/lib64/ld-linux-x86-64.so.2`；跑通 C++11 默认 ABI=1/显式 ABI=0、`std::ostringstream` 共享库（990 补丁）、`-latomic`/`-lquadmath`/`-fopenmp`/`-pthread/-ldl/-lrt/-lutil/-lanl/-lm`、`iconv_open("UTF-8", "GB18030")`、`-flto` + `ar` 插件 + `gcc-ranlib` slim LTO、`as --compress-debug-sections=zstd`；重跑 `native-seed.py --verify` 确认 `seed-root-m1` 零变化。

---

### 批次 M2-C：单次 3 阶段 GCC 自举 + 直接构建正式基础工具链 + 冻结 `m2-toolchain-root` + B1–B9 验收（预计冷构建 ~18–20 分钟）

**交付代码与产物：**
1. 完善 `scripts/native-m2.py`（M2.1 单次严格三阶段 GCC 自举 → M2.2 直接用 Stage 3 GCC 构建全部 26 个正式基础工具链包 → 空目录离线组装冻结 `m2-toolchain-root`、单 staging 预校验 + 原子发布回滚、`m2-manifest.json` 生成、`--verify` 纯只读审计、`--dry-run` 严格零写入、`NATIVE_REBUILD=1` 精确等值门禁、幂等跳过、接入 `checkout-lock.py`）。
2. 在 [include/toplevel.mk](../../../include/toplevel.mk) 新增 `native-m2` 目标（走 `$(CHECKOUT_LOCK)`，并在 `distclean` 中对 `build_dir/native-m2` 解锁只读权限）。
3. 新增 `scripts/native-m2-audit.py`（全仓 ELF `.comment`/RPATH/`PT_INTERP`/SONAME/硬化扫描 + 独立 `stage2 == stage3` 二次复验 + 零-M1 沙箱探针执行器）与宿主单测 `scripts/tests/test-native-m2.py`。
4. **从完全干净的冻结源码树与空的 `build_dir/native-m2` 执行冷构建**：`make native-m2 NATIVE_JOBS=16`。
5. 归档全部原始证据至 `/srv/openwrt-validation/native-userspace-m2-YYYYMMDD/`，在 [docs/native-userspace-build-validation.md](native-userspace-build-validation.md) 追加 M2 批次验收记录，完成对抗审查后停下等待放行进入 M3。

**M2-C Agent 自我验证操作清单（对应第 8 节 B1–B9，全部拿真实退出码与日志后方可交付对抗审查）：**
- [ ] **冷构建前冻结与干跑/门禁负例**：主仓与 `feeds/packages` 工作树干净、`audit-feed-mirrors.py` 与 `git diff --check` 通过；清空 `build_dir/native-m2` 后执行 `make -n native-m2` 断言目录仍不存在（零写入）；验证 `NATIVE_REBUILD=0|2|true|yes` 与 `NATIVE_ROOT`/`--root` 均被拒绝（非零退出）。
- [ ] **空输出冷构建、幂等跳过与并发锁**：执行 `make native-m2 NATIVE_JOBS=16`（退出码 `0`）；随即无参再跑 `make native-m2` 确认幂等跳过且摘要不变；验证持锁状态下并发 `--nonblocking` 调用返回非零互斥失败。
- [ ] **B2 严格三阶段自举与独立 Compare 复验**：核对 M2.1 的 `config.log`（三元组全等、`--enable-bootstrap`、`BUILD_CONFIG=''`）、`stage_current == stage_final == stage3`、`compare` 存在、`.bad_compare`/`stage2-lean` 不存在、日志含 `Comparing stages 2 and 3` 与 `Comparison successful.`；运行 `native-m2-audit.py --check-compare` 确认 `stage2-stage3-compare.json` 满足 `compared_objects >= 500`、`differing_objects == 0`、`missing_stage2 == 0`、`missing_stage3 == 0` 且 21 项入包编译器/插件/运行库均源自 `stage3`。
- [ ] **B3–B5 全仓静态与装根审计**：运行 `native-m2.py --verify` 与 `native-m2-audit.py --check-repo --check-root`，确认 `apk verify`/`apk audit --system`/`apk audit --full` 全为 `0` 且无越权输出；全部 26 个非 GCC 基础工具链包的 `.comment` 100% 归属 Stage 3 `OpenWrt GCC 15.3.0 native-m2`（`0` 处 M1、`0` 处宿主机 GCC），6 个最终 GCC 家族 APK 实证含 `native-m2` 且 `0` 处宿主机 GCC（允许 M1 `crt*.o`/post-compare `fixincl` 历史标记，不为此触发重编）；`0` 条非法/空 `RPATH`/`RUNPATH`、`PT_INTERP` 全为 `/lib64/ld-linux-x86-64.so.2`；全部版本号避开 `configs/apk-elf-rebuilds.mk` 保留位且与 M1 零冲突；根内 0 个 M1 包、0 个 `/usr/bin/apk`、0 个私钥、`/etc/apk` 仅有 `arch`/`keys`/`world`。
- [ ] **B6–B8 零-M1 独立只读挂载探针（命令行严禁出现 `seed-root-m1`！）**：通过 `native-run.py --stage m2` 直接 `--ro-bind m2-toolchain-root /` 执行全部 B6/B7 探针（含旧 `r15` 失败基线对照、默认 ABI=1/显式 ABI=0、990 补丁、`std::locale`/`std::thread`/`-latomic`/`-lquadmath`/`-fopenmp`/`-pthread/-ldl/-lrt/-lutil/-lanl/-lm`/`iconv(GB18030→UTF-8)`、UAPI `7.3.7`、硬化、`zlib`/`zstd` LTO、`ar` 插件、`gcc-ranlib` slim LTO、`as --compress-debug-sections=zstd`）；执行方案 A 负例（纯 `--ro-bind m2-toolchain-root /` 下 `#include <zlib.h>`/`<zstd.h>` **必失败**）与正例（叠装 `zlib-dev`/`libzstd-dev` 编译运行成功 + 写 `/` 返回 `EROFS (errno=30)` + 断网无私钥）；复核 `seed-root-m1` 与 `m2-toolchain-root` 的 `root_tree_sha256` 均**零字节变化**。
- [ ] **B9 全套单测与证据归档完整性**：`test-native-m2.py`、`test-native-seed.py`、`test-native-run.py`、`test-custom-package-updates.py`、`audit-feed-mirrors.py`、`git diff --check` 全通过；确认 `/srv/openwrt-validation/native-userspace-m2-YYYYMMDD/` 覆盖 B1–B9 每项原始日志与退出码，且 [native-userspace-build-validation.md](native-userspace-build-validation.md) 已分栏填写（源码/包审计、沙箱探针，VM/真机标注本阶段不适用）。

---

## 8. 测试用例与可量化验收标准

### 8.1 必测用例清单

1. **宿主单测与门禁负例（`scripts/tests/test-native-m2.py`）**
   - `NATIVE_REBUILD` 非精确 `1`（`0`/`2`/`true`/`yes`）拒绝（非零退出）；`make -n native-m2` / `--dry-run` 严格零写入；重复执行 `make native-m2` 幂等跳过；并发 `checkout-lock.py` 互斥拦截；`NATIVE_ROOT` 与未审计 `--root` 在 M2 模式下仍被拒绝。
   - 篡改 `m2-toolchain-root` 文件、伪造未签名 APK、混入 M1 包或缺失 `compare_evidence` 时，`verify_m2_root()` 必须失败。
   - `native_flags.py` 各 profile（`default`/`glibc`/`gcc-bootstrap`/`opt-o3`）正确性与宿主/交叉路径泄漏拦截。
   - `elf-abi.py` 跨 staging 隔离负例（依赖仅存于交叉 `staging_dir/root-x86` 时原生打包必失败）。
2. **GCC 三阶段自举与 Compare 专项校验**
   - 检查 M2.1 的 `config.log`（三元组全等、`--enable-bootstrap`、`BUILD_CONFIG=""`）、`stage_current == stage_final == stage3`、`compare` 存在、`.bad_compare` 与 `stage2-lean` 不存在、日志含 `Comparing stages 2 and 3` 与 `Comparison successful.`。
   - 独立遍历所有 `stage3-*/*.o`（断言总数 `>= 500`），与对应 `stage2-*/*.o` 逐一执行 `cmp --ignore-initial=16` 并做双向缺失校验，断言 **0 差异**并输出 `stage2-stage3-compare.json`。
3. **全仓静态 ELF 与 APK 身份审计（`scripts/native-m2-audit.py`）**
   - 仅信任本批 `public-key.pem` 对 `m2-toolchain-repo/packages.adb` 与全部 M2 APK 执行 `apk verify`。
   - 解包扫描全部 M2 APK 内的每一个 ELF、`.o`、`.a`（含 `crt*.o`、`libc_nonshared.a`、`libc.so.6`、`ld-linux-x86-64.so.2`、`libmvec.so.1`、`gconv/*.so`、`gcc`/`cc1`/`cc1plus`/`lto1`/`liblto_plugin.so`、`libgcc_s.so.1`/`libstdc++.so.6`/`libatomic.so.1`/`libquadmath.so.0`/`libgomp.so.1`、`ld.bfd`/`as`/`ar`/`objdump`/`libbfd`/`libctf`/`libopcodes`/`libsframe`、`libz.so.1`、`libzstd.so.1`、`make`）：
     - 全仓 `0` 个宿主机 GCC 残留；全部 26 个基础工具链包 `.comment` 100% 归属 `OpenWrt GCC 15.3.0 native-m2`（`0` 个 `toolchain-*`）；6 个 Stage 3 GCC 家族 APK 实证含 `native-m2`（允许历史链接 M1 `crt*.o`/post-compare `fixincl` 标记，不为此触发重编）；
     - `DT_RPATH`/`DT_RUNPATH` 为 `0` 项宿主机/交叉/空路径；
     - 可执行文件 `PT_INTERP` 全部为 `/lib64/ld-linux-x86-64.so.2`；`libc.so.6` 内嵌 `gconv` 为 `/usr/lib/gconv`、`localedir` 为 `/usr/share/locale`。
4. **零-M1 独立只读挂载运行期探针（直接 `--ro-bind m2-toolchain-root /`，不挂载 `seed-root-m1`）**
   - **C++11 ABI 与补丁回归**：对照旧 `gcc-15.3.0-r15` 失败基线，验证默认 `_GLIBCXX_USE_CXX11_ABI=1` 链接交叉与原生 `libsample.so` 均输出 `cross-library OK`，显式 `-D_GLIBCXX_USE_CXX11_ABI=0` 通过；`libstdc++.so.6` 导出符号以 GCC 15.3.0 官方 `libstdc++-v3/config/abi/post/x86_64-linux-gnu/baseline_symbols.txt` 为兼容基线（零缺失；标准 `-O2` 编译不保留 M1 `--enable-target-optspace`/`-Os` 下未内联泄漏的非基线弱符号）；共享库使用 `std::ostringstream` 验证 `990` 补丁无 `_Disable_exceptions` 未定义符号；验证 `std::locale`、`std::thread`、`-latomic`（`std::atomic<__int128>`）、`-lquadmath`（`__float128`）、`-fopenmp`（OpenMP 并行循环）。
   - **UAPI、硬化、LTO 与工具链能力**：`uapi.c` 输出精确匹配冻结 `kernel-7.3`（当前 `7.3.7`）；`gcc -dumpmachine` 为 `x86_64-openwrt-linux-gnu`；`gcc -v` 显示 `Supported LTO compression algorithms: zlib zstd`（实证链接系统 `libz.so.1` 与 `libzstd.so.1`）且无 `/home/` 路径；输出 ELF 命中通用 `x86-64`、`DYN`（PIE）、`__stack_chk_fail`（SSP）、`GNU_RELRO`、`BIND_NOW`、`DT_RELR`、`NT_GNU_BUILD_ID`；默认 `zstd` 分区 LTO（WPA/LTRANS）、`ar` 自动加载 `/usr/lib/bfd-plugins/liblto_plugin.so`、`gcc-ranlib` slim LTO 静态库索引均运行输出 `LTO=42`（注：上游 GCC 在 `--with-zstd` 下默认仅产出 zstd LTO，WPA `copy_function_or_variable()` 不支持对 zlib LTO 输入跨算法转码，读取 zlib LTO 对象仅在单分区 `-flto-partition=none` 下受支持，不引入非上游补丁）；`-pthread`/`-lpthread`/`-ldl`/`-lrt`/`-lutil`/`-lanl`/`-lm` 全通过；`iconv_open("UTF-8", "GB18030")` 成功；`as --compress-debug-sections=zstd` + `ld.bfd` 链接通过。
   - **方案 A 洁净度与只读/叠层零写入**：在 `--ro-bind m2-toolchain-root /` 内直接 `#include <zlib.h>`/`#include <zstd.h>` **必须编译失败**；经 `--apk-overlay-install` 从 `m2-toolchain-repo` 向临时 `<pkg-upper>` 装入 `zlib-dev`/`libzstd-dev` 后，在 `--overlay-src m2-toolchain-root --overlay-src <pkg-upper> --ro-overlay /` 下编译运行 zlib/zstd 压缩解压探针成功；写 `/`、`/usr`、`/etc` 返回内核 `EROFS (errno=30)`，断网无外部路由，无私钥；整个过程前后 `seed-root-m1` 与 `m2-toolchain-root` 的 `root_tree_sha256` 均**零字节变化**。

### 8.2 可量化验收标准矩阵（B1–B9）

全部条目必须在**同一冻结输入与空 `build_dir/native-m2` 冷构建产物**上实测通过；任一项失败、跳过或缺原始证据均保持待验收：

| 编号 | 验收维度 | 量化通过条件 |
| --- | --- | --- |
| **B1** | **冻结输入与 `seed-root-m1` 不变性** | `seed-root-m1` 在 M2 全程零写入，前后 `root_tree_sha256` 完全一致；主仓/`feeds/packages` 提交、`audit-feed-mirrors.py` 与冻结 `dl/` 源码哈希完整归档 |
| **B2** | **GCC 15.3.0 严格三阶段自举实证** | Out-of-tree 构建、三元组全等 `x86_64-openwrt-linux-gnu`、`enable_bootstrap=yes`、`stage_current == stage_final == stage3`、`compare` 退出码 `0` 且无 `.bad_compare`/`stage2-lean`；独立二次比对 `>= 500` 个 `.o` 文件 **0 差异**；入包编译器与运行库均源自 `stage3` |
| **B3** | **全仓 ELF 来源审计与路径净化** | 解包 `m2-toolchain-repo` 全部 32 个正式 APK，扫描全部 ELF/`.o`/`.a`：全仓 `0` 处宿主机 GCC 残留；26 个非 GCC 基础工具链包 `.comment` 100% 归属 Stage 3 `OpenWrt GCC 15.3.0 native-m2`（`0` 处 M1 `toolchain-*`）；6 个最终 GCC 家族 APK 实证含 `native-m2`（允许历史 M1 `crt*.o`/`fixincl` 标记，不为此触发重编）；`0` 处宿主机/交叉/空 `RPATH`/`RUNPATH`；`PT_INTERP` 全为 `/lib64/ld-linux-x86-64.so.2` |
| **B4** | **包身份、文件归属与方案 A 洁净度** | 全部 APK 避开 `configs/apk-elf-rebuilds.mk` 保留位且与 M1 零同版本冲突（含 `libquadmath1` 一致）；`gcc`/`libc-dev`/`linux-uapi-headers`/运行库同根安装 0 冲突；`m2-toolchain-root` 含 `0` 个 M1 包、`0` 个非 libc `-dev` 包（直接 `#include <zlib.h>`/`<zstd.h>` 必失败） |
| **B5** | **离线验签装根与宿主审计** | 仅信任本批 `public-key.pem` 运行 `apk verify`、`apk audit`、`apk audit --full`、`native-m2.py --verify` 退出码全为 `0`；根内无 `/usr/bin/apk`、无 `/etc/apk/repositories*`、无私钥，`/etc/apk` 仅含 `arch`/`keys`/`world`，merged-`/usr` 软链完整 |
| **B6** | **C++ ABI、关键运行库与补丁回归** | 默认 `_GLIBCXX_USE_CXX11_ABI=1` 链接交叉与原生 `libsample.so` 均输出 `cross-library OK`（保留旧 `r15` 失败基线对照）；显式 ABI `0` 通过；`libstdc++.so.6` 零缺失满足 GCC 15.3.0 官方 `x86_64-linux-gnu/baseline_symbols.txt`（不要求保留 M1 `-Os` 未内联泄漏的非基线弱符号）；`std::ostringstream` 共享库（990 补丁）、`std::locale`、`std::thread`、`-latomic`、`-lquadmath`、`-fopenmp`、`-pthread`/`-ldl`/`-lrt`/`-lm` 与 `iconv(GB18030→UTF-8)` 全通过 |
| **B7** | **UAPI、架构、硬化、LTO 与 Binutils zstd** | `uapi.c` 输出匹配冻结 `kernel-7.3`（当前 `7.3.7`）；通用 `x86-64`、PIE、SSP、RELRO、BIND_NOW、DT_RELR、Build-ID 全命中；`gcc -v` 报告 `zlib zstd` 且默认 `zstd` 分区 LTO、`ar` 自动加载 `liblto_plugin.so`、`gcc-ranlib` slim LTO 均输出 `LTO=42`（单分区 `-flto-partition=none` 兼容读取 zlib LTO，不要求对上游 GCC WPA 跨算法透传打自研补丁）；`as --compress-debug-sections=zstd` 通过 |
| **B8** | **零-M1 内核只读挂载与增量 OverlayFS** | 不挂载 `seed-root-m1`，直接 `--ro-bind m2-toolchain-root /` 与 `--overlay-src m2-toolchain-root --overlay-src <pkg-upper> --ro-overlay /`（叠装 `zlib-dev`/`libzstd-dev` 编译运行消费探针）全部通过；写 `/` 返回 `EROFS (errno=30)`，断网无外联，`m2-toolchain-root` 树摘要零变化 |
| **B9** | **门禁、隔离负例、单测与交叉回归** | `NATIVE_ROOT`/`--root` 拒绝、`NATIVE_REBUILD` 非 `1` 拒绝、`make -n native-m2` 零写入、幂等跳过、并发锁互斥、`elf-abi.py` 跨 staging 隔离负例、`test-native-m2.py`、`test-native-seed.py`、`test-native-run.py`、普通交叉 `make defconfig` 零冲突与 `git diff --check` 全部通过 |

---

## 9. 交付产物与放行门禁

M2 全部三批完成并经独立对抗审查通过后停下，放行前不进入 M3 编码，需交付：

1. **代码与配方**：`include/native-package.mk`、`scripts/native-pkg.py`、`scripts/native-m2.py`、`scripts/native-m2-audit.py`、`scripts/tests/test-native-m2.py`、扩展后的 `scripts/native_flags.py` / `scripts/native-run.py` / `include/toplevel.mk`，新增 `package/devel/linux-uapi-headers`、`package/libs/glibc`，补齐 `binutils`/`zlib` 原生段，以及 `feeds/packages` 独立提交（`gcc`、`zstd`、`pkgconf`、`make`）与同步镜像补丁/清单。
2. **冻结正式产物**：`build_dir/native-m2/repo`（`m2-toolchain-repo` 签名仓及 `packages.adb`）、不可变只读 `build_dir/native-m2/m2-toolchain-root` 与 `m2-manifest.json`（含 `stage2-stage3-compare.json` 摘要与全部 APK SHA-256）。
3. **验证记录与外部证据**：[docs/native-userspace-build-validation.md](native-userspace-build-validation.md) 中的 M2 重做批次完整实测矩阵（源码/包审计、沙箱运行期探针分栏记录，VM/真机标注本阶段不适用）及外部原始证据目录 `/srv/openwrt-validation/native-userspace-m2-YYYYMMDD/`。
