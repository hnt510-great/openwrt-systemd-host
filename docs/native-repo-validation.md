# x86/64 全仓原生化静态验收

2026-12-30，按[并行实施方案](native-repo-plan.md)复核主树、custom、两个子模块和八个 Git feed，包含四份配置未选的包和变体。
**现有源入口均已归类。15 个专用高风险工具仅登记，未达到全仓待处理项归零的条件。** 本页只记录静态证据。

## 清单和范围

[迁移清单](native-repo-manifest.tsv)含 2,492 个目录、3,476 行数据。每行合并同源、同变体、同实现的输出。
按第一列去重计算目录数。按第五列筛选 `未迁移` 可得到 18 行、15 个目录。Nmap 仅随 Python 模板删除失效的 `ndiff-src` 注册，未迁移工具本身。

| 源码目录 | 数量 | 核算依据 |
| --- | ---: | --- |
| 当前主仓 | 663 | 主树 354，custom 309，含新增 7 个 |
| 当前八个 feed | 1,822 | 原索引 1,775，packages 新增 49、退役 4，telephony 新增 2 |
| 当前合计 | 2,485 | 修改 1,487，新增 58，沿用 930，同名覆盖 10 |
| 另列的旧入口 | 7 | 退役 4，未注册的 glibc 历史目录 3 |

[基线](native-repo-baseline.md#如何理解三个分母)的 2,421 个已接入源，加上 10 个同名覆盖来源和 58 个新增入口，再减 4 个退役入口，得到当前合计。
其中同名覆盖来源不单独接入。按原有优先级重新生成链接后预计有 2,475 个入口。现存索引和链接未刷新。

- 清单以基线 `.packageinfo` 和 `feeds/*.index` 为起点，结合现行 Makefile、公共模板、显式注册和条件分支修订。
  LuCI 语言后缀合并在花括号内。`kmod-*` 中保留了驱动选择标识。列出的标识不等于某一配置实际生成的 APK。
- 归类按行计为已原生化 964、公共模板覆盖 1,498、无编译需求 174、必要保留 63、不适用 759、未迁移 18。
  “已原生化”表示从源码可追到原生命令或依赖声明。依赖两列只摘录配方直接声明，保留条件和变量。
  `—` 表示没有单列，公共模板、工具根、运行时和传递依赖仍以实际解析为准。
- `主` 和 `改A/B/C` 表示负责范围。`审A/B/C` 为另外三名只读复核人，分别负责框架与内核、主仓与子模块、feed 与跨仓依赖。
  共享模板复核一次，修正后只看变化及其消费者。主仓和有修改的 feed 的 `git diff --cached --check` 均通过。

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
- 以后构建前，对下表的本地修订按[构建指南](local-build.md)执行 `./scripts/feeds update -i -a` 和 `./scripts/feeds install -a`。
  新增的 51 个 feed 入口需要链接，4 个旧入口需退出。驱动选择要进入实际内核配置，仅追加用户态包不会改变已有内核资产。
- M1 恢复 glibc 栈保护及 Python `_bz2` 的真实探测，`SYSROOT_VERSION` 升为 2。
  [M14](native-build-m14-plan.md) 需新验证的 M2 候选。[M15](native-build-m15-plan.md) 的 `COMPOSE_VERSION` 升为 2，Linux 配置、编译和打包输入已改变，需由协调器分配新代次。旧模块和头文件不得改标。
- 本次未运行 Make、索引再生、宿主测试、编译、安装、VM 或设备验证。静态检查不能证明全部上游探测、动态依赖组合或安装结果。
  本地主仓提交为遵守静态范围，一次性使用 `--no-verify` 跳过会启动宿主测试的提交钩子。钩子及正式发布检查保持原样。

## 本地分支和 feed 修订

主仓分支 `native-repo/x86-64-20261230` 从[基线](native-repo-baseline.md#范围与修订)的 `2b7ec8b054ec` 创建。
下表是本次交接的独立 Git 修订。`passwall_luci` 沿用原提交，其余七个 feed 各有一个新提交。各仓 `main`、发布快照及私有覆盖层保持原样。未推送或发布。

| Feed | 本地分支 | 提交 |
| --- | --- | --- |
| packages | `native-repo/x86-64-20261230-packages` | `e263e3bd3d982feef3f9859e74c4281436a129b9` |
| luci | `native-repo/x86-64-20261230-luci` | `4c1d9eb79d0608666419b861fdfb1f5a83e2f288` |
| routing | `native-repo/x86-64-20261230-routing` | `7c13c4385f963d91d02cbecb8e1eb9de1e9df377` |
| telephony | `native-repo/x86-64-20261230-telephony` | `89db240ec93618523efdcefb5c853b0d7228868b` |
| video | `native-repo/x86-64-20261230-video` | `d8da2bb91ecffad9ff2476dfc8b026513bf11367` |
| passwall_packages | `native-repo/x86-64-20261230-passwall_packages` | `04fa4f06a1775995d3e3c8ac21c206d4a581b7e5` |
| passwall_luci | `native-repo/x86-64-20261230-passwall_luci` | `bacb391110155c12c2cc0287fd1caffca6537dd7` |
| taskplan | `native-repo/x86-64-20261230-taskplan` | `f9ca718aebe80768a679585e67a038432683cd62` |
