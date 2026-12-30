# M15 验收记录

[实施计划](native-build-m15-plan.md) · [M11 缓存与资产验证](native-build-m11-validation.md) · [M12 七包与升级验证](native-kernel-m12.md)

**2026-12-14 已在隔离工作区实编并验签。** schema 3 使用第 106 代，schema 2 最终使用
第 108 代。当时默认工作区和发布目录仍为第 105 代 amd64。此次隔离测试没有部署设备。
2026-12-15 的[默认工作区验收](native-build-m14-m15-release.md)使用 7.3.9，和本文隔离构建的
7.3.8 第 106 代采用不同的资产目录和输入。日常重试[沿用原工作区](local-build.md#复用同一套构建目录)，
无需重新创建以下历史对照目录。
[机器可读记录](native-build-m15-results.json)列出主树基点、各 feed 提交、配置和输入摘要、
工具来源、正式候选逐包 SHA-256、镜像及测试计数。以下短摘要均取 SHA-256 的前缀。

## 切换前的静态基线

原记录采集时主仓 `8b90681200`、packages feed `c3bcebc79`，完整提交和编译器文件记录见
[M14 基线](native-build-m14-validation.md)。下列值来自本地工作区，不代表线上状态。

| 项目 | schema 2 | schema 3 |
| --- | --- | --- |
| `build_dir/native/` 下的目录 | `kernel/` | `kernel-amd64/` |
| `kernel_release` | `7.3.8-99-openwrt` | `7.3.8-105-amd64` |
| 清单包数 | 305 个整批包 | 7 个 Linux 包，21 个 support 包 |
| `kernel_inputs_sha256` 前缀 | `f3541440c3b03a8f` | `c03550298d01d3af` |
| `cache/inputs.json` 重算摘要前缀 | `371b06a0a3abaa04` | `c03550298d01d3af` |
| `support_inputs_sha256` 前缀 | 无独立字段 | `6ce2460d536f0abc` |
| 清单中的 `bzimage_sha256` 前缀 | `da399bae3337cd9e` | `410e74c13cefdad5` |
| 能否用缓存解释该清单的输入 | 否，完整摘要不同 | 可以，完整摘要一致 |

第 99 代缓存未通过归属检查，原因未确定。不能用它判断哪些文件使第 99 代失效，
也不能据此认定旧资产损坏。第 105 代可用于输入比较。当时的静态对照未验证 APK 签名、
索引、模块或磁盘上的 bzImage。后续独立验签结果见下文。缓存与清单匹配不能替代这些验证。

下列命令从仓库根目录读取旧格式，按 [digest()](../scripts/kernel-build-inputs.py)
对解析后的 JSON 排序并计算摘要。直接对文件字节运行 `sha256sum` 可能受排版影响。

```sh
python3 -B - <<'PY'
import hashlib
import json
from pathlib import Path

for name in ('kernel', 'kernel-amd64'):
    root = Path('build_dir/native') / name
    manifest = json.loads((root / 'kernel-manifest.json').read_text())
    if 'kernel_inputs_version' in manifest:
        print(name, 'new format, use the matching verifier')
        continue
    expected = manifest['kernel_inputs_sha256']
    print(manifest['kernel_release'], expected)
    try:
        inputs = json.loads((root / 'cache/inputs.json').read_text())
    except (OSError, ValueError) as error:
        print('cache unavailable', error)
        continue
    actual = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    print('cache', actual, 'match', actual == expected)
PY
```

## 切换窗口与隔离范围

本次基于主仓 `9c6b760aa5eaa41f9307d2792dfcd78f2c475e68` 加 M15 工作区改动，
packages feed `3ab3891cbd116da7cffdf6f26777094bb37d913d`。在 `build_dir/m15/` 中
分别复制 [M14 验收](native-build-m14-validation.md)的 M2、root 和仓库。
M2 为 `m2-4513bc425a0f0e4b`，root 为 `root-2349198dcc61c96d`，
GCC 15.3.0，目标 `x86_64-openwrt-linux-gnu`。工具来自经过验证的构建根与签名 APK 覆盖层。
两种布局均使用根内 62 个工具包，schema 3 另挂载 12 个、schema 2 另挂载 11 个。
机器记录中 `common_tool_apks` 与对应 `tools` 下的 `additional_tool_apks` 合在一起是各自的闭包。

在移动旧指纹覆盖的文件前，先用 Desktop 配置副本、旧 105 代和已准备的 M14 工具做预检。
旧算法已要求构建第 106 代，摘要为 `312397ada8de8f88`。可归因到 `libmd0`、
`libopenssl-conf`、`libopenssl3`、`libsqlite3-0`、`libuuid1`、`openssl-util`、
`perl`、`python3` 八个依赖的变化。切换到格式 1 后仍计划第 106 代。
当时默认目录的 M2 输入格式较旧，新预检返回 `unknown`，明确列出 `M2: input format changed`。
该目录当时仍能验证第 105 代原件，不能据此推断新构建可直接复用。

## 输入与决策测试

[专项测试](../scripts/tests/test-native-m15.py)用临时文件、受控工具记录、伪造故障和原件副本
检查下列规则。除单独注明的实编外，变更矩阵按输入、决策和事务函数断言，不为每个变体构建整套内核。
默认假设配置序号下限未提高，工具证据完整，本地存在与原代一致的已验证资产。

| 变化 | schema 3 规则 | 重点核对 |
| --- | --- | --- |
| 仅改 runner、amd64 或跟踪器的入口导入、日志、帮助 | 复用原代 | 不启动 Linux 构建，不重打七包 |
| 仅改镜像分区、ISO 或 EFI 制镜代码 | 复用原代 | 普通包回执与 Linux、support 输入不变 |
| 仅改固件选包、GRUB 规则或其专用工具 | 原代，仅更新 support | 七包、签名索引、bzImage、配置的 SHA-256 全部保持 |
| 改非活动内核系列补丁、无关用户态包 | 复用原代 | 有效配置和实际工具闭包相同 |
| 改活动补丁、配置片段、外部模块、有效 KCFLAGS 或编译工具 | 新代 | 编译分项变化，序号只分配一次 |
| 仅改七包依赖、headers 布局或模块安装规则 | 新代 | 打包分项变化。release、模块目录和 headers 使用同一新代 |
| 相同输入重试未发布候选 | 沿用符合条件的候选 | 不与历史、已签名候选或开发组撞号 |
| 首次切换输入格式 | 新代 | 旧资产仍可验证，未改写旧清单或沿用旧身份 |
| 缺少历史明细或缓存摘要不符 | 无法做逐项归因 | 仍按可验证的清单和有效输入判断，不用缓存代替资产验证 |
| 缺当前工具证据、存在未完成事务或签名不符 | 不得宣称可直接复用 | 报告具体缺项或阻断原因 |
| 构建期间输入变化、同步中断或同代包字节冲突 | 拒绝提交冲突候选 | 验证恢复路径和原代可用性 |

schema 2 单独检查驱动 Kconfig、provider、独立 kmod、固件和整批打包规则。
错误序号、缺失或重复的准备戳、错误批次、目录替换及损坏缓存均不能命中对象复用。
第 108 代实编后用实际 `objects.json`、inode、批次摘要、序号与准备戳确认命中同代 Linux 树。
schema 2 不做 support 独立复用。

另在隔离副本执行 12 次 `--explain-kernel`。正常候选、模拟已发布候选、还原后的候选均复用；
缓存与清单不匹配时仅取消归因。删除本地原件后仍能判定已发布输入相同，但阻断直接复用。
缺少扫描或工具文件、改变编译器记录、覆盖层内 rsync 与签名载荷不符时返回 `unknown`。
破坏索引、留下 `.pending` 或强制使用错误布局时返回 `blocked`。缺扫描用例未生成新工作目录。

回归入口位于 [scripts/tests](../scripts/tests/)，包括 `test-native-run.py`、
`test-native-root.py`、`test-native-pkg.py`、`test-native-amd64.py`、
`test-native-kernel-layout.py`、`test-kernel-build-inputs.py`、`test-kernel-bundle.py`、
`test-native-image.py`、`test-native-prune.py` 和 `test-native-release.py`。
同时覆盖原生跟踪器和发布协调器，仅运行旧内核输入测试不能证明两者一致。

## 三种配置、两种布局

三份 [profile 快照](local-build.md)均未显式开启通用内核。对每份原始输入测 schema 2，
再向副本追加 `CONFIG_NATIVE_AMD64_KERNEL=y` 测 schema 3。保留原始 kmod 请求供 Kconfig
和固件选择使用。投影后两种布局均保留用户态 kmod 及两种 GRUB。
schema 2 选中 302 项，其中有 278 个独立 kmod。schema 3 选中 21 项 support，无独立 kmod。
Router 不请求 headers tracker，Router Dev 和 Desktop 请求与本代匹配的 tracker。

| 原始 profile 的选项 | schema 2 对照 108 | schema 3 对照 106 |
| --- | --- | --- |
| Router | 直接复用 | rsync 不同，计划 107 |
| Router Dev | rsync 不同，计划 109 | 直接复用 |
| Desktop | rsync 不同，计划 109 | 直接复用 |

表内数字是独立目录中的只读决策。两列不共享本地占号，未为表中另选的序号创建签名资产。
逐项比较只发现 rsync 的 APK 身份和 SHA-256 有差异。把 Desktop 的工具层直接用于 Router
会返回 `unknown`，列出 `CONFIG_RSYNC_acl`、`CONFIG_RSYNC_xattr` 和
`CONFIG_OPENSSL_WITH_CAMELLIA` 的差异，避免误用旧工具证据。

另用副本对齐选项。schema 2 对齐 Router 的两个 rsync 选项，schema 3 对齐 Desktop 的
rsync 选包、ACL、xattr 和 OpenSSL Camellia 选项。六组均得到 `direct_reuse=true`，
分别命中 108 和 106。仅对齐选项的副本与相应工具记录配套使用，未修改三份快照。
机器记录中 `profile` 表示原选项，`aligned` 表示对齐后的选项，`stale` 表示过期工具层。

## 内核构建与复用

使用顶层 Makefile 的 `kernel-tools` 和协调器
`python3 scripts/build-and-publish.py build-only -j16 V=s native-kernel`。
各目录独立指定 `NATIVE_CONFIG`、`NATIVE_WORK_DIR`、`NATIVE_M2_DIR`、`NATIVE_ROOT_DIR`、
`NATIVE_ROOT_MANIFEST`、`NATIVE_KERNEL_DIR`、`NATIVE_KERNEL_MANIFEST`、`NATIVE_REPO_DIR`
和 `NATIVE_IMAGES_DIR`。耗时为命令经过的秒数，包含等待主仓锁的时间，不用于性能比较。

| 隔离实编 | 签名资产 | 内核输入摘要 | 首次 / 复用耗时 |
| --- | --- | --- | --- |
| Desktop 105 → 106 amd64 | 7 个 Linux 包、21 个 support 包 | `f024af5081a9fd0a` | 437.11 / 44.24 |
| Desktop 106 仅更新 support | 7 个原件、22 个 support 包 | `f024af5081a9fd0a` | 136.62 / 再预检复用 |
| Router 99 → 107 openwrt，中间验证 | 305 个包、278 个独立 kmod | `2cdae1702b90fa69` | 594.39 / 165.64 |
| Router 107 → 108 openwrt，最终验证 | 305 个包、278 个独立 kmod | `287ad088a3646889` | 472.82 / 97.90 |

- 第 106 代执行内核准备、编译、外部模块、headers、七包、固件和 GRUB PC/EFI 构建。
  Linux 编译摘要 `5b9dcd15ae85bfe1`，打包摘要 `84ebebb9a67d02b0`。预检、构建计划、
  缓存明细重算和清单一致。`--verify-only` 及 `test-amd64-group.py` 通过，
  验证了 390 个模块 ELF、8 个 Kbuild 辅助 ELF、七包依赖、索引和引导资产。重试后原件逐文件不变。
- 单独增加 `CONFIG_PACKAGE_iwlwifi-firmware-iwl3160=y`，support 摘要由
  `9dc2a6e8f3113ba7` 改为 `bb1628de0a8afd8`。只新增一个固件包。没有运行 Linux 准备、
  编译或七包重打。七包、`packages.adb`、`bzImage` 和 `linux.config` 共 10 个原件
  在更新和重新组装校验中逐文件保持一致。
- schema 2 从第 99 代副本启动，主动将隔离副本的序号下限设为 107，避开另一目录的 106。
  初次跨 profile 对照发现分区大小参与整批指纹。排除仅供制镜的两个分区大小和四个 GRUB
  菜单选项后，按变化的整批输入另建 108，保留中间代原件。两轮均实际构建 Linux、独立
  kmod、固件、内核包和 GRUB，并通过验签和重复构建。最终版 108 的预检、构建计划、
  缓存重算和清单一致，重试保持原清单。
- 默认 99 和 105 的 `--verify-only` 均通过。另用 `M11_TEST_V1=build_dir/kernel-tree`
  在临时目录验证第 98 代旧布局迁移和损坏拒绝。默认 `.config`、两份内核清单、M2
  与 root 清单、统一仓 `packages.adb` 在前后两次校验中 SHA-256 均相同。
- 在两个实编目录调用 `native-prune.py` 的 `kernel_objects()`，均通过资产校验，
  仅列出所属的 Linux 对象目录和缓存目录。核对路径和 inode 后未执行清理。

## 制镜、冻结和回归

两次使用第 106 代初版选包，在独立仓库复制既有签名用户态包并同步匹配的内核组，
执行 `make images`。没有重新构建整个 Desktop 用户态。每次安装 1,251 个包，含
28 个内核轨道包、30 个 M2 包和 1,193 个用户态包。两次的配置、精确选包、安装清单、
仓库索引、headers、分区和内核清单一致。带介质冻结和 `verify_bundle` 均通过，
每份冻结仓库 1,630 个包。制镜前后核对全部内核文件，未发生修改。

| 轮次 | 用时（秒） | EFI img.gz | 安装 ISO | 解压后的磁盘 |
| --- | --- | --- | --- | --- |
| 首轮 | 226.58 | `0e4c0b0a62c2c898` | `511c6f64b50e3956` | `042d297a4382863f` |
| 拆分磁盘和安装器模块后 | 444.17 | `dc0f5359c098722e` | `54631384e2ac2f09` | `042d297a4382863f` |

从 EFI 系统分区、ISO 的 `/boot/vmlinuz` 和 `/install/esp/boot/vmlinuz` 读回的文件
均与第 106 代 `bzImage` 一致，摘要 `b4eabb338679c4a8`。两轮解压后磁盘相同，
压缩文件与 ISO 字节不同，本次未证明封装结果可逐字节复现。

[机器记录](native-build-m15-results.json)中列出的 25 组共 415 项通过，含 M15 专项 19 项、
临时发布环境中的协调器 78 项、真实 ISO 的安装器预检和光盘检查 3 项。
另有一项环境差异需保留记录。使用现有 native-host 的 apk 运行 `test-kernel-apk-policy.py`
时，读取受保护依赖失败的两个子用例返回 `-11`，未得到预期正错误码。改用签名目标包
`apk-openssl-3.0.5-r6` 的隔离副本和匹配库后，15 项全部通过，计入上述总数。未更换默认宿主 apk。

VM 和物理设备均未运行。本次范围为隔离构建、离线验签、镜像和事务检查，未测试启动或在线升级。
正式发布另按[发布准备要求](publication-readiness.md)和[协调发布流程](lan-apk-feeds.md)执行。
