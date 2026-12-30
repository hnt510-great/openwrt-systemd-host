# 02　完整工具链

[总计划](../native-gcc16-plan.md) · [验收记录](../native-gcc16-validation.md) · [01 基线](01-bootstrap.md) · [03 系统验收](03-system.md)

**统一构建，同批分项验证。** 主 GCC 已完成普通自举，续做时先看[当前候选](../native-gcc16-validation.md#gcc16-02-build)。
各项功能共用一份源码、配置和 Stage 2/3 比较报告。M2 只冻结必要包，独立安装每个前端时只更换签名覆盖层。

## 构建前检查

最新输入、离线重放和探针结果见[依赖复核](../native-gcc16-validation.md#gcc16-02-deps)。
新环境用 `python3 -B scripts/native-gcc16.py stage1-tools --fetch` 补齐
[锁定的引导 RPM](../../toolchain/gcc/gcc16-stage1.json)。缓存齐全时去掉 `--fetch` 即可离线验证。
日常构建[复用现有工作区](../local-build.md#复用同一套构建目录)。仅在明确要求用 01B 做隔离对照时，
保留基线，02 复用同一个候选目录。输入未变时直接复核记录中的指纹。

- **复用已有证据。** 核对 [01B](../native-gcc16-validation.md#gcc16-01b-3) 的源码、签名根及六包清单。
  用留存的 `ipkg-install` 复核[分包回放](../native-gcc16-validation.md#gcc16-02a-2)，仅补缺失的静态检查和故障测试。
  原 02A 中断目录仅作诊断。新增功能的正式文件归属、签名安装留到本次统一出包后验证。
- **合并主编译器配置。** 在同一份 Make 配方中准备下表全部输入。用[锁定源码](01-bootstrap.md#源码与补丁基线)
  核对开关和先决条件，去掉冲突的禁用项。保留 `--enable-bootstrap --with-build-config=no`、默认 64 位、
  原三元组和加固策略。用 Make 展开值和配置检查提前发现无效组合，构建后再以 `config.log`、驱动输出和实际产物核实。
- **先验证依赖边界。** 准备引导工具、临时 CRT、签名依赖、分包清单及 ELF 和比较规则。
  对缺工具、缺来源、挂载漂移、错架构、重复出包、私有链接和错误配套依赖做[主机测试](../native-gcc16-plan.md#主机测试)。
  引导链不闭合时先集中解决，记录阻塞项。不得通过逐个打开语言或临时关闭 Multilib 来启动一串完整自举。

| 统一输入 | 构建前要落实的事项 |
| --- | --- |
| 核心 | 用锁定的 ISL 替换 `--without-isl`，启用 Graphite，核对 CET、GNU2 TLS、十进制浮点、libitm、Sanitizers、C++ 回溯和时区数据。核对 [GCC 配置说明](https://gcc.gnu.org/install/configure.html) 与下方探针 |
| 语言 | 一次设置 `--enable-languages=c,c++,fortran,objc,obj-c++,go,m2,algol68,cobol,ada,d`，核对锁定源码实际接受的标识。预先扩展 Stage 1 交接、Stage 3 来源和安装清单 |
| COBOL | 按 [GCC 引导依赖](https://gcc.gnu.org/install/prerequisites.html)核对 Bison 3.8.2、Flex 2.6.4 和 128 位数值支持。主 GCC 一并编译前端，用户态按需分包，推迟 libgcobol 的构建和安装。禁止借用宿主 XML 库 |
| Ada 和 D | 分别锁定同版 Fedora 签名 GNAT、GDC、libgnat、libphobos 及依赖的版本、架构和摘要。在 Stage 1 生成并登记 `gen_il-main`、`xsnamest`、`xoscons`，清除 `ADA_INCLUDE_PATH` 和 `ADA_OBJECT_PATH`。只在 Stage 1 必需的配置与编译中只读挂载，分别测试缺工具时报错 |
| GPU | 主 GCC 同时设置 `--enable-offload-targets=nvptx-none,amdgcn-amdhsa --enable-offload-defaulted --without-cuda-driver`。准备 Newlib、NVPTX Tools 和 LLVM/LLD 的来源与依赖。设备后端单独晚建 |
| Multilib | 核对 [amd64 配置](../../configs/kernel/amd64.config)的 `CONFIG_IA32_EMULATION=y`。准备 i686 glibc 头、临时启动对象与加载器，复核 feed 对 `MULTILIB_OSDIRNAMES` 的处理。替换 01B 的 `--disable-multilib`，只开放 `-m64`、`-m32`，关闭 x32 |

**按本批配置审计。** [Make 输入查询](../../scripts/native_build/m2/recipes.py)读取展开后的主 GCC 配置，
将超出 01B 基线的选择写入 M14 的 `gcc_config`。构建前对照上表确认实际选齐全部功能。
[自举比较](../../scripts/native_build/m2/toolchain.py)按该输入核对 `config.log`、Stage 1 交接、
Stage 2/3 对象和最终安装目录。归档复核读取同批清单并校验输入摘要，缺少扩展字段的旧 GCC 16
批次沿用 01B 的 C/C++ 单架构规则。保留 GCC 15 历史核验和 M1 临时工具配置。

[语言及运行库规则](../../scripts/native_build/m2/gcc_config.py)要求 Ada、D 的引导前端和
Multilib 的 32 位启动文件、静态库在交接时可查。逐个核验所选前端和双架构 C/C++ 运行库的
Stage 3 来源，按架构区分参与比较和比较后生成的库。错目标、错前端、x32 和混入其他自举模式
均须拒绝。见[审计测试记录](../native-gcc16-validation.md#gcc16-02-audit)。

[扩展包审计](../../scripts/native_build/m2/audit.py)只对启用 Multilib 且在
`GCC_MULTILIB_PACKAGES` 或 `GLIBC_MULTILIB` 中登记的包开放 32 位目录。
[ELF 依赖](../../scripts/elf-abi.py)和[批次审核](../../scripts/native-batch-audit.py)区分
64 位 `so:` 和 i686 `so32:`。实际出包后按[发布 ABI 审核](../elf-abi-upgrades.md)
联合核对 class、machine、解释器和搜索路径，
只对声明的 32 位载荷开放专用目录，禁止把 `/usr/lib32` 并入无架构区分的公共目录。

## 分包与安装范围

现有 `gcc`、`libgcc1`、`libstdcpp6`、`libatomic1`、`libquadmath1`、`libgomp1` 延续原升级路径。
保留 Kconfig 名到 APK 名的映射，例如 `libquadmath` 对应 `libquadmath1`，文件仍按实际
`libquadmath.so.0` 核验。保留 `libgcc` 的默认 libc 依赖例外，避免 Kconfig 环。

[M2 选包](../../scripts/native_build/m2/recipes.py)只取 `GCC_CORE_APKS` 的六个 GCC 包。
冻结仓、清单和已安装集合必须完全相同，`M2_REPO_ONLY_APKS` 为空。自举中使用的
`gcc-stage3-i686`、`zlib-dev` 和 `libzstd-dev` 在组装前移出最终选包目录。
历史格式 1 的仓只允许复核，不能导入新批次。

[独立分包](../../scripts/native_build/root/toolchain_packages.py)从匹配代次的安装树取文件，
校验 `stages/m2-final/install-trees.json` 中的摘要，在临时目录执行分包、依赖检查和签名。
M3 单独准备 `ldd`、`glibc-locale-utf8` 和两种压缩库的开发包，后两者只供覆盖层使用。
常规恢复直接使用签名工具包。仅在缺少工具或恢复检查失败时，用 M1 临时工具组装首批构建根。
手工复核冷启动时，给 `native-root.py` 的 `assemble-bootstrap`、`assemble-wave1` 和
`seed-m2-baseline` 传 `--bootstrap-repo`，指向只含同批 25 个 M2 包和上述 4 个辅助包的签名仓。
首批工具组装后和最终根中均须验证 M1 包数为 0。
其余子包由 Make 解析实际配置及原生工具、开发依赖后选取。生成的 APK 在统一仓登记为
`userspace`，打包回执保存在工作目录的 `toolchain-packages/receipts.json`。
只有缺包或相关输入变化才重新出包。缺安装树或摘要不符时恢复同代次构建缓存，保留已验证的 M2。
AMD 主机插件由[独立配方](../../package/devel/gcc-plugin-amdgcn/Makefile)使用同版本源码和
已安装的 libgomp 构建。主 GCC 安装树内的原始 GCN 插件只用于归属核对，不重复出包。

| 生产和安装范围 | 计划包名与内容 | 依赖约束 |
| --- | --- | --- |
| M2 构建并进入核心根 | `gcc` 提供 C/C++、LTO、插件、私有 ISL 和核心开发文件，另有上述五个运行库 | 只把自举实际需要的闭包放进各层。单装应用运行库不得反向拉入编译器 |
| 用户态按需分包 | `gcc-libitm`、`gcc-sanitizers`、`gcc-gfortran`、`gcc-objc`、`gcc-objcxx`、`gcc-go`、`gcc-gm2`、`gcc-algol68`、`gcc-gnat`、`gcc-gdc` 及相应运行库 | 运行库按 SONAME 分包。开发链接、静态库、模块、头文件随对应开发包。用签名覆盖层逐个安装验证 |
| COBOL | 用户态单独打包前端，再用日常配方构建 libgcobol 和完整入口 `gcc-gcobol` | 前端只依赖核心工具链即可生成对象。晚建运行库使用正式前端和签名开发依赖，完整入口再依赖两者 |
| 日常原生配方 | `gcc-offload-nvptx`、`gcc-offload-amdgcn`、`gcc-full` | 后端带入对应的设备运行库和插件。元包只选已验收组件，不参与自举 |
| 32 位可选包 | `gcc-multilib` 聚合 i686 开发文件和匹配的运行库 | 32 位文件单独归属，主驱动只由 M2 提供。明确自举用临时文件和最终签名文件的界限 |

- 扩展 feed 的 `devel/gcc/split.py`，按安装清单分配文件，
  对照 `ipkg-install` 列出未分配、重复、丢失和主动裁剪项。公共头文件及链接只归一个包。
  各前端、插件和后端锁定配套 GCC 的实际 APK 身份，按包记录同批来源，不假设所有子包的 `-rN` 相等。
- 核对 `M2_REPO_APKS == M2_ROOT_APKS`、`M2_NON_GCC_REPO_APKS`、
  `M2_REQUIRED_PROVENANCE_KEYS`、根安装集合和历史清单校验。对可选前端同样做最终阶段来源检查。
  验证重复版本、缺包、未声明的额外包、私有链接越界和不配套的前端都会失败。
- 晚建组件使用独立源码配方，复用锁定源码，通过 `NATIVE_DEV_DEPENDS` 和 `NATIVE_TOOL_DEPENDS`
  声明签名依赖。检查 [Make 选包](../../Makefile) 和 [生产者清单](../../scripts/native_build/root/repository/producers.py)，
  确认日常构建不重跑 M2 的 `gcc`，同一 APK 只有一个生产者。
- 检查 `write_compiler_inputs()` 对新增核心工具、私有库和开发链接的覆盖。可选前端不在核心根内，
  消费方须声明相应工具和开发依赖。用只改前端载荷的夹具证明其消费者会重编，C/C++ 核心输入保持不变。

## 统一构建与验证

本节仅适用于 02 专项验收。各轮共用同一候选和固定的试装路径。每个用例记录结果后，
卸载挂载并回收已停用的测试根，再准备下一个用例。保留签名仓、安装树和审计回执。

1. 固定主仓、各 feed、实际配置、签名身份和工具版本。按[隔离预检](../native-gcc16-plan.md#隔离预检)
   比对三份配置的 M2 摘要。先解释并消除无关差异，核对 01B 到完整配置的预期变化。
2. 用既定的 router-dev 候选目录执行一次[自举与审计](../native-gcc16-plan.md#自举与审计)，按
   [01B 的交接和比较要求](01-bootstrap.md#自举与构建顺序)验证完整功能集。撤销引导挂载后继续构建，
   核对全部实际组件、前端、插件、目标运行库和双架构文件来源。最终产物不得含临时 CRT、引导二进制、宿主库或临时路径。
3. 对照 01B 列出六包保留、迁移、新增、裁剪及链接变化，逐项解释。核实正式签名 APK、三个覆盖层、
   核心根、统一仓及生产者。只装任一应用运行库不拉入编译器。新前端、Sanitizers 和 32 位开发包按需安装。
   执行一次[两轮增量](../native-gcc16-plan.md#两轮增量)，保存同一代次和零重编证据。
4. 用同批工具链构建晚建包。先在不挂载 M1 的只读根验证默认行为，再为下列用例分别安装签名依赖。
   每项记录命令、退出码、关键输出、实际 APK 身份和根摘要。移除可选包后复测 C/C++，核对没有调用宿主工具。

### 核心能力

核对 `--enable-cet`、`--with-tls=gnu2`、`--enable-decimal-float`、`--enable-libitm` 和
`--enable-libsanitizer` 的实际效果。保留无可选包和装入 `gcc-sanitizers` 的两组结果。

| 能力 | 验证方法和通过条件 |
| --- | --- |
| C/C++、并发和加固 | 运行跨共享库异常、线程、需要 libatomic 的原子操作和 OpenMP 归约。用 `-###` 检查启动对象及链接参数，分别验证默认 PIE 和原生编译参数下的 RELRO、BIND_NOW、Build ID、GNU Hash |
| LTO 与插件 | 直接链接和 slim LTO 静态归档均输出 `LTO=42`。用 `ar` 自动插件和 `gcc-ranlib` 分别索引，加载一个用同批头文件编译的 GCC 插件。另用同版本、编码已确认的 zlib 和 zstd LTO 对象各链接运行一次。[压缩等级](https://gcc.gnu.org/onlinedocs/gcc/Optimize-Options.html)变化不能证明切换了算法 |
| Graphite | 用包含可优化循环的程序启用 `-fgraphite-identity` 并检查 pass dump、私有 `libisl.so.23` 实际加载路径及结果。当前 M2 除 gconv 特例外禁止 RPATH，若需 `$ORIGIN`，同步收紧 M2 与批次审核的允许范围到指定对象和目录，测试越界拒绝 |
| CET 与 GNU2 TLS | 检查目标运行库构建参数及适用对象的 GNU property、入口指令。用共享库动态 TLS 样例检查 TLSDESC 重定位及多线程隔离。区分编译插桩与硬件强制执行 |
| C++ 回溯与时区 | `std::stacktrace` 样例获取非空栈。核实 `zoneinfo-core` 配方新增的同源 `tzdata.zi` 已安装到 `/usr/share/zoneinfo`。带数据验证 UTC、纽约冬夏偏移，缺数据时排除读取宿主目录 |
| 十进制浮点与 libitm | 移除 `--disable-decimal-float`，运行 `_Decimal64` 运算及转换。安装 `gcc-libitm` 后以 `-fgnu-tm` 运行并发事务，核对链接到本批 libitm 和最终计数 |
| Sanitizers | 替换 `--disable-libsanitizer`，分别用 ASan 越界、UBSan 未定义行为、TSan 数据竞争、LSan 泄漏样例核对诊断类型和位置。每项另跑无缺陷对照，运行库加载失败不得算作命中 |

### 语言程序

以下各行是同一批次的独立测试。只安装对应前端、工具及开发依赖，分别编译、链接、运行。
核对驱动路径、内部前端、模块、开发文件和运行库的唯一归属。

| 语言 | 最小验收程序 |
| --- | --- |
| `fortran` | `gfortran` 独立编译模块与使用方，执行数组计算和格式化 I/O，验证模块目录与运行库 |
| `objc,obj-c++` | 分别用 `gcc`、`g++` 编译 `.m`、`.mm`，调用 Objective-C 方法，混合样例还使用 C++ 对象和析构 |
| `go` | 用 `gccgo` 编译带标准库和通道通信的程序，核对 libgo，不替换现有 Go 工具链 |
| `m2,algol68` | 分别运行 Modula-2 跨模块调用和 Algol 68 数组、输出样例。记录各自的库搜索路径 |
| `cobol` | 先编译对象，再安装完整包，运行定点运算和 `XML PARSE` 样例，核实 libgcobol 到 libxml2 的依赖 |
| `ada` | GNAT 分别编译、绑定、链接含独立包和异常处理的程序，检查 `gnatls -v` 路径 |
| `d` | `gdc` 调用 Phobos 标准库并捕获异常，核对最终运行库来源 |

COBOL 先验证在核心根叠加前端后不含 libxml2，前端可独立生成对象。再用同源源码、正式前端和签名
`libxml2-dev` 晚建 libgcobol，安装 `gcc-gcobol`，分别用默认链接、`-static-libgcobol` 和显式 `libgcobol.a` 测试 XML。Ada、D 另附各自的引导工具回执、
缺工具反例、撤销挂载后的结果和路径检查。

### GPU 卸载

按 [GCC 卸载配置](https://gcc.gnu.org/install/configure.html)先验证无后端的 CPU 路径。
再用同批 GCC 源码、Newlib 和 `--enable-as-accelerator-for=x86_64-openwrt-linux-gnu` 分别构建设备后端。

- **NVPTX** 使用锁定的 NVPTX Tools。**AMDGCN** 核对 desktop 已选的 `CONFIG_LLVM_TARGET_AMDGPU=y`
  和 `CONFIG_LLVM_ENABLE_LLD=y`，从签名 `llvm-tools`、`lld` 核实实际汇编、链接能力。
  AMD 运行时核对 `rocm-runtime` 提供的 `libhsa-runtime64.so.1` 及其 `libnuma` 依赖。
  列出设备编译器、`mkoffload`、设备库和 libgomp 插件的唯一归属。
- 同一 OpenMP target 样例测试无后端、仅 NVPTX、仅 AMDGCN、同时安装四种情况。逐一显式传
  `-foffload=nvptx-none` 或 `-foffload=amdgcn-amdhsa`，从详细链接日志和设备镜像确认对应目标。
  设置 `OMP_TARGET_OFFLOAD=DISABLED` 验证 CPU 结果。仅得到正确数值不能证明生成了设备代码。
- 在装齐 AMD 插件和 ROCr、没有 `/dev/kfd` 的根中，不设环境变量也应能回退到 CPU。
  用 OpenMP 和 OpenACC 分别复核默认、禁用和强制设备模式。无设备时强制卸载必须失败。
- 对有条件验证的硬件分别设置 `OMP_TARGET_OFFLOAD=MANDATORY`，在 target 区域返回
  `omp_is_initial_device()`，要求值为零且结果与 CPU 一致。缺硬件或驱动时单列未验证项，
  不将代码生成、链接或 CPU 回退计为硬件通过。

无硬件时可交接软件结果，分别标明 NVIDIA、AMD 未验证的原因。有设备但强制卸载失败时记录故障并复测。

### 双架构

64 位保留 `/usr/lib` 和 `/lib64/ld-linux-x86-64.so.2`，32 位使用 `/usr/lib32` 和 `/lib/ld-linux.so.2`。
核对 `-print-multi-lib`、`-print-multi-os-directory`、`-print-file-name=crt1.o` 和链接跟踪。
在具备执行条件的环境分别运行默认、`-m64` 和 `-m32` 的 C、C++ 异常与线程样例。目标内核实测见 03。

使用同 SONAME 的两套库分别测试只装 64 位、只装 32 位提供者、共存、移除正确提供者和错误链接。
从打包元数据、离线 APK 求解、动态加载三层验证。错误提供者不得满足请求，移除 Multilib 后
64 位开发环境仍能工作。逐语言列出已支持的 32 位运行库，不能从 C/C++ 结果推断其他语言。

## 交接

将同一批次的修订、完整参数、来源和比较报告、M2 输入及代次、签名仓与根摘要、工具依赖、
各功能结果、未验证项和恢复路径写入[验收记录](../native-gcc16-validation.md)。
对照下表核对 `gcc-full` 和各配置的实际选包，交给 [03](03-system.md) 验证镜像和离线安装。

| 配置 | 当前 `CONFIG_PACKAGE_gcc` | 迁移后检查实际安装结果 |
| --- | --- | --- |
| router | `m` | 保留入仓能力。镜像只带应用需要的运行库，不带编译器、开发文件和卸载后端 |
| router-dev | `y` | 核心 GCC 16、常用原生开发工具、`gcc-libitm` 和 `gcc-sanitizers` 可用，不因开发工具引入整套 GPU 栈 |
| desktop | `y` | 选 `gcc-full`，纳入已验收语言、GPU 后端和 Multilib，核对安装 ISO 离线仓也能求解 |

## 可选附录

**GCC 自身的 LTO／PGO 优化实验（原 04）。** 仅在明确选择评估时运行，不阻塞系统验收。
保持目标程序的默认编译参数不变。普通自举复用本篇完整候选，用户程序的 LTO 验证始终必做。
以下不同构建模式各自消耗额外自举，单列次数和耗时。

1. **LTO 候选。** 单独启用 `--with-build-config=bootstrap-lto --enable-link-serialization=1`。
   按锁定源码生成的比较命令记录可比较对象、规范化规则和例外，故意改动一个有效对象须能检出。
   默认审计仍要求普通模式的空 `BUILD_CONFIG`。
2. **PGO 候选。** 在 PGO 专用的固定目录运行 `make profiledbootstrap`，记录插桩构建、训练命令、非空反馈数据、
   消费反馈的编译日志和 `stagefeedback` 到安装目录的来源对照。缺失或混用其他批次的反馈必须失败。
   如拟组合 LTO 与 PGO，组合本身也要独立通过。比较报告、清单验证和重放入口按明确模式分派。
3. **决定默认值。** 固定主机、源码、配置、并行度和缓存条件，记录自举耗时、峰值内存及磁盘占用。
   用相同 C、C++、LTO 工作负载交替测量各组编译和链接时间，至少三轮，保留原始值、中位数与波动。
   功能或来源审计失败、编译性能回退或收益无法复现时，继续用普通自举。

各实验模式的输出相互隔离，同一模式重试复用原路径。分别核验比较报告、来源、签名包及两轮复用。用故障测试证明模式混用会失败，
复跑核心、语言、卸载和双架构用例。未尝试的模式写明未评估。
若决定更换正式工具链，先重新核验受影响的包、系统和镜像，再更新验收结论。
