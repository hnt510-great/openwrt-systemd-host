# x86/64 内核使用自举 GCC 原生编译实施计划

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

新构建可选用 [M12 通用 amd64 内核](../../native-kernel-m12.md)。
下文的独立驱动包和旧路径对应早期里程碑。

已于 2026-12-10 实施。三个原生 profile（router、router-dev、desktop）使用签名 M2 工具链，在只读 `native-root` 沙箱中编译 Linux 内核、树内与树外模块，以及随内核头文件交付的 Kbuild helper。**内核仍在全量用户态之前构建**。M2 和基础构建根就绪后，只提前准备 Kbuild 实际使用的工具和开发包。desktop 选择的 LLVM 继续服务于用户态配方。

## M11 实施后的入口

日常构建由主仓库按同一份有效配置调度。内核阶段生成独立选择和依赖文件，
使用 native-host 和签名工具批次。持久资产与编译缓存分开管理。
参见[现行构建指南](../../local-build.md)和[M11 验收记录](../../native-build-m11-validation.md)。

## M11 之前的构建顺序与职责

| 顺序 | 执行位置 | 工作与交付物 |
| --- | --- | --- |
| 1 | 顶层 Make、`native-bootstrap.py` | 扫描元数据，归一化本轮配置，准备签名 M2、用户态 UAPI 头文件和 `native-root`。 |
| 2 | 既有原生用户态构建流程 | 准备工具批次的工作区，构建缺失或输入已变的工具 APK，核对基础根与 overlay 中 Kbuild 将使用的包。正式构建据此选定 sequence。 |
| 3 | 外层 Track 1 Make、内层 Kbuild 沙箱 | 外层沿用隔离的 `kernel-tree` 做源码准备、OpenWrt 配置合成和补丁应用。Kbuild 在沙箱里用 M2 GCC 和 GNU binutils 生成实际的 Linux `.config`、`bzImage`、模块、BTF 和 helper。 |
| 4 | 外层 Track 1 Make、`native-host` | 沿用现有固件与微码处理、裸机 GRUB、头文件归集、模块分包和 APK 签名。验证产物、写入或复用 `kernel-manifest.json`，再同步 Track 1 APK 到统一仓。 |
| 5 | 用户态 Make、离线制镜 | 按当前流程消费已签名 Track 1 包。用户态编译完成后，`world` 组装镜像，`rolling-packages` 提供滚动包。 |

现行 `native-prep-world` 已按“bootstrap → Track 1 → 用户态工作区”调度。实施时扩展前两个步骤之间的工具准备，并让独立的 `make kernel-tree` 使用同一个入口。`iptables` 继续读取本轮内核生成的真实配置，`dnsmasq-full` 等配方的构建 overlay 继续使用真实 kmod 依赖。[构建准备](../../../include/native-prep.mk) · [独立构建入口](../../../include/toplevel.mk) · [iptables 配方](../../../package/network/utils/iptables/Makefile)

本期保留 Track 1 外层的 `tools/install`、`toolchain/install` 及 GRUB、微码的 host 配方。它们供外层 Make 使用，Kbuild 的编译器、头文件、库和二进制工具均取自沙箱。整套宿主工具的裁剪可在内核迁移验收后单独评估。[Track 1 驱动](../../../scripts/native-kernel-track.py) · [M5.1 产物契约](native-userspace-m5/m5.1-full-kernel-and-kmods.md)

## 已有实测依据

2026-12-10 使用本工作树的 Linux 7.3.8 源码及已签名 APK，在临时工作目录完成以下探针。

- 只读根提供 M2 GCC 15.3.0、GNU binutils 2.46.1 和目标 glibc 2.44。沙箱内重新编译的 `fixdep`、`objtool` 均可执行。`objtool` 的编译器标识为 `OpenWrt GCC 15.3.0 native-m2`，对新编目标文件执行 `--stackval` 成功。
- `pahole` 1.31 从 GCC 生成的 `fixdep` DWARF 提取了 2827 字节 BTF，GNU `objcopy` 将其写入 ELF 的 `.BTF` 段。新编 `objtool` 的直接 `DT_NEEDED` 包括 `libelf.so.1`、`libgcc_s.so.1`、`libc.so.6`，对应仓中签名包 `libelf1`、`libgcc1`、`libc`。
- 使用当前签名索引和基础根的 APK 数据库，排除账本里的全部 303 个 Track 1 包，并排除 `clang`、`lld`、`llvm-tools` 后，`pahole elfutils-dev libbpf-dev rsync cpio kmod` 的离线安装模拟成功。`libbpf-dev` 是编译 `pahole` 的开发依赖。该模拟只验证已有 APK 的可安装性。从空工具仓生成它们以及完整内核、外部模块和 VM 启动，均属后文待验收项目。[pahole 配方](../../../package/devel/pahole/Makefile) · [libbpf 配方](../../../package/libs/libbpf/Makefile)

同日用现有 `.packageinfo`、基础根 manifest 和三份 profile 分别生成定向 Make 依赖图。`pahole`、`elfutils-dev`、`rsync`、`cpio`、`kmod` 的生产者及其依赖均可在 Track 1 和 LLVM 之前调度。另有两个临时目录探针复现了现行代码的行为。

- 父进程持有 checkout 锁时，经 Track 1 的 `run_logged()` 启动子进程，再以非阻塞方式申请同一把锁，得到 `BlockingIOError`。按默认阻塞模式接入 `native-run.py` 会使父子进程互等。修复点在步骤 2。[Track 1 驱动](../../../scripts/native-kernel-track.py) · [checkout 锁](../../../scripts/checkout-lock.py)
- 使用模拟的已发布第 94 代，仅修改临时配置的 `CONFIG_KERNEL_CFLAGS`。本地复用检查所用的配置签名发生变化，现行 `kernel_inputs_sha256` 却相同，`plan_kernel()` 仍选择 94。步骤 4 统一两处的比较依据。[Track 1 复用](../../../scripts/native-kernel-track.py) · [发布选代](../../../scripts/native-release.py)

## 实施步骤

### 1. 在 Track 1 前准备签名工具

- 从同一份 `.effective.config` 和 `.packageinfo` 生成内核工具的定向构建目标。当前 BTF 路径使用 `pahole` 和 `elfutils-dev`。`headers_install` 使用 `rsync`。按启用步骤加入 `cpio`、`kmod` 等工具。编译这些工具时，由既有 `NATIVE_DEV_DEPENDS`、`NATIVE_TOOL_DEPENDS` 及包依赖规则展开各自的依赖。例如，准备 `pahole` 要先满足 `libbpf-dev` 和 `elfutils-dev`。[内核配置与 headers_install](../../../include/kernel-defaults.mk) · [配方构图](../../../scripts/package-metadata.pl)
- 在顶层 checkout 锁内，bootstrap 完成后先为工具批次调用 `prepare_workspace(..., kernel_manifest=None)`。从本轮签名仓恢复 ABI 和 pkginfo，用 `package-metadata.pl --selective`、基础根 manifest 和本轮扫描结果生成批次的 `.packagedeps`。Track 1 验签入仓后，`world` 和 `rolling-packages` 再按原流程用本轮内核 manifest 准备全量用户态工作区。[工作区准备](../../../scripts/native-root.py) · [现有调度](../../../include/native-prep.mk)
- 在批次专用的配置副本中补选工具，保留 profile 的功能选项。历史 `make_batch()` 会清除全部 `CONFIG_PACKAGE_*` 并启用所选配方的所有子包。这里只复用它直接调用内层 Make 的方式，按定向图运行所需的 `package/…/compile`。工具批次的配置、依赖图和安装清单与制镜工作区分开保存。`kernel-tree`、`world` 和 `rolling-packages` 共用这段前置准备。[bootstrap 批次](../../../scripts/native-bootstrap.py) · [顶层入口](../../../include/toplevel.mk)
- 复用 `write_overlay_tool_inputs()`、签名索引、生产者账本及 `overlay_install_unified()`。从指定的 `NATIVE_ROOT_DIR` 和 `NATIVE_REPO_DIR` 解析工具，在实际安装结果中核对包身份与摘要。隔离构建使用其指定仓。交互式 `native-run.py --overlay-pkg` 会附加默认统一仓，不能直接作为隔离仓的实现。冷构建须能在没有历史内核 APK 和 manifest 的情况下完成这一批工具。[overlay 解析与安装](../../../scripts/native-root.py) · [沙箱运行器](../../../scripts/native-run.py)

### 2. 将 Kbuild 调用接入只读原生根

- 先接通锁与并行控制。外层 Track 1 的工作目录是隔离的 `kernel-tree`，传给 runner 的 `--repo` 应指向顶层持锁的真实 checkout。在 `run_logged()` 及中间启动子进程的 Python 调用中，沿用 `native-pkg.py` 的做法，用 `inherited_lock_matches()` 核对该 checkout 的锁，再用 `pass_fds` 将已验证的描述符传到 `native-run.py`。锁在沙箱外处理。沙箱内的 Make 复用现有 jobserver FIFO 映射，无 FIFO 时沿用本轮分配的并行度。[Track 1 启动子进程](../../../scripts/native-kernel-track.py) · [锁继承与 FIFO 解析](../../../scripts/native-pkg.py) · [沙箱运行器](../../../scripts/native-run.py)
- 在 `NATIVE_KERNEL_TRACK=1` 的 Kbuild 调用处复用 `native-run.py`。把同一工具 overlay 用于 Kconfig 探测、`headers_install`、`vmlinux`、`bzImage`、树内模块和 helper。固定 `CC=gcc`、`HOSTCC=gcc`、`HOSTCXX=g++`，链接、汇编和对象处理使用沙箱内的 GNU 工具。将 Make 展开的 `CROSS_COMPILE`、`HOSTCFLAGS`、链接参数、`PKG_CONFIG_LIBDIR` 和绝对路径逐项适配到沙箱。保留本轮内核配置、架构、优化选项、可复现时间戳和并行度。[Kbuild 参数](../../../include/kernel.mk) · [模块与镜像环境](../../../include/kernel-build.mk)
- 外层先在隔离的 `kernel-tree` 中准备源码，再只向沙箱映射所需的 Linux 工作树、外部模块工作树和符号文件。使用稳定的 `/work` 路径，给实际输出目录写权限。整体挂载 checkout 会暴露其下的签名私钥。应按所需子目录绑定，并在沙箱内检查私钥路径不可见。宿主 staging 的编译器和库也应排除在编译搜索路径之外。[隔离工作树](../../../scripts/native-kernel-track.py) · [绑定规则](../../../scripts/native-run.py)
- 核对每个已选树外模块的真实 Make 调用。`button-hotplug` 经 `KERNEL_MAKE` 编译。`mac80211` 自行展开 `KERNEL_MAKEOPTS`，其 `allnoconfig` 和 backports 编译都要接入同一沙箱。把 `M=`、`KLIB_BUILD`、`KBUILD_EXTRA_SYMBOLS` 等路径映射到同一代源码与 `Module.symvers`。外层继续从现有位置归集和签名 APK。[button-hotplug](../../../package/kernel/button-hotplug/Makefile) · [mac80211](../../../package/kernel/mac80211/Makefile) · [分包挂钩](../../../include/package-pack.mk)

### 3. 使 headers 包携带真实的 helper 运行依赖

- 在 `kernel-bundle.py` 打包已暂存的 `linux-headers-<release>` 时，检查允许交付的 ELF helper 的实际 `DT_NEEDED`，用统一签名仓的 SONAME provider 生成 APK 依赖。对已测 `objtool` 应能解析到 `libelf1`、`libgcc1`、`libc`。复用仓库现有 ELF 解析逻辑，保留 `kernel-dev-headers` 对同代 headers 的精确依赖。[headers 归集](../../../package/custom/kernel-dev-headers/Makefile) · [bundle 打包](../../../scripts/kernel-bundle.py) · [ELF 元数据](../../../scripts/elf-abi.py)
- 扩展 `native-image.py` 的 `audit_kbuild_helpers()`，以实际签名 provider 的版本定义校验每个版本需求，包括 `GLIBC_*`、`ELFUTILS_*` 和 `GCC_*`。保留 helper 路径名单、x86_64 架构、解释器、RPATH/RUNPATH 和构建路径泄漏检查。缺少 provider、符号版本不满足或出现未经批准的直接依赖时，审计报出具体 helper 和库。用一次性目标根离线安装交付的 headers，运行 helper 并编译树外模块。[镜像审计](../../../scripts/native-image.py)

### 4. 让构建、代次规划和增量复用使用同一份输入

- 让 `plan_kernel()`、`check_kernel_reuse()` 和 Track 1 生成 manifest 时共用一个输入计算函数。在现有源码与规则摘要上合入归一化配置中的内核及 backports 选项、选中包名及其 `source_path` 和 `variant`、实际生效的 Kbuild 参数（含 `CONFIG_KERNEL_CFLAGS` 和 `CONFIG_EXTRA_OPTIMIZATION` 展开的部分）、沙箱适配规则及工具身份，生成 `kernel_inputs_sha256`。计算这个摘要时剔除 `CONFIG_OPENWRT_KERNEL_SEQUENCE` 及由它派生的 release，使选代前后可直接比较。选定后将 sequence 和 release 单独写入 manifest，本地复用时也须核对这两项。[配置签名、选包与指纹](../../../scripts/native-kernel-track.py) · [Kbuild 参数来源](../../../include/kernel.mk) · [发布选代](../../../scripts/native-release.py)
- 编译器复用 `write_compiler_inputs()`。对 Kbuild 用到的其他工具、开发包及其实际加载的库，从基础根 manifest 和已安装的 overlay 逐包核对版本、APK 身份和摘要。例如当前启用 `CONFIG_KERNEL_XZ=y`，基础根的 `xz` 和它使用的 `liblzma` 会参与生成 `bzImage`。`overlay_packages` 只列出相对基础根有变化的包，须从根内补齐其余实际输入。显式控制 `objtool` 的可选库探测，将启用的库纳入指纹。manifest 记录 GCC 标识、目标三元组和相关 APK 摘要。根的 `generation_id` 和全仓索引可用于验签溯源，选代只比较上述构建输入。[编译器输入](../../../scripts/native-bootstrap.py) · [overlay 安装记录](../../../scripts/native-root.py) · [内核压缩配置](../../../target/linux/generic/config-7.4)
- 正式构建先归一化配置并完成工具批次，再由 `plan_kernel()` 选定 sequence，用带该 sequence 的最终有效配置执行 Track 1、用户态构建和制镜。首次从宿主 GCC 迁移时分配新代次。只读 `--explain-kernel` 在工具证据不足时列出缺项。`--allocate-rebuilds` 重建工具 APK 后，重新解析实际工具身份，在下一次 Track 1 编译前完成选代。旧账本仍可读取和验签，已发布 APK 保留原身份。[发布驱动](../../../scripts/native-release.py) · [代次复用](../../kernel-generation-reuse-plan.md)
- 将输入摘要接入 Kbuild、树外模块和 headers 的 stamp。即使工具路径、命令行和旧对象时间戳相同，编译器或工具身份变化也应使受影响的对象、helper 和暂存 headers 重建。首次迁移可使用新工作目录，在验签后启用结果。输入和代次均匹配时，复用已验证的 manifest、包集合、内核与 GRUB 摘要，直接同步统一仓。[Kbuild 增量规则](../../../include/kernel-defaults.mk) · [统一仓导入](../../../scripts/native-kernel-track.py)

## 验收与记录

以下项目均在实施后执行。各 profile 使用独立输出目录，保留根 `.config`、私有覆盖层和已有可信构建资产。正式发布与物理设备部署沿用独立授权流程。[本地构建指南](../../local-build.md) · [发布就绪门槛](../../publication-readiness.md)

| 项目 | 验收证据 |
| --- | --- |
| 冷构建与入口 | 分别从 `make -j16 kernel-tree` 和默认 `make -j16` 启动。每次使用新的 `NATIVE_WORK_DIR`、`NATIVE_KERNEL_DIR`、`NATIVE_REPO_DIR`、`NATIVE_IMAGES_DIR` 和独立根及其 manifest（可复制可信底座）。起始工具仓为空且无历史 Track 1 产物。日志应显示工具批次完成、Track 1 验签入仓，以及默认构建随后消费这些包。`rolling-packages` 走相同准备路径。复跑持锁子进程探针，核对 runner 继承同一 checkout 锁，并在 FIFO 可用时与外层 Make 共用 jobserver。 |
| 独立制镜 | 保持本轮输出目录覆盖参数，以 `make images NATIVE_CONFIG="$NATIVE_WORK_DIR/tmp/.effective.config"` 离线制镜（`NATIVE_WORK_DIR` 取本轮工作目录的绝对路径）。该文件应是选代后全量构建所用的有效配置。核对镜像 manifest 的配置摘要和 kernel sequence，desktop 同时验证安装 ISO 的代次检查。[独立制镜入口](../../../include/toplevel.mk) · [镜像校验](../../../scripts/native-image.py) |
| GCC 与内核产物 | 三个 profile 都核对沙箱编译记录、最终 Linux `.config` 的 `CONFIG_CC_IS_GCC=y`、`CONFIG_CC_VERSION_TEXT`，以及剥离前模块与 helper 的 M2 GCC 标识。验签 Track 1 包，比较 `bzImage` 与已签名包中 `vmlinuz` 的 SHA-256。按配置与 manifest 核对 kmod 集合及所选树外模块的 release，当前基线为 277 个 kmod。 |
| 内核与模块 BTF | 三个 profile 均启用 `CONFIG_KERNEL_DEBUG_INFO_BTF_MODULES=y`。检查构建所得 `vmlinux` 的非空 `.BTF`，再从验签后的 `linux-image-<release>` APK 解出一个本轮选中的树外模块（如 `button-hotplug.ko`），用 `readelf -SW` 确认最终交付的 `.ko` 含非空 `.BTF`，并核对其 vermagic 中的 release。[模块归集](../../../scripts/kernel-bundle.py) |
| headers 与 ABI | 在全新一次性目标根里从同一签名仓安装 GCC、`kernel-dev-headers` 和对应 headers。验证三种实测库的解析、`objtool --stackval`，并编译最小 `hello.ko`。负例覆盖漏装 provider、超出目标库的符号版本、非法解释器及 RPATH。 |
| 增量与发布预判 | 分别测试首次迁移、只改 `CONFIG_KERNEL_CFLAGS`、只替换实际使用的基础根 `xz`，以及变更 GCC 或 `pahole`。相对于模拟已发布代次，各例应预判新代，实际选代与重编结果相符。输入相同、只更新无关用户态包、或只刷新根内无关包时，应复用原代次及 APK 摘要。协调发布 `--dry-run` 使用隔离仓副本，并将预检策略的 `ssh_target` 指向测试 VM。[发布流程](../../lan-apk-feeds.md) |
| VM 启动 | 用 router-dev EFI 镜像启动一次性 QEMU/KVM，核对 `uname -r`、`/proc/version`、`kernelctl check` 和 `/sys/kernel/btf/vmlinux`。用客体内同代 headers 编译、加载并卸载 `hello.ko`，验证 headers 与模块 ABI，复跑网络检查。当前 headers 文件清单省略了 `vmlinux`，Linux 7.3 的 `scripts/Makefile.modfinal` 在这种情况下会跳过模块 BTF 生成，模块 BTF 以交付包检查为准。需要验证 daed 的 BTF 加载时，使用已选入 daed 的 desktop 镜像运行专项测试。[headers 文件清单](../../../package/custom/kernel-dev-headers/Makefile) · [网络验证](../../../scripts/test-image-network.py) · [daed 验证](../../../scripts/tests/test-daed-vm.py) |

源码回归优先扩展已有的 [内核输入测试](../../../scripts/tests/test-kernel-build-inputs.py)、[bundle 测试](../../../scripts/tests/test-kernel-bundle.py)、[沙箱测试](../../../scripts/tests/test-native-run.py)、[镜像审计测试](../../../scripts/tests/test-native-image.py) 和 [发布测试](../../../scripts/tests/test-native-release.py)。实施记录应分别列出源码测试、隔离构建、VM 与发布模拟结果，并与此前 GCC 14.4 客体构建的历史验证记录分别保存。[历史验证记录](native-kernel-build-validation.md)


## 2026-12-10 实施验证

本轮验证的临时工作区、日志和回执已清理。下文保留验证结果和镜像摘要。

router 使用独立的工作区、空统一仓、单独的 Track 1 目录以及已有可信根的副本。

- 工具批次从签名 M2 和基础根启动，定向 Make 构建了 pahole、elfutils-dev、rsync、cpio 和 kmod。工具 overlay 成功安装。
- Kbuild 生成的 Linux 7.3.8 配置记录 `CONFIG_CC_IS_GCC=y`、`gcc (OpenWrt GCC 15.3.0 native-m2) 15.3.0` 和模块 BTF。GCC 目标为 `x86_64-openwrt-linux-gnu`。本轮 vmlinux 的 .BTF 大小为 0x587bfa，暂存的 button-hotplug.ko 经剥离后仍有 0x33a 字节 BTF。
- 把本轮编出的 12 个 helper 放入独立签名测试 APK，从实际 ELF 解析出 libc、libelf1 和 libgcc1。使用隔离仓中的签名 provider 检查 helper 的解释器、直接依赖、符号版本和构建路径，12 项通过。
- router 的 Track 1 已验签并同步到隔离仓，共 303 个 APK，含 277 个 kmod。内核 release 为 `7.3.8-1-openwrt`，bzImage 与包中 vmlinuz 的 SHA-256 均为 `017346bf0236f55666ed74b4e0fe2d51760c106948ab1dd6643ce62098cedc12`。签名的 linux-image 中 button-hotplug、cfg80211、mac80211 和 iwlwifi 均保留非空 BTF，vermagic 均与 release 一致。
- 独立执行 `--verify-only` 通过。使用相同工具记录和有效配置调用复用检查，也通过了产物验证。用真实 router 选包和工具记录模拟已发布第 94 代，不改输入保留 94，只改 `CONFIG_KERNEL_CFLAGS` 得到 95。
- 最终签名 headers 的直接依赖为 libc、libelf1、libgcc1。使用隔离仓在可信根的一次性 overlay 中安装该 headers 和 kernel-dev-headers，编译 hello.ko，并成功运行 objtool 的栈检查。hello.ko 的 vermagic 为本轮 release。产物包不含 vmlinux，此次外部编译按 Kbuild 设计跳过模块 BTF。
- Checkout 锁回归测试由持锁父进程启动 Track 1 子进程并非阻塞申请同一 checkout，成功。另用隔离基础根和本轮 overlay 检查沙箱，宿主与沙箱中的 jobserver FIFO 设备号和 inode 一致，Make 收到 FIFO 地址。签名私钥的宿主绝对路径在沙箱和私有 PID 命名空间的 /proc/1/root 下均不可见。
- mac80211 的第一次 allnoconfig 因调用 yacc 失败。签名基础根提供 GNU Bison 和 Flex，配方现将二者作为 backports 的 YACC 和 LEX。版本解析使用内核实际报告的主、次版本。重建日志显示 Bison 成功生成解析器，随后 cfg80211、mac80211 和 iwlwifi 完成编译和 BTF 生成。
- 源码回归通过内核输入（14 项）、bundle（8 项）、沙箱（6 项）、镜像审计（12 项）及发布（9 项）共 49 项测试。
- desktop 独立冷工具仓的 Track 1 已构建并通过独立验签。release 为 `7.3.8-92-openwrt`，共 303 个 APK、277 个 kmod，bzImage 的 SHA-256 为 `4bfb62ff815752919f6ea3b2da64586cea253b361e495024eb07915927b784f2`。统一仓的镜像审计检查了 387 个内核模块 ELF、541 个 GRUB 模块 ELF 和 12 个 headers helper。
- desktop 用本轮签名 headers 生成用户态 Make 依赖图时，首次遇到 libelf1 无法定位配方。生成器现复用 ABI-Version 对应关系，将签名依赖解析为实际生产配方。签名包本身保留 libc、libelf1、libgcc1 三项依赖。真实 desktop 元数据已成功生成构建图，包含 ABI 包名和虚拟 provider 的元数据回归共 6 项通过。
- router-dev 首轮从空仓运行默认 make，已生成 bzImage 和模块。编译期间上项生成器发生变更，Track 1 校验按设计拒绝为该次构建写入 manifest。以修正后的输入从同一默认入口重新构建。
- router-dev 镜像生成后，网络和模块探针可在同一次 VM 启动中运行：`python3 scripts/test-image-network.py --image <efi.img.gz> --work-dir <新测试目录> --kernel-manifest <kernel-manifest.json>`。测试回执在模块完成编译、加载和卸载后记录对应 release。
- router-dev 默认 make 的重试已完成 Track 1 并导入签名 APK，随后开始用户态包编译。独立 --verify-only 通过，release 为 `7.3.8-1-openwrt`，303 个 APK、277 个 kmod，bzImage SHA-256 与 router 相同。desktop 离线仓另外从源码生成了缺少的 swig 和 openwrt-build-deps 两个签名 APK，并完成了它们的配方依赖构建。
- desktop 的独立 `make images` 通过。隔离 checkout 使用与主树相同提交的 luci-theme-argon 子模块。镜像配置 SHA-256 为 `4e9d1913585e8a51f659be7a6d8aa92a1437630227e5d94515508122d8f9dd9d`，共安装 1528 个包。EFI 镜像与安装 ISO 文件均独立复算 SHA-256，与镜像 manifest 一致。ISO 的 /boot/vmlinuz 实际提取后 SHA-256 为 `4bfb62ff815752919f6ea3b2da64586cea253b361e495024eb07915927b784f2`，与第 92 代 bzImage 完全一致。用户态使用已有签名仓副本及本轮配方构建产物。
- router-dev 从空仓启动的默认 make 已完成用户态构建和 EFI 制镜，安装 379 个包，内核为 `7.3.8-1-openwrt`。另用独立仓副本和本轮签名内核制作的 router-dev 镜像（SHA-256 为 `5e535855aaf1d35a64bb4a0fa11272f93e310fa6c320b88feb141421ad50a8f9`）已在 QEMU/KVM 启动。客体通过 kernelctl、运行内核 BTF、同代 headers 编译及 objtool 检查，成功加载、卸载模块。双虚拟机的 9 项网络与服务检查均通过。
- 默认空仓构建完成后，再从该次有效配置和该次签名仓执行独立 make images。产物 SHA-256 为 `631daf81e098ff2ead984fbeb29263351e4a38fce8b3933907a380c3e391b783`，配置 SHA-256 为 `83e6e04e2a0c0c2f521b88ed15070fa82ab7fbbc244eab7ec874cf4b4c2caa60`。用这个确切镜像重复双 VM 验证，9 项网络及服务检查、内核模块编译加载卸载均通过。
- 以真实 router-dev 第 1 代 manifest 作为隔离的已发布基线，仅修改 `CONFIG_KERNEL_CFLAGS` 为 `-fno-tree-vectorize`。正式选代函数预判第 2 代；将已验证的第 1 代树迁移到独立目录后从 make kernel-tree 重编。产物 release 为 `7.3.8-2-openwrt`、bzImage SHA-256 为 `0694797593618264b95e8efd938ac1342792cfda57a196a3800ec9bb75b88c66`。实际代次和预判一致。
- 实际协调发布 dry-run 通过，使用 desktop 隔离仓、临时发布目录和仅指向一次性 KVM 客体的 SSH 配置。客体从临时候选目录读取两份签名索引。安装可解性、升级模拟、预检前后基线复核均通过，结果为 `simulation=passed`、`sequence=92`、`active=null`。新镜像首次事务前可能尚无 APK 锁文件，预检现在按 kernelctl 的方式打开同一把可创建的锁，取得共享锁后才读取数据库。预检回归 43 项通过。
- 使用实际配方和开发签名构建 xz 5.8.5-r2 和 pahole 1.31-r2，分别与 r1 对照。xz 的两份基础根各装 121 个包，仅 xz 身份不同；pahole 组的 overlay 也只有 pahole 身份变化。分别用这两组实际工具记录预判第 2 代并执行增量重编，两轮均通过 Track 1 验签：release 均为 `7.3.8-2-openwrt`，各有 303 个 APK、277 个 kmod。它们是隔离的独立实验，正式仓没有分配该代次。GCC 包身份改变另有选代回归。
- 原 router-dev 仓完成全部用户态构建后，再对同一配置执行 make kernel-tree，命中复用。303 个已验签 APK 和完整 manifest 与复跑前逐字节一致。最终源码回归覆盖内核输入、bundle、沙箱、镜像、选代、元数据和升级预检，共 98 项通过。
- 在含实际 xz r2 的基础根副本中仅加入与 Kbuild 无关的签名 swig 包，根从 121 个包变为 122 个。工具输入记录逐字节相同，make kernel-tree 实际复用了第 2 代的 303 个签名 APK。router-dev 的 rolling-packages 也通过同一准备入口复用了已验签的第 1 代，并完成滚动构建清单。
- desktop daed 专项在本轮 EFI 镜像的 KVM 客体上运行，28 项全部通过，覆盖内核 BTF、TCX 挂载、直连和代理流量、清理、重启恢复。
- router 独立 make images 通过；用户态使用空仓 router-dev 构建所得的签名包副本，并导入 router 本轮签名 Track 1。镜像安装 225 个包，release 为 `7.3.8-1-openwrt`，镜像 SHA-256 为 `ff71d3e6b47b9454ac15eba3df504d73d6d1707b9a8f3334be655cd201386e08`。镜像、有效配置的实际摘要均与 manifest 一致。

## 第 95 代正式发布与实机启动（2026-12-10）

沿用 desktop 全量配置执行 `./scripts/build-and-publish.sh --rolling -j16`，正式仓从第 94 代升至第 95 代。批次 `native-f1uy0gne` 首次发布 `7.3.8-95-openwrt`，编译器为 M2 GCC 15.3.0，Track 1 共 303 个签名 APK，其中 277 个为 kmod。发布 manifest 中的 bzImage SHA-256 为 `abf455fab8f26ffe1fbc91c5c50bb3aa7be1de45e4a88ff0f54eae17f8fcca8f`。实机升级模拟和发布前基线复核均通过；发布后经 HTTP 取回的用户态、内核索引摘要均与发布文件一致。

实机于 18:43（UTC+8）从第 93 代启动到第 95 代。`uname -r` 返回 `7.3.8-95-openwrt`，`kernelctl check` 通过，WAN 已上线。旧内核关机时，Windows SMB 共享先于 Frigate 卸载，用户级 systemd 在两分钟后超时强杀剩余进程。提交 `c21f900a52` 修复了关机顺序。KVM 已验证容器停止、CIFS 卸载、最后关闭存储虚机的顺序；实机已在线安装修复包，修复后的物理关机顺序待下次重启核验。[存储关机验证记录](../../podman-systemd-validation.md#vm-backed-storage-and-rootless-shutdown-on-2026-12-10)
