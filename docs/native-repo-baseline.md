# x86/64 全仓原生化静态盘点

2026-12-29，主仓 `main`，提交 `2b7ec8b054ec94056d975e4215dd0406f072d07c`。
三名子 Agent 分别检查构建基础设施、主树与 custom、八个独立 feed。主 Agent 对照源码、实际链接、四份配置和已有构建记录。
**本页记录迁移前证据，实施顺序和完成标准见[并行实施方案](native-repo-plan.md)。** 未重新生成索引、编译或运行 VM。

**优先检查配置参数是否真正生效。** 已有四个包的日志显示配方参数没有传到 configure。
另一方面，现存元数据中有 267 个源声明含 `/host` 的目标构建依赖，其中只有一个源被四份快照直接选中，
由内核支持阶段使用已验证宿主工具。只统计旧变量或警告会同时造成漏报和误报。

## 范围与修订

| 来源 | 已接入源入口 | 快照直接选中 | 目标构建依赖含 `/host` | 独立 feed 提交 |
| --- | ---: | ---: | ---: | --- |
| 主树（不含 custom） | 350 | 112 | 12 | 同主仓 |
| custom | 306 | 293 | 0 | 同主仓及下列子模块 |
| packages | 1,446 | 251 | 237 | `76f420ea7f08022c983c0c01a3b59aaa21421011` |
| luci | 177 | 36 | 0 | `efbf236e5c9aa375bf5e725f817335aa297971a3` |
| routing | 11 | 0 | 0 | `519acc39b13a55272937b13dee6c837c9dba1a8d` |
| telephony | 39 | 0 | 7 | `fa3a5f0dc9ad04de19533f50de368a0a9c15ceab` |
| video | 71 | 29 | 11 | `8b0d6c5e4759f1bd9985c8f77cc27b62e297e368` |
| passwall_packages | 18 | 15 | 0 | `b15a1c957dbc4e06e9239ca70fc573aebdfb7841` |
| passwall_luci | 1 | 1 | 0 | `bacb391110155c12c2cc0287fd1caffca6537dd7` |
| taskplan | 2 | 2 | 0 | `d4d9289b83d4572a541686b71ee36e0ee3e92ca9` |
| **合计** | **2,421** | **739** | **267** | |

八个 Git feed 当时均在干净的 `main`，跟踪 `origin/main`。子模块 `daed/src` 为
`530bab4f82f9ea272c3369293b66a739b4996143`，`luci-theme-argon` 为
`77b6ced71c8848589d29efdf005b99a721ebdb18`，沿用 [.gitmodules](../.gitmodules) 的分支。

### 如何理解三个分母

- **2,421 个源入口**。沿用[扫描规则](../include/scan.mk)的入口特征，在 `package/` 下跟随链接、深度至 5，
  按 Makefile 真实路径去重。包括平台专用、仅构建和无产包入口。主树及两个子模块的 691 个 Makefile 中，
  656 个对应元数据源，32 个为内部构建文件，3 个为未注册的旧 glibc 配方。custom 链接不另计。
- **2,418 个缓存源**。选中和依赖两列依据当时的 `build_dir/native/tmp/.packageinfo`，SHA-256 为
  `caebfa958f3772233ef867bf513c7838e7f6e8783ec3ffe7c65dce82753b1f28`。
  按 `Source-Makefile` 合并，用 `Package` 对照 router、router-dev、desktop、full 的 `CONFIG_PACKAGE_*=y/m` 并集。
  同源任一输出选中即计一次，未计入传递构建依赖。`/host` 列只读 `Build-Depends`，未求值条件，也不含 `Build-Depends/host`。
- **2,223 个快照可见源**。加入四份快照中显式写为 `is not set` 的包后得到。下面的文本筛选仅针对这组源。
  未出现的源仍要检查平台条件和隐藏依赖，例如受旧 BPF 工具链开关限制的包。

### 来源覆盖和缓存差异

八个 feed 索引共 1,775 个源，实际链接 1,765 个。以下十个同名来源已有其他生产者。

| 被覆盖来源 | 当前来源 | 名称 |
| --- | --- | --- |
| packages | passwall_packages | microsocks、sing-box、smartdns、v2ray-geodata、xray-core |
| packages | custom | passt、pipewire、wireplumber |
| video | custom | gmmlib、intel-media-driver |

按输出比较覆盖范围，特别检查原来源的 `sing-box-tiny`、`v2ray-geosite-ir`、`xray-example`。
不能仅凭源码同名认定功能相同，也不要直接恢复重复链接。

另有 `opencl-headers`、`opencl-icd-loader`、`venus-protocol` 三个 video 源已有索引、源码和链接，
现存原生元数据生成早于链接。Mesa 对 `venus-protocol` 的报缺应先检查缓存时序。复查时沿
[feed 安装](../scripts/feeds#L297)、[扫描触发条件](../include/native-prep.mk#L61)和
[模板依赖](../include/scan.mk#L28)追踪，不能从这次时间差直接推断下次构建仍会漏扫。

## 已有日志确认的参数缺口

[原生默认规则](../include/native-package.mk#L488)消费 `NATIVE_CONFIGURE_ARGS`、`NATIVE_MAKE_FLAGS` 和
`NATIVE_MAKE_INSTALL_FLAGS`。下列四份本地 `config.log` 第 7 行只有相同的通用参数。
日志为已有工作区证据，未核验其与本次 HEAD 的逐包对应关系。

```text
./configure --build=x86_64-openwrt-linux-gnu --host=x86_64-openwrt-linux-gnu --prefix=/usr --libdir=/usr/lib --sysconfdir=/etc --disable-nls
```

| 配方 | 未看到的配方选项 | 日志路径，相对 `build_dir/native/build_dir/` |
| --- | --- | --- |
| [ethtool](../package/network/utils/ethtool/Makefile#L60) | full 的 netlink、pretty-dump 开关。tiny 的反向开关也写在旧变量中 | `ethtool-full/ethtool-7.2/config.log` |
| `feeds/packages/net/iperf3/Makefile:78` | nossl 的 `--without-openssl` 和 `--without-sctp`。ssl 分支还引用旧 staging | `iperf-nossl/iperf-3.22.2/config.log` |
| [cpio](../package/custom/cpio/Makefile#L29) | 禁用 rpath、mt 及指定 rmt 路径 | `cpio-2.15/config.log` |
| [xorriso](../package/custom/xorriso/Makefile#L19) | 静态链接选择及 ACL、xattr、readline 等功能裁剪 | `xorriso-1.5.8/config.log` |

日志只能证明调用参数。上游默认值可能刚好满足某个变体，不能据此断定最终功能缺失或其他变体正确。
另外，[OpenSSL](../package/libs/openssl/Makefile#L367) 的固定原生配置命令没有引用前面汇总的
`OPENSSL_OPTIONS`，[FreeRDP](../package/custom/freerdp/Makefile#L19) 的优化选项仍写入旧变量。
这两项依据源码判断，迁移时逐项核对原生默认值及 ABI 影响。

## 开发包与可选功能

从源级和变体级原生开发、工具依赖中提取名称，对照 `Package`、`Provides` 和本地构建根清单。
排除上述已有来源的 `venus-protocol` 后，以下七个名称在本次盘点中未找到对应生产者。
条件选项不一定已启用，实施时先核对同等开发文件是否已有其他归属。

| 需求 | 消费者与条件 | 优先检查的库配方 |
| --- | --- | --- |
| `libmbedtls-dev` | [apk](../package/system/apk/Makefile#L32)、[ustream](../package/libs/ustream-ssl/Makefile#L54) 的 mbedtls 变体、FFmpeg 的 `FFMPEG_TLS_MBEDTLS` | 主树 mbedtls |
| `libwolfssl-dev` | ustream 的 wolfssl 变体 | 主树 wolfssl |
| `libspeex-dev` | FFmpeg 的 `FFMPEG_LIBSPEEX` | packages/libs/speex |
| `shine-dev` | FFmpeg 的 `FFMPEG_SHINE` | packages/sound/shine |
| `libselinux-dev` | Podman 的 `PODMAN_SELINUX_SUPPORT` | 主树 libselinux |
| `libsasl2-dev` | QEMU 的 `QEMU_UI_VNC_SASL` | packages/libs/cyrus-sasl |
| `libopenldap-dev` | Samba 的 `SAMBA4_SERVER_AD_DC` | packages/libs/openldap |

### 从哪里继续追查

以下 feed 路径相对 `feeds/`，行号对应上表修订。独立 feed 的文件不随主仓检出。

| 方向 | 代码证据和处理要点 |
| --- | --- |
| 已选工具 | `packages/net/net-tools/Makefile:89–92` 使用已清空的 `TOOLCHAIN_DIR` 探测 ROSE 头并直接运行配置脚本。`packages/net/git/Makefile:117` 和 `packages/utils/vim/Makefile:149` 在宿主调用 Make 生成配置。 |
| 桌面与 GLib | [桌面启动器](../package/custom/openwrt-desktop-launcher/Makefile#L18) 直接调用被清空的编译器和 pkg-config。[glib2-build-tools](../package/custom/glib2-build-tools/Makefile#L33) 从 staging 拷贝，需核对 glib2-dev、gio、gdbus 已提供的文件，并补查 gobject-query、gresource。 |
| 语言工具 | 65 个源既声明 `golang/host` 又继承签名 Go 工具。238 个 feed 源涉及无同名输出的 Python 或 Perl 历史依赖。参照[构建根合并记录](../scripts/native_build/root/policy.py#L47)，逐项区分标准库和第三方模块。`packages/lang/perl/perlmod.mk:17`、`packages/lang/php8/pecl.mk:16` 仍从旧目录运行工具。 |
| 可选 UI | `passwall_packages/smartdns/Makefile:102–114` 的 UI 直接运行 npm、cargo install 和宿主 make，服务端另走默认规则。`luci/luci.mk:305` 在 Lua 压缩开关开启时明确退出，已有 `packages/lang/lua/luasrcdiet` 配方可核对。 |
| 网络与通信 | `routing/cjdns/Makefile:77` 强制交叉环境，ndppd 直接使用目标编译器。`telephony/net/asterisk/Makefile:19,552` 依赖 libxml2/host 和 staging 前缀。 |
| 图形和 NLS | `video/frameworks/qt5/qt5base/Makefile:295–326` 仍用宿主前缀和 sysroot。[NLS](../include/nls.mk#L6) 已跳过部分依赖，但打开开关后仍设置旧 CMake 前缀。 |
| BPF | [编译宏](../include/bpf.mk#L39) 写死 MIPS，[头文件配方](../package/kernel/bpf-headers/Makefile#L15) 使用独立 6.18 内核、MIPS 配置和 InstallDev。联查 [Kconfig](../toolchain/Config.in#L517)、六个消费者及 tcp-in-udp 的特殊优化级别。签名工具可参考 [daed](../package/custom/daed/Makefile#L98)。 |

## 避免误判

- **宿主工具有不同用途。** 四份配置和工作区配置按已有元数据静态投影，未见日常用户态可达的 `/host/compile` 边。
  唯一直接选中且带该类声明的源是 intel-microcode。[内核阶段](../scripts/native_build/kernel/phase.py#L83)
  使用已验证的 GRUB 和 iucode-tool。[宿主自举](../scripts/native_build/host/tools.py#L406)
  借用传统入口构建指定工具，包括 apk、GRUB 和 iucode-tool。删除入口前必须识别这些调用方。
- **统计依赖要看激活条件。** [依赖图生成器](../scripts/package-metadata.pl#L1014)也遍历未选目录和宿主构建类型。
  旧日志中的警告数不能替代可达性分析。原生用户态 [compile 不自动执行 InstallDev](../include/package.mk#L389)，
  应检查消费者能否从签名开发包取得文件。
- **共享模板和旧配方会干扰关键词计数。** 缓存中的 1,762 个 feed 源有 460 个含展开后的原生开发或工具依赖，
  其中 236 个配方没有直接写这些声明。反过来，custom 的 glibc-gconv、glibc-getent、glibc-locale-utf8
  旧文件没有注册输出，实际由[主树 glibc](../package/libs/glibc/Makefile#L235)接管。
  boot 下的 kexec-tools、uboot-tools 仍需按用户态程序检查。

## 复核风险清单

在具有上述配置、链接及元数据的工作区根目录运行下列只读筛选。行首 `Y` 表示同源至少一个输出被快照直接选中，
不表示命中的代码分支已经启用。可把输出按实际目录分派。缺缓存时直接查源码，不为恢复历史计数重建索引。

| 标记 | 文本命中范围 | 源数 |
| --- | --- | ---: |
| host | 目标构建依赖出现 `/host` | 256 |
| dev | 定义 Build/InstallDev | 315 |
| args | 旧 configure、Make 或编译参数赋值 | 564 |
| legacy | 旧宿主目录、工具链目录或目标编译变量 | 162 |
| step | 自定义构建命令中的 Make、编译器或在线安装特征 | 144 |
| **去重** | **至少命中一项** | **961** |
| **其中** | **快照直接选中** | **113** |

```sh
python3 -B - <<'PY'
import re
from collections import Counter, defaultdict
from pathlib import Path

meta = Path("build_dir/native/tmp/.packageinfo").read_text()
records = defaultdict(str)
for block in meta.split("Source-Makefile: ")[1:]:
    path, _, body = block.partition("\n")
    records[path] += body
cfg = "\n".join(p.read_text() for p in Path("configs").glob("x86-64-native-*.config"))
chosen = set(re.findall(r"^CONFIG_PACKAGE_(.*)=[ym]$", cfg, re.M))
seen = chosen | set(re.findall(r"^# CONFIG_PACKAGE_(.*) is not set$", cfg, re.M))
counts = Counter()
for path, body in sorted(records.items()):
    names = set(re.findall(r"^Package: (.+)$", body, re.M))
    if not names & seen:
        continue
    counts["seen"] += 1
    src = re.sub(r"(?m)^\s*#.*$", "", Path(path).read_text(errors="replace"))
    steps = "\n".join(re.findall(
        r"^define Build/(?:Prepare|Configure|Compile|Install)(?:/[^\n]*)?\n([\s\S]*?)^endef",
        src, re.M))
    flags = {
        "host": re.search(r"^Build-Depends: .*?/host\b", body, re.M),
        "dev": "define Build/InstallDev" in src,
        "args": re.search(r"^(?:CONFIGURE_ARGS|MAKE_FLAGS|MAKE_INSTALL_FLAGS|TARGET_(?:C|CXX|CPP|LD)FLAGS)\s*[:+?]?=", src, re.M),
        "legacy": re.search(r"\$\((?:STAGING_DIR_HOSTPKG|TOOLCHAIN_DIR|TARGET_CROSS|TARGET_CC|TARGET_CXX)\)", src),
        "step": re.search(r"\$\((?:MAKE|TARGET_CC|TARGET_CXX|TARGET_CROSS)\)|\b(?:npm|pip3?|cargo) install\b", steps),
    }
    hits = [key for key, value in flags.items() if value]
    if hits:
        counts.update(hits)
        counts["total"] += 1
        counts["selected"] += bool(names & chosen)
        print("Y" if names & chosen else "-", Path(path).resolve().relative_to(Path.cwd()), *hits)
print(dict(counts))
PY
```

筛选不展开 Make 条件、宏和继承关系，也不会判断编译结果。版本、链接或缓存变动后应保留原基线，
以新差异安排复核，不把命中数降为零设作验收条件。
