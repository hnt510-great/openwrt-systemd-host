# M11　统一原生构建系统与回收构建空间

**状态：已切换。** 2026-12-12 的原始计划和清单保留供复盘。
实际完成范围见 [M11 验收](native-build-m11-validation.md)，当前内核选择见
[M12](native-kernel-m12.md) 和[构建指南](local-build.md)。

## 目标和边界

沿用 [M10 构建与发布基线](archive/native/native-userspace-build-redo-plan.md#m10-status) 和[内核原生编译成果](archive/native/native-kernel-build-plan.md)。内核已有 M2 GCC 和只读原生沙箱。M11 把外层配置、工具准备、Make 调度和产物管理统一到主仓库，取消日常构建用的第二个 TOPDIR。保留内核独立的依赖顺序、签名批次、代次判断和校验。

先回收最占空间的用户态临时依赖，再迁移内核。默认保留增量对象。只有显式深度清理才牺牲下次编译速度。三份配置均通过构建、制镜和一次性 VM 验证后才切换默认路径。正式发布、调度任务和物理设备部署不在本计划内。

### 空间基线

本机工作区抽样，单位 GiB。父目录与子目录不可相加。Btrfs 启用了 zstd 压缩，`du` 统计会受到硬链接和共享数据块影响。

| 对象 | du | compsize 的 Disk Usage | 优先处理 |
| --- | ---: | ---: | --- |
| native 整体 | 196 | 69 | 分开统计缓存和临时文件 |
| 其中 build_dir | 96 | 未单测 | 先保留当前版本及编译对象 |
| 其中 pkg-state 下 512 个 overlay/upper | 94 | 39 | 结束使用后释放 |
| 其中 staging_root | 6.9 | 未单测 | 保留安装状态，先确认消费者 |
| kernel-tree 整体 | 16 | 5.2 | 去掉独立宿主工具和临时副本 |
| 其中 linux-x86_64 | 9.7 | 未单测 | 默认保留 Kbuild 增量对象 |

普通包覆盖层的目标降幅至少 90%。按本机样本，默认模式预计减少约 85～105 GiB 的 `du` 占用，实际可用空间增量单独报告。更换目录名、把数据移至其他挂载点或删除验证副本均不计入架构收益。

## 目标布局与接口

| 用途 | 默认位置与约束 |
| --- | --- |
| 宿主工具、自举编译器、只读根 | 沿用 `build_dir/native-host`、`native-m2`、`native-root` 与根清单 |
| 统一工作区 | `NATIVE_WORK_DIR=build_dir/native`。共用 tmp、pkg-state、staging_dir、staging_root |
| 可重建对象 | 工作区下 `build_dir/linux-x86_64/` 容纳内核及外部模块，其余配方沿用现有目录 |
| 工具批次 | 工作区下 `kernel-tools/`，保留独立工具选择、闭包记录和只读 overlay |
| 内核资产 | `NATIVE_KERNEL_DIR=$(NATIVE_WORK_DIR)/kernel`，含 config、assets、logs 和 kernel-manifest.json |
| 统一仓和镜像 | 沿用 `NATIVE_REPO_DIR`、`NATIVE_IMAGES_DIR`，不更改发布目录和频道 |

顶层 `make`、`make rolling-packages`、单包、`make images` 和 `make kernel-tools` 保持原有语义。新增 `make native-kernel`，原 `make kernel-tree` 指向同一准备目标。保留脚本的 `--verify-only`、`--migrate-from` 和显式路径覆盖。Make、Python、制镜、发布统一按命令行、环境、默认值的顺序解析路径，显式 `NATIVE_KERNEL_MANIFEST` 优先。所有路径以仓库根为相对基准。

## 实施顺序

每个编号对应一个可独立审查和回退的提交。先完成 M11.0。M11.1 可独立启用。M11.2～M11.6 使用隔离输出验证，M11.7 通过前旧路径保持默认。每阶段记录实际提交、验证结果、未覆盖项和下一阶段的进入条件。

### M11.0　锁定对照组

- [ ] **0.1 记录输入。** 记录主仓与各 feed 的提交、工作树差异、profile、有效配置摘要、M2 和根 generation、公钥指纹。记录现有内核输入摘要、实际 Linux 配置、release、sequence、vermagic、工具闭包、APK 名称与变体、镜像和 GRUB 摘要。只保存公开校验信息。
- [ ] **0.2 定义测量方法。** 同一 profile、源码、并行度和文件系统分别测首次构建、连续两次无变化构建、单包重编、清理后制镜。记录耗时、实际执行的编译目标、仓库变化和峰值空间。用 `du -x -B1 --max-depth=1` 分层统计、`df -B1` 记录空闲量，有条件时补充 `compsize -x`。峰值从构建开始每 30 秒采样，记录同盘其他写入。
- [ ] **0.3 隔离输出。** 对照组只读复用已有可信资产。候选组按 profile 分配独立 work、kernel、repo、images、root 和 root manifest，共用已验证的 M2、下载缓存和匹配的宿主工具。需要更新宿主工具时用独立 host 输出，沿用受控签名身份。不得把生产仓或私有覆盖层复制到报告。
- [ ] **0.4 固定验收记录。** 新建 `docs/native-build-m11-validation.md`，每行包含版本、profile、场景、执行命令、前后占用、用时、重编目标、产物摘要、结论。源码、构建、VM、物理机分栏，未运行项明确标注。

**通过条件**　能从记录复原对照输入和各项测量口径。现有配置、已签名产物和发布指针未变。

### M11.1　回收用户态包的临时覆盖层

- [ ] **1.1 列出消费者。** 从 [原生配方适配层](../include/native-package.mk) 的 `Native/RefreshOverlayForBuild` 追到准备、配置、编译、安装、分包和回执生成。检查 feeds 中直接调用 `NATIVE_PKG_RUN` 的打包钩子。需要沙箱的单独重打包路径也必须能按需恢复依赖。
- [ ] **1.2 记录所有权。** 在现有 `overlay_install_unified` 中为普通 `--build-only` 层写入工作区、配方、变体、根代次和本次安装标识。沿用 `tool-sources.json` 保存的签名依赖信息。无额外依赖的 ro-bind 模式不创建 upper。M1、M2 实验、自举和 kernel-tools 不进入回收列表。
- [ ] **1.3 在正确时点释放。** 在 [子 Make 调度](../include/subdir.mk) 的共同出口接入收尾步骤，覆盖静默、详细日志和现有编译包装器。只处理本次成功完成 compile、全部分包已归仓且回执处理已结束的变体。按状态目录互斥，复核本次标识，最后一个使用者退出后才删除 upper 和 work。不得在单个 APK 打包完成时提前删除。
- [ ] **1.4 保留增量信息。** 保留配置、ABI、dev-hash、安装及发布 stamp、tool-sources 和 signed-build 回执。下次确需运行沙箱时从当前签名仓恢复，校验根代次及依赖身份。无变化构建跳过安装。缺失 upper 时不得退回缺少依赖的基础根。
- [ ] **1.5 迁移存量。** 对没有新标识的旧覆盖层，在 checkout 锁下核对普通配方归属、ro-overlay 记录、成功发布戳与仓库生产者，匹配才纳入普通清理。失败、正在调试、来源不明的目录列出跳过理由。提供 `NATIVE_KEEP_OVERLAYS=1` 保留现场。清理异常保留构建结果并报告可重试路径。

**通过条件**　对同一批成功包测量，upper 占用下降至少 90%。无变化构建不重装依赖、不改 APK 字节。仅重打包、同版本依赖替换、并行变体、失败重试和手动保留均通过。回退时关闭自动回收，已释放的层按需重建。

### M11.2　复用宿主工具和原生工具批次

- [ ] **2.1 审计命令来源。** 对照旧日志、配方、实际执行路径及动态库依赖，列出三个 profile 在解包、补丁、配置、模块处理、固件、GRUB 和制镜中需要的工具。逐项标注 native-host、基础根或签名工具 APK，缺失项直接报错。
- [ ] **2.2 扩充最小宿主集合。** 在 [native-host](../scripts/native-host.py) 复用现有 grub2/host 构建结果安装 grub-mkimage，定向构建 iucode-tool/host 并安装 iucode_tool。补充实际需要的运行文件、路径重定位、自检及摘要。微码配方改用 STAGING_DIR_HOST，移除对相邻 host 目录的假定。
- [ ] **2.3 保留自举入口。** native-host 从源码自举仍可用临时传统 Make 环境，完成后释放。验证新工具集及公钥身份后再替换，失败保留旧工具集。不得重签既有 APK 或生成新密钥。
- [ ] **2.4 收敛工具准备。** 沿用 `prepare_kernel_tools` 和签名工具闭包。GCC、binutils、make、bc、bison、flex 取自原生根，rsync、cpio、kmod、elfutils-dev 和按 BTF 选择的 pahole 沿用现有批次。将影响内核资产的宿主工具摘要纳入内核指纹。候选路径去掉全量 tools/install 和 toolchain/install。

**通过条件**　从空候选工作区可准备全部工具，宿主工具无旧树绝对路径。移走必需工具的测试副本后明确失败。Kbuild 仍使用原生编译器，沙箱看不到签名私钥。

### M11.3　合并顶层调度、配置和元数据

- [ ] **3.1 建立过渡开关。** 增加 `NATIVE_KERNEL_BACKEND=legacy|unified`，过渡期默认 legacy。候选模式沿用 `NATIVE_BUILD=1` 并仅对内核子任务设置 `NATIVE_KERNEL_PHASE=1`。保留原有 NATIVE_KERNEL_TRACK 与 NATIVE_BUILD 互斥检查。禁止两种后端共用可写输出。
- [ ] **3.2 统一入口。** 从 [native-prep](../include/native-prep.mk) 依次调用 bootstrap、kernel-tools、内核校验或编译、工作区准备、用户态和制镜。保留 [内核驱动](../scripts/native-kernel-track.py) 调度与校验，在主仓库启动定向 Make，继承 checkout 锁和 jobserver。内部目标不得再次触发 world 准备。
- [ ] **3.3 只扫描一次。** 复用工作区的 .effective.config、.packageinfo 及 Kconfig 输入。由有效配置生成内核阶段配置，保留必要选项覆盖并用现有 conf 归一化。对照 `kernel-selection` 的包名、来源与变体。用 `--selective --kernel-track` 输出独立的 .track1-packagedeps，禁止改写用户态 .packagedeps。
- [ ] **3.4 去除隐式路径。** 统一 kernel-build、kernel-defaults、kernel.mk 和 kernel-bundle 中的配置参数与依赖项，显式传递 DOTCONFIG、TMP_DIR、KERNEL_BUILD_DIR、工具目录和输出目录。修复 TOOLCHAIN_DIR 为空时把宿主 /bin 纳入增量扫描的问题，改用工具输入摘要。
- [ ] **3.5 隔离内核打包状态。** 内核阶段只加载选中的目标及变体，使用单独的临时 staging、pkginfo、stamp 和签名候选目录。日常用户态仍通过内核清单满足依赖。显式构建依赖内核的包时先检查所需资产，缺失时提示运行内核目标。普通单包不触发全量内核准备。

**通过条件**　传入与根 .config 不同的 NATIVE_CONFIG 仍得到正确选包。主仓不新增顶层 tmp、staging_dir 或第二套 scripts。无重复全树扫描、递归锁死或并行度失控。

### M11.4　逐批接入原生 Make

按下表顺序迁移，每行独立验证。沿用现有配方、下载哈希、补丁顺序、KernelPackage 和 APK 打包钩子。内核阶段禁用普通用户态的默认 configure、libc 注入和逐配方归仓逻辑。使用已声明的内核依赖和内核批次提交。

| 顺序 | 实施内容 | 进入下一批前的检查 |
| --- | --- | --- |
| 4.1 Linux | 复用 kernel.mk、kernel-build.mk、kernel-defaults.mk 与 [native-kbuild](../scripts/native-kbuild.py)，固定沙箱 /work/linux | 对照 Linux 配置、编译器标识、bzImage、BTF、release、vermagic、Module.symvers |
| 4.2 树内模块 | 复用 kernel/linux 与模块定义，按选择集合分包 | 逐项核对模块归属、依赖和 bundle 中的实际文件 |
| 4.3 树外模块 | 迁移 button-hotplug、mac80211，保留 /work/module、只读符号表和 remap 参数 | 对照 vermagic、符号依赖、模块 BTF 和 mac80211 UAPI 归属 |
| 4.4 同代头文件 | 沿用 kernel-dev-headers 归集规则及 Kbuild helper | 核对 headers、objtool、fixdep 与内核同代，后续客体编译外部模块 |
| 4.5 固件与微码 | 接入 linux-firmware、wireless-regdb、Intel 微码，按所选子包安装 | 校验文件清单、许可证、架构和微码内容，无新增隐式 libc 依赖 |
| 4.6 GRUB | 保留 PC、EFI 裸机编译参数及模块符号，调用 native-host 的 grub-mkimage | 核对六项启动资产、模块、EFI 与安装器文件。none 变体仍由用户态构建 |
| 4.7 批次归仓 | 沿用 kernel-package、kernel-bundle、签名索引及 import_track_apks | 验证选择集合、签名和 image 内 vmlinuz 一致，再以 track=kernel 一次归仓 |

自举用 linux-uapi-headers 继续从原始发布源码生成，独立于带 OpenWrt 补丁的运行内核。不得把两者合并到同一可写源码树。Kbuild 工具批次不得依赖待产出的 kmod。用户态中实际需要 kmod 的配方继续从统一签名仓解析。

**通过条件**　候选从空内核工作区完成整个批次。无缺包、重复生产者、残留旧变体或部分提交。逐项解释与基线的差异，不把当前包数写成固定要求。

### M11.5　将可验证资产与编译缓存分开

- [ ] **5.1 升级清单。** 新写入 schema_version=2，保留现有 release、sequence、vermagic、签名、工具和输入摘要字段。区分阶段配置与实际 Linux 配置。保存两份配置、kernel.release、bzImage、GRUB 文件、签名内核仓及索引。启用 BTF 时保留可供原检查读取的 vmlinux。记录相对资产目录的路径和摘要，禁止路径越界。统一读取函数为现有消费者解析绝对路径。
- [ ] **5.2 分开两种检查。** 生成时核对编译树、实际 Linux 配置、编译器、BTF、模块、headers、GRUB 与 APK 内容。复用时从持久资产重新验签、核对摘要及包内配置、vmlinuz、模块和代次。与当前有效输入比较后才判定可复用。只读验证不重写清单或仓库。证据缺失时拒绝复用并列明原因。
- [ ] **5.3 统一消费者。** 修改 [原生根准备](../scripts/native-root.py)、[制镜](../scripts/native-image.py)、[发布选代](../scripts/native-release.py) 和 [iptables](../package/network/utils/iptables/Makefile)。iptables 从已验证的 Linux 配置计算 NETFILTER stamp，禁止用通配符取第一棵旧源码树。制镜沿用本轮有效配置并校验与清单同代。更新安装器测试的宿主工具查找路径。
- [ ] **5.4 固定复用规则。** 本地复用、正式选代及 `--explain-kernel` 使用同一个输入函数，覆盖活动补丁、阶段规则、内核选项、来源与变体、工具闭包和宿主工具。sequence 单独比较。迁移导致指纹变化时遵循[现行选代规则](kernel-generation-reuse-plan.md)，不得改写旧摘要伪造命中。
- [ ] **5.5 保证失败可恢复。** 在同一文件系统的候选目录完成写入及验证，保留上次有效清单与资产。沿用 checkout 锁和仓库锁，先记录待切换批次，再提交统一仓和原子替换清单。异常时按上次清单恢复内核批次，重启发现未完成记录时先恢复再允许消费。不得回滚无关用户态包。相同文件优先 reflink，失败则复制并验摘要，禁止共享可写硬链接。
- [ ] **5.6 迁移旧资产。** v1 只读验证仍走原校验器。`--migrate-from` 先验证旧目录，再只提取上述必要文件、生成 v2 并复验。保留原始输入身份。拒绝源目标重叠，重复迁移同一批次应幂等。没有足够证明时在隔离目录重建。

**通过条件**　移除候选 Linux 编译树后可独立验签、恢复空测试仓、构建 iptables 和离线制镜。篡改配置、BTF、GRUB、APK 或混入其他代次必须失败。复用现存已发布 APK 时保持原字节。

### M11.6　统一空间管理

在顶层注册以下独立目标。用一个公共清单生成器完成统计、预览和执行。不得把清理目标路由到 bootstrap 或编译准备。

| 新目标 | 默认行为 |
| --- | --- |
| `make native-disk-usage` | 只读列出分类占用、候选路径、预计可回收量与跳过原因 |
| `make native-prune` | 回收已确认的普通覆盖层、无活动任务的临时目录及已被替代的配方版本 |
| `make native-prune-kernel` | 在 v2 资产复验成功后回收 Linux、模块、固件及 GRUB 的可重建对象 |
| `make native-prune-deep` | 包含上述两种回收，额外删除受管的当前用户态编译目录和对应失效状态 |
| `make native-prune NATIVE_DRY_RUN=1` | 输出与实际执行相同的候选清单，不删除。其他 prune 目标同样支持 |

1. **登记。** 从实际 Make 变量记录配方来源、版本、变体、PKG_BUILD_DIR、NATIVE_BUILD_DIR、所属工作区及完成状态。旧版本只有在同一来源和变体已有新成功产物，且没有其他使用者时才可回收。无法确认的旧目录仅报告。
2. **保护。** 清理时获取 checkout 锁，复核路径和所有权。只允许指定工作区内的受管子目录。拒绝空路径、根目录、符号链接跳转、嵌套挂载、外部源码、未归档 quilt 修改、活动任务和失败现场。保护自举资产、签名密钥、已验证内核资产、统一仓、镜像、dl、feeds、个人 files 和 .config。
3. **执行。** 删除前复核清单，按配方失效相关 prepared、configured、built、安装和发布戳。保留统一仓及其生产者、ABI 与签名证明。禁止直接调用会删除仓内 APK 的 native-pkg-clean。深度清理后下次实际编译允许重新准备对象，单独制镜仍可用。中断后重跑不得误命中已删除对象。
4. **兼容。** 调整 clean、dirclean 和 distclean，避免直接递归移除迁入工作区的可信内核资产。其他组件保留原有清理语义。对自定义 NATIVE_KERNEL_DIR 和独立清单路径同样保护。保持 `make -n` 无写入，显式预览不更新 stamp。
5. **验证。** 在临时工作区放置同名目录、越界链接、并行任务、已失效版本和失败包。预览与实际结果逐项对照。连续第二次回收应无新增候选。对 staging_root 先区分安装状态与副本，未证明可恢复前保留。

### M11.7　分批验收和切换默认路径

- [ ] **7.1 源码回归。** 运行下方测试组。分别用 legacy 和 unified 解析三份 profile，对照选包、变体、有效内核配置和工具来源。先验证临时目录上的清理和迁移负例，再开始实编。
- [ ] **7.2 分批实编。** 按 router、router-dev、desktop 顺序，从空候选统一仓及工作区走顶层 `make -j16 V=s`。显式传入 M11.0 的独立路径和对应 NATIVE_CONFIG。每批完成完整构建、独立制镜、增量矩阵及一次性 VM。记录镜像哈希并核对 VM 使用同一镜像。完成后释放临时盘、冻结包和可再生工作区，再进行下一批。
- [ ] **7.3 发布兼容。** 使用临时目的地与一次性客体验证冻结、选代、同代升级模拟及失败恢复。检查 rolling 不制镜，纯用户态更新不触碰已验证的同代内核。不得连接生产路由器执行变更，不向正式频道写入。
- [ ] **7.4 切换。** 三批通过后将 unified 设为默认。迁移当前可信资产并复测默认路径、显式路径、单包和无变化构建。更新 AGENTS.md、构建指南、内核及发布文档。保留历史里程碑和旧版验证读取能力。
- [ ] **7.5 退役。** 记录可回退提交和 feed 版本。验证回退演练后移除日常构建的双后端开关、旧 TOPDIR 初始化及重复工具安装。保留 native-host 自举仍依赖的传统入口。确认旧目录没有活动引用且迁移完成后，单独列入退役清单并回收。最后重新测量空间。

**停止和回退**　任一配置失败均阻止切换。保留失败日志与必要现场，在隔离路径复现。切换前可直接选 legacy 使用其原输出。切换后如需回滚，使用记录的旧提交和匹配的旧路径，旧树已释放时重新生成。禁止把 v2 工作区作为 v1 TOPDIR 使用。涉及共享规则的修复须重跑受影响的已通过配置。

## 验收矩阵

### 源码与自动化

从仓库根目录运行 `git diff --check`。下表中的新增用例随对应阶段提交。Python 测试沿用 `python3 scripts/tests/<文件名>`，需要真实资产的用例在隔离工作区运行并记录跳过数。

| 范围 | 复用的测试 | 补充场景 |
| --- | --- | --- |
| 依赖、并发、缓存 | test-native-pkg.py、test-native-m3-pipeline.py、test-parallel-build-staging.py | 多变体、仅重打包、失败重试、延迟回收 |
| 自举与沙箱 | test-native-m2.py、test-native-run.py | 空工具目录、锁继承、jobserver、禁止宿主回退 |
| 内核 | test-kernel-build-inputs.py、test-kernel-bundle.py、test-kernel-apk-policy.py | 新旧清单、代次、配置隔离、缺失和篡改 |
| 制镜及发布 | test-native-image.py、test-native-release.py、test-build-and-publish.py | 清理后制镜、冻结、一致性、提交中断恢复 |
| 新增 | test-native-prune.py、test-native-kernel-layout.py | 所有权、越界保护、幂等、旧资产迁移、无第二 TOPDIR |

### 增量与恢复

| 操作 | 必须观察到的结果 |
| --- | --- |
| 连续两次无修改构建 | 第二次无内核和用户态重编，无额外普通 overlay 安装，APK 摘要不变 |
| 修改普通用户态配方或无关桌面选项 | 仅受影响用户态目标重建，内核有效输入相同时复用 |
| 改活动补丁、Kconfig、模块集合或有效工具输入 | 旧凭据失效，选代与本地判定一致，禁止混代 |
| 单包、多个目标、rolling、rebuild-targets | 生产者、变体、=y 和 =m 选择正确，无额外镜像 |
| 普通回收后重跑 | 不出现重编风暴，下一次实际需要时恢复签名依赖 |
| 内核回收或深度回收后验签及制镜 | 使用持久资产与原有效配置，不重新编译内核 |
| 模拟仓库为空、签名失败、提交中断 | 可从可信资产恢复，损坏候选不可见，旧批次可用 |

### 一次性 VM

| 配置 | 介质与场景 |
| --- | --- |
| router | combined EFI 启动，systemd、双机网络、路由、模块加载及服务检查 |
| router-dev | combined EFI，运行内核 BTF、同代 headers、GCC、objtool、外部模块编译及加载卸载 |
| desktop | combined EFI 及安装 ISO，离线安装到空虚拟盘并首次启动，GNOME、Plasma、网络、虚拟化和 daed/BTF 回归 |

复用[网络验证](../scripts/test-image-network.py)、[原生内核客体检查](../scripts/tests/test-native-kernel-guest.sh)和[安装器测试](../scripts/tests/test-installer-components-vm.py)。每批保存输入版本、摘要、检查项与失败原因，报告不依赖临时目录链接。

**完成判据**　上述矩阵通过，日常构建只有一个 TOPDIR，不再运行第二套全量宿主工具和工具链安装。普通包覆盖层达到回收目标，逻辑占用、实际空闲量、峰值和时间均有前后对照。已有签名身份与发布历史未变，文档和回退记录齐全。
