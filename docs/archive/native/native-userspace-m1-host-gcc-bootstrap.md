# M1 宿主 GCC 自举实施与验收方案（x86_64/glibc）

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

日常入口为 `make native-bootstrap`。旧签名批次的 ABI 对照和普通包实编属于手动迁移验收。本轮改动和验证范围见[修复记录](native-userspace-m1-host-gcc-repair.md)。

M1 从锁定源码生成 M2 的临时编译环境和 M3 第一批需要的目标版工具。宿主 GCC/G++ 直接启动 M2 的三阶段自举，省去历史 M1 中的交叉 GCC 和安装进 seed 的临时 GCC。Stage 3 GCC 构建正式基础工具链，M3 用正式 M2 编齐构建工具。冷启动的输入为宿主工具和源码，旧 M2/M3 仅在构建完成后用于 ABI 兼容性验证。

M1 按当前配置展开每个临时工具配方的开发依赖和工具依赖。每批就绪配方最多并行四个，平分 `NATIVE_JOBS`，各自使用独立工作目录和签名依赖层。最终 sysroot 按原配方顺序装配。M2 的 Stage 1 交接只构建 glibc 的 CSU 启动对象和 `libc_nonshared.a`，归档成员由当前 glibc 配置决定。Stage 3 仍完整构建正式 glibc。

## 1. 设计依据与已知问题

### 1.1 当前冷启动实际编译了什么

迁移前，顶层构建在需要 M1 时，检出历史主仓 `c676f188223ea4ac3700ac84ec79eaba10f9cddc` 及对应 feeds。历史脚本依次调度 `tools/compile`、`toolchain/compile`、宿主 APK 工具和 M1 包。在 glibc 路径中，交叉 GCC 经过 `minimal`、`initial`、`final`；随后历史 feed 的 GCC 配方又构建一套能在 seed 中执行的编译器。该 GCC 包还携带目标头文件、CRT 启动对象和 `libc_nonshared.a` 等链接输入，删除它之前必须为这些文件指定新生产者。历史记录的 **19 分 54 秒**是已有 M1 时冷建 M2 的时间。此次检查没有取得 M1 各阶段的可比计时。[当前编排器](../../../scripts/native-bootstrap.py) · [历史 M1 设计](native-userspace-m1-plan.md) · [历史验证记录](native-userspace-build-validation.md)

### 1.2 宿主编译器可用，默认搜索路径会泄漏

本机为 Fedora 45，GCC/G++ 16.2.1，三元组为 `x86_64-redhat-linux`。现有 M2 使用 GCC 15.3.0，三元组为 `x86_64-openwrt-linux-gnu`。两边均为 x86_64、glibc 2.44。在已有 M2 的 checkout 根目录可重查默认搜索结果：

```sh
target_root="$PWD/build_dir/native-m2/m2-toolchain-root"
/usr/bin/gcc --sysroot="$target_root" -print-file-name=Scrt1.o
/usr/bin/gcc --sysroot="$target_root" -print-file-name=crtbeginS.o
/usr/bin/g++ --sysroot="$target_root" -E -x c++ -v /dev/null
```

单传 `--sysroot` 时，`Scrt1.o` 仍指向 Fedora 的 `lib64`，`crtbeginS.o` 仍指向宿主 GCC 16 目录，C++ 搜索列表仍含 Fedora 的 `include/c++/16`。第二个探针只把选定的目标 CRT 暴露在单独的 `-B` 目录，显式选择目标 C++ 头和链接库。实际前端为 `/usr/libexec/gcc/x86_64-redhat-linux/16/cc1plus`；链接跟踪命中 OpenWrt 的 CRT、libc、libgcc 和 libstdc++。包含 `std::string` 和异常抛出、捕获的程序在只读 M2 根中输出 `6`，退出码为 0。**该探针借用了已有 M2，只验证工具链选择和运行兼容性；纯源码冷启动仍待验收。**

M2 根也无法直接运行所抽查的四个 Fedora 命令。逐个只读挂入可执行文件后，均以 127 退出：

| 宿主命令 | 加载器首先报告缺少的库 |
| --- | --- |
| bash | `libtinfo.so.6` |
| grep | `libpcre2-8.so.0` |
| sed | `libacl.so.1` |
| gawk | `libreadline.so.8` |

这决定了 M3 的交接方式：M1 编译目标版 Shell/GNU 命令及其运行依赖，M3 按签名白名单装入。宿主继续负责 Make 调度、元数据处理和签包。现有第一批白名单已经排除了 Perl、Python、bison 和 M1 工具链。[M3 工具清单与装根](../../../scripts/native-root.py)

### 1.3 哪些证据需要补齐

- 现有 GCC 审计核对三阶段标记、Stage 2/3 对象，以及从 Stage 3 构建树到安装目录的工具和运行库摘要。本地已有报告记录 **2504** 个对象参与比对、差异和双向缺失均为 0，并记录 **21** 项 Stage 3 来源核验。新路径还要从安装目录追踪到实际签名 APK，覆盖打包过程中的 strip。[M2 自举审计](../../../scripts/native-m2.py)
- 历史 GCC 包容许特定 M1 CRT 的 `.comment` 标记，对 `install-tools/fixincl` 的检查也有例外；无 `.comment` 的文件不能据此认定来源。GCC 驱动、前端、汇编器、静态链接输入和打包转换都要留证。构建命令中的 `gcc` 名字、版本字符串或最终反汇编单独使用，都无法证明机器码来自哪一轮编译。[现有 ELF 来源检查](../../../scripts/native-m2-audit.py)
- 当前编排在空输出时可能把候选 M2 或候选根自己传给 `previous_m2`、`previous_root`。现有 ABI 审计还只对选定的核心库核对旧导出，并按核心包来源推导 M3 兄弟包。新验收显式指定独立旧基线，以本次签名产物清单确定全量扫描范围。已有报告中的 M2 **32 个 APK**、M3 **174 个 APK** 仅供排查清单异常。[批次审计](../../../scripts/native-batch-audit.py)

## 2. 实施步骤与阶段放行条件

### 2.1 建立独立 checkout，冻结输入

1. 在 `/home/example/openwrt_native_build_m1_hostgcc` 从设计基线创建独立 checkout。每个 feed 独立检出原工作区记录的实际提交；有修改的 feed 使用自己的 `openwrt_native_build` 分支。按主仓记录初始化子模块。仅在新 checkout 执行 `./scripts/feeds update -i -a` 和 `./scripts/feeds install -a`，核对 `package/feeds/` 的真实路径。
2. 复制 `configs/x86-64-native-router.config` 到可写配置，执行 `make defconfig`，保存输入及有效配置摘要。将本次包构建、装根和审计都绑定到同一有效配置。独立使用输出目录、编译缓存、APK 仓和测试签名密钥；只从已有 `dl/` 复用符合锁定哈希的源码。
3. 分别冻结构建与验收输入。前者记录主仓、feeds、子模块、补丁、配置、源码哈希、宿主工具路径与版本；后者记录只读旧 M2/M3 的 generation、公钥指纹、索引、APK 摘要及旧消费者。构建沙箱不能访问旧根、旧包仓或原工作区的构建戳。
4. 顶层 `make native-bootstrap` 直接使用宿主 GCC 构造 M1。可通过 `NATIVE_SEED_DIR` 复用匹配有效配置和签名身份的 M1。历史 M1 使用相应里程碑的源码复现。

**阶段验收：** 新 checkout 的配置、feed 链接、缓存和可写输出可独立核对。首次启动时没有 seed、M2/M3 根、目标 APK 或编译戳。只记录公钥指纹，私钥留在宿主侧。后续每个步骤保存日志、阶段输入和输出摘要。

### 2.2 构建 M1 的两份交付集合

| 消费阶段 | M1 交付内容 |
| --- | --- |
| M2 | 只读临时 sysroot，包括目标 UAPI、glibc 头文件、加载器、CRT、链接脚本、临时 binutils、zlib/zstd 开发文件；另含运行 GCC/glibc 配方所需的 make、Shell/GNU 工具、bison、Perl、Python。记录启动用 C++ 头、libstdc++ 和 libgcc 的来源及可见阶段。 |
| M3 第一批 | 以 `M1_SCAFFOLD_EXACT` 和 coreutils 子包选择规则为准，签包交付 bash、coreutils、sed、grep、gawk、diffutils、findutils、m4、tar、压缩命令及其运行依赖。正式 make、GCC、binutils、pkgconf 由 M2 提供。 |

先由 `native-host` 从源码构建宿主打包工具，使用独立测试身份签名。再用锁定源码准备 UAPI、临时 binutils、glibc 和压缩库，编齐所需工具。将目标 CRT、链接脚本和头文件放在标准目标目录；第 1 节探针用过的旧 M2 头文件及运行库不得充当冷启动输入。两份清单复用同一次生成的工具文件，各自记录消费集合、签名身份、文件或 APK 摘要。M1 工具包单独建仓。[宿主工具构建](../../../scripts/native-host.py) · [M1 校验入口](../../../scripts/native-seed.py)

**阶段验收：**

- 调度日志中历史 `gcc/minimal`、`gcc/initial`、`gcc/final` 及 M1 目标 GCC 包的构建次数均为 **0**。
- 使用新 M1 输入编译、链接、运行 C 和跨共享库 C++ 探针，包含 `std::string` 与异常处理；另测 zlib/zstd 压缩解压。记录实际前端、CRT、头文件及链接库，逐项给出所属清单。
- M3 临时索引及其 APK 全部验签通过。按 M3 白名单装入一次性根后，bash、grep、sed、gawk 均可运行。临时 GCC、glibc 开发文件和宿主发行版二进制进入 M3 工具集合的数量为 **0**。

### 2.3 完成 M2 Stage 1，替换可能混入正式 ELF 的对象

1. 复用现有 GCC 源码、补丁、内嵌 GMP/MPFR/MPC 和 `--enable-bootstrap` 配置。将宿主 GCC/G++ 暴露给 Stage 1 启动环境。不要把宿主 `CC/CXX` 写成后续递归 Make 的命令行覆盖项。
2. 在同一构建树运行 GCC 的 `stage1-bubble`，取得该阶段的 `xgcc`、`xg++`、前端和目标 libgcc/libstdc++。用这套编译器编译并执行 C、C++ 探针，记录编译器和输出摘要。
3. 用 Stage 1 目标编译器重建后续链接会静态吸收的 glibc 启动对象与 `libc_nonshared.a`，从对应的 GCC 构建阶段取得 `crtbegin*`、`crtend*` 和目标 libgcc。将这些输入放入独立只读层，供 Stage 2/3 使用。用实际链接记录核对文件及归档成员。宿主对象静态并入 ELF 后不会出现在 `DT_NEEDED`，仅查动态库会漏检。
4. 撤掉宿主编译器后，在原构建树继续 GCC 的阶段规则。`stage2-bubble` 会回访 `stage1-bubble`，必须验证该回访不会因戳或依赖选择重新调用宿主编译器。明确区分 Stage 2 编译的 Stage 3 GCC 本体和 Stage 3 编译的最终运行库；对 compare 后生成的 `fixincl` 追踪其真实生产命令。

**阶段验收：** 撤掉宿主 GCC/G++ 后能实际编译 Stage 2 并完成 Stage 3。目标三元组为 `x86_64-openwrt-linux-gnu`，GCC 日志出现成功的 Stage 2/3 compare，独立对象核验满足仓库的 `M2_MIN_COMPARE_OBJECTS`，未豁免差异和双向缺失均为 **0**。核验 Stage 3 驱动、前端、LTO 插件和最终运行库的安装来源；将无法归属的文件留在失败清单，回到其生产步骤修复。

### 2.4 构建正式 M2 并切换到正式 libc

按现有 `run_m2_2()` 顺序，先由 Stage 3 环境安装正式 UAPI、编译正式 glibc，再原子切换 libc 层。随后编译 zlib、zstd 和 pkgconf，最后编译 binutils、make。每个配方记录使用的编译器和链接输入，每个正式包从本次候选安装目录签出。源文件、汇编、静态对象、运行时工具和只在构建中执行的辅助程序分别标明用途。

**阶段验收：** 冻结 M2 清单、签名索引、根摘要及 GCC compare 报告。在零 M1 的 M2 根中通过 C/C++、双 ABI、UAPI、硬化与 LTO 探针。最终判定以第 3 节的全量 APK 审计为准。

### 2.5 构建 M3 两批工具，撤掉 M1

1. 从空目录按签名清单装入正式 M2 和 M1 的 M3 工具白名单。先跑 `attr → acl → sed`、`pcre2 → grep` 两条真实依赖链，验证开发包叠层、编译、签包、离线安装，执行新包的 `sed -E` 与 `grep -P`。[M3 试点验收](native-userspace-m3/m3.0-pipeline-validation.md)
2. 沿用现有 Make 依赖图编齐第一批工具。从另一空目录仅用正式 M2 和第一批正式 APK 装出 Wave 1 根，核对 APK 数据库与文件归属。随后让沙箱无法访问 M1 根、临时工具仓和宿主编译器。
3. 在 Wave 1 根中执行现有临时 Perl → libcrypt-compat → 正式 Perl 交接，继续构建 Python、CMake、Ninja、Meson 等第二批工具。临时 Perl 使用单独的目录、戳和包仓。
4. 在最终 `native-root` 中以全新的包工作目录，经顶层 `make package/feeds/packages/which/compile` 实际编译。将本次签出的 APK 安装到一次性消费根，执行 `which sh`，保存包摘要、alternative 指向、运行输出和退出码。

**阶段验收：** 两条试点链和两批构建均成功。从 Wave 1 根开始，M1 文件归属和挂载均为 **0**。普通包的编译日志、签名 APK 和实际执行文件相互对应。仅命中旧戳或执行已装的 `which` 不计通过。

## 3. 一次性迁移验收矩阵

在实施工作树中运行日常构建。

```sh
make -j12 native-bootstrap NATIVE_CONFIG=configs/x86-64-native-router.config
```

换代时，给手动验收命令传入冻结的旧签名快照和对应的新产物。以下使用日常输出目录。

```sh
python3 scripts/verify-bootstrap-migration.py --baseline "$OLD_BOOTSTRAP_SNAPSHOT" \
    --config build_dir/native/tmp/.effective.config --host-dir build_dir/native-host \
    --m2-dir build_dir/native-m2 --root-dir build_dir/native-root \
    --root-manifest build_dir/native-root.manifest.json --repo-dir bin/systemd/packages/x86_64
```

先核验索引、公钥与 APK 摘要，再从本次实际产物清单逐包解开。M2 和 M3 分别出报告，包含 repo-only 包、开发包、同源兄弟包、插件、独立 `.o` 和归档成员。普通 ELF 验证机器码来源，带 GCC LTO 的对象额外验证中间码和最终链接。以下检查在候选激活前执行。

| 验收项 | 核验方法 | 通过条件 |
| --- | --- | --- |
| 扫描覆盖 | 对应产清单、签名仓与扫描回执做集合核对；逐包记录文件路径、类型、归档成员和摘要。 | 覆盖率 **100%**，缺包、验签错误、摘要不符、扫描失败均为 **0**。 |
| M2 机器码来源 | 在受控沙箱记录实际编译器、汇编器、链接器和插件身份，保留链接输入及采用的归档成员。以 SHA-256 串联构建输出、安装文件、strip 前后文件与签名 APK 内文件。将 `.comment` 作为旁证。 | 每个含代码的正式 ELF 和归档成员能追到自举阶段或目标汇编步骤。来源不明、宿主 CRT/静态库成员均为 **0**。覆盖纯汇编、去掉 `.comment` 的对象和 `fixincl`。 |
| M2 LTO | 在零 M1 根中用正式 GCC 编两个翻译单元，经本批 `gcc-ar` 归档，以默认 LTO 分区链接并运行；记录 `lto1`、插件和归档摘要，检查实际带 LTO 节的成员。 | 编译、归档、链接、运行均成功；实际使用本批工具链的 LTO 前端和插件。 |
| M2/M3 动态 ABI | 检查 ELF 类型、x86_64 架构、解释器、SONAME、`DT_NEEDED`、所需符号及其版本。M2 在 M2 内解析，M3 在 M2 加 M3 内解析。私有插件按其加载者、包内目录与真实加载规则解析。 | 缺提供者、未解析的必需符号或版本、错误加载器、非法 RPATH/RUNPATH 均为 **0**；硬化沿用对应 ELF 类型的现行规则。 |
| 旧消费者兼容性 | 显式传入冻结的旧 M2 和旧根，检查公开共享库既有导出和上游 libstdc++ 符号基线。用旧工具链制备默认及显式 ABI 0/1 的跨 DSO 消费者，在候选根运行；运行旧 Perl、Python、CMake 和 Ninja，记录所加载库。 | 旧基线身份匹配；受检公开 ABI 无丢失，探针成功并加载候选运行库。旧基线缺失或误指候选目录时，本项失败。 |
| M2/M3 宿主残留 | 扫描 ELF、归档、软链接、链接脚本、shebang、`.pc`、CMake、Perl/Python 配置。对照宿主三元组和 GCC 目录、原/新 checkout 绝对路径及临时 sysroot，复核编译器搜索路径和加载器的实际解析结果。 | 编译、链接或运行依赖中宿主工具链、宿主库及错误路径为 **0**。合法的目标私有目录按具体文件和用途核验，包括 glibc gconv 及 Perl CORE。 |
| 零 M1 运行 | 复核根清单、沙箱挂载和实际加载路径，运行 M2 工具链及 M3 构建程序，再核对第 2.5 节消费根内的包。 | M2、M3 各自运行探针成功，M3 可独立编译并运行普通包。 |

## 4. 审计负例、失败恢复与完成条件

在一次性测试夹具中分别注入以下错误，不修改真实基线或正式候选仓：

| 故障注入 | 必须观察到的结果 |
| --- | --- |
| 混入宿主编译且已去掉 `.comment` 的 `.o`，再单测封进 `.a` 的宿主成员 | 来源核验分别指出对象和归档成员，即使 ELF 架构、版本字符串或最终动态依赖看起来正常。 |
| 替换 LTO 插件，或移除消费者需要的一个符号版本 | 分别报告错误插件身份、缺失符号版本及对应消费者。 |
| 在 `.pc` 中写入宿主路径，向外部环境注入宿主专有头、库和命令 | 元数据扫描指出具体文件；隔离探针无法从目标环境解析注入项。 |
| 令旧 ABI 基线缺失或指向候选本身 | 手动迁移验收报错，既有根和签名仓可继续用于日常构建。 |

交付证据包括独立 checkout 与 feed 修订、有效配置和源码摘要、M1 两份消费清单、阶段交接及 compare 记录、M2 编译来源与 LTO 报告、M2/M3 各自的 ABI 和宿主残留报告、负例结果，以及零 M1 普通包运行记录。运行相关 seed、M2、自举流水线及 ELF ABI 测试，提交前执行 `git diff --check`。记录本次各阶段墙钟耗时，供后续定位热点。

**完成条件为独立 checkout 的纯源码冷构建通过全部阶段和验收矩阵。** 新旧路径的构建耗时和整仓逐字节对比不作为门槛；上述旧消费者验证与 GCC 自举内部的 Stage 2/3 比对仍须通过。

## 5. 首轮实施记录（清理前）

在 `/home/example/openwrt_native_build_m1_hostgcc` 的 `native-m1-host-gcc` 分支实施。feed 提交、子模块提交、真实链接、源归档 SHA-256 以及有效路由器配置均记录在该 checkout 的 `bootstrap-evidence/`。从锁定的原工作区源码归档复制到独立 `dl/`，构建沙箱只挂载所需的宿主工具和本次构建输入。

修改后的 `feeds/packages` 可从其 `openwrt_native_build` 分支提交 `fa0339a3ff41a1b741e91edeb4ef98152fbce30d` 恢复。生效配置的 SHA-256 为 `4a4c05ebdb9d9ba274f29d6f8ccd36aa401ff2c8addb777ae83b7962366cfb3d`。M1 执行历史 GCC 三项构建目标和签出 M1 目标 GCC APK 的次数均为 0。两份 M1 清单、索引和逐文件清单的摘要见 `bootstrap-evidence/m1-verified-inputs.json`。

已核对旧 M2 generation `m2-dcd0e539c6581e33` 和旧 M3 generation `root-cc410d1897aca213` 的根摘要、公钥、索引与装根 APK。旧 M3 根从冻结的旧签名仓独立装出，保证消费者使用的 APK 与索引一致。公钥指纹和 APK 摘要见 `bootstrap-evidence/old-abi-reference.json`。

宿主打包工具源码构建耗时 350.33 秒。临时 sysroot 通过 C、跨 DSO 的 C++ 异常及 zlib/zstd 往返探针。M1 签名仓包含 24 个 APK，全部通过索引和包签名校验。构建阶段保留了宿主 GCC 的真实程序摘要，并限定其私有加载器和运行库只在 Stage 1 可见。Stage 1 编译器执行了 C 和 C++ 探针，并重建 glibc 的启动对象与 `libc_nonshared.a`。GCC 的后续阶段复用封存的 Stage 1，实际日志记录了由 `prev-gcc` 运行的构建命令。

Stage 2/3 自举比对通过。独立审计比对了 2504 个对象，差异、Stage 2 缺失和 Stage 3 缺失均为 0。Stage 3 安装来源核验覆盖 21 项工具和运行库，另外核对了 compare 后由 Stage 3 `xgcc` 生成的 `fixincl`。正式 M2 仓由本次 32 个签名 APK 组成，空目录装入其中 27 个包后通过 APK 文件审计。隔离的测试身份沿用本地重建版本 `libzstd=1.6.0-r1`，签名仓审计单独记录该版本。

两条 M3 试点链在临时根中离线重装了本次签出的 5 个运行时 APK。新的 `sed -E` 和 `grep -P` 均成功，两个程序及三份共享库的文件摘要与签名 APK 相符。Wave 1 从空目录安装 91 个正式包，启动沙箱未挂载 M1 和宿主 GCC。单独构建临时 Perl 后，Wave 2 使用本次 `libcrypt-compat` 构建正式 Perl，再编出 Python、CMake、Ninja 和 Meson 等工具。M3 批次共签出 174 个 APK。

以下时间来自各阶段实际编译的日志。各阶段间有诊断和重试。第二次独立 M1 冷启动复核含等待同一 checkout 上其他验证释放锁的时间。

| 阶段 | 墙钟时间 |
| --- | ---: |
| 宿主打包工具从源码构建 | 350.33 秒 |
| M1 独立冷启动复核 | 1592.75 秒 |
| Stage 1 探针和 glibc 启动对象重建 | 86.217 秒 |
| Stage 2/3、compare 和 GCC 签包 | 478.884 秒 |
| 正式 glibc 构建和签包 | 132.919 秒 |
| zlib / zstd / pkgconf 并行构建 | 8.064 / 6.677 / 3.988 秒 |
| binutils / make 并行构建 | 39.522 / 5.508 秒 |
| M3 两条试点链 | 26.564 秒 |
| M3 Wave 1 | 63.351 秒 |
| M3 临时 Perl | 55.079 秒 |
| M3 Wave 2 | 354.495 秒 |
| 普通 which 包顶层编译和签包 | 38.847 秒 |

签名批次审计覆盖 M2/M3 的全部 32/174 个 APK，分别检查了 374/438 个 ELF 或归档文件。动态解析分别核对了 6777/29765 项版本化符号引用和 1319/8331 项未版本化引用。旧根的 26 份 M2、45 份 M3 公共库没有丢失导出，候选 libstdc++ 保留 GCC 上游基线的 6095 项符号。旧 C++ 默认、ABI 0 和 ABI 1 跨 DSO 消费者均成功加载候选库并运行，旧 Perl、Python、CMake、Ninja 也成功运行。目标沙箱拒绝宿主注入的头文件、库和命令。零 M1 的 LTO 探针使用了本次 `gcc-ar`、`lto1` 及 `liblto_plugin.so`，归档内存在 LTO 节，链接生成的程序成功执行。

`which-2.23-r1.apk` 由顶层 Make 在新工作目录编译签出，离线装入一次性根后 `which sh` 输出 `/usr/bin/sh`，alternative 指向 `/usr/libexec/which-gnu`，实际文件 SHA-256 与 APK 载荷相同，退出码为 0。编译日志、APK 摘要和运行记录见 `build_dir/.native-bootstrap.v347jrec/which-runtime.json`。

链接证据缺失时，整批审计拒绝激活并保留候选和日志。修复后重新核验了七个 M2 配方的链接输入，对 glibc 重新编译签包后 32 个 M2 APK 的摘要全部一致。最终激活的 M2 generation 为 `m2-305d993a4f8a5ff0`，M3 为 `root-d72ba8fc0d004581`，签名索引与根清单一致。顶层 `make native-bootstrap` 随后成功重新验证和复用该批次。整批报告见 `build_dir/native-m2/batch-audit.json`，分批扫描报告见 `bootstrap-evidence/m2-acceptance.json`、`bootstrap-evidence/m3-acceptance.json`，激活后复查见 `bootstrap-evidence/final-verification.json`。

seed、自举、M2 和 M3 测试分别通过 12、6、25 和 16 项，包含候选切换和有真实签名 APK 的快照回滚测试。现有 ELF ABI 套件中的 49 个失败断言和 2 个错误在设计基线与本次 checkout 的对应测试中完全相同。日志位于 `bootstrap-evidence/test-elf-abi*.log`。
