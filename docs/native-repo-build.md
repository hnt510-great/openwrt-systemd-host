# x86/64 原生化迁移后的本机构建

2026-12-30，在 [上游同步](native-repo-validation.md#同分支上游同步)后的本地分支
`native-repo/x86-64-20261230` 上执行顶层 `build-only -j16 V=s`。起点为主仓
`6b76ec2c44` 和各 feed 的同步修订，构建期间包含本页记录的工作树修正。
构建后，packages 的修正提交至 `7fe6aff42daf`，video 的修正提交至 `470dc7548dc9`。
主仓 `b6c164b1dae0` 的 `configs/feed-mirrors-snapshot.json` 记录这批提交及对应的树哈希。
合并到本地 main 后的[审核修复](native-repo-validation.md#合并后的定向修复)另列，未计入这次实编。
提交时补全了 nlohmannjson 的补丁头，重新应用后与实编时的 `CMakeLists.txt` 逐字节一致。
输入是启用 amd64 通用内核、完整 GCC、GNOME、Plasma 和安装 ISO 的工作区配置。
本页的实编结论只覆盖这份配置及其构建依赖。其他组合的范围见[静态验收](native-repo-validation.md)。

**本地构建成功**。EFI 镜像和安装 ISO 均已生成并核对摘要。上次发布已经使用 GCC 16.2.1，
本次 M2 的 25 个签名 APK 与上次发布全部相同。没有证据显示本轮中断源自 GCC 16 本身。
[产物与验收范围](#产物与验收范围)列出本次安装包与第 4 代发布清单的差异。

## 问题来源

对照上次发布的主仓 `2b7ec8b054`、packages `76f420ea7`、video `8b0d6c5` 和
passwall_packages `b15a1c9`。先比较全仓原生化的各仓提交，再核对后续同步合并，
将本轮触发条件与原有代码分开。遇到重编还要核对实际工作目录、已激活的代次和重试命令。
本轮未发现可以归因于后续上游同步的构建中断。下表只列实际中断的步骤。

| 中断点 | 原生化前的行为 | 本轮触发点和归属 |
| --- | --- | --- |
| Kconfig 递归依赖 | 既有选择器会递归展开依赖和冲突 | 多处为原生化新增关系形成的环。例如 packages `e263e3bd3` 新增两个 libarchive 开发包的双向互斥。修复配方，并简化逻辑上冗余的 Kconfig 条件 |
| M3 第一批 GNU tar 缺 `libacl-dev.dev-hash` | 工具图原有逻辑误删所有包前缀配置，tar 原来无条件要求开发包 | packages `e263e3bd3` 改为按功能取依赖，触发旧图与 Make 选择不一致 |
| M3 第二批提前要求内核 `bzImage` | 原有 M3 选取同源全部输出，OpenSSL 只注册四个包 | 主仓 `0e2aa56266` 新注册三个硬件引擎，触发原有全选逻辑，连带引入 cryptodev 和内核 |
| 内核模块 `xt_connmark` | 旧补丁使用 IP 和 DS 字段接口，未直接包含声明，7.4 的补丁在迁移与同步中保持原样 | 主仓 `0e2aa56266` 新启用该模块，触发已有头文件依赖缺口 |
| 内核第 5 代签名后复核 | 复核函数捕获的工作区路径原本保持不变 | 主仓 `0e2aa56266` 添加外部模块准备流程时复用了变量名，直接引入回归 |
| nlohmannjson 配置 | 旧配方使用 Meson，另附 CMake 文件 | packages `e263e3bd3` 改用项目自身的 CMake 安装规则，3.11.2 仅声明 3.1 版策略，CMake 4 拒绝配置。补丁按项目已有的 CMP0077 设置声明 `3.1...3.13` 的兼容范围 |
| Go 包启动沙箱 | 原来直接调用带版本的 Go 路径。工具层装有 Go 及其源码，未应用 APK 的命令声明 | packages `e263e3bd3` 增加全局 PATH 覆盖，8 个包在启动时被拒绝。删除覆盖，用户态私有工具层按签名包的 alternatives 声明解析命令 |
| Kbuild 工具层校验 | 持久化工具层要求与签名 APK 原始文件一致 | 本次修 Go 时最初也向内核层应用了 kmod 的 6 个命令链接。严格校验拦截后，限定为日常用户态临时工具层，保持内核层校验规则不变 |
| gdk-pixbuf 配置 | shared-mime-info 原来连同 pkg-config 文件一起打包 | packages `e263e3bd3` 把 `.pc` 拆给开发包，video 的消费者仍请求运行包。改为构建时请求 `shared-mime-info-dev`，同时补齐 libgdk-pixbuf-dev 的传递依赖 |
| Rust 源码包 | Rust 1.99.1 的安装步骤使用 `run.path("src")` | 主仓 `0e2aa56266` 升到 1.100.1，安装器改为 `run.alias("rust-src")`，packages 仍传 `src`。修正共用的组件清单，配置和安装同时改用 `rust-src` |

另有三项需要和构建中断分开记录。

- **预防性修正**。仅选 flex 时，原生化新增的按激活输出判断会把 M1 输入误当成
  M2 产物。第二批实际中断时还选了 flex-dev，失败点是内核依赖。生产者归属也在迁移中
  发生变化，packages `e263e3bd3` 修正 libarchive 和 libarchive-dev 的 OpenSSL 变体，
  passwall_packages `04fa4f0` 明确 sing-box 的 full 和 smartdns 的 server 变体。
  当时同配方移交要求只选一个变体。合并后改为检查最终 APK 名的唯一归属，
  继续拒绝跨来源移交，并校验旧包摘要、新包签名和打包路径。
- **原有诊断工具缺陷**。`diagnose-apk-rebuild.py` 的独立入口沿用了旧宿主 APK 路径，
  相对密钥目录也会导致验签误报。改为使用原生宿主工具并解析密钥目录绝对路径。
- **重试操作**。两次 M3 失败后重复自举 GCC，原因和避免办法见下文。

## 用户态工具与开发文件

修复后 `nlohmannjson-dev` 在本地签名仓中包含上游的头文件、CMake 配置、版本和目标文件，
以及 `nlohmann_json.pc`。没有继续维护一份自制 CMake 配置。

Go 使用 `NATIVE_TOOL_DEPENDS` 引入的 `golang1.27` 和同版源码。临时工具层先核对安装库、
签名索引和生产者账本，再按优先级处理直接请求的工具命令。声明、命令文件及解析后的目标
须归同一工具包所有。保留标准沙箱 PATH，构建时继续禁止联网。
修复后 ddns-go、docker-compose、geoview、sing-box、v2ray-plugin、xray-core、
xray-plugin 和 yq 全部出包。内核工具层通过 `build-only kernel-tools` 重建并按原规则验收。
Go 编译器也包含 `golang-package.mk`，改动应用包的启动环境后，它再次编译了 113 秒。
两轮 `golang1.27` 和 `golang1.27-src` 的签名文件摘要均未改变。

四个变体的生产者已在本地账本完成移交。libarchive 除了变体名变化，CMake 缓存中
`ENABLE_OPENSSL:BOOL=ON`，签名包对应的共享库明确链接 `libcrypto.so.3` 与 `libssl.so.3`。

gdk-pixbuf 的 Meson 文件在启用 GIO 嗅探时显式请求 `dependency('shared-mime-info')`。
上次发布的 `libgdk-pixbuf-dev-2.44.8-r1.apk` 中，`gdk-pixbuf-2.0.pc` 的
`Requires.private` 也包含它。分离开发文件时要同时查找构建阶段的直接消费者和
导出元数据中的传递消费者。运行包的 MIME 数据依赖保留。修复后图中自动选入
`shared-mime-info-dev`，Meson 检出了 2.4 版，运行包和开发包都已生成。

Rust 第一次耗时 1,204 秒，已进入分包，但 `rust-src` 缺少源码，未能提交整批输出。
上轮账本保留的八个旧包不能计作这次成功复用。按上游组件名修正后，第二次耗时 848 秒，
安装日志确认 `installing component 'rust-src'`，分包目录含 `core`、`alloc` 和 `std` 的
`src/lib.rs`，八个 `1.100.1-r1` 包全部入库。

## 从包扫描到可构建的配置

包扫描能列出配方，Kconfig 还需要沿所有可见的选择和冲突关系求值。迁移后，未选中的变体也会
在这一步暴露循环。修正后，有效配置的 `CONFIG_PACKAGE_*` 与上次一致，其中
1,322 项为 `y`，61 项为 `m`，另有一项字符串配置。

- 互斥变体保留一条冲突声明。为 LuaJIT 指定默认实现，luv 的选项和所用开发包跟随实现。
  libudev-zero 的开发包要求同源实现和对应版本，避免被另一个提供者误满足。
- 消除 Kconfig 中无效果的自选择和已被无条件依赖涵盖的条件。只有明确为布尔类型的开关
  才能使用排中律，三态变量的 `!m || m` 仍为 `m`。保留 APK 的实际运行时依赖。
- 重新区分开发依赖与工具依赖。例如 syslog-ng 构建时需要签名的 Bison、Flex、gperf 和
  Python，loudmouth 对外提供的 pkg-config 数据需要将 GLib 声明为公开依赖。

## 为什么静态检查通过后还会漏依赖

日常增量构建可以复用已经装好的工具根。本次迁移修改了自举输入，重新组装工具根时，
此前没有重新求解的依赖才暴露出来。此时需要区分三类输入。

- **功能开关**。旧版 GNU tar 原生配方始终需要 ACL 和 xattr。迁移后，开发包、运行库和
  configure 参数跟随同一组开关。旧工具图删除了所有 `CONFIG_PACKAGE_*`，连
  `PACKAGE_TAR_POSIX_ACL` 和 `PACKAGE_TAR_XATTR` 也被删掉，实际 Make 仍要求两个开发包。
  现在只将 `.packageinfo` 中的二进制包名从工具配置中移出，保留配方开关。
- **工具根要求的输出**。OpenSSL 以前只注册四个输出，补齐三个可选引擎后，同源全选会让 M3
  提前依赖尚未生成的内核。现在以两批工具的包名为起点，沿用 `--extra-packages` 计算运行库、
  开发包和工具的传递依赖。两批共享选择范围，第一批可以先产出第二批需要的开发包。
  每次仍只构建当前批次的目标，按该批可用的签名工具计算边。递归 Make 在配方读取选项前
  应用 `NATIVE_GRAPH_PACKAGES`。日常配置中可选的引擎继续按正常依赖参与构建。
- **编译器的输入和产物**。M1 的 flex 用于生成 GCC 源文件，需要进入编译器输入摘要。
  它没有进入 M2 的 25 个签名包。`m1-host-tools` 记录不能用来满足正式 flex 的编译目标。
  M3 按配方先准备 Bison、Perl、Autotools 和 gettext，再编译正式 flex。

## 构建根证据

| 检查点 | 本次观察 |
| --- | --- |
| GCC 16.2.1 | 阶段二和阶段三比对 6,000 个对象，差异和缺失各为 0 |
| GNU tar 1.35-r2 | attr、acl、tar 依次产出签名包。两个开发包的文件摘要与 tar 私有安装层一致。`HAVE_POSIX_ACLS` 和 `HAVE_XATTRS` 均已定义，ELF 使用 `libacl.so.1` 和 glibc 的 xattr 接口 |
| 第一批 | 临时仓由 136 个 APK 减至 83 个，装入根的 89 个包名集合不变。ACL 和 attr 的开发包均未装进公共根 |
| 第二批 | 临时 Perl 仅向 libcrypt-compat 提供工具。正式 Perl 使用 libcrypt-compat-dev。OpenSSL 3.5.10 使用正式 Perl 与 zlib-dev，四个 APK 均通过验签 |
| 激活 | M2 为 `m2-f78700a16c03407b`，构建根为 `root-bf4d3d7fefa4fd2e`，120 个包。APK 系统审计无变化，完整审计无意外条目。进入 world 时两者均复用 |

## 中断后如何判断是否需要重建 GCC

上次发布已经使用 GCC 16。判断是否可复用时，需要区分实际使用的 M2 路径。

| 来源 | M2 代次 | 主包 |
| --- | --- | --- |
| 上次发布的第 4 代镜像，独立目录 `build_dir/gcc16-release-2B5eZ41U/m2` | `m2-0f8de8a5b07809fd` | `gcc-16.2.1-r1.apk` |
| 本次开工前的默认 `build_dir/native-m2`，对应本地第 2 代镜像 | `m2-5f7642ee45ad5b20` | `gcc-15.3.0-r2.apk` |
| 本次激活后的默认目录 | `m2-f78700a16c03407b` | `gcc-16.2.1-r1.apk` |

原始 `.config` 留有 GCC 15 的选择。[当前 x86/64 的 Kconfig](../toolchain/gcc/Config.in)
在未启用外部工具链时选择 GCC 16，开工前的有效配置已是 16.2.1。与上次发布比较，
本次迁移让 M1 Python 用实际的 bzip2 开发包构建扩展，提升了 `sysroot_version`，
去掉了 glibc 的两个强制探测结果，并修改了若干配方。M2 输入摘要从
`abb84bc278e8a478` 变成 `37633eccb478724e`，按 M14 需要重新验证。
本次 M2 的 25 份 APK 与上次发布清单及本地发布源的 SHA-256 全部相同。
其中 24 个包归日常 M2 轨道，`linux-uapi-headers` 由[用户态单独维护](native-package-rebuild-plan.md#用户态-linux-头文件)。

排查两次 M3 中断时，使用默认 M2 路径重试又执行了两次 GCC 自举。
三次的输入摘要相同，各自的 6,000 个对象均通过比对，三份清单中的 25 个 APK 逐一同摘要。
仅计 `00-gcc-stage1.log` 与 `01-gcc-bootstrap.log` 两个步骤，两次重试分别用了
1,114 秒和 1,099 秒，合计约 37 分钟。修复 tar 和 OpenSSL 的依赖本身无需重编 GCC。
激活新 M2 后，内核重试复用该代次。
额外语言和 Multilib 包从同代安装树分包，见[工具链分包](../scripts/native_build/root/toolchain_packages.py)。

M2 和工具根作为一批激活。若 GCC 已通过比对而 M3 失败，默认路径仍然指向旧 M2。
先看失败日志保留的候选目录，再用相同配置和输出覆盖执行[输入预检](local-build.md)。
`NATIVE_SEED_DIR` 只指定 M1，无法让协调器自动采用未激活的 M2。
日常重试[复用原构建目录](local-build.md#复用同一套构建目录)，不要复制 M2。
仅在明确要求隔离诊断 M3 时，按 [GCC 16 隔离续跑](native-gcc16-plan.md#隔离预检)和
[恢复记录](native-gcc16-validation.md)核对候选的签名、工具链输入、配置、UAPI 和比对报告，
在固定的诊断目录中使用已校验的 M2 副本。同一诊断复用该副本，结束后回收临时树。
保留原有工作区，避免手动覆盖正在使用的编译器根或签名仓。

## 编译器之外的工具链包

默认工作区还没有上次发布使用的完整工具链子包。日常构建从安装树分装并签名 47 个工具链扩展包。
其中 GCC 的 38 个包使用 `NATIVE_REPACK_ONLY=1`，耗时 131 秒。AMD 主机插件、两个 GPU
后端和 COBOL 运行库有各自的编译目标，见[完整工具链](native-gcc16/02-toolchain.md)。

与第 4 代发布清单对照，43 个扩展包摘要相同。以下差异出现在 M2 的 25 个包之外。

- `gcc-gnat` 和 `gcc-multilib` 各有 133 个 Ada `.ali` 文件不同。逐条差异均为
  `s-oscons.ads` 生成时间戳，行内校验值未变。
- `libc32` 和 `libc32-dev` 的差异集中在 `libm.so.6` 和 `libm.a`。
  旧构建的 i686 链接探测无法解析 `__sfp_handle_exceptions`，glibc 编入自己的实现。
  本轮三次自举的探测均成功，使用 libgcc 的实现。静态库中只有 `sfp-exceptions.o`
  及索引不同，共享库的动态符号名、类型和所需动态库列表一致。这些检查不涵盖完整 ABI 或运行行为。
  上次发布复用了[先前的安装树](native-gcc16-validation.md#gcc16-02-build)，其原始日志使用
  三个临时工具包，本轮用 `gcc-stage3-i686`。单包临时层在原生化前已经引入。
  现有证据能定位探测结果的差异，尚不能断定改变链接结果的唯一输入。

两个设备编译器此前没有放在默认工作区。本次 NVPTX 和 AMDGCN 分别耗时 412 秒和 1,243 秒，
两个后端与 AMD 主机插件的 APK 均与发布源同摘要。设备端 libstdc++ 的 C++23 模块构建报告
`jmp_buf` 未声明，后续 `std.compat` 也无法导入 `std`。原生化前的成功日志
`build_dir/gcc16-02/addons/late1d.log` 和 `late6.log` 已有相同诊断。上游 `src/c++23/Makefile.am`
允许缺少模块初始化函数时继续构建，故 APK 出包不能作为设备端 C++23 模块可用的证明。

## 内核和签名资产

模块配置新增 `CONFIG_NETFILTER_XT_CONNMARK=m` 后，DSCP 扩展用到了原文件没有声明的
IPv4、IPv6 和 DS 字段接口。修正 [645 补丁](../target/linux/generic/hack-7.4/645-netfilter-connmark-introduce-set-dscpmark.patch)
的头文件依赖后，第 5 代生成了含 616 个模块的签名候选。提交前再次核对代次时，
外部模块的临时目录上下文覆盖了工作区路径，导致复核中断。将两个变量分开后，
协调器仍保留第 5 代编号，按原有签名、历史和输入检查流程分配第 6 代。
发布的第 4 代清单共有 390 个模块，未包含 xt_connmark。
第 6 代完成复核并写入本地清单，`7.4.0-6-amd64` 含 616 个模块、7 个内核包、
21 个配套包及 6 个 GRUB 文件摘要。清单中包含 `kernel/net/netfilter/xt_connmark.ko`。

### 第 4 代到第 6 代的模块增量

两代均使用 Linux 7.4.0。原生化提交 `0e2aa56266` 扩充了已有的
[`modules.config`](../configs/kernel/fragments/modules.config)。此前文件只设置了
`CONFIG_MODULE_STRIPPED`，两代都[无条件合入通用片段](../scripts/native_build/kernel/amd64.py#L53)。
此次将一批可选软件所需的内核功能放进通用片段，允许用户在使用同一代内核时后装这些软件。
这扩大了所有使用此片段的镜像的模块范围。比如当前镜像未安装 `ipvsadm`、`keepalived`
或 `mdadm`，仍带有 IPVS 和软 RAID 模块。后续上游同步未改动这份配置。

对照两代清单，原有 390 个模块路径全部保留，新增 226 个均位于 `kernel/`。
外部模块仍只有 `extra/button-hotplug.ko`。按内核源码目录统计，Netfilter 及其子目录
新增 121 个，其他 `net/` 新增 47 个，`drivers/` 新增 40 个，`crypto/` 新增 15 个，
`fs/` 新增 3 个。两个 `linux-modules` APK 的文件大小相差约 3.75 MiB。
这组数字统计随包交付的文件，实际加载情况由设备及运行时请求决定。

两份 `linux.config` 相比，新增 228 个 `=m` 配置，其中 190 个由通用模块片段直接开启，
另外 38 个由 Kconfig 依赖和默认值带入。例如 RAID456 选择异步校验相关模块，
开启 SPI 后满足了 MSI001 调谐器的默认启用条件。配置项与文件数没有一一对应关系，
例如 `CONFIG_ISCSI_TCP=m` 生成 `libiscsi.ko`、`libiscsi_tcp.ko` 和 `iscsi_tcp.ko`。

## 耗时与重编

从首次预检到镜像生成用时 4 小时 14 分 18 秒。11 次协调器调用合计约 3 小时 48 分，
包括 1 次单独恢复内核工具层。最后一次顶层构建用时 49 分 02 秒，退出码为 0。
日常用户态图实际调度 750 个源码目录、753 个含变体的目标，全部完成，含增量复用。

各轮顶层日志有 146 条至少 60 秒的 Make 记录，涉及 144 个目标。只有 Go 和 Rust 两次达到阈值。
耗时含并行等待和打包，各项不能相加。该统计不含 M2 自举及 M3 独立日志。M3 组装工具根时，
CMake 和 gettext-full 分别用了 111 秒和 101 秒。
用原变体和额外包选择执行只读的 [`native-build-inputs`](native-package-rebuild-plan.md#只读检查)，
按实际 APK 文件名解析 ABI 后缀，再对照对象记录、构建戳、分包和签名账本。

- 与开工前的默认工作区比较，144 个目标都依赖已变化的编译器戳。115 个目标的开发文件输入
  摘要有变化，94 个目标至少有一个直接工具 APK 的文件名或摘要变化。两组有重叠。
  这些变化能解释为何触发重编，不能证明每个输入都改变了产物。
- 与第 4 代发布比较，144 个目标本次选中的 416 个输出中，252 个摘要相同，
  150 个同名不同摘要，14 个文件名或版本改变。50 个目标的全部选中输出相同。
  例如 Intel 媒体驱动用时 1,250 秒，默认工作区的 `libdrm-dev` 输入有变化，
  最终 APK 与上次发布相同。LLVM 用时 974 秒，`spirv-tools-dev`、`zlib-dev` 和
  四个直接工具的输入改变，11 个 APK 均与上次发布相同。
- 本轮可明确区分的重复工作包括两次 M3 中断后的 GCC 自举，以及修改 Go 应用公共规则
  后 Go 编译器的第二次构建。Rust 首次未完成分包，不能归入相同产物的重复构建。
  未调整日常重编策略。

## 产物与验收范围

最终命令为 `python3 -u scripts/build-and-publish.py build-only -j16 V=s`。
原始 `.config` 与四份原生配置快照摘要均未变化。对照开工前的有效配置，只有
`CONFIG_OPENWRT_KERNEL_SEQUENCE` 从 2 改为 6。镜像清单的有效配置摘要为
`29955a9d663a4361bce92e3d449fc6f31dfb8fb1483b202e554328f97842bb48`。

产物位于 `bin/systemd/targets/x86/64-glibc/`，按
`openwrt-x86-64-generic-squashfs-combined-efi.manifest.json` 复算文件摘要。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `openwrt-x86-64-generic-squashfs-combined-efi.img.gz` | 3,012,158,359 | `9d9593060d5f63acbea89af2b20ad30bbdee6e1163407efa86727631528c31a8` |
| `openwrt-x86-64-generic-installer.iso` | 2,990,497,792 | `d1ce80bbccd5d7d83979c0aaee10a2fc987d4aaa49d3e32937371d95715f06c1` |

`native-kernel-track.py --verify-only` 通过。内核、根文件系统和 EFI 分区中的内核摘要一致。
本地 APK 索引验签通过。镜像装入 1,301 个 APK，其中 M2 轨道 24 个、内核及配套 28 个、
用户态 1,249 个。每个包的文件名、版本、摘要和轨道都与生产者账本一致，APK 系统审计为 0。
镜像及安装器额外包清单均不含 `kmodloader-compat`。

对照第 4 代发布的签名包清单，镜像内 1,052 个包摘要相同，50 个文件名或版本改变，
5 个新增，**194 个文件名相同但摘要不同**。例如 `libopenssl-conf-3.5.10-r1.apk`
增加了 `/etc/ssl/modules.cnf.d/` 目录，配置文件清单多了一个空行，与本次引擎拆分有关。
其他包须逐项看证据。整个开发仓账本有 1,694 个条目，其中 300 个同名不同摘要。
该账本也含未装入镜像的包，不能用这个数字推算发布时的冲突数。

此次只执行本机构建及产物校验。未冻结发布候选、分配 APK 修订号、推送、发布、
启动 VM 或操作设备。发布前需按[同版本重建流程](apk-rebuild-release.md)核对实际候选。
