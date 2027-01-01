# x86/64 全仓原生化静态验收

2026-12-30，按[并行实施方案](native-repo-plan.md)复核主树、custom、两个子模块和八个 Git feed，包含四份配置未选的包和变体。
**现有源入口均已归类。15 个专用高风险工具仅登记，未达到全仓待处理项归零的条件。** 本页只记录静态证据。
清单已更新至 [2027 年 1 月 1 日同步](#2027-年-1-月-1-日同步)。初次交接时的清单和修订保存在主仓 `0e2aa56266`。

## 清单和范围

[迁移清单](native-repo-manifest.tsv)含 2,500 个目录、3,485 行数据。每行合并同源、同变体、同实现的输出。
按第一列去重计算目录数。按第五列筛选 `未迁移` 可得到 18 行、15 个目录。Nmap 仅随 Python 模板删除失效的 `ndiff-src` 注册，未迁移工具本身。

| 源码目录 | 数量 | 核算依据 |
| --- | ---: | --- |
| 当前主仓 | 663 | 主树 354，custom 309，含新增 7 个 |
| 当前八个 feed | 1,827 | 原索引 1,775，packages 新增 54、退役 7，telephony 新增 2，luci 新增 3 |
| 当前合计 | 2,490 | 修改 1,487，新增 66，沿用 926，同名覆盖 11 |
| 另列的旧入口 | 10 | 退役 7，未注册的 glibc 历史目录 3 |

[基线](native-repo-baseline.md#如何理解三个分母)的 2,421 个已接入源，加上 66 个新增入口，减去 7 个退役入口和 1 个被 LuCI 同名包覆盖的 routing 入口，得到 2,479 个已接入源。
刷新索引和链接后，按 `.packageinfo` 中 `Source-Makefile` 的真实路径逐一比对，集合完全一致。11 个同名覆盖来源只在各 feed 的索引里单列。

- 清单以基线 `.packageinfo` 和 `feeds/*.index` 为起点，结合现行 Makefile、公共模板、显式注册和条件分支修订。
  LuCI 语言后缀合并在花括号内。`kmod-*` 中保留了驱动选择标识。列出的标识不等于某一配置实际生成的 APK。
- 归类按行计为已原生化 969、公共模板覆盖 1,497、无编译需求 175、必要保留 63、不适用 763、未迁移 18。
  “已原生化”表示从源码可追到原生命令或依赖声明。依赖两列只摘录配方直接声明，保留条件和变量。
  `—` 表示没有单列，公共模板、工具根、运行时和传递依赖仍以实际解析为准。
- `主` 和 `改A/B/C` 表示负责范围。`审A/B/C` 为另外三名只读复核人，分别负责框架与内核、主仓与子模块、feed 与跨仓依赖。
  共享模板复核一次，修正后只看变化及其消费者。标为 `同步` 的配方由负责 packages 的子代理适配、主代理复核。

## 解决的依赖问题

| 模块 | 处理与复核依据 |
| --- | --- |
| 选包与增量 | [扫描](../include/native-prep.mk)跟踪链接和实际包含的模板。[依赖图](../scripts/package-metadata.pl)从快照、显式请求和重建请求出发，按条件、变体、真实及虚拟提供者反复解析到选择稳定。振荡时报告变化项。额外输出仅在日常包构建中按 `m` 传入，不回写配置。 |
| 编译选项 | [原生规则](../include/native-package.mk#L510)接收 ethtool、iperf3、cpio 和 xorriso 的参数。OpenSSL 保留默认完整功能并传递显式裁剪选项，FreeRDP 接入原生优化参数。NLS、CMake、Meson 和变体开关进入相应的重建输入。 |
| 库与生成器 | [基线七个缺口](native-repo-baseline.md#开发包与可选功能)均有开发包生产者。追到头文件、链接库、pkg-config 或 CMake 元数据及对应运行库。Mesa 交付厂商驱动，GLVND 提供分派库。Qt、Wayland、GLib、LuCI 的生成器按需使用签名工具包。Boost.MPI 通过 MPICH 的 `mpicxx` 暴露 C++ 编译入口，支持本机多进程。 |
| 语言和离线输入 | Go 1.27 和 [Rust](../include/rust-values.mk) 分别固定自举输入。SmartDNS UI 用锁定的 npm 和 Cargo 依赖。Meshtasticd 保留 PlatformIO 的依赖解析，使用已校验的归档与签名 SCons。Python 依照构建后端和版本约束分包，SearXNG、AWS CLI 和 Meshtastic 隔离冲突版本。Perl 恢复上游 Makefile.PL 或 Build.PL。 |
| BPF 与内核 | [BPF](../include/bpf.mk)使用签名 clang、LLVM 和同代头文件。普通用户态接口走 UAPI。[60 个 amd64 选项](../config/Config-amd64-modules.in)保留独立驱动请求。[外部模块清单](../configs/kernel/external-modules.json)声明源码、依赖和输出，[内核阶段](../scripts/native_build/kernel/external.py)使用同代 Kbuild 和 Module.symvers，包括 DAHDI 对 OSLEC 的依赖。schema 3 仍由统一模块包交付。 |

### 旧入口和同名来源

- `libtool-bin` 由主树 libtool 提供。CUPS 的客户端库、图像库和开发文件归 `package/custom/libcups-runtime`。
  旧 `golang` 与 `golang-bootstrap` 由 `golang1.27` 及其固定 stage0 接管。
- 旧 `BUILDONLY` 的 cereal、jwt-cpp、libb64、libowfat、libtorrent、linenoise、lvgl、nacl 改为可供消费的开发包。
  Python 模板原先没有单独的原生源码安装步骤，去掉了 205 个旧 `-src` 注册，Python 源码随对应模块交付。
  `uacme-dnsapi-adapter` 和 RTPengine 内核模块分到独立目录。
- 保留[十个同名来源的优先级](native-repo-baseline.md#来源覆盖和缓存差异)。由选中的来源补齐 `sing-box-tiny`、`v2ray-geosite-ir` 和 `xray-example`。
  `passwall_luci` 直接使用 `feeds/luci/luci.mk`。`daed/src` 由外层配方和补丁接入，Argon 继续使用 LuCI 模板。两个子模块修订均未改变。

## 使用限制和下次构建

- 锁定的 `linux-firmware-20261124` 和 `mt76@8ff5a5a13ace` 缺 MT7992 2+4 天线变体及 MT7928/7935 所需固件，未用其他型号代替。
  MT7902、MT7927 的 Wi-Fi 文件已纳入。R81xx 走主线 R8169，ath10k 系列走主线 ath10k，不保证厂商 RSS 或 CT、小缓冲调优等价。
  `ubootenv-nvram` 要求固件提供设备树节点和预留内存。
- 当前工作区已刷新索引。其他工作区切换到下表修订后，按[构建指南](local-build.md)执行 `./scripts/feeds update -i -a` 和 `./scripts/feeds install -a`。
  驱动选择要进入实际内核配置，仅追加用户态包不会改变已有内核资产。
- M1 恢复 glibc 栈保护及 Python `_bz2` 的真实探测，`SYSROOT_VERSION` 升为 2。
  [M14](native-build-m14-plan.md) 需新验证的 M2 候选。[M15](native-build-m15-plan.md) 的 `COMPOSE_VERSION` 升为 2，Linux 配置、编译和打包输入已改变，需由协调器分配新代次。旧模块和头文件不得改标。
- 初次交接时未运行 Make、索引再生、宿主测试、编译、安装、VM 或设备验证。当时的主仓提交使用了 `--no-verify`。
  后续同步正常执行提交钩子。静态检查不能证明全部上游探测、动态依赖组合或安装结果。

## 同分支上游同步

2026-12-30 在原生化分支合入 OpenWrt `1a0bec5ae6..218fac3ebf` 的 40 个提交，另有四个 feed 合入 157 个提交。
主仓合并为 `f4f5d3dc6d`，custom 更新为 `507b9822c4`，恢复快照为 `19de4c183b`。

- 新增的 **`fd` 与补全包**使用 Rust 模板、锁定的离线依赖和签名工具。新增的 `iozone` 使用原生 Make。
  其上游一条规则同时生成三个对象文件，子 Make 保持串行。OpenSSH 保留 PAM、GSSAPI 和 systemd 集成。
  `collectd-mod-modbus` 通过 pkg-config 查找 libmodbus，`minidlna` 的 `libffmpeg-mini` 由 FFmpeg 的提供者声明满足。
  `netatop` 的本地补丁保留严格原型，字符串接口修复只由上游补丁应用一次。
- **custom 更新器**检查了 317 项。`cgif` 从 0.5.0 升到 0.5.4，核对了 HTTPS 下载归档的 SHA-256、开发文件和 vips 消费端。
  修复 SourceForge 项目名写死及 `@SF/` 展开问题后，TrouSerS、traceroute 和 cgif 定向复查通过。
  仅供评估的 distrobox 2.0.0、gmmlib 22.11.0、libimagequant 4.4.1、libpwquality 1.5.0 保留原版本。
- **x86/64 继续使用 7.4**。父目标的 6.18.71 和 mac80211 backports 7.2 分别通过 627、459 个补丁的零模糊应用检查。
  [内核复核记录](mainline-kernel-patch-review.md#openwrt-upstream-sync-through-218fac3ebf-2026-12-30)列出两个尚未启用的设备及后续复核条件。
- **刷新索引**时移除 4 个退役链接，新增 51 条链接。1,812 条 feed 链接加上通过 Perl 父目录扫描的
  `perl-extutils-cchecker`、`perl-module-build`，合计接入 1,814 个 feed 源。依据实际配置副本加选变动包解析依赖，
  选中项无缺失。4 条 `INACTIVE` 来自其他平台的 `dsl-vrx200-firmware-xdsl`、`lcdringer` 以及仅登记的 `evilginx2`、`gophish`。
- **本地签名索引**包含变动源码对应的 44 个包。37 个升版，6 个仅更新翻译的 LuCI 主包及仅增加测试的 crun 版本持平。
- **主仓提交钩子**首次发现独立 CMake 测试仍使用旧开关。改用 `NATIVE_USERSPACE_BUILD` 并保留断言后，60 项通过、3 项部分跳过、1 项跳过、0 项失败。
  部分跳过的是内核布局、并行构建暂存和安装器测试，整项跳过的是 preinit 交接测试。
  三份上游补丁共 22 行空白告警，逐文件核对与上游字节一致。VRX320 有 3 条上游长行提示。
  未执行 defconfig、包或镜像构建、VM 或设备验证。

## 本地分支和 feed 修订

主仓分支 `native-repo/x86-64-20261230` 从[基线](native-repo-baseline.md#范围与修订)的 `2b7ec8b054ec` 创建。
下表记录同步后的独立 Git 修订。packages、luci、telephony、passwall_luci 分别合入 31、121、3、2 个上游提交，其余四个 feed 无新提交。
[恢复清单](../configs/feed-mirrors-snapshot.json)中的六个 feed 均通过补丁重放，树哈希与本地分支一致。routing、telephony 由下表记录。
各仓 `main`、两个子模块、配置和私有覆盖层保持原样。未推送或发布。

| Feed | 本地分支 | 提交 |
| --- | --- | --- |
| packages | `native-repo/x86-64-20261230-packages` | `43db6267dfff31fa0481ae11cb8e13dab1aafc74` |
| luci | `native-repo/x86-64-20261230-luci` | `9cd7cd06ac05a09079beeb8ec4bdba01a346b274` |
| routing | `native-repo/x86-64-20261230-routing` | `7c13c4385f963d91d02cbecb8e1eb9de1e9df377` |
| telephony | `native-repo/x86-64-20261230-telephony` | `5c70e2f30fabd3fa40463206d0f507e9091bcb4a` |
| video | `native-repo/x86-64-20261230-video` | `d8da2bb91ecffad9ff2476dfc8b026513bf11367` |
| passwall_packages | `native-repo/x86-64-20261230-passwall_packages` | `04fa4f06a1775995d3e3c8ac21c206d4a581b7e5` |
| passwall_luci | `native-repo/x86-64-20261230-passwall_luci` | `c3277a93f2d741bbd8ad51a6127ff652c4ecbc91` |
| taskplan | `native-repo/x86-64-20261230-taskplan` | `f9ca718aebe80768a679585e67a038432683cd62` |

## 合并后的定向修复

2026-12-30，主仓和 8 个 Git feed 快进至各自的本地 `main`。以主仓 `b6c164b1dae0` 为审核起点，
集中修复本次原生化引入的问题。下表为静态检查、隔离用例和已有资产的只读预检。

| 改动 | 验收依据 |
| --- | --- |
| DAHDI 头文件 | 延迟展开解包命令。Make 变量检查得到 `tar`、`dahdi-headers-3.4.0` 独立目录和固定的 `dahdi-linux-3.4.0.tar.gz`。 |
| [构建依赖与复用](native-package-rebuild-plan.md#复用条件) | 递归 Make 和直接查询都使用选包图的实际提供者。真实配方分别解析到 `libwolfsslcpu-crypto-dev` 和 `openssh-client-gssapi`。隔离用例检查提供者变化后失效、相同输入复用和安装身份不符时拒绝。 |
| SmartDNS | 用旧账本和双选图确认 `server`、`ui` 分别拥有 `smartdns`、`smartdns-ui`。[移交测试](../scripts/tests/test-native-producer-handoff.py)覆盖 ABI 展开后同名、过期图及事务回滚。 |
| Xray 独立服务 | 两个数据包在 `/usr/share/xray` 提供相对链接。用真实下载文件在临时目录执行安装宏，链接目标和两份 SHA-256 均符合配方。共用的 `PKG_RELEASE` 升至 2，`v2ray-geosite-ir` 同步升版，内容未改。 |
| Go 模块准备 | 在 `dl/go-mod-cache/.openwrt` 保存按输入核验的回执。离线并发请求只准备一次。外部锁文件改动、登记文件或模块目录缺失、解包中断均使回执失效。复用时核对登记路径的文件身份，不逐文件扫描模块内的源码。 |
| CoreDNS | 检查自定义 Go 清单时定位到 packages `e263e3bd3` 引入的 Make 条件错误。改在配方入口选择锁文件，默认与插件两种模式均能展开，插件模式下载和配置共用 `plugins.mod` 和 `plugins.sum`。 |

当前配置预检允许复用 `m2-f78700a16c03407b` 和本地 `7.4.0-6-amd64`，没有新增冻结包。
Go 公共模板本身参与编译输入，首次应用修复后相关配方可能重编。此次未重新构建包、内核或镜像，未运行 VM 或设备验证。
已有的 bridger VLAN 内核缺口、AppArmor 和 NumPy 的旧依赖声明未计入本次修复。

修复后的 packages `34adae2dfc1e`、passwall_packages `b9b8a4f29a95` 已纳入
[恢复清单](../configs/feed-mirrors-snapshot.json)，6 份镜像补丁均可重放到相同的树。
telephony 单独记录为 `bc45a4078d5ecd19506e6d83476fd09148de29e7`。

## 12 月 31 日同步

2026-12-31 在各仓库的 `main` 合入 OpenWrt 的 32 个提交和五个 feed 的 48 个提交。
主仓合并为 `ffcf5e1c75`，Fastfetch 2.74.0 更新为 `326bff353d`，[恢复快照](../configs/feed-mirrors-snapshot.json)
为 `11d5e5dd90`。六个镜像从各自基线重放后均与本地树一致。

- `linux-utils` 接管 `cpupower` 并新增 `turbostat`。两者使用独立解包的 Linux 7.4 源码和签名开发包。
  按配方提取源码后，`turbostat.c` 通过语法检查。上游删除的 `node-javascript-obfuscator` 及其本地锁文件一并退役。
- 新增 `wireguard-endpoint-log` 和 `luci-proto-amneziawg`。前者安装脚本和配置，后者沿用 LuCI 模板。
  本地配置和四份原生快照均未选中这两个包。
- 更新链接后再次扫描，主仓与 feed 共 2,478 个接入源与清单逐路径一致。
  [内核复核](mainline-kernel-patch-review.md#openwrt-upstream-sync-through-396cb9911d-2026-12-31)记录了 DSA 的适用条件。
  本次只做静态检查。

## 2027 年 1 月 1 日同步

主仓 `30c49b93fe` 合入 OpenWrt 的 41 个提交。packages、luci、passwall_packages 和 passwall_luci
合计合入 19 个提交。[恢复快照](../configs/feed-mirrors-snapshot.json)更新于 `bca29d924d`，六份补丁重放均与对应 feed 的树一致。

- packages 移除未选用的 `netdata`，新增 `mdns-gate`。LuCI 新增配套界面和 JavaScript 版 `luci-app-cjdns`。
  依照 feed 顺序，后者选用 luci 的 2.0-r1，routing 保留 1.3-r9 源码。重建链接后，清单与索引的 2,479 个已接入源逐路径一致。
- `ucode-mod-debug` 依赖新拆出的 `udbg`。比对本地签名索引后，`ucode`、`dnsmasq-full` 和 `wifi-scripts`
  的修订号分别升至 3、9、14。`libunwind` 升至 1.10.0，ABI 版本由 8 变为 11，29 个补丁全部零模糊应用。
- SmartDNS 保留 server 和 ui 两个变体，按新源码和本地 Cargo.lock 补丁重新生成离线依赖归档并核对摘要。
  `5032adeec3` 更新 cargo-c-bin 和 xorgproto。归档包含四个 cargo-c 工具，旧版 X.Org 头文件和 pkg-config 模板均保留。
- 使用上次构建的有效配置和额外选入变动包的配置分别解析依赖，均只报告已有的四条 `INACTIVE` 提示。
  [内核复核](mainline-kernel-patch-review.md#openwrt-upstream-sync-through-dc90bac4ce-2027-01-01)记录了两套内核与无线补丁验证。未执行构建或运行时验证。
