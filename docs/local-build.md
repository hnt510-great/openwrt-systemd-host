# x86/64 原生构建

主仓 `main` 使用顶层 `Makefile` 构建 x86_64/glibc、APK 和原生 systemd
镜像。用户态在只读原生构建根中编译。配方通过 `NATIVE_DEV_DEPENDS` 和
`NATIVE_TOOL_DEPENDS` 声明构建所需的签名 APK。内核、模块、固件和裸机 GRUB
由主仓库内独立的 Track 1 阶段构建。系统使用 `failsafe=true` 进入原生预初始化控制台，
整机安装使用安装介质或离线写盘。 [构建组件与产物](#构建组件与产物) ·
[systemd 单 init](systemd-only-plan.md)

[M11 构建统一与空间回收计划](native-build-m11-plan.md)及[验收记录](native-build-m11-validation.md)列出三种配置的验证范围。
构建根的 Python 模块边界、兼容入口和回执检查见 [M13 脚本模块化](native-build-m13.md)。
排查意外重编时，可用 [M14 的 M2 输入回放](native-build-m14-validation.md)和
[M15 的内核预检](native-build-m15-validation.md)检查既有记录。旧资产可继续验签，
首次使用新格式构建时要由协调器分配新代。

## 复用同一套构建目录

**日常构建、修复后重跑、失败重试和滚动构建都在原 checkout 中复用同一套输出。**
使用当前 `.config` 时，从仓库根目录执行以下命令。重试时执行相同命令。

```sh
python3 scripts/build-and-publish.py build-only -j16 V=s
```

1. 先核对命令行和环境中已有的 `NATIVE_*` 设置。默认使用下方[组件路径](#构建组件与产物)，
   不给每次调用另配工作目录、工具链、构建根、内核、签名仓或镜像目录。
   用户指定过输出布局时，后续预检和重试沿用该布局。同一套输出串行使用。
2. 让 Make 的阶段标记和原生输入校验决定重编范围。出现错误先检查首个失败步骤，
   修复后原地重跑。不要复制构建树、清空 `build_dir`，也不要为重试改用空目录。
3. AI 日志、前后快照和诊断报告固定写入 `logs/ai-native-current/`，按用途覆盖同名文件。
   保留需要的摘要和交付物。核实临时目录属于本任务、没有挂载或进程占用且不再被引用后，
   清掉试装根、展开的源码副本和已被成功重试取代的失败现场。保留增量缓存、密钥、
   已验证的 seed、内核资产和签名仓。

只有明确要求对照实验或不兼容配置隔离时才单独指定输出，同一实验重试沿用原路径。
历史验收记录中的目录名只用于追溯。协调器会短暂创建事务目录，自举失败也可能保留候选。
需要[冻结发布候选](lan-apk-feeds.md#jenkins)时，只有新批次的 `--vm-artifacts` 目标
必须是新路径。继续验证或提交同一批次时使用原冻结包，禁止覆盖。

## 选择配置并构建

| 配置 | 用途 |
| --- | --- |
| `configs/x86-64-native-router.config` | 纯路由 |
| `configs/x86-64-native-router-dev.config` | 纯路由和原生开发工具链 |
| `configs/x86-64-native-desktop.config` | 双桌面和完整 GCC，预装 `openwrt-build-deps`，可用于[自托管构建](openwrt-self-host.md) |
| `configs/x86-64-native-full.config` | 全功能桌面配置，保留完整 GCC，省去 `openwrt-build-deps` 和它引入的 `swig` |

`desktop` 和 `full` 都提供 GNOME、Plasma、虚拟化和离线安装 ISO。两者均选用
`gcc-full`，包含 Multilib、NVPTX 和 AMDGCN。两份配置都启用 `xdg-utils`，
由它带入 `gio` 和 `desktop-file-utils`，提供打开链接和管理文件关联的工具。

`full` 是独立快照，与工作区的 `.config` 分开维护。要使用该快照，从第一次构建起
就指定 `NATIVE_CONFIG=configs/x86-64-native-full.config`。后续沿用同一配置和工作区，
避免来回切换 libdrm 的 AMDGPU 支持导致图形栈重编。

以上快照都已选用 [M12 通用 amd64 内核](native-kernel-m12.md)。使用其他输入文件时，
确认其中有 `CONFIG_NATIVE_AMD64_KERNEL=y`。`.config` 中的 `CONFIG_PACKAGE_kmod-*` 仍可用于选择固件和工具。
构建时按有效配置移除独立驱动包，保留用户态 `kmod`。新增驱动要核对
`configs/kernel/amd64.config`、片段和生成的模块清单。
amd64 默认将 `kmodloader-compat` 选为 `m`，只供在线仓库使用。磁盘镜像、安装 ISO
和离线 APK 仓库都排除该包。保留旧救援内核的设备须先完成
[一次性迁移](native-kernel-m12.md#legacy-module-loader)。

先准备匹配的 feed checkout，再以仓库根目录为当前目录生成链接。在已有配置的工作区，
通过 `NATIVE_CONFIG` 选择输入。需要手工运行 `defconfig` 或叠加片段时，先复制
配置到可写的独立文件。新 checkout 可将配置复制为 `.config`，之后运行
`make defconfig` 和 `make -j16 V=s`。

```sh
./scripts/feeds update -i -a
./scripts/feeds install -a
# 直接使用桌面快照
make -j16 V=s NATIVE_CONFIG=configs/x86-64-native-desktop.config
```

使用已选中 amd64 的本地 `.config` 时，直接执行 `make -j16 V=s`。
日常通过协调器只构建时，使用 `python3 scripts/build-and-publish.py build-only -j16 V=s`。
只构建也可能分配内核代次。发布入口的区别见[操作选择](lan-apk-feeds.md#choose-an-operation)。
协调器按 Linux 主次版本（如 `7.4`）分别为 amd64 分配代次，输入的序号只给出下限。
新系列从 1 开始，同系列的补丁版本沿用计数。参见[内核代次选择](kernel-generation-reuse-plan.md)。
可运行 `./scripts/build-and-publish.sh --explain-kernel` 核对。

构建时会归一化配置并保存实际使用的副本 `build_dir/native/tmp/.effective.config`。
选择配置时沿用[同一套构建目录](#复用同一套构建目录)。普通 combined 镜像会消费本地
`files/` 覆盖层，离线安装器只纳入
Git 跟踪的覆盖文件。 [安装器](installer-iso.md)

## 叠加功能片段

需要自选功能时，先选定基础配置和片段。下面以给桌面配置叠加 Qt 开发包为例。
将 `fragment` 换成对应指南中的片段路径，已有自定义配置可将 `base` 改为 `.config`。
在同一个 shell 中操作，确认每一步成功后再继续。

```sh
base=configs/x86-64-native-desktop.config
fragment=configs/qt6-dev.config
profile="$PWD/build_dir/qt6-dev.config"
mkdir -p build_dir &&
    ./scripts/kconfig.pl + "$base" "$fragment" > "$profile" &&
    make defconfig NATIVE_CONFIG="$profile"
```

示例会覆盖同名的配置副本。保留已有手工选择时，跳过合并步骤，直接复用该文件。
核对 `"$profile"` 中的选包和内核选项。后续命令都传入 `NATIVE_CONFIG="$profile"`，
例如 `python3 scripts/build-and-publish.py build-only -j16 V=s NATIVE_CONFIG="$profile"`。
需要复现时保存这份输入。`make defconfig` 会写回所选文件，直接传入版本库快照会改动快照。

## 构建组件与产物

顶层 Make 在同一个 checkout 中协调六个组件。`native-host` 准备制包和制镜工具，
`make native-bootstrap` 准备 M2 自举工具链和只读构建根。`kernel-tree` 是
`make native-kernel` 的别名，内核阶段在主仓库中运行。`packages` 将签名 APK
归入统一仓库，`images` 用同一次构建的有效配置、已验证内核和签名包组装介质。
启动构建时使用上面的顶层命令，无需手动依次执行六个组件。

| 组件 | 默认路径 |
| --- | --- |
| 宿主打包与制镜工具、签名材料 | `build_dir/native-host/` |
| GCC 三阶段自举工具链 | `build_dir/native-m2/` |
| 原生构建根和清单 | `build_dir/native-root/`、`build_dir/native-root.manifest.json` |
| amd64 内核清单与资产 | `build_dir/native/kernel-amd64/kernel-manifest.json`、同级 `assets/` |
| amd64 内核编译目录 | `build_dir/native/build_dir/linux-x86_64/amd64-phase/` |
| 未选 amd64 时的清单与编译目录 | `build_dir/native/kernel/kernel-manifest.json`、`build_dir/native/build_dir/linux-x86_64/kernel-phase/` |
| 统一签名 APK、索引及生产者清单 | `bin/systemd/packages/x86_64/` |
| combined EFI 镜像、镜像清单及可选 ISO | `bin/systemd/targets/x86/64-glibc/` |

GCC 16 的 M2 只冻结必要的构建根包。完整语言、Multilib 和其他子包由
[用户态按配置出包](native-gcc16/02-toolchain.md#分包与安装范围)。迁移构建目录时，保留
`native-m2/stages/m2-final/install-trees.json` 及对应的 GCC、glibc、zlib、zstd
`ipkg-install` 目录。这些是重新打包用的构建缓存。若缓存缺失或校验失败，先恢复同代次文件。

在镜像中预装[全套开发组件](native-development.md#gcc-16-与多架构开发)时，给选定的配置副本加
`CONFIG_PACKAGE_gcc-full=y`，只需双架构 C/C++ 时加 `CONFIG_PACKAGE_gcc-multilib=y`。
用同一 `NATIVE_CONFIG` 运行 `make defconfig`、构建和镜像组装。先按
[GCC 16 系统验收](native-gcc16/03-system.md#全功能配置的构建顺序)核对 M2 输入和签名。
仅增加用户态选包且输入匹配时应复用主编译器。M2 仓保留 25 个必要包。
同一配方的日常包和工具链分包可能由不同步骤生成。迁移工作目录时一并保留
`toolchain-packages/receipts.json`。镜像组装按该回执核对分包的 M2 代次、打包规则和
签名 APK 摘要，日常包仍核对 Make 的 `.install`。见[实测结果](native-gcc16-validation.md#gcc16-03-media)。

`make package/<源码路径>/compile V=s` 编译单个配方。已知 APK 名时，使用
`make rebuild-targets NATIVE_REBUILD_PACKAGES='包名 …'` 解析生产者并重建。
即使当前配置未选中 `gcc-go`、`libc32` 等工具链子包，也可以按名从同代 M2 安装缓存
重打包。已有回执与版本、依赖规则仍匹配时复用签名包，点名不会改变镜像选包。
`make native-root-refresh` 刷新构建根中已安装的工具。
使用 `make native-shell NATIVE_OVERLAY_PKGS="包名 …"` 在签名构建根中检查依赖。
`python3 scripts/native-kernel-track.py --verify-only` 校验默认目录中的 Track 1 资产。
现有 APK 索引和内核资产齐备时，`make images` 可按同一有效配置重做介质。

用户态通用 Linux 头文件由 [linux-uapi-headers 配方](../package/devel/linux-uapi-headers/Makefile)
独立锁定上游版本和源码 SHA-256。升级启动内核时保留这两个值。需要新接口时，
一起更新配方的 `PKG_VERSION` 和 `PKG_HASH`。M1 和 M2 冷启动也读取该配方。
已有 M2 保留自举时的头文件，日常构建根只替换签名的 UAPI 包。
外部内核模块继续使用与目标内核代次匹配的头文件。
参见[构建根更新和重编范围](native-package-rebuild-plan.md#用户态-linux-头文件)。

全新环境可由顶层构建引导所需资产。恢复已有签名身份时，通过
`make native-host NATIVE_KEY_DIR=/path/to/private-key-directory` 引用已有密钥对。
生产私钥留在宿主侧。已有签名产物可用 `./scripts/publish-changed-feeds.sh --explain-publish`
只读核对选包和历史冲突。独立可写目标可用 `--dry-run` 准备并校验两个视图。
在已配置 Jenkins 的环境中，正式发布前，用 `build-only --vm-artifacts` 冻结产物，由[本地 AI 选测](vm-test-selection.md)，
再提交给 [Jenkins](lan-apk-feeds.md#jenkins) 校验计划并执行 VM 测试。
发布流程不连接路由器，设备检查和安装需分别授权。[原生 APK 发布](lan-apk-feeds.md) ·
[在 OpenWrt 上构建 OpenWrt](openwrt-self-host.md) · [可复用的设备配置](openwrt-runtime-settings.md)

## 判断增量构建范围

日志里的 `package/…/compile` 表示 Make 进入配方。判断是否重编要结合编译命令和
`.built` 戳。查看 `.pkgdir/*.installed` 和 `apk mkpkg` 可以区分重新安装到打包目录
与生成 APK。两个步骤都可能复用原有编译产物。

日常 CMake 和 Meson 的 Ninja 构建默认尝试复用通过核验的 C/C++ 对象。
构建图已包含 Rust 工具链时，签名的 sccache 还可以跨重新配置复用编译结果。
首次实际构建会建立记录，已有工作区无需清理。用 `NATIVE_EXPLAIN_REBUILD=1` 查看
失效原因和命中数。临时关闭两层优化可运行
`make -j16 V=s NATIVE_NINJA_INCREMENTAL=0 NATIVE_CPP_CACHE=0`。
详见[复用条件、诊断与验收](native-ninja.md)。

同一变体的子包共用一次配置和编译。Make 只检查本变体实际选中的输出，
与子包声明顺序无关。选中 `hardware-support` 的 `video-support` 时，
`tmp/.compiler-inputs.stamp` 变化会触发 `v4l-id` 重编。只选 `PKGARCH:=all`
的子包时不跟踪该戳。日常原生 APK 构建还允许经核对只安装现成文件的输出
跳过这条依赖。符合条件的上游预编译 ELF 继续跟踪 M2 的 SONAME 清单。
只要有一个选中的输出仍需编译器，整个变体就保留这条依赖。

开发包跟踪直接声明和上次签名仓 overlay 实际引入的传递开发包的 `.dev-hash`。
工具按上次构建环境和当前选中的 APK 比较。仅分包时使用的生成器发生变化，重新暂存和打包相应输出。
源码、编译参数、ABI、打包规则仍各自生效。详见[复用条件与只读检查](native-package-rebuild-plan.md)。

新增开发依赖时，在消费方声明 `NATIVE_DEV_DEPENDS` 或对应的变体依赖。
准备工作区时会收集这些声明，非标准命名的开发包也能生成摘要。
日常原生 APK 默认按配方目录及 `PKG_FILE_DEPENDS` 的相对路径、类型、权限、链接目标和
内容判断是否需要重新准备。保留已有的 `PKG_PREPARE_EXCLUDE` 选择规则。只刷新文件时间
或迁移工作目录不会改变这些输入。旧准备戳无法证明内容相同，首次使用新规则会重新准备和编译。
CMake 和 Meson 配方还跟踪影响构建类型的 `CONFIG_DEBUG`。
需要额外校验构建记录的配方可声明 `NATIVE_BUILD_RECEIPT:=1`。
这些声明随配方一起移动，顶层 Makefile 无需登记路径。

日常原生 APK 构建用 `.pkgdir/*.pack-key` 记录公共打包规则的内容摘要、安装命令、
strip 命令及脚本、维护脚本、配置文件列表和包元数据。仅在比较安装和 strip 命令时
将工作目录、源码树前缀换为逻辑名称。单纯刷新 `include/package-pack.mk` 的时间戳不会重打所有包。公共规则的
实际内容变化仍会触发一次全量重新打包。只有使用 `LICENSE_CMD` 的包依赖
`include/package-license.mk`，配方用 `LICENSE_DEPENDS` 声明生成许可证所需的脚本。
此类脚本变化只需重新生成相应 APK。工具链自举和传统构建保留原来的规则文件依赖。

## 内核准备与空间回收

`make native-kernel` 和 `make kernel-tree` 使用同一入口，`make kernel-tools` 只准备工具。
路径相对仓库根解析，命令行优先于环境变量。`NATIVE_KERNEL_DIR` 根据输入配置选择
`$(NATIVE_WORK_DIR)/kernel-amd64` 或 `$(NATIVE_WORK_DIR)/kernel`，显式 `NATIVE_KERNEL_MANIFEST` 优先。旧版目录可用
`python3 scripts/native-kernel-track.py --migrate-from build_dir/kernel-tree`
验签并提取资产，旧目录保持只读。保留原输入摘要，规则变化时按新输入重新选代。

使用 `./scripts/build-and-publish.sh --explain-kernel` 做只读预检。隔离验证时传入与正式
构建相同的 `NATIVE_CONFIG` 和各输出路径。命令在临时目录中规范化配置，不执行工具准备。
`missing_inputs` 列出缺失或过期的证据，`blockers` 列出需要处理的资产或事务冲突。
只有 `direct_reuse=true` 才表示本地整批签名资产可直接复用。`decision=support` 表示
保留原代的 Linux 七包、索引、配置和启动内核，只更新固件和 GRUB。

对 amd64（schema 3），Linux 编译指纹按工具闭包中的包名和签名 APK 的文件载荷计算。
包版本、许可证或依赖版本约束变化后，如果实际选中的包名、文件内容、权限和链接目标
都没变，工具更新本身不会升代。`comparisons.local` 和 `comparisons.published` 分别列出
`equivalent_tool_packages`。例如 `elfutils 0.197-r1` 更新到 `0.197-r2` 时，
`elfutils-dev`、`libasm1`、`libdw1` 和 `libelf1` 可保留原代。改动头文件、库或可执行文件
仍需新代。工具准备后由协调器重新检查，实际选择的 APK 与计划不同会中止构建。

历史清单的 `kbuild_tools` 保留当时的 APK 身份。比较旧指纹时，若找不到与记录完全一致的
签名包，就保守地比较该包的完整身份。当前工具的验签、构建根和覆盖层校验仍然必需。
详见 [M15 工具指纹规则](native-build-m15-plan.md#kbuild-工具包)。

如果前一批的输入记录与已验证清单匹配，且只有固件配方或其许可证生成规则变动，
会从该批持久资产中复制并复核 GRUB 启动文件和两个签名 APK。选包、公共规则、
工具或 GRUB 自身变化时仍走正常构建流程。amd64 的 `--verify-only` 输出
`modules` 数量，旧布局继续显示独立 `kmods` 包的数量。

如需让协调器完成工具准备、代次分配和内核构建，使用
`python3 scripts/build-and-publish.py build-only -j16 V=s native-kernel`。
配置中的序号是下限。直接运行 Make 目标不会分配代次，已占用的身份不能重新签名。

内核构建完成后，`objects.json` 记录 Linux 和支持包对象目录的路径、设备号、inode
及可用的文件系统 ID。Btrfs 重新挂载后设备号可能变化。后续构建会核对原路径、
文件系统 ID 和 inode。缺少文件系统 ID 的旧记录仍需设备号和 inode 都匹配。
清理操作继续严格核对设备号和 inode。

普通包成功归仓后自动释放依赖覆盖层。调试时传 `NATIVE_KEEP_OVERLAYS=1`。
用 `make native-disk-usage` 统计，`make native-prune NATIVE_DRY_RUN=1` 预览。
去掉预览参数后，`native-prune` 清理已核实的闲置层和过期对象，
`native-prune-kernel` 复验清单后清理内核对象，`native-prune-deep` 还会清理
登记的当前用户态对象。三者均保留签名仓及持久资产，后两者会增加下次重编开销。
深度清理后可继续用 `make images` 从上次有效配置组装介质。

## 主仓提交与合入

以下流程仅适用于配好 Jenkins、提交钩子和推送别名的 Gitea 工作区。GitHub 的 `main` 分支沿用常规 Git 推送流程。
在 Gitea 主仓 `main` 分支执行 `git commit` 时，提交钩子会检查暂存内容。
本地构建无需推送。获准推送后执行 `git push-and-wait`，等待 Jenkins 确认该提交已合入正式分支。
普通 `git push` 只异步推送到 `ci/main`。失败或超时时，按[提交检查指南](../scripts/tests/README.md#daily-pushes)
核对完整 SHA 和日志。源码合入不会触发 [APK 发布](lan-apk-feeds.md#jenkins)。

下文的独立 feed 使用各自的远端配置，即使分支同名也不套用主仓推送流程。

## Feed 来源

`feeds.conf.default` 指向对应的公开 GitHub feed 镜像仓库（各 feed 使用其
`main` 或 `master` 分支），`custom` 链接到主仓的 `package/custom`，子模块沿用
`.gitmodules` 的分支。8 个 Git feed 在本地跟踪配置中对应的 `origin/<分支>`，
保留上游 remote 以合并外部更新（如 `git remote add upstream <URL>`）。恢复时以相应
里程碑交接或同步验证文档中记录的主仓和 feed 提交为准。

`scripts/feeds` 在检测到源地址变化时可能重新克隆 feed。迁移已有 checkout 时，
先核对各 feed 的提交和分支。单分支克隆需先将配置中的分支加入
`remote.origin.fetch`，获取 `origin/<分支>` 并确认包含本地提交后再切换。
运行常规更新前，确保 `feeds/<name>.tmp/location` 中的 `URL;分支` 与当前配置一致。
只重建索引时使用 `./scripts/feeds update -i -a` 和 `./scripts/feeds install -a`。

## Feed 补丁备份

`patches/feeds/` 和 `configs/feed-mirrors-snapshot.json` 保存历史 feed 补丁及其基线。
仅在复现清单对应的历史 checkout 时，向干净且基线匹配的 feed 应用其中的累积快照。
`python3 scripts/audit-feed-mirrors.py` 在临时索引重放补丁，并与 feed 的 HEAD 树及上游引用比较。公开镜像与快照不同时，可直接核对清单中的 `tree`。
GitHub feed 镜像已同步到当前清单版本（顶层公开 README 保留）。复现原生分支的配方时，请按[源码同步记录](gitea-source-sync-20270102-validation.md#matching-source-revisions)从清单基线重放快照；各 feed 的公开修订见 [feed 同步记录](gitea-feed-sync-20270102-validation.md)。
早期版本见 [M9 交接](archive/native/native-userspace-build-validation.md#m9-原生-gnome-与双桌面实施记录)。

## SPICE / VirtIO / OpenGL

原生桌面配置已包含虚拟化图形支持。纯路由配置如需这一组包，可在单独的可写配置中
合并 `configs/virtio-spice.config`。片段选择 `libmesa-virtualization` 作为 OpenGL
提供者，并启用 SPICE、EGL/GBM、VirGL、GLX 和 Vulkan ICD。新建客体启用 3D 时，
还需配置渲染节点权限。 [虚拟机管理](virt-manager.md) ·
[SPICE 验证](spice-egl-build-validation.md)

## Fastfetch 和 Argon 的 custom feed 更新

这两个包位于 `package/custom/fastfetch` 和
`package/custom/luci-theme-argon`，由 `configs/custom-package-updates.json`
登记。`./scripts/feeds update custom`（或 `update -a`）自动检查上游；
`./scripts/feeds update -i custom` 只重建索引。

Fastfetch 按 `fastfetch-cli/fastfetch` 的最新稳定 release 更新版本与
SHA256，允许跨次版本升级，保留本地 CMake 裁剪选项。
`PKG_VERSION`、源码目录和下载地址使用[配方](../package/custom/fastfetch/Makefile)中
的上游版本。安装包版本采用 `2026.06.28.<PKG_VERSION>-r<PKG_RELEASE>`，固定前缀保证
它高于旧快照 `2026.06.28~0e90f3a7-r3`，后续稳定版继续按上游版本升级。

Argon 保留独立 Git 仓库，追踪 `jerrykuku/luci-theme-argon` 的 `master`
（包括稳定版发布后的修复）。新 checkout 中 `./scripts/feeds update`
会自动执行 `git submodule update --init` 初始化已保存的 submodule 历史，
并切换到 `.gitmodules` 指定的分支（`master`）。更新器合并上游并保留本地提交；合并前先检测
冲突，有已跟踪文件改动、隐藏索引标记或未完成 Git 操作时停止，不覆盖
未跟踪文件。更新前的 HEAD 保存在嵌套仓库的
`refs/custom-package-updates/`，报告位于 `logs/custom-package-updates/`。
同版本源码更新会递增 `PKG_RELEASE`，该工作区改动应在下次更新前于
Argon 仓库单独审阅并提交。版本或内容冲突需要人工解决。

以下操作限定在这两个包。只检查时执行第一行即可。确认需要更新后再执行后续命令，最后两行会编译包。

```sh
python3 scripts/update-custom-packages.py --check --package fastfetch --package luci-theme-argon
python3 scripts/update-custom-packages.py --update --package fastfetch --package luci-theme-argon
./scripts/feeds update -i custom
./scripts/feeds install -p custom fastfetch luci-theme-argon
make package/custom/fastfetch/compile V=s
make package/custom/luci-theme-argon/compile V=s
```

更新前先审阅并提交 Fastfetch 配方的本地修改，避免触发更新器的脏配方保护。
