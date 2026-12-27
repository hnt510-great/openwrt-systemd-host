# 在固件上编译 C/C++ 程序

在原生开发版路由或原生桌面配置中启用 `native-build-deps`，可获得
GCC/G++、binutils、glibc 头文件、GNU Make、pkgconf 和常用构建工具。
其中 `native-libs-dev` 是常用开发依赖集合。具体头文件、链接名和构建元数据由各库的
`-dev` APK 维护，并与对应运行库一起从同批签名仓安装。需要额外库时直接选择它的
开发包，例如 `libcurl-dev`、`libjson-c-dev`、`libpcap-dev` 或 `libnghttp2-dev`。

头文件位于 `/usr/include`，链接名位于 `/usr/lib`，pkg-config 元数据通常位于
`/usr/lib/pkgconfig` 或 `/usr/share/pkgconfig`。Qt 开发使用 `qt6base-dev`，
并按模块选择相应的 Qt 开发包。 [Qt 6 开发](qt6-development.md) ·
[在设备上构建 OpenWrt](openwrt-self-host.md)

编译外部内核模块时，amd64 使用 `linux-headers-amd64` 跟踪匹配的头文件。
旧 `-openwrt` 布局使用 `kernel-dev-headers`。先检查 `uname -r` 和
`/usr/lib/modules/$(uname -r)/build`，避免升级后尚未重启时误用另一代的头文件。
设备上的 `libc` 和 `gcc` 可随签名源更新，构建根的 M2 版本由构建清单独立约束。

在安装新镜像或通过签名 LAN APK feed 安装开发包后，直接编译并运行：

```sh
cat > hello.c <<'EOF'
#include <stdio.h>
#include <sqlite3.h>
#include <openssl/crypto.h>
int main(void)
{
    printf("SQLite: %s\nOpenSSL: %s\n",
           sqlite3_libversion(), OpenSSL_version(OPENSSL_VERSION));
    return 0;
}
EOF
gcc -Wall -Wextra hello.c -o hello $(pkg-config --cflags --libs sqlite3 openssl)
./hello
```

常用 pkg-config 模块有 `libcurl`、`json-c`、`libffi`、`libpcre2-8`、
`liblzma`、`libzstd`、`libxml-2.0` 和 `zlib`。静态链接需要单独满足有关库的
静态依赖。正式升级使用 [签名 LAN APK 源](lan-apk-feeds.md)，整机更换使用安装介质
或离线写盘。

## GCC 16 与多架构开发

使用提供 GCC 16 的同批签名仓。`gcc` 提供 C 和 C++，默认生成 x86_64 程序。
普通升级会保留旧仓里同名同版本的已安装包。使用正式发布且已处理
[同版差异](native-gcc16-validation.md#gcc16-03-delivery)的仓库，不要直接混用本地测试包。
`gcc-full` 另带 Fortran、Objective-C、Objective-C++、Ada、Go、D、Modula-2、COBOL、
Algol 68、事务内存、Sanitizer 运行库、NVPTX 和 AMDGCN 后端以及 `gcc-multilib`。
仅需双架构 C/C++ 时，安装 `gcc-multilib` 即可。它要求 `binutils >= 2.46.1-r2`，
使 i386 链接器能在 `/usr/lib32` 查找间接依赖。卸载到 GPU 还需兼容的硬件和驱动。

`gcc -dumpfullversion` 显示完整版本，`gcc -dumpversion` 显示用于私有目录的主版本。
用编译器查询路径。`g++ -m32` 自动选择 i686 的头文件和库，不需要手工指定 `-isystem`。
执行 32 位程序要求运行内核支持 `CONFIG_IA32_EMULATION=y`。

```sh
gcc -dumpfullversion
gcc -print-multi-lib
g++ -m32 -print-file-name=libstdc++.so
printf '%s\n' '#include <iostream>' 'int main() { std::cout << 42 << std::endl; }' > answer.cc
g++ -m64 answer.cc -o answer64
g++ -m32 answer.cc -o answer32
./answer64
./answer32
```

32 位 Ada 使用 `gnatmake -m32 --RTS="$(dirname "$(gcc -m32 -print-file-name=adalib)")" answer.adb`
选择配套运行库。COBOL 运行库仅支持 64 位。完整测试见
[来宾探针](../scripts/tests/test-native-gcc16-guest.sh)和[系统验收记录](native-gcc16-validation.md#gcc16-03-system)。

## 原生应用依赖与 Cockpit

运行库和构建工具由独立 APK 提供。编译 Cockpit 时，在
`native-build-deps` 基础上按需安装下列包及其依赖。

| APK | 用途 |
| --- | --- |
| `glib2-dev`、`glib2-utils` | GLib/GIO 头文件、原生代码生成工具与运行时 schema 工具 |
| `json-glib-dev`、`libgnutls-dev`、`libnettle-dev` | JSON-GLib、GnuTLS、Nettle/Hogweed 开发文件 |
| `libpam-dev`、`libcrypt-compat-dev`、`krb5-dev`、`libcomerr-dev` | PAM、libcrypt、Kerberos 开发文件 |
| `gettext-tools` | `msgfmt`、`msgmerge`、`xgettext` 及 XML 翻译数据 |
| `cockpit-runtime-deps` | 在 APK world 中保留源码安装的 Cockpit 所需运行库和 Python，Cockpit 本体单独安装 |

原生配方使用 `NATIVE_DEV_DEPENDS` 和 `NATIVE_TOOL_DEPENDS` 从签名仓装配
包级沙箱。GLib 工具、Kerberos 构建元数据和程序都来自同一架构的原生包。
构建两个依赖集合的命令如下。

```sh
make -j6 package/custom/native-build-deps/compile package/custom/cockpit-runtime-deps/compile V=s
./scripts/publish-changed-feeds.sh --explain-publish
```

最后一行只解释选包结果。完整预演需在独立可写目标上执行 `--dry-run`，
本机正式发布由 [Jenkins](lan-apk-feeds.md#jenkins) 执行。
配置未选中的 APK 可通过 `make rebuild-targets NATIVE_REBUILD_PACKAGES='包名'` 重建。
预检和正式发布使用统一签名仓，设备安装是独立操作。

本地 native APK 仓库会在库的 ABI 包名变更时保留仍有已索引消费包依赖的
旧运行库，包括当前配置未选中的消费包。后续更新该库的 APK 批次时，如果旧包名
和 SONAME 已无消费者，才会从索引中淘汰旧 ABI。恢复构建元数据时，
基础包名和开发链接使用较新的 ABI，旧运行库仍可通过其完整包名解析。

日常构建按条件和变体展开 `NATIVE_DEV_DEPENDS` 和 `NATIVE_TOOL_DEPENDS`。
直接开发依赖及上次 overlay 实际引入的传递开发包中，头文件、静态库等内容变化会使消费方的配置失效。声明的生成器
按实际提供工具的 APK 判断。进入相应步骤时才从签名仓准备环境。库的 ABI 版本
和 SONAME 仍由原有 Make 规则检查。直接消费的开发包应显式声明，以确定构建顺序。
参见[工具链与普通包复用](native-package-rebuild-plan.md)。
[M16 发布检查](lan-apk-feeds.md#native-publication)在主机本地逐包离线求解，并核验 ELF 和 ucode 合约。
设备升级另行授权，届时按[设备预检](apk-upgrade-preflight.md)检查该设备的实际事务。

设备从同一原生发行版的签名用户态仓安装这些包：

```sh
sudo apk update
sudo apk add --simulate native-build-deps
sudo apk add native-build-deps
sudo apk add --simulate cockpit-runtime-deps
sudo apk add cockpit-runtime-deps
sh /path/to/test-native-app-deps.sh
```

验证脚本为仓库的 `scripts/test-native-app-deps.sh`，会真正编译和运行
库调用、生成 D-Bus C 代码、编译 GLib resource，并执行 gettext XML 翻译。
`native-libs-dev` 是库开发文件集合，`native-build-deps` 额外安装常用工具；
Meson 和 Ninja 由 `native-build-deps` 选择，应用专属工具按项目要求补齐。

### 从远端手工安装迁移

先记录 `apk info`、`/usr/local` 安装清单及 Cockpit 的构建环境。
APK 不接管或删除已有 `/usr/local` 文件。安装开发 APK 后，重新配置源码
构建时使用系统路径，例如：

```sh
export PATH=/usr/bin:/usr/sbin:/bin:/sbin
unset PKG_CONFIG_PATH PKG_CONFIG_SYSROOT_DIR CPPFLAGS CFLAGS CXXFLAGS LDFLAGS
export PKG_CONFIG_LIBDIR=/usr/lib/pkgconfig:/usr/share/pkgconfig
pkg-config --modversion gio-unix-2.0 json-glib-1.0 gnutls krb5-gssapi pam libcrypt
pkg-config --variable=gdbus_codegen gio-2.0
krb5-config --prefix
```

预期工具位于 `/usr/bin`，Kerberos prefix 为 `/usr`，不再加入
`-Wl,-rpath,/usr/local/lib`。新构建应在新的构建目录重新 configure，
避免复用旧依赖探测缓存。验证新二进制的动态依赖及实际加载路径后，再按
原安装清单处理旧副本，尤其是 `/usr/local/lib/libkrb5*`；不要批量删除
`/usr/local` 或依靠 `--force-overwrite` 解决冲突。

Cockpit 本体目前仍是远端源码安装，本次依赖包不会重装或切换 Cockpit，
也不调整其 PAM、证书、监听地址或 systemd 单元。`po/LINGUAS` 属于源码
准备；Python 安装路径、`pam_systemd` 会话以及 vendored `systemd_ctypes`
缓存修复属于 Cockpit 安装/运行问题，不能用安装 C 库开发包代替处理。
继续保留已验证的远端修复；动态 socket 用户/组交给其 systemd 单元创建。
`cockpit-runtime-deps` 会作为 APK world 中的运行依赖入口，避免以后移除
构建工具时把源码安装的 Cockpit 所需库当作孤立依赖一起删除。它只管理
APK 安装的系统库；只有新构建实际使用这些系统库后，才完成从旧
`/usr/local` 库的迁移。

### 历史验证与脚本说明

仓库提供两套目标机验证脚本（可复制到设备后用 `sh` 执行）：

- `scripts/test-native-libs.sh`：在临时目录中验证所有列出的库及头文件、C/C++ 动态链接、线程、程序运行，以及 CMake/pkg-config 构建（当前 router-dev 和 desktop 配置使用原生 `cmake`，旧镜像曾用 `cmake-bin`）。
- `scripts/test-native-app-deps.sh`：验证 GLib/GIO、JSON-GLib、GnuTLS、Kerberos 等库调用、D-Bus C 代码生成、GLib resource 编译与 gettext XML 翻译。

初始镜像验证与 2026-10-18 物理设备 Cockpit 依赖迁移记录保留在外部证据目录
`/srv/openwrt-validation/native-app-deps-validation-20261018/` 与
`/srv/openwrt-validation/native-app-deps-deployment-20261018/`。

## 解析器和内核构建工具

当前桌面镜像配置还选择 `flex`、`bison`、`bc` 和 `pahole`。
其他配置可以合并 `configs/native-build-tools.config` 后运行
`make defconfig`。`bison` 包包含 `/usr/share/bison` 的 skeleton 和 m4
数据，并依赖 `m4`；运行时使用 `/usr/bin/m4`，因此设备上可以直接
生成 C/C++ 解析器，不会引用宿主 staging 路径。

`package/devel/pahole` 是目标包，与 `tools/dwarves` 的宿主构建分开。
它复用宿主包的 dwarves 1.31 源码和校验和，支持当前 glibc 固件，
动态使用目标 `libdw`、`libelf`、`libbpf` 和 zlib；私有 dwarves 库链接
到命令中。它依赖 `binutils`，默认使用 `/usr/bin/objcopy` 添加 BTF
段，保留上游 `LLVM_OBJCOPY` 环境变量覆盖。它可检查 DWARF 结构
布局并生成内核构建使用的 BTF。
上游构建选项见 [dwarves README](https://github.com/acmel/dwarves/tree/v1.31)。

当前 Bison 的数据目录和依赖声明见 `feeds/packages/devel/bison/Makefile`。
通过 [构建指南](local-build.md#feed-来源) 准备对应的 packages feed checkout 后，
可以单独构建这些工具。

```sh
make -j8 package/feeds/packages/flex/compile \
  package/feeds/packages/bison/compile package/feeds/packages/bc/compile \
  package/devel/pahole/compile V=s
```

在匹配的设备上运行 `sh scripts/test-native-build-tools.sh`，验证实际
lexer/parser 生成、编译和运行，bc 小数运算，以及 DWARF/BTF 往返。
该检查需要已有的 GCC 和 readelf，仅使用自动清理的临时目录。

2026-10-13 的镜像和物理设备检查结果见
[构建工具验证记录](native-build-tools-validation.md)。


## Building an upstream kernel on a development device

The following experiment uses a separate upstream Linux source tree on
the device. To build this distribution's signed kernel assets, follow
[the native kernel workflow](local-build.md#内核准备与空间回收).

`configs/native-build-tools.config` now includes GCC/binutils/make, the
`native-libs-dev` headers and linker metadata, Bash, Git with HTTPS and CA
certificates, Perl with File/Getopt modules, Python, awk, and compression tools.
The desktop profile already selects these dependencies. Kernel host tools use
libc, libelf/gelf, OpenSSL and zlib development files from the target packages;
the kernel's own internal headers come from the cloned kernel source.

The [upstream build requirements](https://docs.kernel.org/process/changes.html)
describe configuration-dependent tools such as Rust, LLVM, and pahole.

The historical GCC cross-build repair restored the upstream `limitx.h + glimits.h + limity.h`
wrapper during packaging. Cross-building native GCC can otherwise leave only
its integer limits in `<limits.h>`, hiding glibc/POSIX `PATH_MAX`, `NAME_MAX`,
and `MB_LEN_MAX`. This causes Kconfig compilation to fail before defconfig.
The historical patch is in the Git history of `patches/feeds/`.
The current native GCC comes from the signed M2 toolchain.

Use a writable build disk with at least 20 GiB free, rather than `/tmp` or the
firmware's small overlay. For a 12-vCPU VM with 10 GiB RAM:

```sh
cd /srv/kernel-build
git clone --depth=1 https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git linux
cd linux
git rev-parse HEAD
make -j12 ARCH=x86_64 x86_64_defconfig
make -j12 ARCH=x86_64
```

The build produces `arch/x86/boot/bzImage`, `vmlinux`, `System.map`, and kernel
modules. Building these artifacts does not install the new kernel or replace
the running OpenWrt kernel. An unmodified x86_64 defconfig disables Rust and
BTF; the existing pahole smoke check separately exercises BTF generation.
See [native kernel build validation](archive/native/native-kernel-build-validation.md) for
the tested commit, actual missing dependencies, and final-image acceptance.
