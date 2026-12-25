# Fedora GCC 16 原生工具链升级计划

**状态（2026-12-25）**　已核对 Fedora 源码包签名、摘要和补丁清单。尚未修改工具链、应用补丁或编译验证。
当前三份[原生配置](local-build.md#选择配置并构建)仍使用 GCC 15.3.0。下文列出拟采用的配置、分包和验收标准。

## 升级后的系统

直接用 Fedora 45 稳定更新仓的 GCC 16.2.1 源码和适用补丁替换 M2 的 GCC 15.3.0。
M2、原生构建根、内核构建和设备开发共用一套 GCC。保持 `/usr/bin/gcc`、`/usr/bin/g++` 和现有 APK 升级路径，
无需切换 PATH 或 alternatives。GCC 15 只留在历史记录和回退资产中。

| 项目 | 目标 |
| --- | --- |
| 平台与 ABI | `x86_64-openwrt-linux-gnu`，CPU 基线 `x86-64`，`-mtune=generic`，保留 glibc 2.44 和 binutils 2.46.1 |
| 安装布局 | 前缀 `/usr`，64 位库放在 `/usr/lib`，GCC 私有目录为 `/usr/lib/gcc/x86_64-openwrt-linux-gnu/16/` |
| 语言 | C、C++、Fortran、Objective-C、Objective-C++、Ada、Go、D、Modula-2、COBOL、Algol 68 |
| 保留能力 | POSIX 线程、LTO 及 zlib/zstd 压缩、插件、OpenMP、C++ 双 ABI、GNU IFUNC、GNU Unique Object、GNU Hash、Build ID |
| 新增或显式启用 | ISL/Graphite、CET、GNU2 TLS、libstdc++ 回溯和系统时区、十进制浮点、libitm、ASan、UBSan、TSan、LSan |
| 程序加固 | 保留默认 PIE、RELRO、BIND_NOW 和现有原生编译参数策略 |
| 分阶段交付 | LTO/PGO 自举、NVIDIA 与 AMD GPU 卸载、i686 Multilib |

完整配置下，`gcc -v` 的关键字段应包含以下信息。实际功能还要通过[验收测试](#验收与回退)。

```text
OFFLOAD_TARGET_NAMES=nvptx-none:amdgcn-amdhsa
OFFLOAD_TARGET_DEFAULT=1
Target: x86_64-openwrt-linux-gnu
Thread model: posix
Supported LTO compression algorithms: zlib zstd
```

保留 OpenWrt 的编译器标识和 `native-m2` 来源标记。版本为 `16.2.1`，源码日期为 `20261029`。
开启 `--with-gcc-major-version-only` 后，分别核对主版本目录、`-dumpfullversion` 和 APK 完整版本。

## 源码与补丁基线

使用 [Fedora 45 Stable Updates 签名源码包](https://dl.fedoraproject.org/pub/fedora/linux/updates/45/Everything/source/tree/Packages/g/gcc-16.2.1-3.fc45.src.rpm)。
本次用 `rpmkeys -Kv` 复核了签名、头部和载荷摘要。Koji 的同名副本缺少签名，不作为下载回退源。

| 核验项 | 固定值 |
| --- | --- |
| SRPM | `gcc-16.2.1-3.fc45.src.rpm` |
| 签名密钥指纹 | `4F50A6114CD5C6976A7F1179655A4B02F577861E` |
| SRPM SHA-256 | `2cd86e16d008273a91a9241fc2c38fa0352a2255e4754c84b275544e99f960c5` |
| `gcc.spec` SHA-256 | `72434812359ee6ab10ef4844b42b74b9cc096cf022efb5a7bfd1e88a76f47e39` |
| `gcc-16.2.1-20261029.tar.xz` SHA-256 | `0d9d5e19470b8ac95deb0d030d6ebe1ff925e40329a026ab46add57a22022f9f` |
| GCC 上游修订 | `9854b2abd1c53ec5909a0c6fc2a89d27110865e9` |
| 随包源码 | ISL 0.24、NVPTX Tools `212da2e781ed0f9423824e85eb04819958513f7a`、Newlib `d35cc82b5ec15bb8a5fe0fe11e183d1887992e99` |

1. **统一准备源码。** 在已验证的 SRPM 中提取源码、SPEC 和补丁。M1 单独构建 libstdc++ 和 M2 构建 GCC 时共用同一份来源清单及展开规则。保留现有 GMP、MPFR、MPC 的固定输入。下载、验签和解包在编译沙箱外完成，沙箱内离线构建。
2. **按 SPEC 复现补丁顺序。** 按 Fedora 45 x86_64 的 `%prep` 顺序处理实际存在的补丁。启用 ISL 的 5、6 和 50 号补丁，7 号仅随 libstdc++ 文档构建启用，排除 RHEL 专用的 100 号补丁。逐项记录兼容性改动和跳过原因。随后移植 OpenWrt 的 Stage 1 交接、库目录、路径重映射和仍有必要的本地修复。未预期的补丁冲突立即中止。
3. **固定并跟踪输入。** 将 SRPM 身份、子源码及补丁摘要、应用顺序、准备规则、引导工具、配置参数和分包选择纳入 [M2 输入指纹](native-build-m14-plan.md)。更新检查仅查询 Fedora 稳定仓和稳定更新仓，输出差异供审阅。禁止构建时自动追踪最新版或切换至 Rawhide、updates-testing。
4. **分别维护修订。** 主仓 `main` 管理原生版本选择、seed、三份配置快照和自举审计。packages feed 的 `openwrt_native_build` 分支维护 `devel/gcc` 配方、补丁和分包。交接时记录两边的提交和 feed tree。保留本地 `.config`，先在副本上验证旧配置迁移。

## 自举与构建顺序

| 阶段 | 输入、动作和交付物 |
| --- | --- |
| M1 临时引导 | 准备 glibc、binutils、临时 libstdc++、数学库、ISL、Bison 和 Flex。为 Ada、D 准备隔离引导工具。 |
| M2.1 | 执行 Stage 1、CRT 交接、Stage 2 和 Stage 3。独立核对比较结果及安装产物来源，生成 GCC 和运行库签名 APK。 |
| M2.2 | 用 Stage 3 重建 Linux UAPI、glibc、zlib、zstd、pkgconf、binutils 和 Make。验签并组装只读 M2 根。 |
| M3 与日常原生包 | 建立完整原生构建根。待 libxml2、LLVM 和 LLD 可用后完成 COBOL 运行库和 GPU 后端。通过统一签名仓供应扩展包。 |
| 发行版 | 依据编译器实际载荷和依赖指纹重建受影响的用户态包，重新判定内核代次，再组装三种镜像。 |

### 自举审计与优化

- 首轮保留 `--enable-bootstrap --with-build-config=no` 和 `make bootstrap`。要求最终阶段为 `stage3`，逐项检查 Stage 2/3 对象、缺项、比较日志和安装产物摘要。保留所有现有强制检查，补充新增前端和运行库的来源验证。
- 将 GCC 完整版本和主目录版本分开处理。同步更新插件、C++ 头文件、LTO 插件链接、运行库链接、Stage 1 交接路径、审计和测试。用旧清单读取原有资产时按记录版本核验。
- 编译用户程序的 LTO 在首轮即保留。优化 GCC 自身时另建候选，先验证 `--with-build-config=bootstrap-lto --enable-link-serialization=1` 和 GCC 的 LTO 比较规则，再验证 Fedora 的 `make profiledbootstrap`。
- PGO 最终阶段为 `stagefeedback`。为该阶段单独验证插桩、训练、反馈数据和最终二进制来源，保留普通自举的 Stage 3 检查。以同一批源码、配置和并行度比较自举耗时、峰值内存、编译性能和功能回归。只有优化候选通过独立审计、功能测试且编译性能无回退时才切换。否则保留已通过验收的 GCC 16 普通自举版本。

### 打破引导依赖循环

- **Ada 和 D。** 遵循 [GCC 引导依赖](https://gcc.gnu.org/install/prerequisites.html)，锁定同版 Fedora 签名 GNAT、GDC、libgnat、libphobos 及其必要依赖。仅在 Stage 1 只读挂载，记录摘要和工具来源。交接后撤销挂载，检查后续阶段和正式 APK 不含 Fedora 引导二进制、宿主库或临时路径。
- **COBOL。** M2 构建前端，调整顶层目标，将依赖 libxml2 的 libgcobol 编译和安装延后。原生根就绪后用同批源码、正式 GCC 和签名 `libxml2-dev` 构建运行库。完整 `gcc-gcobol` 在统一仓能解析其全部依赖后才交付。M2 自身保持依赖闭合。
- **ISL 与时区。** 按 Fedora 补丁将私有 `libisl.so.23` 放到编译器可加载的位置。验证 Graphite 真正加载该库。为 `--with-libstdcxx-zoneinfo=/usr/share/zoneinfo` 补齐时区数据库和 `tzdata.zi`，按需安装数据。
- **GPU 卸载。** 主 GCC 配置 `--enable-offload-targets=nvptx-none,amdgcn-amdhsa --enable-offload-defaulted --without-cuda-driver`。使用同源 Newlib、NVPTX Tools 和支持 AMDGPU 的签名 LLVM/LLD 构建两套加速器编译器。分别打包设备运行库、`mkoffload` 和对应 libgomp 插件。按 [GCC 配置说明](https://gcc.gnu.org/install/configure.html)保留无插件时的 CPU 路径。
- **Multilib。** 在 64 位系统验收后，以已有的 `CONFIG_IA32_EMULATION=y` 为基础，先准备 i686 glibc、启动对象、头文件和加载器，再构建支持 `-m64`、`-m32` 的同一套 GCC。使用 `/usr/lib32` 和 `/lib/ld-linux.so.2`，保留现有 64 位布局。按 ELF 类别、机器类型和搜索目录隔离同名库，拒绝跨架构误解析。不开启 x32 ABI。

## APK 与镜像选择

现有 `gcc`、`libgcc1`、`libstdcpp6`、`libatomic1`、`libquadmath1`、`libgomp1` 延续原升级路径。
前端和扩展绑定同批 GCC，运行库按实际 SONAME 和现有 ABI 规则分包。开发链接、静态库、模块和头文件随对应开发组件交付。
不要让普通应用仅因依赖运行库而拉入编译器。

| 计划包名 | 内容 |
| --- | --- |
| `gcc` | C、C++、LTO、插件、Graphite |
| `gcc-gfortran`、`gcc-objc`、`gcc-objcxx` | Fortran、Objective-C、Objective-C++ |
| `gcc-gnat`、`gcc-gdc`、`gcc-go` | Ada、D、Go |
| `gcc-gm2`、`gcc-gcobol`、`gcc-algol68` | Modula-2、COBOL、Algol 68 |
| `gcc-sanitizers` | ASan、UBSan、TSan、LSan 开发支持 |
| `gcc-offload-nvptx`、`gcc-offload-amdgcn` | 两种 GPU 编译后端及其对应插件依赖 |
| `gcc-multilib` | i686 开发支持 |
| `gcc-full` | 完整开发组件集合，按阶段加入验收通过的功能 |

区分 M2 根必装包、M2 仅入仓包和后续原生包。同步维护 Stage 3 覆盖层、仓库清单、APK 生产者和批次审计。
每个文件及 APK 只由一个阶段交付。晚建组件通过 `NATIVE_DEV_DEPENDS` 和 `NATIVE_TOOL_DEPENDS` 声明签名依赖，
避免日常构建重复生成 M2 的 `gcc`。各配置共用 M2，镜像选择如下。

| 配置 | 默认安装 |
| --- | --- |
| router | 仅应用依赖的运行库 |
| router-dev | 核心 GCC 16、常用原生开发工具和 `gcc-sanitizers` |
| desktop | `gcc-full`，最终包含全部语言、GPU 后端及通过验收的 Multilib |

## 实施顺序

每阶段使用隔离候选，保留输入摘要、日志、主仓和 feed 修订、测试结果及未验证项。阶段编号仅用于本计划。

| 阶段 | 交付与完成条件 |
| --- | --- |
| GCC16.0 | 固定来源和补丁，记录旧系统基线，验证离线展开、补丁顺序和输入变化检测。 |
| GCC16.1 | 替换 M1/M2 的 GCC，迁移配置和版本目录，C/C++ 严格三阶段自举与签名根审计通过。 |
| GCC16.2 | 验证 Graphite、CET、GNU2 TLS、回溯、时区、十进制浮点、libitm 和 Sanitizers。 |
| GCC16.3 | 交付 Fortran、Objective-C、Objective-C++、Go、Modula-2、COBOL 和 Algol 68 及对应运行库。 |
| GCC16.4 | 完成 Ada 和 D 自举，撤销引导挂载后再次验证编译和链接。 |
| GCC16.5 | 分别验收 LTO 和 PGO 自举，记录性能对比与默认版本选择。 |
| GCC16.6 | 交付 NVPTX 和 AMDGCN 后端，验证设备代码生成、链接和 CPU 回退。 |
| GCC16.7 | 在纯 64 位配置下完成三种镜像的全系统回归。 |
| GCC16.8 | 实施 i686 Multilib，验证双架构链接、运行、APK 依赖解析和错误架构拒绝。 |
| GCC16.9 | 完成最终全量、增量、升级和回退演练，交付独立验收记录并更新开发指南。 |

## 验收与回退

1. **源码与主机测试。** 在主仓和 packages feed 分别执行 `git diff --check`。扩展 M2、原生包、M3、ELF 和内核指纹测试，覆盖签名错误、补丁漂移、旧配置迁移、缺失前端、错误库目录、比较失败及重复出包。按[测试索引](../scripts/tests/README.md)区分通过、失败与跳过。
2. **隔离构建。** 用同一组配置和输出参数先运行 `python3 scripts/native-release.py build-only --explain-m2` 与 `./scripts/build-and-publish.sh --explain-kernel`。按[本地构建指南](local-build.md)隔离 M2、构建根、工作区、仓库、内核和镜像。首次构建使用 `build-only`。对比[普通包重建范围](native-package-rebuild-plan.md)，后续连续两次无变化构建均须复用 M2，说明任何意外重编。
3. **编译与 ABI。** 核对 `-dumpmachine`、`-print-search-dirs`、`-print-multi-lib` 和各语言驱动。每种语言实际编译、链接并运行最小程序。验证 C++ 双 ABI、异常、线程、OpenMP、两种 LTO 压缩、插件、优化和 Sanitizer 报错。检查旧程序需要的 `GLIBCXX`、`CXXABI` 和 `GCC` 版本符号。核对全部签名 APK 的解释器、加固、库依赖及宿主路径泄漏。
4. **GPU 与系统。** 分别显式指定两个卸载目标并检查设备镜像，防止静默 CPU 回退造成误判。硬件实测要求强制卸载并确认计算在设备执行，无对应设备时标记未验证。三种配置分别验证启动、systemd、网络、内核模块和开发工具，桌面另验 GNOME、KDE、LLVM 与 Rust。分列主机、VM 和实机证据。
5. **升级与回退。** 保留 GCC 15.3.0 的已验证 M2、原生根、签名仓库及内核资产。在隔离环境演练 APK 升级和失败回退，按[已发布包身份规则](apk-rebuild-release.md)处理同版冲突。依据 [Kbuild 实际工具载荷](native-build-m15-plan.md)决定内核代次，禁止重标旧模块或头文件。候选校验失败保留原环境，成功后由协调器整批切换，禁止跨批混装。

正式发布、设备检查与部署分别授权。发布遵循[现有 Jenkins 流程](lan-apk-feeds.md#jenkins)，本计划不触发发布。
