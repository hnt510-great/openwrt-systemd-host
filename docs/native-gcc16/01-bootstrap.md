# 01　锁定源码并建立 C/C++ 自举基线

[总计划](../native-gcc16-plan.md) · [进度与交接](../native-gcc16-validation.md) · [通用检查](../native-gcc16-plan.md#通用检查) · [下一步](02-toolchain.md)

**已完成的基线。** 保留本篇供核验和回退。继续升级时从 [02](02-toolchain.md) 开始，无需重跑本篇。

**输入**　主仓和 packages feed 的实际检出、GCC 15 资产、已记录的 Fedora SRPM 身份。
先完成 01A 的离线重放，再使用同一份输入做 01B。保留 15 的回退资产和 16 的普通自举对照。

## 01A 源码准备

本步对应 GCC16.0。先采集旧基线，再实现来源清单、公共准备规则和指纹测试。
**本步止于源码准备和静态验证**，不改默认 GCC 选择，不启动自举。

### 迁移前基线

2026-12-27 读取默认工作区的 `build_dir/native-m2/m2-manifest.json`。下表区分检出版本和
清单记录的构建版本。本次未重新验签、重算根目录或复跑比较，实施前需按实际工作区重新采集。

| 证据 | 记录 |
| --- | --- |
| 盘点时主仓 / packages feed | `d50fc40453` / `5664eeb67f`，均在 `main` |
| 清单中的主仓 / packages feed | `900158f02e` / `1b858969bf` |
| M2 代次 / 输入格式 | `m2-5f7642ee45ad5b20`，外层 schema 1，`build_inputs.schema=2` |
| `build_inputs.sha256` | `b58972ce757f4fc51e2900f56235d88353e32f187b589c221edc563b5ad44e69` |
| M2 包集 | 仓库 32 个，根内 26 个。GCC 和五个运行库均为 `15.3.0-r2`，另有 `libc-2.44-r2`、`binutils-2.46.1-r1` |
| Stage 2/3 | 旧批次比较 2,504 个对象，差异和双向缺项均为零。新批次按实际组件核对覆盖范围 |

从已有资产中留存旧版最小 C/C++ 程序、共享库和一组真实应用的签名 APK、构建参数、动态符号需求和预期输出，
用于跨版本升级测试。记录当时的已发布仓库身份，不能从本地 M2 推断设备安装版本。
缺少现成样例时，登记缺口，在 01B 开始切换前用隔离的旧工具链补齐。

### 源码与补丁基线

使用 [Fedora 45 Stable Updates 签名源码包](https://dl.fedoraproject.org/pub/fedora/linux/updates/45/Everything/source/tree/Packages/g/gcc-16.2.1-3.fc45.src.rpm)。
2026-12-25 用 `rpmkeys -Kv` 复核了签名、头部和载荷摘要。Koji 的同名副本缺少签名，不作为下载回退源。

| 核验项 | 固定值 |
| --- | --- |
| SRPM | `gcc-16.2.1-3.fc45.src.rpm` |
| 签名密钥指纹 | `4F50A6114CD5C6976A7F1179655A4B02F577861E` |
| SRPM SHA-256 | `2cd86e16d008273a91a9241fc2c38fa0352a2255e4754c84b275544e99f960c5` |
| `gcc.spec` SHA-256 | `72434812359ee6ab10ef4844b42b74b9cc096cf022efb5a7bfd1e88a76f47e39` |
| `gcc-16.2.1-20261029.tar.xz` SHA-256 | `0d9d5e19470b8ac95deb0d030d6ebe1ff925e40329a026ab46add57a22022f9f` |
| GCC 上游修订 | `9854b2abd1c53ec5909a0c6fc2a89d27110865e9` |
| 随包源码 | ISL 0.24、NVPTX Tools `212da2e781ed0f9423824e85eb04819958513f7a`、Newlib `d35cc82b5ec15bb8a5fe0fe11e183d1887992e99` |

### 准备步骤

1. **来源清单。** 主仓在 [source.mk](../../toolchain/gcc/source.mk) 旁维护一份机器可读的锁定清单。
   保存上表的来源和校验值，补全 ISL、NVPTX Tools、Newlib 归档的文件名和 SHA-256。
   沿用 feed 配方锁定的 GMP 6.3.0、MPFR 4.2.2、MPC 1.3.1，逐一校验。
   更新检查只报告 Fedora 稳定仓和稳定更新仓的差异。构建不跟踪最新版，不转向 Rawhide 或 updates-testing。
2. **准备入口。** 当前 [M1 的 `Bootstrap.unpack()`](../../scripts/native_build/bootstrap/gcc.py)
   直接读 `dl/PKG_SOURCE` 并按 tar 展开，feed 的 `Build/Prepare` 另走 `PKG_UNPACK`。
   统一由准备入口在编译沙箱外校验 SRPM 签名、完整指纹和摘要，再按清单提取并复核成员。
   建议 `PKG_SOURCE`、`PKG_HASH` 对应内层 GCC tarball，外层 SRPM 单独锁定。
   M1 开始前就要备齐文件。缺少来源证明时停止，避免走 GNU 同名下载或把 RPM 当 tar 解包。
3. **补丁表。** 在 `feeds/packages/devel/gcc` 记录每项的来源、文件名、SHA-256、顺序、条件、
   应用目录、`-p` 层级和取舍理由。按 Fedora 45 x86_64 的 `%prep` 展开补丁及非补丁操作，
   以实际执行顺序为准。ISL 启用 5、6、50，7 仅用于 libstdc++ 文档，排除 RHEL 专用的 100。
   对照现有 `patches-15.x` 的 21 项逐项标明已上游化、移植或不适用，另审 `host-gcc-handoff.patch`。
   重点核对 `990`、`991`、库目录、GMP 探测、`DEV-PHASE` 和 `DATESTAMP` 处理。
4. **展开回执。** M1 和 M2 分别从干净目录调用同一套公共规则，按相对路径、文件内容、权限和链接目标
   比较结果。分别登记只用于 M2 的交接补丁、数学库接入等差异。M1 当前按 `-p1` 应用补丁，
   不可假设会执行 `series` 中的其他参数。拒绝遗漏、重复、意外偏移、模糊匹配和反向应用。
   在禁网条件下重放两次，另用篡改成员、交换补丁、删掉条件补丁的副本验证失败路径。

### 输入指纹与仓库分工

沿用 [M14 输入格式 2](../native-build-m14-plan.md)。[配方查询](../../scripts/native_build/m2/recipes.py)
和实际构建读取同一份有效选择。只读预检解析锁定值和本地规则，不做下载、解包或签名。
候选激活前重算输入，构建期间发生漂移则拒绝激活。

| 改动 | 记录位置与预期决定 |
| --- | --- |
| SRPM、SPEC、参与自举的源码、补丁顺序或准备规则 | 纳入 GCC 的 `source_sha256`、`patches`、`rules` 和有效 Make 文本。通过 `NATIVE_INPUT_FILES` 显式登记额外规则。单项变化可在 `--explain-m2` 定位并要求重建 |
| Stage 1 引导工具、挂载顺序、CRT、语言、优化模式、分包和覆盖层 | 共用 [bootstrap 参数](../../scripts/native_build/bootstrap/parameters.py) 与 `m2_1_spec()`、`overlay_packages()`，难以参数化的行为调整相应版本号。改变任一有效输入均重建 |
| 只改日常选包或晚建配方 | 比较三份配置解析出的 M2 摘要。相同工具链应复用，晚建包按自己的输入更新。避免将独立配方写进 GCC 的整文件哈希范围 |
| 仅改通用 CLI 帮助、日志、输出路径或并行度 | 指纹不变。普通 UAPI 更新继续独立处理，冷启动时仍记录并复核 `bootstrap_uapi_inputs` |
| 缺少签名、清单自相矛盾、旧格式 | 按 [M14 验收用例](../native-build-m14-validation.md)分别验证阻断、拒绝复用或重建。不得给旧资产补写新摘要 |

主仓 `main` 管理版本、快照、引导、审计和测试。packages feed 的 `main` 管理 `devel/gcc`、
分包及 `utils/zoneinfo`。涉及 LLVM 时核对 video feed 的 `libs/llvm`。各仓分别提交，
交接时记录配套的 commit 和 tree，保留可恢复的上一组修订。生成的 `package/feeds/` 链接不承载修改。

### 01A 验收与交接

- [ ] 交付版本清单、签名核验结果、按执行顺序排列的补丁表及旧批次恢复位置。
- [ ] 两次重放得到相同公共树摘要，列出 M1 与 M2 的预期差异。篡改、乱序和缺项均被拒绝。
- [ ] 用[主机测试](../native-gcc16-plan.md#主机测试)中的临时夹具验证指纹变化和无关改动复用，标明未运行项。
- [ ] 在[验收记录](../native-gcc16-validation.md)填写 01A，注明 01B 应使用的主仓、feed 修订和输入路径。

## 01B 普通自举

本步对应 GCC16.1。核对 01A 回执与实际文件，缺失或摘要不符时先回到 01A。
仅在明确要求复现基线时，在同一个隔离目录中完成版本迁移、普通自举和两轮复用。
不启用新语言、GPU、Multilib 或自举优化。日常构建沿用[现有工作区](../local-build.md#复用同一套构建目录)。

### 配置与版本目录

- [Config.in](../../toolchain/gcc/Config.in) 和 [Config.version](../../toolchain/gcc/Config.version)
  同步处理 `GCC_USE_VERSION_16`、`GCC_VERSION`、`GCC_USE_DEFAULT_VERSION` 及其对 `KERNEL_WERROR` 的影响。
  限定原生 x86/64 的切换范围，保留其他目标和外部工具链的选择逻辑。更新 `configs/native-seed.config`
  和三份 `configs/x86-64-native-*.config`。检查旧输入显式选择 15 的情形，不能只改默认值。
- 在可写副本上将旧原生选择迁到 16，执行两次 `make defconfig NATIVE_CONFIG=…`，第二次应无变化。
  比对原始配置、归一化副本和构建时的 `tmp/.effective.config`。三份系统配置保留
  `CONFIG_NATIVE_AMD64_KERNEL=y`、内核序号下限及原有 `kmod-*` 输入。核对非预期选包差异，
  原工作区 `.config` 和历史快照保持原样。
- 在 `native-build-inputs`、`config.log` 和驱动输出之间逐项比对。当前快照中的通用
  `GCC_DEFAULT_PIE` 未选中，feed 的原生配方仍传 `--enable-default-pie`。Graphite、语言和加固
  同样以实际生效的参数和产物为准。清理无效或互斥的旧 configure 参数，逐项处理未识别选项。

| 含义 | GCC 16 候选必须一致的值 |
| --- | --- |
| 源码和 APK | `PKG_VERSION=16.2.1`、`gcc-16.2.1-build`、`gcc-16.2.1/ipkg-install`、`-dumpfullversion`。OpenWrt 的 `-rN` 按本仓分配，独立于 Fedora 的 `3.fc45` |
| 安装目录 | 令 `T=x86_64-openwrt-linux-gnu`。用主版本 `16` 定位 `/usr/lib/gcc/$T/16`、`/usr/include/c++/16`、插件头和开发链接。同步修改 M1 的 `--with-gxx-include-dir` 和 `cxx-headers` |
| 搜索路径 | 以 `gcc -print-prog-name=cc1`、`g++ -E -v -x c++ /dev/null`、`gcc -print-file-name=liblto_plugin.so` 核对，跟随 `/usr/lib/bfd-plugins` 链接到同批文件。拒绝悬空链接和残留 15 目录 |
| 历史核验 | 改造 `M2_GCC_VERSION` 默认值、`_load_or_audit_compare()`、`_gcc_version()` 和安装目录推断。历史批次按记录核对 `15.3.0`，新候选出现多个 `cc1` 目录或版本冲突就报错 |

### 自举与构建顺序

首轮使用 `--enable-languages=c,c++`、`--disable-multilib --enable-bootstrap --with-build-config=no`。
保留用户程序 LTO、插件、OpenMP 和已有运行库。本批作为对照，后续所有主 GCC 功能合入 02 的同一份配置。

| 顺序 | 实施位置和操作 | 进入下一步前核对 |
| --- | --- | --- |
| M1 | [bootstrap/gcc.py](../../scripts/native_build/bootstrap/gcc.py) 用宿主驱动建立临时 sysroot、binutils、glibc、独立 libstdc++、压缩库和工具层 | C/C++ 探针的头文件与链接路径均来自预期目录。封存 `m2-inputs.json`、`scaffold-manifest.json` 和引导工具回执 |
| M2.1 Stage 1 | feed 的 `native-gcc-stage1` 以 `OPENWRT_BUILD_STAGE1=1` 调用 `stage1-bubble`，只在配置和此轮挂载 `/work/host-gcc` | 核对 `xgcc`、`xg++`、`cc1`、`cc1plus`、`lto1`、libgcc 和 libstdc++。后加组件同步扩展 [交接清单](../../scripts/native-stage1-handoff.py) |
| CRT 交接 | `stage1_handoff()` 用刚生成的编译器生成 glibc 启动对象和 `libc_nonshared.a`，写 `layers/m2-stage1-crt/inputs.json` | 核对 `HANDOFF_CRT`、编译器摘要和 `stage1_files`。撤销宿主驱动后重入 `stage1-bubble` 只校验。测试删文件、添文件、换链接及中断恢复 |
| M2.1 Stage 2/3 | 在 CRT 覆盖层上执行 `make bootstrap`。安装到 `ipkg-install` 后用 [toolchain.py](../../scripts/native_build/m2/toolchain.py) 独立比较 | 比较报告通过才将核心 GCC 包解入 `m2-stage3-gcc-layer`。比较失败的 APK 不导入统一仓 |
| M2.2 | 先用 Stage 3 准备 UAPI、glibc，再按 `m2-base` 顺序构建 zlib、zstd、pkgconf，最后构建 binutils 和 Make | 逐包验签，核对索引、安装数据库、world 和只读根。01B 的两个压缩库开发包只供覆盖层使用，02 起由用户态单独出包 |
| M3 与日常包 | [pipeline.py](../../scripts/native_build/bootstrap/pipeline.py) 用候选 M2 组装核心工具及原生根，运行冒烟、UAPI 和批次审核，再激活到指定隔离目录 | 保存 M1 关键回执后再清理临时目录。核对 `.compiler-inputs` 和 `.compiler-inputs.stamp`。后续晚建组件从统一签名仓取得依赖 |

**普通自举的硬性检查。** 保留三元组、树外配置、空 `BUILD_CONFIG`、`stage_final=stage3`、
`compare` 标记和日志先后顺序检查，拒绝 `.bad_compare`、`stage2-lean`。覆盖已轮转和未轮转两种布局。
比较对象数须达到当前下限 500，同时核对组件集合，未豁免差异、双向缺项均为零。
逐项列出原有 checksum 例外和比较后才生成的目标库，新增例外须有原因和回归测试。
把驱动、前端、LTO 插件及运行库从最终构建目录到安装目录的 SHA-256 对照写入
`stage2-stage3-compare.json` 和 `m2-manifest.json` 的 `compare_evidence`。
分包的 strip、路径重写和链接另核对签名载荷，避免拿处理前的摘要直接比处理后的文件。

### 01B 验收与交接

按[隔离预检](../native-gcc16-plan.md#隔离预检)、[自举与审计](../native-gcc16-plan.md#自举与审计)、[两轮增量](../native-gcc16-plan.md#两轮增量)依次验证。

- [ ] seed、三份系统快照和旧配置副本已核对。保留归一化差异、驱动输出和目录检查结果。
- [ ] Stage 1 交接、Stage 2/3 比较、M2 与 M3 核心包审计通过。留存比较报告、根清单与 APK 摘要。
- [ ] 复跑[核心能力表](02-toolchain.md#核心能力)中已有的 C/C++、LTO、插件探针，连续两轮复用通过。
- [ ] 记录该批六个 GCC 包的文件清单和根安装范围，作为 [02A](02-toolchain.md#分包与安装范围) 的对照。
