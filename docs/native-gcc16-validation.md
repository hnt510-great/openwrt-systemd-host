# GCC 16 验收记录

[总计划](native-gcc16-plan.md) · [通用检查与失败处理](native-gcc16-plan.md#通用检查)

## 进度表

**03 全功能配置的本地验收通过。** 只覆盖当前 `.config` 加选 `gcc-full` 的副本。
复用 02 的 25 包 M2，主 GCC 重编 0 次。两轮增量、16 项标准 VM 检查、真实升级和整批回退通过。
**当前产物不可直接发布**，相对 01A 旧签名仓有 987 个同版本不同内容的 APK。
其中 915 个在普通升级中保留旧包，详见[升级差异与交付限制](#gcc16-03-delivery)。

| 分册 | 应交付的证据 | 状态 | 已有记录 |
| --- | --- | --- | --- |
| [01 源码与基线](native-gcc16/01-bootstrap.md) | GCC 15 回退资产、来源锁定、离线重放、GCC 16 C/C++ 签名根、三阶段比较与两轮复用 | 通过 | [01A](#gcc16-01a-1)、[01B](#gcc16-01b-3) |
| [02 完整工具链](native-gcc16/02-toolchain.md) | 一份完整配置、统一自举与审计、分包归属、核心和语言探针、卸载与双架构、两轮复用 | 通过 | [统一构建](#gcc16-02-build)、[依赖复核](#gcc16-02-deps)、[构建准备](#gcc16-02-prep)、[自举审计预检](#gcc16-02-audit)、[原 02A 第 1 次](#gcc16-02a-1)、[第 2 次，已暂停](#gcc16-02a-2) |
| [03 系统与最终验收](native-gcc16/03-system.md) | 全功能配置的镜像、ABI、VM、升级和回退证据 | 通过（本地） | [系统构建](#gcc16-03-system)、[最终产物](#gcc16-03-media)、[升级与回退](#gcc16-03-delivery) |

旧编号仅用于检索历史。01A、01B 合为 01。原 02A、02B、03A 至 03C、05、07 合为 02，
原 06、08 合为 03。原 04 为[可选实验](native-gcc16/02-toolchain.md#可选附录)，未执行时记为未评估。
下方历史记录保留当时的执行顺序和交接说明，后续以本表为准。

状态用「未开始」「进行中」「待验收」「阻塞」「通过」。只完成实现或静态检查时，
仍有必需验证就记「待验收」。失败写明原因和复现步骤。GPU 硬件未覆盖时按分册单列。

## 逐次记录

每次执行按分册追加一节，同批用例集中记录，在表中链接到该节。保留结论、摘要和必要回执。
重试[复用同一套构建目录](local-build.md#复用同一套构建目录)，允许覆盖旧的中间产物和日志。
下文的历史路径可能已经回收，无需重建同名副本。避免写入密钥、私有配置、完整环境变量或大段原始日志。

```markdown
### 分册编号 / 日期 / 第几次

- 结论与范围　状态，已完成的子项，未验证项及原因
- 输入　上次通过记录，主仓与各 feed 的提交和 tree，未提交改动摘要，来源与有效配置 SHA-256
- 操作　修改的文件，工作目录，实际命令、参数、退出码、耗时、GCC 自举次数及额外重建原因
- 产物　隔离输出路径，M2 代次及输入摘要，索引与根摘要，APK 差异，适用的内核代次和镜像摘要
- 验收　按分册逐项写预期值、实际值和证据路径。分列主机、VM、GPU 与其他实机，列出失败和跳过
- 恢复　保留的上一批产物、回退结果或失败现场
- 下一步　下一分册或本次恢复位置，所需输入及仍需解决的问题
```

未涉及的字段可标「不适用」。复用已有证据时注明原检查点和本次核对的摘要。

<a id="gcc16-03-system"></a>
### 03 / 2026-12-27 / 全功能系统

**范围**　按本次指定范围，仅验收当前 `.config` 的独立副本。原件保留，未替换为配置快照。
在副本上用 `scripts/kconfig.pl +` 叠加唯一选项 `CONFIG_PACKAGE_gcc-full=y`。
两次 `make defconfig` 结果相同。与原输入单独规范化的结果比较，新增 49 个选包（含元包和依赖），
未取消已选包。原有 GCC 15 选项由 Kconfig 迁移至 16.2.1。router 和 router-dev 不在本轮范围内。

工作目录为 `build_dir/gcc16-03/`，记录在 `record/`。主仓、各 feed 和子模块起点见 `refs`、
`status`、`source.json`，已核对 [02 交接](#gcc16-02-build) 的修订和文件摘要。
构建结束时复查 `built/refs` 无变动。主仓为 `f9de17c00924`，改动的两个 feed 为
packages `f02756b3f188`、video `e2037929f1f7`。其余为 luci `3ea9f0062dc6`、
passwall_luci `6a51f95ab385`、passwall_packages `78e0adc6c412`、routing `519acc39b13a`、
taskplan `58d44892a9b7`、telephony `fa3a5f0dc9ad`。各仓完整提交和 tree 见 `built/refs`。
`built/source.json` 记录构建后的工作树差异、未跟踪构建输入和工具版本，摘要为
`86d68205de4871c439fc5ff9d726bab5f4098332e4f7ee6aef751fa3f3c2a17e`。

| 输入 | SHA-256 |
| --- | --- |
| 原始 `.config` | `fdc9da893f0a3050b8c69f9962fe23d93efc26c6f0d84ecc1cbcb01910611530` |
| 加选后的规范化配置 | `932ba8f0ef09c0ca0ba985311754f8883fdf08e89475854574cf6ad590bc2b12` |
| 第 3 代内核投影后的有效配置 | `350efb858fec617be4139bab91d42ba7416612e1d5eb5f3700a56f9a0bba465e` |
| 编译器文件清单 | `e7d4e4de70bb773d08f03a54c7c4a744cc96a63e70fc0ea16ba8c9301afcec3e` |

- 复用 02 的 `core25/m2` 和 `gcn-plugin/base-repo`、`base-root` 独立副本。
  核对签名、APK 摘要、构建根和编译器输入。M2 代次 `m2-6d51e9f191429fa9`，仍为 25 个必要包。
  M3 根 `root-259c5b2c1f28cfc3`。原件和副本 M14 均为 `reuse`，见 `origfull.m2.json` 和 `full.m2.json`。
- `python3 -u scripts/build-and-publish.py build-only -j16 V=s` 使用独立输出，完整参数见各轮 `.cmd`。
  `tools1` 准备 `kernel-tools` 成功，74 个 Kbuild 输入包中的 GCC 与 02 同摘要。
  `tools1.after.kernel.json` 的缺失输入和阻断项均为空。Linux 与支持包输入变化，协调器选定第 3 代。
- `world1` 已生成并验签 `7.4.0-3-amd64` 的 7 个 Linux 包、390 个模块和 21 个支持包。
  Kbuild 编译器为 `gcc (OpenWrt GCC 16.2.1 native-m2) 16.2.1 20261029`，
  目标 `x86_64-openwrt-linux-gnu`，真实内核配置有 `CONFIG_IA32_EMULATION=y`。
  清单摘要 `3ebd44df3f45ae386326ef58fd0dc734f391a5c0b623dbee7d945d269739bb81`。
  `graph-warnings.json` 对照本轮选中的 752 个源码目录，307 条扫描警告均来自未选配方。

**构建诊断**　`world1.log` 中两项工具检查报错后上游仍返回成功，保留修复前的 APK 和日志。

- `screen` 的 `make install` 额外执行 `makeinfo` 并忽略错误。配方只取 `PKG_BUILD_DIR/screen`
  和自带的 `screenrc`。删除未使用的 `PKG_INSTALL` 步骤，保留原有编译与打包规则，见 `record/screen/`。
- `xfsprogs` 的 Autoconf C++11 样例把 UTF-8 字面量赋给 `const char *`，默认 C++20 下探测后
  选择 `g++ -std=gnu++11`。工具检查宏与调用处均加引号，生成 `test -z ""$cxx""`，
  编译器带参数时出现 shell 语法错误。`160-quote-compiler-commands.patch` 修复 C/C++ 命令的
  M4 参数引用并同步发布包的 `configure`，未强制改动语言标准。见 `record/xfsprogs/`。
- `record/kauth/old-CMakeCache.txt` 显示 `PolkitQt6-1_DIR-NOTFOUND`，KAuth 把要求的后端改为
  `FAKE`，省略了授权插件和策略生成器。`world1` 自 21:13:38 至 22:18:15，主动停止任务派发，
  保留在途任务的结果。返回 1，仓中已有 1,645 个 APK，尚未生成镜像。见 `world1.stop` 和
  `world1.changes.json`。修正 `kf6-kauth` 的 `polkit-qt6-dev` 构建依赖，要求 CMake 必须找到
  PolkitQt6。`kf6-ktexteditor` 和 `libksysguard` 显式依赖提供策略生成器的签名工具包
  `kf6-kauth`。这三个包的发行号均加一。
- 首次续跑预检 `afterfix.kernel.json` 建议升至第 4 代。唯一变化来自 Kbuild 的 Perl。
  `Configure` 在已有 Perl 的根中自动探测旧解释器，`Config_heavy.pl` 的 `perl5` 从空值变为
  `/usr/bin/perl`。`130-avoid-implicit-previous-perl.patch` 让旧模块目录探测仅在显式指定旧解释器时启用。
  `fixperl1` 用 `package/feeds/packages/perl/compile` 只重建 Perl，返回 0。`perl` 与 `perl-dev`
  签名 APK 均与 02 逐字节相同，`perlpath` 仍为 `/usr/bin/perl`。见 `record/perl/fixed.sha256`。
  `fixperl1.after.kernel.json` 核对本地差异归零，复用第 3 代。
- `python3-setuptools` 的差异仅在 `_distutils_hack/__pycache__/__init__.cpython-314.pyc`。
  已安装的 setuptools 通过 `.pth` 在安装器启动时提前导入该模块。同一 wheel 在原生根中重放，
  普通启动复现差异，`python3 -S` 配合包目录 `PYTHONPATH` 复现 02 字节码。
  仅该包的 wheel 安装阶段使用隔离参数。`world2` 生成的完整签名包与 02 一致，
  见 `record/perl/setuptools-check1.log` 和 `setuptools.fixed.sha256`。
- `world2` 已复用内核、M2 和原生根。`screen` 和四个 XFS 工具 APK 均与修复前逐字节相同，
  原工具错误未复现。`record/kauth/` 保留四个新包的验签及文件清单。CMake 选择 `POLKITQT6-1`，
  后端链接 `libpolkit-qt6-core-1.so.1`，`kauth-policy-gen` 生成 KTextEditor 和 KSysGuard 两份策略。
- `qsb -O` 找不到 `spirv-opt` 时会返回成功并跳过优化。部分调用使用 `-s`，日志没有提示。
  在独立根安装同批签名 `qt6shadertools-dev` 和 `spirv-tools`，按 Ninja 的生成和替换命令重放
  六个源码目录的 408 项输出，333 项静默。原文件全部匹配关闭优化的结果，355 项与开启优化时不同。
  见 `record/qsb/before3.log` 和 `before3/shaders.json`。
  `world2` 自 22:27:43 至 22:38:36，发现问题后在 Plasma 两个同类目标前停止派发，
  KWin、KScreen 完成后返回 1，见 `world2.stop`。共生成或更新 23 份 `.built`。
  Qt Quick、Qt Multimedia、KDeclarative、Kirigami、KQuickCharts、Union、Plasma Workspace
  和 Plasma Desktop 均在源码中请求优化。补齐这八处 `NATIVE_TOOL_DEPENDS` 并更新发行号。
- `world3` 自 22:39:08 至 22:54:24，签名仓达到 1,681 个 APK。上述八个配方和
  `openwrt-desktop-plasma` 产生新的 `.built`，其余复用。`record/qsb/after1.log` 在独立签名根
  重放了包含两个 Plasma 包在内的全部 412 项优化命令，所有结果逐字节相同。
  `world3.graph.json` 中 11 个修改依赖的源码目录均有正确的 Make 依赖边，已选源码集合未变。
- `world3` 在镜像选包阶段返回 1。`libzstd-dev` 来自同批工具链安装树，和日常命令 `zstd`
  共用源码目录。`zstd.default.install` 只记录命令，无法证明另一个生产者的打包结果。
  组装时按已验签的仓库和 `toolchain-packages/receipts.json` 检查每个选中的后置包的来源、
  M2 代次、打包规则、APK 摘要和源码目录。日常配方继续核对 `.install`，未修改生成清单。
  `record/image-selection/resolve.json` 记录原错误和修复后的选择结果，核对 46 份回执，
  `y` 为 1,294 个，`m` 为 61 个。包括内核固定项的安装请求共 1,296 个。
  `tests/image-tests2.log` 的 22 个用例通过，含分包回执过期、来源错误和普通包漏记的反例。
  `tests/kernel-verify.log` 独立复核第 3 代内核、7 个 Linux 包和 390 个模块。

<a id="gcc16-03-media"></a>
**最终构建与增量**　`world4` 首次成功，`repeat1`、`repeat2` 使用相同输入和输出路径。
三次均用 `build-only -j16 V=s` 和 `--vm-artifacts`，返回 0。`record/comparison-repeat2.json`
对照 749 份 `.built`、749 份 `.built_check`、开发包和工具记录以及所有签名包。
两轮增量的戳与 APK 变化均为 0。每轮出现的 777 条 Make 计时记录包括依赖检查。

| 轮次（新加坡时间） | 用时 | EFI 压缩镜像 SHA-256 | 安装 ISO SHA-256 |
| --- | ---: | --- | --- |
| `world4` 22:57:30–23:02:40 | 310 秒 | `879d3e1bc853e3bbe123db8be916e39e9de82d1a6b57f043152d08c02f537ec4` | `88a7b77c940198dc62e9712bd6a25d7420eddd6da0e64e8caab9a27f829fb36f` |
| `repeat1` 23:04:07–23:09:16 | 309 秒 | `b3fc727d7975f0e60d8c90487b8b51238a7430ea33c2ce278509ee326188f8fb` | `24fe96293291ffc5cb3f165628c5733053000318e2735ed9b1e35c5f128fc5ac` |
| `repeat2` 23:13:17–23:18:23 | 306 秒 | `f871c4efda1a0fec7041d8721c95c4f9eadd2e265f4979484f66eadb741b5fb3` | `365a0c995387515b0a7db90edc1d438220825c4ef6617c24ada4aa088e362925` |

- 从 `tools1` 到 `repeat2` 的八次调用合计 6,600 秒，含中止的两轮和单独重建 Perl，
  不含诊断、测试及间隔。首次构建较慢的 Intel 媒体驱动、Rust、Qt Base 分别约 1,511、
  926、831 秒，均为本仓新增，时间有重叠。见各轮 `.changes.json` 和 `.time`。
  03 全程未启动 M1，自举和主 GCC 重编均为 0 次。内核仅构建第 3 代一次。
- 三次构建的有效配置、生产者账本、签名索引、M2、根、分包回执和内核清单完全一致。
  与 02 的 386 包起点对照，381 个同名包仅 `linux-image-amd64`、`linux-headers-amd64`
  随内核换代。受检的 81 个工具链及配套包全部与 02 同摘要。仓库 1,681 个 APK 中，
  内核 28、M2 归属 24、用户态 1,629。25 个 M2 包里的 `linux-uapi-headers` 在统一仓归用户态。
- `record/media.json` 按介质内容复核。压缩镜像仅 gzip 时间戳不同，解压磁盘相同。
  ISO 文件整体摘要不同，逐一读取的 774 个文件，以及追加的 EFI 分区和安装用 SquashFS 均相同。
  离线仓 761 个 APK 与签名仓逐一匹配。基础系统 600 包，另有 60 个可选包，
  `full-profile` 包含 `gcc-full`。镜像与离线选项均无 `kmodloader-compat`。
- 最终介质位于 `build_dir/gcc16-03/images/`，文件为
  `openwrt-x86-64-generic-squashfs-combined-efi.img.gz`、同名前缀的 `.manifest.json`
  和 `openwrt-x86-64-generic-installer.iso`。签名仓为同级 `repo/`。只使用 `repeat2`
  最终冻结介质进行新系统 VM 验收，旧系统只用作升级和恢复基线。

| 复核对象 | SHA-256 |
| --- | --- |
| 02 对象比较报告 `m2/stage2-stage3-compare.json` | `65140150069a7d24833ed402c67a6066497050bdfa79667d06f6ba5af4a31577` |
| 构建输入 M14 | `d7e3a170e25dc95fd1ce1aeccdf7e0da3a9984231b4e7d35cee22c9bcd2819d4` |
| M2 清单 | `0ebf10dfd2e9e05f54f30e275d1ee8cd4488f840c2aeebd219750e07012b6a74` |
| M3 根清单 `root.json` | `08f2e85548ce6e675943a4809e655f0bb3085e1d0e9e377c1f19622f29278bfe` |
| 签名公钥 | `81702d53112ccbb8566a62ab33d8266241a663cdeb92278c71e17f3d2f28e237` |
| 统一仓 `packages.adb` | `1916f1ee56c30f6dfdc6464c787a9c78f7c65d8242da29f9b78ab0a63b64c8ca` |
| ISO 离线仓 `packages.adb` | `0d898b27b7765e0ffb5f5c283ae163c91494afcbd1c59a0159df2e7e4c18d0f7` |
| 解压后的 EFI 磁盘 | `17f1cedd8a5c44d81e7377736cd72c15ef4850cd49833345235fbf4f6a63ab66` |
| `repeat2` 镜像清单 | `c544ceb44ed4d36b562b0fbe96a823701dd3614e27978b0d2ad3cf73c295523d` |
| `repeat2` 冻结清单 | `8ad25264aecbbb36f0f50743211392ba33a9e3a7fe20233a1dc5afa3227aca37` |

**主机与签名仓**　以下证据均在 `build_dir/gcc16-03/tests/`。

- `core-audit1/` 运行 `native-m2-audit.py --all --check-extensions` 和 `native-batch-audit.py`。
  6,000 个对象零差异，全部四组检查和 10 个探针通过。25 个 M2 包和 48 个用户态包合计
  792 个 ELF、83 个归档、17,125 条编译器标记，未发现错误。批次审计 M2 为 25 包、
  368 个对象、1,967 项版本引用，M3 为 178 包、445 个对象、3,496 项引用，均零问题。
- `abi-repo/` 对 1,681 个签名身份分别求解，核对 ucode、ELF 合约及强符号。
  除 7 个 Linux 包外，1,674 个包共有 3,716 个 ELF，3,675 个 x86_64、41 个 i386。
  32 位文件均属指定的多架构包，工具链扫描未检出受查的宿主或自举路径。
  `final-recheck/` 在这份仓上复跑 02 的 10 组、42 项检查，包括 54 种安装组合、
  31 个纯运行库、语言、LTO、插件、Graphite、TLS、libitm、四种 Sanitizer 和两种设备后端。
  上述两项使用 `world4` 签名仓，同 `repeat2` 的 1,681 个 APK、索引和账本逐字节一致。
- `host1/` 的 16 个主机脚本共 312 例通过。首次把真实的 `NATIVE_KERNEL_DIR` 传给
  发行协调器的临时夹具，4 例建目录时报错。撤去输出覆盖后单独复跑该脚本 31 例全部通过，
  见 `host1/release-isolated.log`。另有镜像选择 22 例、自定义包登记 68 例和用例登记检查通过。
  `artifact.log` 在最终冻结目录运行 `--gate artifact --frozen`，仓、镜像和 ISO 三项全部通过。

**升级基线与预检**　以下为隔离主机测试，实际来宾升级和回退另列。

- `previous/baseline.json` 对照 01A 留存的 `releases/native-pieyoy0n`，校验旧 EFI 压缩镜像、
  解压磁盘、内核清单、签名索引、安装数据库和每个 APK。镜像的 1,252 包与旧签名仓一致。
  实际 world 为 1,247 项，摘要 `df45e83c52cfd6e2fa37e0abfa671be459d824cf1d8121a25c4edd706101a2a5`。
  非特权解包时无法创建 `dev/console`。主机用例排除该节点，在隔离环境单独挂载 `/dev`。
- `abi2/results.json` 比较 15 与 16 的 libstdc++、libgcc_s、libgomp、libatomic、libquadmath，
  旧的 6,802 个受检版本化导出符号及版本定义无缺失。C++ 双 ABI 的同值组合通过，
  两个交叉组合都按预期链接失败。C++20 跨库传递、异常、原子等待、信号量和格式化通过。
  旧 LTO 对象和旧插件均被 16 拒绝，同源码重新编译后通过。
- 对照 [GCC 16 的 libstdc++ 变更](https://gcc.gnu.org/gcc-16/changes.html)，
  包含空基类和非平凡析构的 C++17 `std::variant` 样例，大小和偏移量从 `16/0` 变为 `24/8`。
  `cxx-old/summary.json` 检查旧系统 3,508 个 ELF 的清单和编译器标记，其中 1,112 个直接依赖
  libstdc++。动态符号筛出 28 个相关包、12 对跨包导出和引用关系，涉及 LLVM/Clang、Qt/Plasma
  和 Fcitx5。这是复核范围，不能仅根据符号名认定布局兼容。
- `variant2.log` 用实际开发头文件中的 Qt QML `AOTLookupValidation::Signature` 和 LLVM HLSL
  `RootElement` 复现上述接口。GCC 15、16 各用 C++17 和 C++20 构建动态库，四种布局相同，
  大小及对齐分别为 96/8 和 64/4。16 组互调中字符串、向量、成员切换、析构及
  `dumpRootElements` 均通过。这个结果只适用于测试的具体类型。
- `upgrade/core.plan.json` 使用旧系统副本、02 的签名仓和 `apk upgrade --simulate`。
  无阻断后在隔离根执行同一次六包升级，主机阶段不执行包脚本。只升级 gcc、libgcc1、libstdcpp6、
  libgomp1、libatomic1 和 libquadmath1，world 未变。升级前后旧版 C/C++ 二进制、跨库异常、
  真实 grep、Ninja、Boost.Log 两个库、zlib 和重新编译样例均通过。GCC 私有目录和 C++ 头文件
  只余 `16`，见 `upgrade/{before,after}/result.json`。两边分别用 `RTLD_NOW` 单独加载
  11 个桌面、LLVM 和 Clang 库，Fcitx5 和 Node.js/ICU 探针输出一致，见
  `{previous,upgrade}/desktop-abi.log`。`extensions-pre1.log` 使用 GCC 16 离线编译、安装并加载
  Perl XS 和 setuptools 原生扩展，两个扩展返回 42。
- `upgrade/multilib1/result.json` 在升级后独立安装 `gcc-multilib`，共增加 9 个包。
  C/C++ 默认、`-m64` 和 `-m32` 均通过，32 位 C++ 无需额外头文件参数。错误位宽的库提供者被拒绝。
  移除后所有原包身份和 world 恢复，64 位仍能使用，32 位编译按预期失败。
- 在另一份升级副本安装 `gcc-full`，新增 49 包。`lang-pre1.log` 覆盖 11 种语言、除 COBOL 外的
  10 种 i686 程序、默认 LTO、双后端代码生成及无设备回退。`clang-pre.log` 和 `rust-pre.log`
  验证 Clang/LLD、Rust 与 Cargo。未提供显示服务时 Qt 的 xcb 初始化失败，
  `qt-headless-pre.log` 在离屏环境下通过 CMake、QML、qmake、pkg-config、Linguist 和 SQLite。

**升级前 VM**　`tests/guest/before1/result.json` 记录旧镜像在隔离 KVM 中的实测结果。
系统运行 `7.4.0-2-amd64`，同时为默认、已验证和救援内核。GCC 15.3.0、systemd、
procd 和 ubus 检查通过。与旧镜像直接解包比对，world 和 1,252 包的安装数据库摘要一致。
挂载旧批次的只读 APK 仓，在来宾内验签两个索引并执行离线升级模拟，零阻断、零变更。
旧样例、grep、Ninja、Boost.Log、zlib 和重新编译通过。从该关机快照分支测试升级和恢复。

**全功能镜像与来宾**　`new/results.json`、`new/extracted.json` 复核最终冻结清单、
解压磁盘和实际文件系统。1,301 个已安装包的名称、版本、APK 身份与签名索引相同，
world 共 1,296 项。内核摘要与 ESP、根文件系统及内核清单一致。
`gcc`、`gcc-full` 均为 `16.2.1-r1`，主包与 02 M2 同摘要。

- `vm-suite.sh vm1 -j2 --suite all` 使用 `scripts/tests/run-host-tests.py --gate vm --frozen`，
  两条并发队列共 644 秒，`vm1/reports/summary.json` 记录 16 项通过，零跳过、零失败。
  覆盖 LAN/WAN DHCP、DNS、NAT、LuCI 登录和 RPC、PPPoE、systemd 就绪、libvirt、
  virt-manager、SPICE、Plasma RDP、APK 中断恢复、内核切换与回退。
  `test-native-kernel-guest.sh` 在运行内核对应的头文件上编译、加载和卸载外部模块。
  光盘用 BIOS/SATA/Btrfs，USB 用 UEFI/virtio/XFS，均离线安装并冷启动。
  `full_desktop` 核对全量选包并用同一用户完成 GNOME → Plasma → GNOME。
- `guest/new2/` 直接启动最终磁盘，实际内核 `7.4.0-3-amd64`，安装数据库和 world 均与解包记录
  同摘要，离线升级模拟为零变更。[GCC 来宾探针](../scripts/tests/test-native-gcc16-guest.sh)
  通过 24 个检查点，覆盖默认 LTO、11 种 64 位语言、除 COBOL 外的 10 种 32 位语言、
  NVPTX 与 AMDGCN 双镜像、CPU 回退及无设备时拒绝强制卸载。32 位 COBOL 只验证拒绝。
  `upgrade/multilib-final/` 复核加装 9 包、位宽错误的提供者、移除后的原始身份和默认 64 位。
- 来宾实际加载 `KAuth::Polkit1Backend`，`pkaction` 返回 KTextEditor 和 KSysGuard 的 6 项授权。
  Perl XS、setuptools、Clang/LLD、Rust/Cargo 均通过。Plasma 普通用户完成 Qt CMake、QML、
  键盘事件、XWayland、qmake、pkg-config、Linguist、SQLite 测试，Fcitx5 拼音输入得到「你好」。
  `new1` 首次尝试用无桌面会话的 `nobody` 访问用户总线失败，正式结论取真实 Plasma 会话。

<a id="gcc16-03-delivery"></a>
**升级、回退与交付限制**　旧端为 01A 的已发布快照，目标为 `repeat2` 签名仓。
以下是隔离环境中普通 APK 事务的结果。没有强制重装、跳过验签、改写旧包或分配发布号。

| 场景 | 实测结果 | 证据（`tests/` 下） |
| --- | --- | --- |
| 未启动的旧根副本 | 离线求解后执行 82 项变动，升级 72、新装 5、移除 5。该根尚未登记运行内核，增删的均为具名内核包。主机阶段不执行包脚本 | `upgrade/full1/{plan,result}.json` |
| 已启动的旧系统 | 预演无阻断，普通 `apk upgrade` 连同包脚本完成 77 项变动，升级 72、新装 5、移除 0。1,257 个身份与预期逐包相符，原 world 不变。第 2 代内核继续运行并保留为回退、救援内核 | `guest/upgrade2/` |
| 重启与完整开发环境 | 第 3 代为运行、默认和已验证内核，第 2 代为回退、救援内核，两代均验签通过。再次求解零变动。正常加装 `gcc-full` 新增 49 包，共 1,306 个身份，含 5 个旧内核包。与主机副本逐一核对相同，24 项 GCC 检查、KAuth、Clang、Rust、原生扩展及离屏 Qt 均通过 | `guest/after2/`、`upgrade/post-full/verified.json` |
| 升级后的桌面 | 在升级分支上启动 Plasma，实际 Qt 会话与中文输入通过。Meta+W 打开概览，确认 KWin 进程同时加载旧 `libeffectsplugin.so` 和新 `libQt6Qml.so.6`。退出后进程号不变，plasmashell 重启数为 0 | `guest/mixed2/` |
| 整批回退 | 从升级前只读快照恢复，旧仓两份索引重新验签，模拟升级零变更。内核、服务、旧程序输出、world、全部 1,252 包的数据库与升级前相同，GCC 15.3.0 恢复，未残留 GCC 16 | `guest/restore1/` 与 `guest/before1/` |

`upgrade1` 的事务完成后，临时探针误要求 `/usr/libexec/gcc` 存在。
改用 `gcc -print-prog-name=cc1`、`g++ -print-prog-name=cc1plus` 和 `gcc -print-libgcc-file-name`，
实际都在 `/usr/lib/gcc/x86_64-openwrt-linux-gnu/16/`。私有目录和 C++ 头文件下无旧版残留。
`after1` 等待一次性服务持续 active 超时，`after2` 核对退出时间、`Result=success`、
`ExecMainStatus=0` 和 `kernelctl` 状态。`mixed1` 的进程查询选项写错，修正为
`pgrep -x -u alice kwin_wayland` 后复核。上述重试只用快照分支，未改变产物。

**跨库兼容性**　`mixed-full/report.json` 对旧系统、新装、普通升级和加装全套开发包四种实际组合，
从签名 APK 重建 ELF 清单，与安装文件逐一比对，并校验架构、依赖、强符号和版本需求。
下表只统计用户态。插件的无版本回调用相应宿主复核，GCC 16 的 C 和 C++ 插件分别有 57 和
194 个此类引用，均在对应前端找到。首版夹具错把升级前的 GCC 当成新插件宿主，已纠正。

| 组合 | ELF 文件 | 直接依赖边 | 强符号引用 | 版本需求 | 结果 |
| --- | ---: | ---: | ---: | ---: | --- |
| 升级前 | 3,508 | 27,716 | 535,102 | 33,272 | 通过 |
| 新装 | 3,639 | 27,941 | 553,974 | 35,079 | 通过 |
| 普通升级 | 3,511 | 27,698 | 535,254 | 33,317 | 通过 |
| 升级并安装 `gcc-full` | 3,639 | 28,143 | 554,278 | 35,106 | 通过 |

- `abi-final/` 在实际新根复核导出、双 ABI、旧 LTO 和插件。`cxx-final/reachable.json`
  按实际 ELF 位宽和可达库匹配，1,127 个 C++ ELF 分属 242 个包，48 包命中待查类型，
  37 对实际导出和引用关系，未见跨编译器版本的匹配。旧 28 包中的 85 个受查文件里
  84 个发生变化，仅预编译 `node-bin` 保持原样。新根中 3,599 个 ELF 可读到 GCC 16 标记，
  40 个未读到该标记，没有 GCC 15 标记。未将缺失标记计为重编。
- 升级后旧包到新提供者有 2,842 条直接依赖，涉及 972 对包。`cxx-post-full/reachable.json`
  在受查 C++ 类型中找到 4 对跨版本关系。`variant-{upgraded,final}.log` 的 Qt/LLVM
  各 16 种组合通过。`cxx-real/observe1/` 中，用 GCC 15 消费者加载旧 Qt5Compat、Qt Location、
  KWin 组件，实际分别进入新 Qt QML 的 `validateLookupSignature` 31、16、8 次。旧 Fcitx5
  时间戳格式化通过，普通时间戳不触发本地化转换。另以 `locale1/` 旧二进制触发两项
  `GLIBCXX_3.4.34` 转换函数，旧、升级及新装环境的中英文输出逐字节相同。
- `versions-final.log` 核验 1,546 对同名同版同架构签名包。559 对逐字节一致，987 对解码后的
  ADB 内容也不同，56 对依赖改变。新旧系统共同安装的同版包中，260 对一致、915 对不同，
  其中 53 对依赖改变。普通升级保留全部 915 个旧身份。`diagnosis.json` 逐对记录离线诊断，
  不同的 987 包中 M2 归属 18、用户态 969。964 包需审查，21 包诊断建议另分配发行号，
  2 包被拒绝。这里只与 01A 比较，未对生产发布历史作完整预检。
- 两个拒绝项是 `fcitx5` 的 dbus、spell、unicode 插件和 `kf6-kcodecs` 的 `libKF6Codecs.so.6`。
  4 个文件的 OS/ABI 标记从 GNU 变为 System V，ELF64 和机器类型不变，每个文件的 7 个
  GNU 唯一符号消失。移除的导出均为标准库弱符号或唯一符号。插件的各 1 个全局入口和
  KCodecs 的 84 个全局导出保持一致。`osabi.json`、`cxx-real/public1/` 记录使用签名开发包
  编译的 GCC 15、16 消费者，7 组运行均通过编解码往返和三个插件工厂的实际加载、调用。

**交付结论**　本地全功能配置通过，升级后的包集与新装仍有差异。以上检查只证明受测组合。
保留诊断拒绝结果，禁止原样发布。若另行授权发布，先按[已发布身份规则](apk-rebuild-release.md)
处理 M2 与用户态同版差异、依赖联动及被拒绝的身份，重新冻结并复验受影响范围。
本轮未触发发布、推送、设备检查或部署。GPU 仅复核同批的生成、链接、无设备回退，
AMD 实卡结果沿用 [02 同摘要产物](#gcc16-02-build)。NVIDIA 由 VFIO 占用，未验证。
未测其他实机、CET 硬件强制执行和编译器自身的 LTO／PGO 优化构建。

`record/acceptance.json` 汇总本轮结果。关机后，10 份测试磁盘均通过 `qemu-img check`。
保留磁盘与 UEFI 变量摘要、各轮清单和测试日志，清理 25 份一次性 VM 文件及 3 份临时冻结副本，
详见 `record/disposable.json` 和 `record/vm-cleanup.log`。原 `.config`、01A 基线和 02 的
M2 清单复核一致。`record/final.m2.json` 与 `record/final.kernel.json` 均判定为 `reuse`。

<a id="gcc16-02-build"></a>
### 02 / 2026-12-27 / 完整工具链统一构建

证据放在 `build_dir/gcc16-02/`，当前候选为 `core25/`，复核目录为 `core25-check/`。
最终签名仓为 `gcn-plugin/base-repo/`，配套构建根为 `gcn-plugin/base-root/`。
脚本在 `verify/` 和 `core25-check/qa-final/`。
主仓 `f9de17c009`、packages `f02756b3f` 均含工作区修改。原始构建的各仓修订和树、输入身份、
工具版本及配置见 `candidate3/` 的 `refs`、`source.json`、`tools.log`、`inputs.sha256` 和 `profile.config`。
本节时间均为 UTC+8。

**当前冻结范围**　`core25/m2/` 的格式为 2，`frozen_packages=root`。仓、清单和根各 25 包，
`repo_only_packages=[]`，禁止可选包。过渡检查中的 `core26/` 仍含 `glibc-getent`，
它只由需要的配置选取，已移到用户态。以下为保留集合。

| 用途 | 包名 |
| --- | --- |
| 仅请求 `gcc` 时的 19 包 | `gcc`、`libgcc1`、`libstdcpp6`、`libatomic1`、`libquadmath1`、`libgomp1`、`binutils`、`ar`、`objdump`、`libbfd`、`libctf`、`libopcodes`、`libc`、`libc-dev`、`libpthread`、`librt`、`linux-uapi-headers`、`zlib`、`libzstd` |
| 构建工具 | `make`、`pkgconf`、`libpkgconf` |
| glibc 构建和校验 | `ldconfig` 供 zlib 安装及首批工具配置，`libthread-db` 补齐 libc-dev 的 `libthread_db.so` 链接，`glibc-gconv` 供 GB18030 转码探针 |

| 标识 | 值 |
| --- | --- |
| M2 代次 | `m2-6d51e9f191429fa9` |
| M14 输入 | `d7e3a170e25dc95fd1ce1aeccdf7e0da3a9984231b4e7d35cee22c9bcd2819d4` |
| M2 根 | `4b63f1f1e0d24719c3664cd4797c826937956e5b7fdaa69c4e1d458a08a15157` |
| M2 签名索引 | `3da753dd4cb93b6a962241bce1b019ea856e1837be6fcf1bd3aa03702c7d691f` |
| Stage 2/3 报告 | `65140150069a7d24833ed402c67a6066497050bdfa79667d06f6ba5af4a31577` |

- 复核 `candidate3/` 原始签名、输入差异和编译来源，复用同次安装树，**本次精简新增主 GCC 自举 0 次**。
  重新比较 6,000 个对象，差异为零，Stage 3 来源记录相同。分包回放的 17 个正式包与原件逐字节一致。
  经正式组装、验签和根审计冻结的 25 个 APK 均与原件同摘要。见 `scope-diff.json`、
  `pack.log`、`assembly.log` 和 `core-compare.json`。
- 重新组装的 Stage 3、glibc32、libc、libs 临时覆盖层分别为 6、1、14、20 包。
  `gcc-stage3-i686` 只供 glibc 自举，含私有目录所需的启动文件、C++ 头及静态 libatomic。
  两个压缩库开发包供 binutils 和 Make 构建，三者均不在冻结仓内。见 `layers.log`。
- 分别验证只打包 `gcc-go`、分批追加运行库和插件、从测试仓移走单个前端后补回。
  Make 与 ELF 检查都从同批安装树取得配套库。补回的 APK 与原件同摘要，重复请求不重新出包，
  未选子包未导入。见 `single1.log`。

**M3 怎样使用 M1**　M1 只在工具不齐或恢复失败时为首批工具提供临时构建环境。
本轮直接从签名仓恢复了 M3，另用已有的首批签名包复核冷启动组装，未重编首批工具。

| 路径 | 实测结果 |
| --- | --- |
| 正常恢复 | `core25/import.log` 复用 175 个用户态包，`restore1.log` 另打包 4 个构建辅助包。统一仓共 203 包，其中 24 个归 M2，179 个归用户态，含已交给日常配方的 UAPI |
| 冷启动组装 | `core25-check/wave1.log` 的临时根有 51 包，包括 M1 的 24 包、M2 的 25 包和用户态的 `ldd`、`glibc-locale-utf8`。首批工具组装后为 90 包，M1 为 0。`zlib-dev`、`libzstd-dev` 只在需要的覆盖层安装 |
| 恢复不完整 | `partial1.log` 验证命令行拒绝直接拿含 `bash` 等工具的 203 包仓组装临时根。重新选出 25 个原始 M2 包及 4 个辅助包并签名，临时根、首批根和基线元数据组装通过 |
| 最终构建根 | `root-259c5b2c1f28cfc3` 共 120 包，M1 为 0。与原候选相比仅移除 `glibc-getent`，其余身份与 APK 摘要一致。`core25/batch.json` 核验 M2 的 25 包、368 个对象和 M3 的 178 包、445 个对象，问题数均为 0 |

**两轮复用**　同一 router-dev 配置的 `native-bootstrap` 先完成恢复和 UAPI 刷新。
用 `verify/recheck25.sh 2 3` 复查，实际命令、起止时间和退出码见 `core25/reuse{2,3}.*`。
两轮分别用时 239.44 秒和 6.07 秒，首轮与晚建包共用检出锁。均退出 0，
`M2: reuse`、`Root: reuse`，没有启动 M1、编译主 GCC 或重打用户态子包。
两轮与 `cold.sha256` 的 240 项逐项相同，清单 SHA-256 均为
`3ce3038f72e6901a2285ef6c204810e1ea5465ae1c19c5c2dca91ad6236ab6da`。

**同批安装与主机验证**　`core25/audit.json` 记录精简后的首轮审计。
AMD 插件独立出包后的比较、根、仓和 10 项探针均通过，见 `core25-check/plugin-audit/audit.json`。
扩展审计分开读取 25 个 M2 包和 48 个用户态包，检查 792 个 ELF、83 个归档。
解释器、加固和搜索路径违规数均为 0。48 个用户态包中，4 个 M3 辅助包和 43 个
按需子包与原仓签名文件逐字节相同。余下 1 个是单独修复的 AMD 主机插件。
可从仓库根目录复核，输出另存。

```bash
base="$PWD/build_dir/gcc16-02"
out="$base/core25"
seed="$base/candidate3/.native-bootstrap.x7iaxv0h/m1"
python3 -B scripts/native-m2-audit.py --output-dir "$out/m2" --seed-dir "$seed" \
    --all --userspace-repo "$base/gcn-plugin/base-repo" --check-extensions
```

- `core25/checks/` 在 25 包根复测 C/C++、跨库异常、旧二进制、线程、原子、OpenMP、加固与插件。
  原子操作结果为 42，4 线程归约为 5050。`core25/core-tests/` 复测单装 GCC、Graphite、
  CET 插桩、GNU2 TLS、回溯、十进制、无时区数据及无设备后端的回退。
  两种 LTO 编码由审计探针单独核实。未测试 CET 硬件强制执行。
- `core25/tests/` 的 54 个安装集合通过，含 31 个单装不引入编译器的运行库。
  libitm 并发事务及 ASan、UBSan、TSan、LSan 的缺陷样例和正常对照通过。
  Fortran、Objective-C、Objective-C++、Go、Modula-2、Algol 68、Ada、D 的 64 位和
  i686 用例均通过。COBOL 只支持 64 位，32 位拒绝用例通过。
- `gcc-multilib` 单装共 28 包。`g++ -m32` 自动找到三元组下的 `32/bits/c++config.h`，
  只有自举私有目录需要 `-isystem`。见 `headers-cxx32/` 与 `overlay-headers/`。
  两种 ABI 的同名库分别验证提供者、错误依赖、加载和卸载，移除 32 位包后 64 位仍正常。

**设备后端和 COBOL**　实际参数与日志在 `addons/late*.{cmd,log,rc,time}`。
各次均用隔离的 desktop 配置和 `build-only`，主 GCC 沿用原比较结果。

- `late2` 构建 LLVM 23 后，ROCr 的 `gfx940`、`gfx941` 被 Clang 拒绝。
  `late3` 暴露 ROCr 缺少定宽整数声明。修正 CDNA 3 着色器目标及头文件后，
  `late4` 于 19:53:15 至 20:06:33 退出 0，ROCr、AMD 后端、COBOL 分别用时
  12.22、592.93、16.19 秒。`late5` 切换至 25 包 M2 和 120 包根后通过。
- `core25/cobol-main/` 验证 XML、默认动态链接、`-static-libgcobol` 和显式链接
  `libgcobol.a`。首轮独立编译样例遗漏 `-main`，补齐测试命令后通过，无需修改配方。
- 签名包扫描发现 AMD 的 6 份 `libgfortran.a` 携带 `/work/build/`。
  上游配置未将 `FCFLAGS_FOR_TARGET` 传给目标库。用独立构建目录验证 `FCFLAGS`，
  仅在 AMD 配方指定优化和路径映射。见 `core25-check/pre-amd4.log` 和 `pre-fc/`。
  `late6` 于 20:24:18 至 20:34:57 退出 0，AMD 设备包单项 596.74 秒，其余 385 包不变。
  6 个设备目标的 `libgfortran.a` 和 `libgomp.a` 成员集合未变，后者只变更了
  `openacc.o`。路径问题已清零。见 `core25/final-inventory/{affected,members}.json`。
- 补测发现，装有 ROCr 但缺少 `/dev/kfd` 时，原插件在发现设备阶段直接退出。
  见 `core25/acc-results.log`。将 `gcc-plugin-amdgcn` 转为同名的独立用户态配方。
  仅当默认 ROCr 报资源错误且设备节点不存在或无权限时允许普通探测返回零设备。
  自定义 HSA 库、显式禁止回退和强制卸载仍会报错。
- 首次刷新补丁时直接传入了原始 Kconfig，依赖图要求已被通用内核合并的驱动 APK。
  用 `native-kernel-profile.py` 在副本生成对应的 Make 配置后，`gcn-plugin/refresh2.cmd` 通过。
  `plugin1.cmd` 于 20:47:45 至 20:51:27 退出 0。源码命令的 `prepare --stage m1`
  只提取同版公共源码。插件单项用时 10.71 秒，共编译 3 个对象，链接现有 `libgomp`。
  对照 `addons/late6`，只变更该插件的来源和内容，仍精确依赖 `gcc` 和 `libgomp1`
  的 `16.2.1-r1`。其余 385 个 APK、根和编译器戳一致。见 `core25/signed-inventory/changed.json`。

**最终签名包验证**　`core25/signed-tests/` 保存签名安装、编译和运行日志。
仅请求 `gcc-full` 从空根装入 106 包，与 M2 一并请求时共 112 包。
单独安装 `libgcobol2`、`libnuma1`、`rocm-runtime` 均不拉入 GCC。
时区数据、COBOL XML 三种链接、LLVM AMD 汇编及 LLD 链接通过。

| 场景 | 结果 |
| --- | --- |
| 设备代码 | NVPTX、AMDGCN 单装及共存均经 `mkoffload` 生成对应镜像。C、C++、Fortran 在禁用卸载时均回到 CPU。未验收设备端 C++23 `import std` |
| AMD 实卡 | 指定 `gfx10-3-generic`。OpenMP 强制卸载得到 `VALUE=42 INITIAL=0 DEVICES=1`，C++ 返回 42，Fortran 调用设备库的 `selected_int_kind` 返回 4，二者 `INITIAL=0`。OpenACC 返回 `ACC=42 RADEON=1` |
| 无设备 | 默认 OpenMP 和 OpenACC 均回退到 CPU。显式强制设备时失败。只装 `gcc-full` 再分别运行默认、仅 AMD 和仅 NVPTX 程序均返回 `VALUE=42 INITIAL=1 DEVICES=0`。见 `core25/signed-fallback.log`、`core25-check/default-cpu.log` |
| NVIDIA 实卡 | VFIO 占用，无 `/dev/nvidia*`。未改绑，仅验收代码生成、链接和 CPU 回退 |

**交接到 03**　`handoff/` 记录修订、来源、工作区文件摘要和配置。三份配置均两次规范化一致，
`--explain-m2` 全部为 `reuse`，没有缺失输入。router、router-dev、desktop 的按需分包
分别为 0、9、43，只有 desktop 另选独立 AMD 插件和两个设备后端。见 `tests/graph/checks.json`。
`check9/summary.log` 记录 16 组、312 项主机测试全部通过，无跳过。四份补丁的
`checkpatch.pl` 合计 0 错误，GCN 插件补丁有 8 条与上游 GNU 缩进及调用空格有关的风格警告。

- 最终仓共 386 包，其中用户态 334、M2 生产者 24、已有内核组 28。
  索引 SHA-256 为 `977a4d7a223c75f1e2a4f34b469be571eed907550d1720ca3ed9de9fa382e15d`。
  `gcn-plugin/base-inventory.json` 核验仓库签名、生产者、摘要和 317 条相关路径，无冲突或私有路径。
  两个隔离仓中的 `libcap-bin`、`python3-dev` 同版本不同内容，均不在构建根。
  前者的 capsh 默认 shell 不同，后者的再生成命令和 LTO 节不同。剔除 LTO 节后对象及归档一致。
  见 `gcn-plugin/base-differences.json`、`addons/python-delta/`。没有发布这些本地身份。
- 386 包是工具链工作仓，整仓求解发现内核镜像和 `kmodloader-compat` 缺系统升级依赖。
  02 的用户态范围排除 28 个已有内核包及 schema 3 不安装的 `kmodloader-compat`。
  单独验签的 357 包逐一离线求解通过，1,200 个 ELF64 和 41 个 ELF32 通过 ABI 检查，
  见 `core25/signed-inventory/{userspace/scope,abi/report}.json`。整仓和升级验收留到 03。
- 01B 和原始候选摘要复核通过。隔离内核预检缺 7 个 `work/kernel-tools` 输入，判定为
  `unknown`。03 先准备对应工具并重查内核代次。未重建内核、生成镜像、启动 VM、连接路由器或发布。
  GCC 自身 LTO／PGO 实验未评估。

**原始构建与历史证据**　下文至本节结束记录主 GCC 编译经过、原始 `candidate3/` 的 73 包仓及后端调试。
旧仓的安装范围、清单和代次只用于对照，不再作为新构建输入。

**构建经过**　总计发起两次主 GCC 普通三阶段自举，另有一次在 M1 中止。

- `candidate/` 17:06:53 至 17:29:21，输入 `8cedb0334009419f…`。GCC 内建比较完成，
  分包发现 HWASan 的 5 项未归属，未激活。保留原日志和安装树。用 `trial01/`、`diagnostics/1/`
  回放分包、签名安装和 glibc32，补齐 `libhwasan0`、开发链接及 glibc32 所需的同批 C++ 库。
  由实际 configure 调用区分两阶段 Phobos，复核 i686 libgcc 的真实输出路径。
  修正语言运行库的路径映射、Ada 和 Modula-2 加固及 i686 Sanitizer 的链接搜索路径。
- `candidate2/` 17:46:44 至 17:50:51，输入 `a85b176fed95d863…`。扩展 32 位测试发现
  `cc1gm2` 重复拼接 `32/32`、i386 链接脚本找不到间接依赖 `libm.so.6`。主动在 M1 停止，
  没有启动 GCC。用留存对象在 `multicheck/` 单独验证了 GM2、GNAT、链接脚本和驱动修复。
  诊断包均未进入正式候选。
- `candidate3/` 18:00:06 启动。源码、ABI 默认值和 M2 配方已变化，见 `changes.json`。
  `review4/` 下三份配置各两次 `defconfig` 一致，`--explain-m2` 对照 01B 均判定重建，无缺失项。
  三者与禁网两轮回放的 M2 输入均为
  `ffa8a538aba77101946a6401c3e6e32d6775274d15735e011fffe8238a9e3a36`。
  公共源码树摘要与 01B 一致，M2 树为
  `8f4eae893ba03dcd978fd080641f281f2da84e3ca4dd2dcd89604f097e82a3b8`。
  `check3/summary.log` 记录 16 组 304 项主机测试通过，无跳过，含仅变更可选前端载荷的消费者重编测试。

**封存与恢复**　以 router-dev 的隔离参数运行
`python3 -u scripts/build-and-publish.py build-only -j16 V=s native-bootstrap`，完整变量见
`../args.sh` 和 `bootstrap.time`。M1 为 `m1-host-gcc-1af96774adacd2cf`，
12 个签名 RPM、三个 Ada 生成器、8,213 项交接文件、14 项启动和非共享库文件均已复核。
C、C++、i686 C 三个探针通过，逐个移走 9 项交接输入和 5 个工具均被拒绝。
Stage 3 实际挂载中无宿主编译器和引导 sysroot，见 `handoff-review.log`、`stage3-mounts.json`。

- 内建比较成功。独立比较 6,000 个对象，差异、缺失和排除差异均为 0。
  797 个单阶段对象另核摘要，含两种 ABI 各 346 个 Phobos 对象、103 个 Ada 工具对象和两个 Ada 运行库对象。
  39 个关键产物与安装目录逐字节匹配，见 `m2/stage2-stage3-compare.json`、`inventory/stage3-only.json`。
- 18:27:58 封存后，统一仓导入因旧代码写死 32 包而停止。保留 `.native-bootstrap.x7iaxv0h/`，
  改为按封存配置核对完整包集合、唯一版本、文件名与 SHA-256。旧 32 包和新 73 包通过，
  缺包、额外包和清单不符被拒绝。复核原 M1、M2、UAPI 和比较报告后，在同一隔离输出内以
  reflink 保留已验签 M2 的原样副本，`frozen.sha256` 核对清单、比较报告、73 个 APK 及索引。
  18:30:40 协调器带原 `NATIVE_SEED_DIR` 恢复，预检与执行均为 `M2: reuse`，
  未重编主 GCC。见 `recover-m2.log`、`restore-inputs.json`、`restore.log`、`m3-records/`。
- M2 代次 `m2-c35edd0929a5dcbc`，核心根 26 包，仅入仓 47 包。签名公钥与 01B 相同。
  M2 根摘要 `e7d7cf3db51545b3abd59bb441ace0d32b64c7fd5a2b8d3caddaa9230a8c47df`，
  索引摘要 `c672cce409d443d71b7d7dd152f42128e096e13e6dccaa95c2bbb6140259ef78`。

**实际安装范围**　对照 01B，核心根包名集合完全相同。仅入仓由 6 包增至 47 包。新增的
41 包包括语言前端和运行库 22 包、双架构 9 包、事务内存和 Sanitizer 8 包、GPU 插件 2 包。
分别在空根中向同一份 M2 签名索引请求一个包，计数含自动安装的依赖。

| 请求 | 总包数 | 核验结果 |
| --- | ---: | --- |
| `libstdcpp6` | 3 | 仅带入 `libc` 和 `libgcc1`，见 `tests/installs/` |
| `gcc` | 19 | 64 位 C、C++ 线程与异常运行通过，见 `standalone/` |
| `gcc-multilib` | 28 | 额外带入全部 9 个双架构包，默认 64 位和显式 32 位可用，见 `m2-headers/` |

项目基础构建根在 `gcc` 的闭包上再加 `make`、`pkgconf`、`libpkgconf`、`ldconfig`、
`glibc-gconv`、`glibc-getent` 和 `libthread-db`。这些计数只描述空根求解，不能当作镜像新增包数。

**Multilib 头文件与默认架构**　签名空根只请求 `gcc-multilib`。用
`g++ -m32 -H -v -O2 -pthread` 编译使用标准库、异常和线程的程序，无额外 `-isystem`，
自动命中 `/usr/include/c++/16/x86_64-openwrt-linux-gnu/32/bits/c++config.h`，
加载 `/usr/lib32/libstdc++.so.6`。两种 ABI 分别输出 `CXX=42 ABI=32` 和 `CXX=42 ABI=64`。
在 glibc32 专用临时层，`-B` 和 `-L` 只能补足启动文件和库，单独使用会报
`bits/c++config.h: No such file or directory`。只给该层的 CXX 加 `-isystem` 后成功，
见 `m2-headers/`、`m2-cxx32.log`、`m2-overlay.log`。

`multilib.mk` 从配置取 GCC 主版本和目标三元组，完整移除两组 flags 原有的 `-march=…`，
C/C++ 驱动统一传 `-m32 -march=i686`。回归覆盖模拟主版本 17 及 x86-64、v2、v3、v4。
glibc 的 `links-dso-program` 实测分别为 ELF32 和 ELF64，见 `proof/glibc.json`。
取消 GCC 16 通用 `--with-arch` 对分架构选项的覆盖。实测两驱动默认及 `-m64` 为 x86-64，
`-m32` 为 i686。原生运行库构建仍可显式指定 CPU 选项，本批只在 x86_64 主机验证兼容执行。

**分包和签名**　阶段 3、glibc32 专用层、libc 和 libs 覆盖层分别使用 6、3、15、21 个同批包。
8,510 个安装输入中 8,428 个有归属，82 个按规则裁剪，含 54 个开发或 libtool 元数据、
25 个文档或调试辅助文件及 3 个 `libcc1.so*` 文件。最终 45 个 GCC 包有 8,430 个路径和 47 个链接。
对照 01B 六包，1,710 个原有载荷路径全部保留，无迁移和链接目标变化。新增四个卸载启动对象和
私有 `libisl.so.23` 均归 `gcc`。编译器输入从 2,210 项增至 2,224 项，另计入 8 个已有工具和
BFD 插件链接，35 项摘要变化，见 `inventory/`。

- `proof/` 逐一追溯 265 个 ELF64、189 个 ELF32 和 71 个静态库。
  其中 524 个与构建树匹配，私有 ISL 用最终 `xgcc`、ISL 和 GMP 静态库重链后字节一致。
  410 个签名包内文件与安装树完全一致，115 个剥离符号的 ELF 可加载节内容相同。
- 18:41:03 激活隔离根 `root-6235967d5bdef3de`，安装 121 包。统一仓含 247 包，
  其中 72 个 M2 生产者和 175 个用户态生产者，日常 UAPI 接替引导 UAPI。
  统一仓索引 `bd90a25e2edad4617f4cb47971216f9b617451f92efcd060c69b46550371abb7`。
  `batch.json` 中 M2 和 M3 分别审核 73、174 个包和 885、444 个对象，均无问题。
  `abi-review/` 使用发布流程的只读签名求解、ELF 清单和符号校验，覆盖 835 个 ELF64 和
  41 个 ELF32 动态对象。另复核 01B 原仓 206 包、775 个动态对象。
- `tests/installs/` 验证 53 个安装集合，31 个运行库单装均不带编译器。GCC 版本不匹配时安装被拒绝。
  `tests/graph/` 三配置的 Make 生产者均由 M2 满足，晚建包走独立配方。
  router 的 `gcc=m`，router-dev 选核心 GCC、事务和 Sanitizer，desktop 选 `gcc-full`。
  这里核对的是选包结果，镜像和 ISO 见 03。

**功能验证**　`checks/`、`tests/`、`m2-suites.tsv`、`suites.tsv` 保存原始命令、实际包身份、
根摘要、退出码和输出。测试在无网络、无引导层的只读根执行。

- C++ 跨库异常、旧二进制、线程、libatomic、OpenMP、默认 PIE、原生加固与 GCC 插件通过。
  Graphite 转换和私有 ISL 加载通过，结果 990000。GNU2 TLS 有 TLSDESC 重定位且线程隔离正确。
  CET 验证 GNU property 与入口指令，未验证硬件强制执行。C++ 回溯为 5 帧，缺时区数据时纽约查询失败。
  十进制运算结果 42，并发事务计数 20000。ASan 越界、UBSan 溢出、TSan 竞争和 LSan 泄漏
  均命中指定诊断及源码位置，无缺陷对照均通过。
- 默认、`-m64` 和 `-m32` 的 C/C++ 编译链接和运行通过，x32 被拒绝。
  同 SONAME 的两种提供者分别验证单装、共存、错配、移除、动态加载和错误链接；
  移除 Multilib 后 64 位开发环境仍可用。i386 链接脚本搜索 `/usr/lib32`，
  64 位脚本与 01B 相同。
- Fortran、Objective-C、Objective-C++、Go、Ada、D、Modula-2 和 Algol 68
  分别通过 64 位和 32 位程序。32 位 GNAT 使用匹配的 `--RTS`。COBOL 64 位前端在无 libxml2
  的 M2 根生成对象，`-m32` 明确报 `COBOL requires a 64-bit configuration`，不计为支持。
- `native-m2-audit.py --all` 的比较、根、仓库和 10 个探针全部通过，含 zlib 单分区 LTO、
  zstd LTO 及缺开发头文件的反例。M1、M2 根均未改变。见 `audit.json`。

**两轮增量**　同一 router-dev 候选的规范化输入为
`5b87240475c8ff217c9c79e61c41ee36834cd179a3a14a9d11c41d9fcb7db359`，有效配置为
`6a38c942d54653a2c216b3bd10cb8626341b267c2e449878f0cfc48ea6c1fdd5`。
恢复完成后不指定引导根，原命令两轮耗时 22.81 秒、16.53 秒，均退出 0。
每轮前后 `--explain-m2` 均为 `reuse`，执行日志均有 `Root: reuse` 和 `M2: reuse`。
两轮未启动 M1 或重编主 GCC。清单、比较报告、签名包、索引、生产者、根清单和编译器戳等
330 项均无变化。`cold.sha256`、`repeat-1.sha256`、`repeat-2.sha256` 的 SHA-256 均为
`ea1c3060623c74ea46a89ea9f949bb0899fb15ef9b2141570b949fe74e9b7a9a`。

**晚建包**　以 desktop 的 `addons/` 隔离目录和同批 M2 继续。复制已验签的统一仓，
核对装入包和根树摘要相同。初次 Make 依赖图因缺少 amd64 内核组停止。
复制并通过 `native-kernel-track.py --verify-only` 校验已有的 `7.4.0-2-amd64` 签名组，
供生成依赖图使用。未编译、改代次或验证 GCC 16 内核。实际参数和日志见 `addons/late*.cmd`、
`addons/late*.log`，不使用默认构建目录写入产物。

- 构建入口为 `python3 -u scripts/build-and-publish.py build-only -j12 V=s`。
  `late1` 因缺内核清单退出 1。补齐后 `late1b` 完成 `zoneinfo-core`，在 NVPTX 的
  libcpp 诊断字符串处退出 1。只对设备编译器 C++ 保留 `-Wformat-security` 警告并取消升级为错误。
  `late1c` 设备编译成功，APK 检查发现缺少三个 SONAME，退出 1。两个后端显式声明
  `libgmp`、`libmpfr`、`libmpc` 运行时依赖，开发依赖仍由签名覆盖层提供。
  共享配方纳入三个包的 `SCAN_DEPS`，旧缓存回放只刷新这三项，见 `addons/metadata-final/`。
- `late1d` 18:57:32 至 19:01:11 退出 0。NVPTX 单项 181.27 秒，新增一个包，
  前 277 个 SHA-256 未变。相对路径 configure 和目标前缀工具避免把构建目录写入驱动。
  NVPTX 单独补丁让 PTX 内联汇编行号使用已有的前缀映射，两个库的普通及 mgomp 版本
  均不再含 `/work`。目标 newlib 缺 `jmp_buf`，libstdc++ 按上游规则用空对象替代
  可选 C++23 模块对象，未验收设备端 `import std`。
- `candidate3/late-tests/` 中，装入时区数据后纽约冬、夏和 UTC 偏移为 −18000、−14400、0 秒。
  仅装 NVPTX 后端，C 默认与显式卸载均经 `mkoffload`，程序中有 `nvptx_data` 和 PTX 代码。
  C++ 与 Fortran 亦生成了设备镜像。禁用卸载时三者均返回 42，`omp_is_initial_device()` 为 1。
  无后端、缺目标的反例均通过。NVIDIA 设备由 VFIO 占用，无 `/dev/nvidia*`，未改绑，实卡未验证。

<a id="gcc16-02-deps"></a>
### 02 / 2026-12-27 / 依赖修复与复核

**准备检查通过，正式构建待验收。新增 GCC 自举 0 次。** 沿用下方准备记录的主仓和 packages
修订，包含本次工作区修复。证据位于 `build_dir/gcc16-02/review`，保留 01B、原 02A 和上次准备现场。

- **最新输入**　三配置分别两次 `defconfig` 一致。对照 01B 的 `build-only --explain-m2` 均为
  `rebuild`，无缺失输入。三份 `m2-vs01b.json` 和禁网两轮 `native-gcc16.py replay` 的 M2 指纹同为
  `8cedb0334009419fe1d99b5b8514eac871fbca236b1d9bc4c31a43d94c2d7c5e`。
  两轮 M2 源码摘要一致，见 `replay-final/replay.json`。
- **引导与交接**　在 01B 临时副本用锁定的引导工具执行顶层 configure，编译三个 Ada 生成器。
  撤销宿主驱动挂载后运行 `gen_il-main` 和 `xsnamest` 成功。Ada、D 和 32 位 C 小程序通过，
  仅直接依赖 libc 的 32 位程序执行线程退出和取消成功，见 `configure.log`、`probe.log`、`thread.log`。
  已修正 Ada 默认库目录、D 交接清单、后生成对象比较规则、32 位覆盖层输入和 ISL 重链参数。
- **分包与后置依赖**　保留六个 GCC 核心包，新增可选 `gcc-libitm`。01B 安装树加模拟文件分为
  44 个 GCC 包，1,888 个输出，48 条链接的目标均可由依赖取得，见 `full-split.json` 和 `check.log`。
  M2 计划 72 包，核心根 26 包，仅入仓 46 包。三份 Make 图使用包名夹具，只有 desktop 选中
  AMD 后端及 ROCr、libnuma。两种卸载驱动保留检查和 Ada、D 交接篡改反例通过。
- **主机检查**　M2、M14、host-gcc 的 gcc16 和 stage1 用例、seed、package-inputs 及 ELF 双架构和
  求解用例合计 89 项通过。GCC 15 回退根和 01B 归档复查通过，见 `graph-test.log`、`archive.json`。
- **待验收**　用 router-dev 新隔离目录统一自举一次，再验证真实签名包、独立安装、后端和设备运行。
  COBOL 需验证静态 libgcobol 配动态 libxml2，当前 libxml2 包不提供全静态链接所需的归档。
  本次未构建正式 APK，未运行 VM 或 GPU 实机测试。

<a id="gcc16-02-prep"></a>
### 02 / 2026-12-27 / 完整工具链构建准备

**准备检查通过，正式构建待验收。新增 GCC 自举 0 次。** 主仓 `f9de17c009`、packages
`f02756b3f` 加工作区修改。证据位于 `build_dir/gcc16-02/prep`，`summary.json` 记录各仓版本、
签名公钥摘要、主机 GCC 和配置摘要，`source.sha256` 记录 39 个修改或新增的实现、配置及测试文件。
`SHA256SUMS` 的 SHA-256 为 `e161947fc66da4371a1f34b8384874b351db495d72fa90df1e0344ec59ea8edb`。

- **统一输入**　router、router-dev、desktop 在独立目录各做两次 `defconfig`，输出稳定。
  对照 01B 的 `build-only --explain-m2` 均为 `rebuild`，无缺失输入。最终 M2 指纹同为
  `b1162227beb1da570611ea62d808858b5d1980a5556491569c00afb71e5de8eb`。
  `replay-locked/inputs.json` 记录 11 种语言、Graphite、GNU2 TLS、CET、十进制浮点、C++ 回溯与时区、
  libitm、Sanitizers、双卸载目标和 m64/m32。M2 构建 COBOL 前端，libgcobol 和设备后端另有日常配方。
- **来源与引导**　`scripts/native-gcc16.py verify` 核对签名和 28 项输入。`stage1-tools` 核对
  [12 个 Fedora RPM](../toolchain/gcc/gcc16-stage1.json) 的签名、身份及摘要，未安装到宿主。
  禁网执行两轮 `replay`，源码和补丁结果一致，见 `replay-locked/replay.json`。另检查了 NVPTX Tools 和
  Newlib 的离线解包。在 01B 引导驱动的临时副本中检查 GNAT、GDC、运行库和 i686 CRT。首次
  `gcc -m32 -###` 预演发现 glibc 启动对象误选 64 位，改用 `startup/32` 后复查双架构、Ada 和 D 的
  搜索与链接参数，见 `driver-test.log`。实际编译与链接仍待统一构建。
- **真实旧批次**　GCC 15 回退根签名和 APK 审计通过。01B 比较 2,723 个对象，差异为零，原 32 个
  签名 APK 和核心根复核通过。留存的 `ipkg-install` 六包回放产生 1,710 个路径，清单与原 02A
  第 2 次逐字节一致，见 `archive.json`、`legacy/manifest.json`。默认基线与 01B 冷备摘要通过。
- **模拟新增载荷**　用旧安装树加模拟文件检查 43 个 GCC 子包，1,886 项分配、29 项裁剪，含两个新增链接
  共 1,888 个输出，见 `full-split.json`。计划 M2 共 71 个 APK，核心根维持 26 个，另 45 个仅入仓。
  用本批 Make 选包数据和原签名根检查三份依赖图，GCC、glibc 由 M2 满足，desktop 另选三个晚建源包。
  依赖图仍有其他配方的宿主依赖警告，见各目录 `graph.log`。此项未生成新签名包。
- **主机检查**　15 组共 262 项通过。运行 `scripts/tests/test-native-{m2,m14,m15,seed,run,package-inputs,state-migration,repository,m3-pipeline,root,release,pkg}.py`、
  `test-allocate-rebuild-releases.py`、`test-native-host-gcc.py -k gcc16 -k stage1` 和
  `test-elf-abi.py -k multilib -k real_solver`。主仓和 packages 的 `git diff --check` 通过。
- **后续**　三份隔离目录的 `--explain-kernel` 均为 `unknown`，尚缺新 M2、根、仓库及内核工具输入。
  不分配代次。统一出包后核查实际 Stage 交接、对象比较、分包归属、签名安装、功能和两轮增量。
  尚未构建新工具链或镜像，未做 GPU、VM、实机或发布验证。

<a id="gcc16-02-audit"></a>
### 02 / 2026-12-27 / 自举审计预检

**待验收，新增 GCC 自举 0 次。** 主仓 `f9de17c009` 加本次工作区修改，packages 为 `f02756b3f`。
证据目录为 `build_dir/gcc16-02/audit-20261227`，其中 `source.sha256` 记录代码与测试文件，
`SHA256SUMS` 的 SHA-256 为 `56bafd8f86bced8ec3eb4237f44a27e0942986a1f75d01ea038334edc6ded6bf`。

- **主机测试**　用 `python3 -B` 执行 `scripts/tests/test-native-{m2,m14,seed,run,package-inputs,state-migration}.py`
  各套件及 `test-native-host-gcc.py -k stage1 -k gcc16`，共 103 项通过。完整语言集、双卸载目标、
  Multilib、前端和运行库来源仅用夹具验证。配置互换、错误 ABI、缺文件、对象差异和清单篡改均被拒绝。
- **旧产物复核**　GCC 15 回退根通过签名及 APK 审计。用 `scripts/native-m2-audit.py` 对
  `build_dir/gcc16-01b/candidate3` 的 `m2` 和 `seed` 执行 `--check-compare --check-repo --check-root`，
  退出码为 0。复核 Stage 1 选择，Stage 2/3 比较 2,723 个对象，差异为零，签名仓 32 个 APK 和根均通过。
  详见 `audit.json` 和 `preflight.json`。
- **复用与后续**　用 01B 有效配置查询现有配方，M2 摘要仍为
  `92961771ff37771fa67206347edd4540fb240985e76b871af79ada5f79c717c8`，与原 02A 第 2 次预检一致。
  默认基线及 01B 冷备摘要检查通过。原 02A 保持暂停。下一步集中补齐完整配方、引导依赖、分包和
  双架构依赖规则，再统一自举。未运行新工具链、VM、GPU 或实机验证。

<a id="gcc16-01a-1"></a>
### 01A / 2026-12-27 / 第 1 次

**通过。** 完成旧批次留存、签名源码核验、两轮禁网重放、故障测试及格式 2 输入检查。
默认 GCC 仍为 15.3.0。没有配置迁移、自举、制包、VM、GPU、实机、推送或发布。
下文的 `out` 为主仓下的 `build_dir/gcc16-01a`。证据索引 `$out/SHA256SUMS` 的 SHA-256
为 `bda5b62f5ff32604a995f781a5e9ef4a8366ab1b1fe7a636e8d6f7e7a829ed6e`。

#### 01B 使用的修订和输入

| 仓库 | 01A 前的 main | 交接 commit | 交接 tree |
| --- | --- | --- | --- |
| 主仓 | `d50fc40453` | `89f5232f542a99b5b17f77b857372bcdd4a7a5df` | `73dde07caf576d60523f17a07c00c70ce61cafd5` |
| packages | `5664eeb67f` | `3ae968a5c9412c7536fa96f770eb2bb76f0293ab` | `393009654174f2f6e7cab74aa429ff2e1ce9dc76` |

两个实现提交仅在本地。主仓和八个 Git feed 的完整前后修订、tree 见 `refs.before`、`refs.after`，
其余七仓未变。开始时主仓已有计划、索引、分册和本记录的文档改动，见 `status.before`。
实现提交只包含本步的源码、规则、补丁表、测试和 feed 说明。提交后重算的输入与重放批次一致。

- [主仓来源清单](../toolchain/gcc/gcc16.json) 的 SHA-256 为 `231954d855e8483486cf1629361d76bf0defd6ab26065345b98e1ec9e1ba3403`。
  以 `dl/gcc-16.2.1-3.fc45.src.rpm` 和同目录的 `gmp-6.3.0.tar.gz`、`mpfr-4.2.2.tar.gz`、
  `mpc-1.3.1.tar.gz` 为输入。每次从已验签 SRPM 提取成员，禁止以独立同名 tarball 代替。
- packages 的 `devel/gcc/gcc16-series.json` 按执行顺序登记条件、应用位置、层级、摘要、允许偏移和理由，
  SHA-256 为 `604d16ea45aab3c7d2b82ca342b7862a36da8c57dc24f5bb14a8a32e05a5fe8f`。
  同目录 `gcc16.md` 列出 %prep 的取舍、21 项旧补丁及交接补丁的逐项审核结果。
- 使用 [公共准备规则](../scripts/native_build/bootstrap/gcc16.py)、[M1 入口](../scripts/native_build/bootstrap/gcc.py)
  和 feed 的 `gcc16.mk`。M1 开工前先验来源，展开回执摘要进入 seed。M2 对照 M1 的公共树和补丁清单。
  [配方查询](../scripts/native_build/m2/recipes.py)只读声明及本地规则，CLI 和重放工具不计入准备规则摘要。

#### 旧批次与恢复

以 `verify_m2_root(check_apk_verify=True)` 分别复核 `build_dir/native-m2` 与 `$out/gcc15/m2`。
两处均无错误。副本含旧只读根、32 个签名 APK、索引、清单及比较报告，根内 26 包。
主仓 / packages 的构建修订为 `900158f02e` / `1b858969bf`，代次为 `m2-5f7642ee45ad5b20`。
GCC 和五个运行库均为 `15.3.0-r2`，libc 为 `2.44-r2`，binutils 为 `2.46.1-r1`。
旧报告的 2,504 个对象无差异或双向缺项，本次校验报告摘要，未重新比较对象。

| 旧批次证据 | SHA-256 |
| --- | --- |
| 默认有效配置 | `4528251817bcc509fd92690562b70cf703d6ee6755cce51054bd6ab228819879` |
| M2 输入，外层 1、输入 2 | `b58972ce757f4fc51e2900f56235d88353e32f187b589c221edc563b5ad44e69` |
| M2 根 | `8527cd25b56c5df134b72934eadb1af40cb5b8a5f15658c885622ef6fe343cb7` |
| M2 索引 | `c99c1c33816a34ba851bb3834096fd473476f89caa990e956626c5249bfc132c` |
| 已发布 `releases/native-pieyoy0n` 的总清单 | `6e7d457ab446e479cf8b9bd5d28b15c204fe0935a1cebea40cbb7a493e65c834` |

`gcc15/published` 另列已发布的 native 索引和 GCC r1、r2 身份，未推断设备安装版本。
从旧 CRT 交接层保存了 `stage1-c`、`stage1-cxx`、源码和命令，两个程序摘要与原探针回执一致。
`gcc15/samples` 保存了验签通过的 grep、Ninja、Boost.Log 和 zlib APK。编译参数、预期输出和
`readelf -W -d -V --dyn-syms` 结果见 `gcc15/`，由 `samples.sha256` 汇总。未运行样例。
原工作区的配置、旧 M2、根清单和统一仓索引复核通过，见 `baseline.sha256`。未触发回退或更换旧资产。

#### 来源、重放与故障检查

从锁定的 Fedora 45 稳定更新地址取得 SRPM。临时 RPM 数据库只导入 Fedora 45 主公钥。
`rpmkeys -Kv` 的完整指纹为 `4F50A6114CD5C6976A7F1179655A4B02F577861E`，签名、头部及载荷均为 OK。
SRPM、SPEC、GCC、ISL、NVPTX Tools、Newlib、14 个随包补丁以及三份数学库归档全部匹配。
`rpmkeys.log`、`members.sha256`、`verify.json` 留存原始证据。
`rpmspec -P --target x86_64` 展开见 `expanded.spec`，其 sysroot 包名宏警告不涉及 %prep。
`check-updates` 仅查询 Fedora 45 稳定仓和稳定更新仓，分别为 `16.2.1-2.fc45.1`、`16.2.1-3.fc45`，
未改锁定值。试展开时用户命名空间无法恢复 ISL 归档的原 UID，改用 `--no-same-owner` 后重试通过。

实际在仓库根目录执行以下命令，退出码均为 0。重放耗时 38.282 秒，其他检查未分别计时。
`gcc16.config` 是 router-dev 的临时 Make 夹具，仅替换 GCC 选择和版本字符串，未经 Kconfig 归一化。
复跑须为 `--out` 指定尚不存在的目录，并同步调整独立核对脚本中的重放路径。

```sh
out="$PWD/build_dir/gcc16-01a"
python3 scripts/native-gcc16.py check-updates
unshare -Urn python3 -B scripts/native-gcc16.py verify
unshare -Urn python3 -B scripts/native-gcc16.py replay --config "$out/gcc16.config" --out "$out/replay"
unshare -Urn python3 -B "$out/compare.py"
unshare -Urn env PYTHONPATH=scripts python3 "$out/negative.py"
unshare -Urn env PYTHONPATH=scripts python3 -B "$out/profiles.py"
unshare -Urn bash "$out/host.sh"
```

两轮均通过 `Bootstrap.unpack()` 和 M2 的实际 Make `prepare` 入口，未进入 configure 或 compile。
公共树应用 12 个 Fedora 补丁和 5 个本地补丁，包括 5、6、50、990、991，排除文档 7 和 RHEL 100。
M2 再应用交接补丁。两轮分别保存在 `replay/first` 和 `replay/second`。两份 M1 回执 `m1/gcc16-source.json` 逐字节相同，
两份 M2 回执 `stages/m2-final/build_dir/gcc-16.2.1.source.json` 也逐字节相同。见 `replay/replay.json` 和 `compare.log`。

| 两轮一致的项目 | SHA-256 |
| --- | --- |
| router-dev 临时输入 | `4d95baaf55784d17ec2c2f2e74f10dcdcfc72164a3e7139973bf0ef0eef4511c` |
| 三配置 GCC 16 夹具的 M2 输入 | `7077f4080950c88ee3341a9012ab245992fcf5ba31be09ad71fd389ed4bb9e89` |
| M1 与 M2 公共树，166,568 项 | `56cf015c70c44c0b1293ee60b116d5cf7da587970952b62e594aabf3240ca0ac` |
| M2 完整源码树，169,862 项 | `f3ff711eb6bd9d5a02b30c72ba342e2c6f918439d380fd780b0a328086741a68` |

落盘后独立按相对路径、类型、权限、内容和链接目标重算，仅排除 Make 的准备戳。
两轮均只改变 `Makefile.in` 和 `configure`，新增 GMP、MPFR、MPC 目录及三个链接。
M2 保留 GMP 探针修正、MPFR 禁用 LTO 和 Stage 1 交接。公共树保留空 DEV-PHASE 和日期 `20261029`。

- **故障副本**　`negative.log` 的 10 个反例全部被拒绝。覆盖篡改或删除内层 GCC、交换 5/6、删除 50、
  重复 990、改交接补丁、错密钥、缺 SRPM、保留旧选择及 15/16 同选。
- **主机测试**　`host.sh` 与 `host.log` 记录所选用例。host-gcc 8、seed 8、M14 9 项均通过，无跳过。
  覆盖反向、模糊、额外偏移、签名和回执异常、来源和规则变更、引导参数漂移、旧格式、无关改动复用。
  两仓 `git diff --check` 通过。主仓提交钩子另有 60 个脚本全通过，3 个部分跳过，1 个整体跳过，0 失败。
  缺 M11 旧目录、提交测试禁用宿主编译、缺 whiptail 和 BusyBox ash，详见 `main-commit.log`。
- **复用**　默认及三份原生配置逐一执行 `python3 scripts/native-release.py build-only --explain-m2`
  （快照传 `NATIVE_CONFIG=configs/x86-64-native-<profile>.config`），均为 `reuse`。三份 16 夹具
  经 `effective_build_inputs()` 和 `decide()` 判定重建，差异仅在 GCC，详见 `profiles.json`。
  16 的正式归一化预检、候选激活和两轮构建复用留到 01B。

#### 恢复与下一步

先运行 `(cd "$out" && sha256sum -c SHA256SUMS)`、`sha256sum -c "$out/source.sha256"` 和
`(cd "$out/gcc15" && sha256sum -c samples.sha256)`。证据缺失或不匹配时先补验 01A。
**01B 切换前**，用隔离的旧 GCC 15 最终工具链补齐带共享库、跨库异常传播的最小 C/C++ 签名样例，
并记录升级前输出。已留存的 Stage 1 探针未打包，不能覆盖该项。随后按 [01B](native-gcc16/01-bootstrap.md#01b-普通自举)
迁移配置和版本目录。私有 ISL 的编译、安装与加载及 Ada 的 lib64 假设分别留给 02、03C。

<a id="gcc16-01b-1"></a>
### 01B / 2026-12-27 / 第 1 次

**Stage 1 失败，未激活。** 本次只做 router-dev 的隔离 C/C++ 普通自举。证据目录为主仓下的
`build_dir/gcc16-01b`，以下称 `b`。首个候选为 `$b/candidate`。未运行系统构建、VM、GPU、
实机或发布。默认 `.config`、原有工具链、根和仓库不参与切换。

#### 输入及版本迁移

- [01A](#gcc16-01a-1) 的修订和 tree、证据清单、下载件、旧样例和原工作区摘要均已复核。
  两轮源码树分别重算，公共树和完整树均与 01A 一致，见 `01a.log`、`compare.log`。
- 切换前用 01A 留存的只读 GCC 15.3.0 最终根构建最小签名样例。验签后解包与原始文件逐字节比较，
  C 调用共享库输出 `C 42`，C++ 捕获库抛出的异常并输出 `C++ gcc15-dso`。签名 APK
  `old/gcc15-abi-sample-1-r1.apk` 的 SHA-256 为
  `0512b584d30e45aabd5d7a032059c0bbec1e1de4e18764ee02cdd140ef2545ff`。
  源码、参数、动态符号及期望输出见 `sample.sh`、`old/elf.log`、`sample.sha256`。
- 本地提交和 tree 见下表。八个 feed 的完整前后记录在 `refs.before`、`refs.after`，其余七仓不变。
  主仓仍有原来的计划文档改动，本记录单独更新。未推送。

| 仓库 | commit | tree |
| --- | --- | --- |
| 主仓 | `6d9eb2559b78262fbb199ae026ac071f8191e817` | `5b3b184b0338552aebacd95e35c087cb8957ded6` |
| packages | `30e5abf8836ae8d32ee2e28b23abf96c53fb7ca4` | `2adf48c5a4649ecce8bbaa7b70496eaad883bc52` |

Kconfig 在非外部工具链的 x86/64 上迁移默认版本及显式 15 选择。seed、三份系统配置和旧
`.config` 的副本各执行两次 `make defconfig`，第二次逐字节不变。用 01A 的 GCC Kconfig
和相同扫描元数据作对照，归一化差异均只有两个 GCC 字段。三份系统配置保留 amd64、序号下限、
原有 kmod 选择及 `KERNEL_WERROR=y`。新出现的 `kmod-tpm-tis-core` 在旧版对照中也存在。
详情见 `normalize.sh`、`control.sh`、`control.log` 和各目录的 `gcc-only.diff`、`kmod.diff`。

router-dev 归一化副本 SHA-256 为 `35e2c8199da45a592455285ea388e6a8f6c86ffafbf2c04ff41bb4228e195af8`，
构建时有效配置为 `d4c0a4c1c4fac5714c6533d5ade9d80e207364eef2a8406a3f8b7325d33bfa1a`。
原生 Make 图按 M12 去掉 278 个 kmod 选择和两项头文件包请求，见 `candidate/effective.diff.json`。
三份系统配置、旧配置迁移副本与构建时有效配置的 M2 输入摘要一致，均为
`a28446fbd761bd47f09d9783d16212b5ed3b8ff8ab163debdc4d458c181c1947`，见 `inputs.log`。
首轮预检为首次构建。与旧清单比较仅 GCC 输入变化。内核预检缺少候选 M2、根、仓库和
kernel-tools 记录，结果为 `unknown`，没有分配代次。

#### 首轮自举

在仓库根目录运行 `bash "$b/build.sh" "$b/candidate"`，由 `args.sh` 设置隔离目录。
2026-12-27 14:57:31 +08:00 启动
`python3 -u scripts/build-and-publish.py build-only -j16 V=s native-bootstrap`。
首轮输出见 `candidate/bootstrap.log`、`candidate/.native-bootstrap.e2oynm14/m1/logs/`。
首轮耗时 5 分 06.62 秒，退出码为 1。

M1 的 C、C++ 跨库异常及压缩探针通过。C++ 头指向 `cxx-install/usr/include/c++/16`，
启动和链接使用 `/bootstrap/startup` 与 `/bootstrap/sysroot/usr/lib`。M1 和 M2 两份源码回执
与 01A 逐字节一致。M1 的 sysroot、Stage 1 驱动、工具层和回执已封存至 `candidate/seed`。
`m2/logs/m2-final/00-gcc-stage1.log` 第 6713 行报告缺少 flex，随后无法编译
`gengtype-lex.cc`。Fedora 归档只提供词法源文件，旧工具集合不能生成该文件。未运行后续比较、
M3 审计或增量。失败后按 `baseline.sha256` 复核原工作区通过。

14 个专项主机脚本中，首次有一个 checkout 锁继承测试与构建争用，等待 15 秒超时。
释放锁后 `test-native-pkg.py` 重测 23 项全通过。M2 测试初稿遗漏 libgomp 的 Stage 2
夹具，补齐后 24 项全部通过。见 `host.log`、`host/native-pkg-retest.log` 和
`host/native-host-gcc-final.log`。两次主仓提交钩子各有 60 个脚本全通过、3 个部分跳过、
1 个整体跳过、0 个失败，详见 `main-commit.log` 和 `main-flex-commit.log`。

<a id="gcc16-01b-2"></a>
### 01B / 2026-12-27 / 第 2 次

**M2.2 的 UAPI 链接失败，未激活。** 沿用[第 1 次](#gcc16-01b-1)的 `b`、签名身份、旧样例和配置对照。
新建 `out="$b/candidate2"`。主仓及八个 feed 的提交和 tree 见 `$out/refs`。
主仓和 packages 分别新增本地提交，其余仓库不变。

| 仓库 | commit | tree |
| --- | --- | --- |
| 主仓 | `470798772595b57a22d4358eb7c13af41f038f8e` | `c557ef89a3603b5126f8e17095c0e46adf4cbec9` |
| packages | `b59cbb5234fcee5d8e55cf527528fb2bbe5348b1` | `2d2cb04254c03592d3401d27da2765557a883f9b` |

在 M1 通过发布归档自带的 configure 和扫描器构建 flex 2.7.26，只递归 src。
保留日常配方的 autoreconf。将 flex 配方纳入 M14 的有效输入，保持 M2 的包集不变。
`$b/try-flex.py` 在隔离层产出签名 APK，验签解包后使用首轮只读根实际生成 114,495 字节的
`lex-check/scanner.cc`。M14 更新后 10 项通过。两仓提交范围的 `git diff --check` 通过。

`next.sh` 对新副本做了两次 defconfig，结果与首轮一致。
`inputs2.py` 确认三份系统配置、旧配置迁移副本和实际有效配置的输入摘要均为
`09ed083d31425025373e00888eade665f9d10470d2466993c64965e402c3a507`。
与旧批次比较仅 GCC 和 flex 变化。内核预检仍缺同样的 13 项新批次资产。
15:04:34 +08:00 以临时用户服务 `gcc16-01b-candidate2.service` 执行
`bash "$b/run.sh" "$out"`，自举参数同首轮，原始日志位于 `$out/bootstrap.log`
和 `$out/.native-bootstrap.l0e21bll/`。脚本在成功后依次执行审计、六包清单、探针和两轮复用，
任一步失败即停止。未启动 02A、内核或镜像构建、VM、实机、推送或发布。

第二次耗时 13 分 44.10 秒，退出码 1。M1 三项探针通过，签名 flex 可用。
两份源码回执与 01A 逐字节一致。Stage 1 成功生成并编译 `gengtype-lex.cc`。
CRT 交接记录 4,359 个文件、4 个编译器摘要、6 个启动对象和 `libc_nonshared.a`。
Stage 2/3 独立比较 11 个组件、2,723 个对象，差异、双向缺项和实际使用的 checksum 例外均为零。
21 项 Stage 3 产物与安装文件摘要匹配。比较报告位于该失败现场的
`m2/logs/m2-final/02-stage2-stage3-compare.json`，SHA-256 为
`50408dff976f5db2959575b121d600187ee3ac136b8a5d63667fcb28b9134167`。
同目录 `04-linux-uapi-headers.log` 显示链接 fixdep 时找不到 `-latomic_asneeded`。
M2.2 后续包、M3 和增量未执行。保留现场，默认资产复核通过。

<a id="gcc16-01b-3"></a>
### 01B / 2026-12-27 / 第 3 次

**通过。** 冷启动结束时批次审计误报，经修正和完整复核后原批次通过，两轮增量均复用。证据在 `b="$PWD/build_dir/gcc16-01b"`，本轮使用 `out="$b/candidate3"`。
沿用[首轮配置和 GCC 15 样例](#gcc16-01b-1)、[第二轮 flex 修正](#gcc16-01b-2)。
主仓与八个 feed 见 `$out/refs`。本次变更均为本地提交，计划和记录文档仍在工作区。

| 仓库 | commit | tree |
| --- | --- | --- |
| 主仓 | `69d5156349f1d3a2ce1c0e9c333007c73d3f302b` | `de47a0826d3069aeafc23fcecabbbe0f521899dc` |
| packages | `1fe73d3d1df61c3f8173aa2109d74f17f2797a8e` | `895fda9659e3f2e6aa64c621852bad88a54dafaa` |

将 `libatomic_asneeded.so`、`libgcc_s_asneeded.so` 和 `libatomic_asneeded.a -> libatomic.a`
一起放进 gcc 包的版本目录，并在 M2 审计中检查。用旧根副本、第二轮 Stage 3 层和上述文件
做诊断，补齐测试所需的 Linux scripts/include 后 fixdep 链接成功，插件、跨库异常、
原子操作与 OpenMP 探针通过，详见 `link-recheck.log`。诊断混合根仅用于定位故障，不计入正式验收。

`next3.sh` 与 `inputs3.py` 检查通过。两次 defconfig 结果和实际有效配置与首轮相同。
三份系统配置、旧配置迁移副本和实际配置的 M2 输入摘要均为
`171bd4b26b42d84a1a483c19c8eb8099dd0b8846aec62f4886fb83912842757e`。
与原 M2 相比仅 GCC、flex 输入变化，内核预检仍为 `unknown`，未分配代次。
15:19:35 +08:00 启动临时用户服务 `gcc16-01b-candidate3.service`，
运行 `bash "$b/run.sh" "$out"`，入口和参数同前两轮。日志见 `$out/bootstrap.log`
及 `$out/.native-bootstrap.n6a3igk3/`，保留 M1 回执后按顺序运行审计、清单核对、探针和增量。
未启动 02A、系统构建、VM、实机、推送或发布。

#### 冷启动与审计恢复

- 本轮 `build-only -j16 V=s native-bootstrap` 用时 24 分 24.99 秒。M1、M2、M3、冒烟和 UAPI
  均已构建或执行。原命令在激活前的批次审计退出 1，见 `bootstrap.rc`。扫描器将上游
  GCC 诊断示例中的路径误判为宿主泄漏。原来已识别的注释从 `diagnostic.h` 移到
  `diagnostics/context.h`。主仓 `d6cbfc07b8` 仅扩展相同原文的识别位置，增加其他头文件和额外路径的反例。
- 运行 `PYTHONPATH=scripts python3 -uB "$b/resume.py" "$out"`，在 checkout 锁内核对源码差异、
  公钥、配置和 M2、UAPI 输入。重验 host、M1、M2、M3、Stage 2/3、冒烟与整批签名 APK。
  再次确认输入未变后调用原有 `pipeline.activate()` 和 `write_compiler_inputs()`，只激活到
  `candidate3` 的空目标路径。用时 26.08 秒，退出 0。见 `resume.log` 与 `pre-activation.json`。
- 首次独立审计仅 UAPI 探针的期望值失败。配方记为 7.4，头文件的 `LINUX_VERSION_CODE=459776`
  解码为 7.4.0。主仓 `8837fd1b75` 按相同版本码生成三分量期望值，测试区分 7.4.0 和 7.4.1。
  旧报告保存在 `audit-initial/`。这两项审计修正只改检查逻辑和测试，未修改签名载荷、重写构建身份
  或重编 GCC。验收时主仓 commit 为 `8837fd1b75a3cc91d12bd2eb61b737a2e856c07e`，
  tree 为 `89c5dc0c466c771b8885eb4bf58082fcb7f9791e`，feed 不变，见 `refs.audit`。
- `bash "$b/recheck.sh" "$out"` 核对冷启动摘要后运行以下审计和后续探针、两轮复用，退出 0。
  `audit.json` 的 compare、repo、root、probes 全通过。激活前后的 M2 和 M3 批次报告一致。
  最终重新校验三个根、原工作区、编译器输入及所有签名包，见 `final-check.log`、`$b/baseline.sha256`。

```sh
python3 scripts/native-m2-audit.py --output-dir "$out/m2" --seed-dir "$out/seed" --all --json-out "$out/audit.json"
python3 scripts/native-batch-audit.py --m2-dir "$out/m2" --repo-dir "$out/repo" --root-manifest "$out/root.json"
```

#### 自举和产物

| 证据 | 结果或 SHA-256 |
| --- | --- |
| M1 代次 | `m1-host-gcc-e12d112080b4373e` |
| M2 代次 | `m2-6750636b1f78d59a` |
| M2 根 | `9641f0ab0cf2d065baf921344b95492f43d6918450560ea6e60aac40ca20bf3c` |
| M2 索引 | `5f84ff74b538108598fb7249b90f41e7f84e38a853287bc3c6a00c9d3ecc90e3` |
| `m2/m2-manifest.json` | `ef63b1065eff8d6a312bfea8bb45a6f8b4a3b8cc596d25cdb37f9c933528769a` |
| `m2/stage2-stage3-compare.json` | `5c99cf29c1e204aea013ba120fc43419fffcebf99af6f5ed6855bab9be78f767` |
| M3 原生根，121 包 | `0a30f2a3abf48716763cbf9fa9a3b3460a0dffd7293c54c50d826e6ed0502df4` |
| 统一仓索引 | `9ff1ae9433e3115b37add04dd8526c5eed195f108ddce39820daeebf3933e64d` |
| `root.json` | `334e5b533180e3be47670a58e90a0d8e7c76549b998b9d3eae33eedf28972c58` |

`seed/` 留存本批 M1 的 sysroot、工具层、Stage 1 驱动、回执、签名仓及探针日志。
两份源码回执与 01A 逐字节相同。C、跨库异常和压缩探针均通过。Stage 1 使用宿主驱动，
`m2/layers/m2-stage1-crt/inputs.json` 记录 4,359 项文件、xgcc、xg++、cc1、cc1plus、
六个启动对象和 libc_nonshared.a。撤销宿主驱动后重入只校验。重新核对全部 CRT 摘要和覆盖层。
故障测试覆盖删除、增加、替换、改链接和轮转后恢复。

`gcc-make.txt`、`m2/stages/m2-final/build_dir/gcc-16.2.1-build/config.log` 和 `checks/driver.log`
一致。三元组均为 `x86_64-openwrt-linux-gnu`，CPU 为 x86-64、generic。树外配置，C/C++、
POSIX、默认 PIE、LTO、插件和 OpenMP 开启，Multilib、ISL 和自举优化关闭。
通用 GCC_DEFAULT_PIE 未选中，实际传入 `--enable-default-pie`。移除 libmpx、libmudflap 和 libcilkrts
废弃选项。未见 GCC 未识别选项告警。Make 扫描仍报告部分无关 feed 的 host 依赖警告，见 `bootstrap.log`。
`-dumpfullversion` 为 16.2.1，源码日期 20261029。cc1、C++ 头、插件、开发链接按主版本 16 定位，
BFD 插件与驱动定位到同一文件，无旧版目录和悬空链接。

实际为 unstaged 布局，空 BUILD_CONFIG、stage_final=stage3、比较标记及日志顺序正确，
无 .bad_compare 或 stage2-lean。gcc、gmp、mpfr、mpc、libbacktrace、libcody、libcpp、libdecnumber、
libiberty、lto-plugin 和目标目录共 11 个组件，2,723 个对象，无差异、无双向缺项。
现有 `gcc/cc*-checksum.o` 例外未命中，未增加差异豁免。fixincludes、libitm、libquadmath 在比较后生成。
21 项 Stage 3 到 ipkg-install 的 SHA-256 对照均匹配，报告与清单的 compare_evidence 一致。
另按签名包的实际文件及链接检查最终根。M2 32 包、根内 26 包，M3 审核 174 包。
M2 和 M3 分别检查 374 和 444 个对象，2,011 和 3,501 个版本引用，无问题。

#### 功能、增量和 02A 交接

10 组独立探针全通过。直接 LTO、ar 自动插件、gcc-ranlib 和经确认转为 zlib 的 11 个流均得到
`LTO=42`，原 zstd 编码也已验证。`checks/` 另有同批头文件编译并加载的插件 `PLUGIN16_OK`、
跨共享库异常、线程、libatomic 和 OpenMP 归约 `atomic=42 sum=5050 threads=4`。
默认 PIE 及原生参数下的 SSP、RELRO、BIND_NOW、RELR、Build ID、GNU Hash 均通过。
新旧样例都输出 `C 42`、`C++ gcc15-dso`。只读根及网络隔离检查通过。

两次原参数 `native-bootstrap` 分别耗时 11.24 秒和 6.10 秒，均退出 0。
`m2-after.json`、`m2-repeat-1.json`、`m2-repeat-2.json` 均为 reuse。
两次日志均有 Root: reuse，M1 和 M2 启动次数均为零。第一轮在日常 work 目录准备 UAPI，
执行 fixdep、unifdef 编译和头文件制包，仓库字节不变。第二轮直接复用。
冷启动及两次增量的 248 项摘要包括两份根清单、全部 APK、索引、生产者记录、
`.compiler-inputs` 和 `.compiler-inputs.stamp`。三份清单 SHA-256 同为
`033fc887789da296c43cfa8c04428a3007708801fabe5421c227084b785735b4`。

主机专项 14 个脚本按最终复测计 269 项通过，未跳过。提交钩子另计，最终 60 个脚本全通过、
3 个部分跳过、1 个整体跳过，缺旧 M11 路径、whiptail、BusyBox ash 或提交门禁不运行宿主编译。
两仓提交范围和工作树 `git diff --check` 通过。

**下一步为 02A。** 使用 `$out/inventory/summary.json` 及同目录各包 JSON 作分包对照。
全部为 16.2.1-r1，均已装入 M2 根。gcc 有 1,703 个文件或链接，libgcc1 有 3 个，
libstdcpp6、libatomic1、libgomp1、libquadmath1 各 4 个。保留本批和 01A 的旧根及恢复资产。
证据索引 `$b/SHA256SUMS` 的 SHA-256 为
`b01a1a5d6e7891d95ac7256edbe624613544618447102959e4ade56fe6ba738e`。
复核用 `(cd "$b" && sha256sum -c SHA256SUMS)` 及 `(cd "$out" && sha256sum -c cold.sha256)`。
本次不涉及 VM、GPU、其他实机、内核代次、镜像和发布。

<a id="gcc16-02a-1"></a>
### 02A / 2026-12-27 / 第 1 次

**M1 封存失败，未进入 GCC 自举。** 以下两次的工作目录为 `build_dir/gcc16-02a`。
沿用 [01B 第 3 次](#gcc16-01b-3) 的签名候选、源码和六包清单，复核其修订和摘要。
主仓 `d2c18f7f4a`，packages `f02756b3f`，完整修订和 tree 见 `candidate/refs`。
两次均按通用检查用 router-dev 隔离目录、两次 defconfig 和预检，
运行 `python3 -u scripts/build-and-publish.py build-only -j16 V=s native-bootstrap`，
目录参数见 `args.sh`。第一轮运行期间我修改了主仓审计及测试代码，触发源码身份检查。
退出 1，耗时 4 分 26.61 秒，见 `candidate/bootstrap.log` 和 `bootstrap.time`。未激活任何产物。

<a id="gcc16-02a-2"></a>
### 02A / 2026-12-27 / 第 2 次

**待验收，按用户要求暂停。** 固定主仓 `f9de17c009` 和 packages `f02756b3f` 后使用空目录
`candidate2`，各仓修订、tree 和工作区摘要见该目录的 `refs` 和 `source.json`。
两轮有效配置 SHA-256 均为 `d4c0a4c1c4fac5714c6533d5ade9d80e207364eef2a8406a3f8b7325d33bfa1a`，
M2 输入均为 `92961771ff37771fa67206347edd4540fb240985e76b871af79ada5f79c717c8`。
`m2-vs01b.json` 仅列出 GCC 安装规则、输入文件声明、Makefile 和 split.py 变化。
M1 已封存，16:01:55 至 16:08:39 运行 6 分 44 秒，在 GCC Stage 1 终止。
`bootstrap.log` 和 `.native-bootstrap.08cj2uo5/m2/logs/m2-final/00-gcc-stage1.log` 记录 Terminated。
外层 EXIT trap 写入的 `bootstrap.rc=0` 不能作为成功证据。没有生成正式 M2 清单、签名根或增量结果。

- 用 01B 留存的 ipkg-install 回放新分包脚本。1,741 个输入中 1,708 个分配、33 个主动裁剪，
  另生成两个链接，1,710 个载荷路径及归属与原六包一致。见 `trial.log`、`trial2/manifest.json`。
  缺 cc1、额外前端、越界链接、缺插件头均拒绝，见 `negative2.log`。
- `host.log` 记录 16 个脚本 296 项通过，无跳过。提交检查另计 60 个脚本通过、
  3 个部分跳过、1 个跳过。GCC 15 旧根和 01B 仓、根复核通过，见 `15-audit.log` 和 `01b-audit.json`。
- `before/` 全为 **01B 对照**。五个运行库单装均未引入编译器，核心 26 包，三层分别 6、15、21 包。
  ldd 依赖 bash，使用同批统一仓。生成日常选包图时仅读取保留的 7.4.0-2-amd64 清单，
  GCC 已由 M2 满足，未分配内核代次。独立签名测试包显式安装时增加 1 包，
  错误 GCC 依赖被拒绝，见 `fixture-before2.log`。尚未验证新配方实际生成的签名 APK 和安装结果。
- 保留 01B 和默认工作区，停机后复核 cold.sha256 和 baseline.sha256 均通过。
  现场索引 `paused.sha256` 的 SHA-256 为 `db4d113afb1122939418dfa2983797d0a8035daa43056a01db46c509a335c03b`。
  未运行内核、镜像、VM、GPU、实机或发布。后续先确定合并验收安排，不自动重启。
