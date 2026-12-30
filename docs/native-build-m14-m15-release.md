# M14 和 M15 默认工作区构建与发布验收

> 本次验收早于 M16。记录中的路由器预检仅描述当次操作。
> 当前[发布流程](lan-apk-feeds.md)在主机完成全部仓库检查。
> 平时[复用同一套构建目录](local-build.md#复用同一套构建目录)，无需复刻下文的隔离试验。

2026-12-15 在 `openwrt_native_build` 顶层使用现有 x86/64 desktop 配置运行
`./scripts/build-and-publish.sh -j16 V=s`。第三轮发布 `native-m6keu7xp`，
替换 `native-p1xv_cyi`。正式镜像的源码为 `77fc6b9fe4`，packages 为 `df88ba8f7`。
[机器可读记录](native-build-m14-m15-release.json)包含六个 feed 的提交、配置与签名包摘要、
每轮重新编译的变体、制镜结果和测试计数。之前的 [M14](native-build-m14-validation.md)
和 [M15](native-build-m15-validation.md) 隔离目录仅作为历史对照。

## 哪些目标实际重建了

对照构建前后的 743 份普通包状态。根据 `objects.json` 解析到实际的对象目录，
比较 `.prepared_*`、`.configured_*`、`.built`、配置参数和打包输入的文件身份及纳秒时间戳。
用详细日志中的编译、`apk mkpkg`、仓库写入和签名包 SHA-256 交叉核对。
`time: package/.../compile` 也包含执行依赖检查后直接返回的目标。

| 轮次 | M2 和构建根 | 内核决策 | 普通包重新配置并编译 | 普通包 mkpkg 次数 | 结果 |
| --- | --- | --- | ---: | ---: | --- |
| 1 | 旧格式迁移，创建新候选 | 新建 106 | 33 | 158 | 40 个同版冲突，未切换 |
| 2 | 复用 | 同代更新 support | 7 | 31 | 3 个同版冲突，未切换 |
| 3 | 复用 | 直接复用 106 | 0 | 0 | 路由器预检通过，正式发布 |
| 4 | 复用 | 直接复用 106 | 0 | 0 | 独立输出目录的完整 dry run |

表中普通包计数排除候选自举、kernel-tools、内核和固件阶段。两次热运行的
3,773 个包内戳、1,448 个已暂存 APK、1,630 条生产者记录与各自上轮一致。
19 个已有 kernel-tools 构建戳从首轮开始一直未变。最后一轮还逐个比对了
3,988 份 `.provides`，内容、inode 和修改时间均未变。

### M14 工具链

- 输入格式变化使 `ccbc634faad6dc71` 切换到 `7ec99afcb72afee2`。
  旧 `m2-0c733210a5374973` 和 `root-0fd932cb05791242` 被已验证的
  `m2-1f1ea42f3dd061c5` 和 `root-28d8e65760ae3eee` 替换。
  M2 记录的创建时主树为 `1b4998356f`。之后的用户态修改没有改变 M2 有效输入。
- 只进行了一次 GCC 三阶段自举。Stage 2 和 3 的 2,504 个对象均一致，无缺项。
  32 个签名 APK 中 26 个装入工具链根。与旧批次相比 25 个 APK 逐字节相同，
  GCC 和五个运行库升至 15.3.0-r2，冷启动 UAPI 升至 7.3.9-r1。
  普通仓的 UAPI 由用户态配方单独生成，本次两者 SHA-256 一致。
- 在隔离候选中构建临时 Perl、正式 Perl、CMake、Python 和其余核心工具，满足新根的依赖。
  独立重建激活时的签名包集合后复核 M2 和 M3，分别检查 32 和 174 个包、
  374 和 438 个 ELF 对象、2,005 和 3,472 条版本引用，未发现异常。
  这次复核固定了激活时的摘要，避免把并行写入的普通工作仓当作同一个批次。
- 普通工作区的 LLVM、Rust、CMake、Python 和 Perl 均沿用已有编译结果。
  GCC 发行号改变了 `gcc.private`，需要重新打包部分下游 APK。首轮 LLVM 目标用时
  92.94 秒，生成了 clang、llvm-dev 和 llvm-toolchain，`.built` 没有变化。
  同样，Rust 的打包日志没有实际编译 rustc 的命令。

### 两处不必要的重编

1. packages 的 `92fc73e8a` 删除了两个 libtool 描述文件中无效的
   `/usr/lib/libstdc++.la` 依赖。`df88ba8f7` 给已发布的 GCC 配方分配 r2。
   验签解包六对新旧 APK，1,639 个文件或链接中只有六份 ELF 清单和两份 `.la` 有差异。
   含 2,127 条记录的 `.compiler-inputs` 也只差这两个描述文件。
   `1b4998356f` 保留完整清单用于 Kbuild 和审核，给普通包增加
   `.compiler-inputs.stamp`。它仅排除 GCC 插件目录内的 `.la`，仍跟踪插件二进制、
   编译器、库和头文件。首次切换时用旧 M2 复算并核对原清单后迁移了普通工作区的戳。
   两个工作区的有效摘要均为 `e61ab70111f36ca3`。新旧清单的 Make 回放中，
   旧规则运行 configure 和 compile，新规则均跳过。测试同时覆盖有效输入变化和损坏的戳。
2. 引入 `kernel.mk` 的普通配方隐式依赖内核序号。仅从 105 改为 106 就让
   fuse、fuse3、lsof、iptables、grub2-none 重编。`77fc6b9fe4` 保留模块和旧路径的
   自动依赖，原生用户态继续跟踪升级模式、显式声明的序号和配方自身的配置。
   第二轮这五个变体及 base-files、mtd 各重编一次以切换依赖。把序号从 106 换成
   107 分别查询七份 Make 输入，参数、准备戳、构建戳和包名清单都相同。
   iptables 的 NETFILTER 配置摘要仍生效。

## 核对有没有漏编

首轮前对 743 个普通配方变体查询真实 Make 目标 `native-build-inputs`，再和上次工作仓
1,630 个 APK 的生产者、版本及源码变动核对。25 个变体预期需要新准备戳，其中 22 个有版本或
配方输入变化，另有 gawk、lua5.4 的文件时间和 python-lxml 的测试脚本变化。25 个均已重建。
随后 hostapd 发行号变更又带来两个变体，uwsgi 显式传入的 `LINUX_UNAME_VERSION`
由 `7.3.8-105-openwrt` 变为 `7.3.9-106-openwrt`。加上前述五个误触发，合计 33 个。
未发现当前选包存在应编未编的变体。

- 对已发布的同版包，除 GCC 外还补了两处发行号。`f9755a40f1` 将 netifd 升到
  `2026.12.12~9cc9a5aa-r2`，使 `utils.uc` 读到文件末尾的修复进入更新。
  `2eed8871e7` 将 hostapd-common、hostapd-utils 和 wpad-openssl 升到
  `2026.12.03~96e58eab-r7`，使恢复的无线选项能从已发布的 r6 升级。
- 原始 `.config` 的摘要始终为 `7459ad281a437e02`。它启用 `CONFIG_NATIVE_AMD64_KERNEL=y`，
  序号下限为 92，含 277 项 kmod 选择和 21 项固件选择。回放旧流程时，对已剔除 kmod
  选项的配置再次运行 Kconfig 会丢失 11ac、11ax、11be。M15 从原始请求只替换序号，
  由 Kconfig 重新派生配置。三个 profile 都有回归断言。实编的两个 hostapd 变体
  `flags.stamp` 保留三项 `CONFIG_DRIVER_11*_SUPPORT=y`，wpad 的 `.cflags` 也含
  `CONFIG_IEEE80211AC`、`CONFIG_IEEE80211AX`、`CONFIG_IEEE80211BE` 宏。
  最终镜像保留 `kmod` 工具，无逐驱动 `kmod-*` APK。
- 工作仓已含更新后的 flite、tcpdump 和 FFmpeg。FFmpeg 发布三个 9.1-r3 包。
  Perl 的源码变化只涉及 CPAN 子目录。LuCI 的 base 和构建工具更新至
  `26.349.07506~c93f633-r1`，中文语言包沿用独立版本。12 个 ucode 包升至
  `2026.12.13~fda347dd-r1`，ABI 包名仍为 `libucode20261009`。
  冷启动补齐了 19 个 util-linux 子包从 2.42.2 到 2.42.4 的更新。
  镜像中已确认 python3-pip 26.3-r2、gtksourceview 5.22.1-r1 和 upower 1.91.6-r1。
- UAPI 的 1,025 个文件中只有 `linux/net_dropmon.h` 的注释和 `linux/version.h`
  的补丁号改变。引用版本头的 pppol2tp 未选中。普通包工作区各有 12 个 `.dev-hash` 和
  `.private` 戳变化，`.version` 和 `.sonames` 戳均未变。按
  [原生依赖规则](native-development.md)，兼容的开发包或工具升级不会让所有使用方重编。
- 比较 72 对签名用户态包，覆盖 28 个共享对象及插件、3,718 个旧导出符号。
  唯一减少的是 UPower 的 `up_exported_device_{dup,get,set}_capacity_level`。
  GNOME 控制中心、设置守护进程和 Shell 的 ELF 均未引用它们。FFmpeg 的变动涉及
  文档和静态归档的可复现性，KPipeWire、Qt Multimedia、Sunshine 均动态链接 libav 库。
  以上检查覆盖所选消费者的符号与依赖，未做所有 C/C++ 类型布局和内联代码的兼容性证明。

## M15 内核

首轮由 `7.3.8-105-amd64` 升至 `7.3.9-106-amd64`。本轮有
[内核源码更新](mainline-kernel-patch-review.md)和指纹格式迁移，使用 74 个 Kbuild
工具包完成一次内核编译。OpenWrt 6.18 未新增需要移植的 x86 专用补丁，已适配通用
`tag_mtk` 错误路径。与 105 对照，390 个模块没有缺失，另核对了 8 个 Kbuild 辅助程序。
默认 schema 3 的七个 APK 和旧 schema 2 第 99 代的 305 个 APK 分别通过验签。

第二轮预检只有 support 输入中的 `include/package.mk` 变化，实际按同代流程处理
GRUB PC、EFI 和 21 个配套包。清单只改变 `asset_dir` 与 `support_inputs_sha256`。
`vmlinux` 的 inode、长度、时间及 SHA-256 都未变。七个内核包、签名索引、bzImage、
内核配置和 21 个配套包的字节均未变。第三、四轮直接复用。发布后再次预检，
本地和已发布代次都为 106，`assets_verified` 与 `direct_reuse` 均为真。

## 发布冲突和保留结果

前两轮均在切换前被同版本保护拦下。按[保留流程](lan-apk-feeds.md#retaining-reviewed-development-rebuilds)
核对本地和线上签名原件及完整 SHA-256。只更新本机 `retain-published.json`，
移除四个已过期的 GCC r1 条目，原有八对继续有效。

- 第一轮新增 40 对。六个工具包的差异涉及 coreutils 构建 ID、gawk 签名封装、
  gzip 可执行文件、Perl 配置时间、Meson 和 MarkupSafe 的 WHEEL 生成器。
  未选用新生成的同版二进制。其余 34 个 Qt 包含 55 个有差异的 ELF。
- 第二轮新增三对。colord 的 25 份独立和 12 份内嵌 ICC 配置只有日期和可重算的
  ID 变化。KWin 和 Plasma Workspace 涉及 75 个 ELF。与前述 Qt 合计 130 个 ELF，
  `.rodata` 差异均能对应 8 字节时间字段，另有派生的构建 ID 变化。
  所查动态依赖、导入导出符号和版本引用不变。
- 这些桌面暂存件早于首轮构建。更新开发子包或恢复 `.provides` 时，同一配方的
  `publish-apks` 一起收录了已有子包，`.built` 未变。

另有 73 个暂存件与工作仓记录的摘要不同。逐一验签并核对时间得知，它们都早于首轮，
对应配方未在本轮重编。工作仓和线上实际选用的 73 个包在发布前后均维持原摘要。
旧暂存件没有入库，也没有加入保留清单。将来相应配方再次打包时仍须复核。

冻结仓的 1,630 个包逐一对应生产者记录，其中 51 个使用审核过的线上原件。
50 个进入镜像，`librsvg-dev` 未安装。`base-files-1800.25.74717~77fc6b9fe4.apk`
记录实际制镜源码。本验收文档在正式发布后单独提交。

| 频道 | 发布前 | 新增 | 按保留策略退出 | 发布后 |
| --- | ---: | ---: | ---: | ---: |
| 用户态 | 2,178 | 78 | 0 | 2,256 |
| 内核 | 36 | 7 | 4 | 39 |

第 98 代的四个条目退出内核频道，保留 99、105 和 106。旧版本中仍在索引的文件
均维持原摘要。候选仓离线求解、ELF 和 ucode 检查通过。路由器预检的升级模拟列出
55 项变更，无阻塞，发布前再次核对基线通过。发布后验证了两个索引和全部 APK 的签名，
再通过 HTTP 读取 2,297 个文件，摘要全部匹配，无重试。未升级路由器或更改 UCI。

## 镜像、复验和边界

第四轮指定独立的制镜目录，保留正式产物。复验命令为
`./scripts/build-and-publish.sh --dry-run -j16 V=s NATIVE_IMAGES_DIR="$out"`，其中 `$out` 为新建的空目录。
路由器模拟通过，活动批次未变。两轮冻结清单与线上清单逐字节一致。

- 按两份制镜清单核对压缩磁盘、原始磁盘和 ISO 摘要。检查 GPT 和 EFI 引导文件，
  从根文件系统读出 1,251 条已安装包记录和 390 个模块。EFI 与根文件系统中的内核
  都匹配签名清单。安装介质含 598 个基础包、11 个可选组件和 60 个附加 APK。
- 两份原始磁盘的 SHA-256 均以 `d7c2e7da20d08481` 开头。压缩文件只在 gzip 头时间戳的
  偏移 4、5 处不同。ISO 差异共 15,228 字节，逐一匹配 7,614 个时间戳的分、秒字段。
  解出 ISO 的 738 个文件和目录，逐项核对路径、类型、权限和文件内容，另核对 EFI
  分区的两个文件。EFI 和 SquashFS 分区逐字节相同。压缩文件和 ISO 未达到字节级复现。
- 25 组 M14、M15 相关测试通过 421 项，另六组通过 142 项，共 563 项，无跳过。
  包含正式 ISO 的组件与光盘检查、M3 签名仓恢复及回滚、两种内核布局、发布和升级预检。
  在两个临时根分别从冻结仓和线上仓离线安装 65 个包，13 项运行检查结果一致。
  其中 netifd 的 `handler_load` 遇到无效行和没有换行符的末行时输出 `11,19`。
  还检查了 pip 运行器与配置、wpad、Perl、Python、gzip 和 Meson 等。
- 按[发布要求](publication-readiness.md)，本次为同系列内核点升级、兼容更新、
  原有选项修复及构建依赖调整。未做 VM 或物理设备启动、无线射频和桌面交互验证。
  路由器上的模拟只验证升级计划。

在本工作区可用以下只读命令检查当前复用判断，以及新旧两套已签名内核资产。

```sh
python3 -B scripts/native-release.py build-only --explain-m2
./scripts/build-and-publish.sh --explain-kernel
python3 -B scripts/native-kernel-track.py --verify-only
python3 -B scripts/native-kernel-track.py --output-dir build_dir/native/kernel --verify-only
```
