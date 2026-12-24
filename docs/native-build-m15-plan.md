# M15 内核输入、运行器与制镜模块化

**2026-12-15 默认工作区已启用新指纹。** [隔离验收](native-build-m15-validation.md)
保留切换前基线和两种布局的结果。[默认工作区验收](native-build-m14-m15-release.md)
记录 7.3.9 第 106 代的构建、同代 support 更新和复用结果。
沿用 [M11 工作区和资产事务](native-build-m11-validation.md)、[M12 amd64 布局](native-kernel-m12.md)
和 [M14 工具链](native-build-m14-plan.md)。

目标是让开发者在编译前知道哪些输入变了、是否需要新代、哪些签名原件可以沿用。
迁移完成后，只改 Python 入口、导入、日志或制镜流程，不应触发内核编译或升代。
内核包身份、签名验证、正式发布及旧安装的回退策略保持原有约束。

## M15.0 先让预检解释现有决定

切换前 [native-kernel-track.py](../scripts/native-kernel-track.py) 的
`kernel_build_inputs()` 在两种布局下都哈希 `native-run.py`。schema 3 还包含
`native-amd64.py`，schema 2 在工具记录含 `host` 时还包含跟踪器自身。
这些文件的普通重构都会改变旧摘要。切换前先在外部调用方增加差异报告，
保留旧指纹算法、文件内容和 [M13 兼容导出](native-build-m13.md)。

- [x] 扩展已有的 `./scripts/build-and-publish.sh --explain-kernel`，保留
  `local`、`published`、`planned_sequence`、`missing_inputs` 等 JSON 字段。
  增加变更分类、可证实的文件或工具差异、代次选择原因及可执行动作。
  分开报告“输入可沿用原代”和“本地签名资产已验证可直接使用”。
- [x] 在临时目录使用和 Make 相同的 Kconfig 规范化及
  [profile 投影](../scripts/native-kernel-profile.py)。按实际配置验证 M2、root、
  编译器输入、工具选包和来源，缺项时列出缺项，不启动工具准备、编译或发布。
- [x] 旧 `cache/inputs.json` 仅在重算摘要等于所比较清单的
  `kernel_inputs_sha256` 时用于归因。缺失或不匹配时显示“历史明细不可用”。
  不使用本地缓存解释另一个摘要的已发布代次。缓存本身不能证明签名资产完整。

### 只读预检

```sh
./scripts/build-and-publish.sh --explain-kernel
```

配置和输出覆盖参数与构建命令相同。预检不会运行 Make 目标、创建工具覆盖层或写入发布目录。
`comparisons.local` 和 `comparisons.published` 分别列出可验证的差异。
`history_details=unavailable` 时只报告清单能够证明的分类。
`inputs_reusable` 表示输入能否沿用原代，证据不足时为 `null`。
`assets_verified` 记录本地原件是否通过校验，`direct_reuse` 只对整批直接复用为真。

| `decision` | 含义及处理 |
| --- | --- |
| `reuse` | 同代原件可直接使用 |
| `support` | 保留 Linux 原件，在同代更新 support |
| `build` | 按 `planned_sequence` 构建新代。由 `python3 scripts/build-and-publish.py build-only native-kernel` 分配和复核 |
| `unknown` | 查看 `missing_inputs`，检查配置、扫描结果、M2、root 和工具证据。需要准备工具时另行运行 `make kernel-tools` |
| `blocked` | 查看 `blockers`。先处理未完成事务、恢复已签名原件或解决布局与代次冲突 |

## M15.1 模块边界

| 新模块 | 迁移内容 |
| --- | --- |
| `native_build/runner/` | `native-run.py` 的环境生成、沙箱挂载、阶段选择和根验证调用 |
| `native_build/kernel/` | `native-kbuild.py`、`native-kernel-track.py` 的执行参数、工具闭包、输入、构建、缓存和资产事务 |
| `kernel/amd64.py` 与 `kernel/packaging.py` | 配置合成、外部模块、headers、七包文件布局和依赖图 |
| `kernel/legacy.py` | schema 2 的 Kconfig、独立 kmod、保存的模块规则和旧资产处理 |
| `kernel/verification.py` | 独立验证两种清单及签名资产，供内核、制镜、清理和发布使用 |
| `native_build/image/` | `native-image.py` 的精确选包、rootfs、内核接入、EFI/ISO 和制镜验证 |

保留原有 CLI、Make 目标、命令参数和工作区位置。让制镜和跟踪器直接调用共享验证模块，
解除两者相互按文件名加载的依赖。同步迁移 root、pkg、prune、audit 和 release 调用方。
发布协调器继续负责读取历史、分配代次和冻结候选，完整发布事务拆分留到 [M16](native-build-m16-plan.md)。

## M15.2 明确输入归属

下表适用于 schema 3。输入按用途归类，执行和摘要计算读取同一份参数。

| 范围 | 应跟踪的内容 | 对复用的影响 |
| --- | --- | --- |
| Linux 编译 | 内核版本和源码、活动补丁、板级准备规则、amd64 defconfig、按序片段、外部模块映射及源码、Kbuild 工具闭包和参数 | 改变时申请新代 |
| Linux 打包 | 七包名称和精确依赖模板、文件路径、权限与链接、模块安装及索引筛选、headers、元数据和实际打包规则 | 改变时申请新代 |
| 固件与 GRUB（support） | profile 选包、变体、固件和 microcode 来源、GRUB 规则及相应工具 | 单独变化时保留已验证的 Linux 七包和索引 |
| 镜像 | rootfs、EFI/ISO、分区和介质参数 | 只影响对应制镜步骤，沿用现有制镜记录 |

### 从整份脚本收窄到构建行为

- `native-run.py` 和 `native_flags.py` 提取实际生效的环境、工具选择及沙箱路径。
  不哈希 CLI、日志和其他阶段的分支。难以提取的共享沙箱行为沿用 M14 的整数版本约定。
- `native-kbuild.py` 和 `native-amd64.py` 共用实际命令生成规则。跟踪
  `ARCH`、`KCFLAGS`、`KAFLAGS`、固定的构建时间、用户和主机、工具覆盖、
  模块路径及符号表映射。消除临时目录、并行度和 jobserver 文件名的噪声。
- 保留直接构造载荷的小型规则文件摘要，例如 `kernel-bundle.py` 中的打包规则。
  不能仅凭文件名把共享代码归为纯诊断。改变被调用实现时，必须有相应的有效输入或行为版本变化。
- 目前 `kernel_host_inputs()` 同时收集 Linux 和 GRUB 等工具。按实际使用拆分，
  仅供 GRUB 或 microcode 使用的工具进入 support。用途未分清的工具保守计入两边。
  既有工具完整性验证保持全量，分组只改变复用判断。

### Kbuild 工具包

schema 3 沿用输入格式 1。新批次的 `linux.tools.packages` 以实际依赖闭包的包名为键。
从统一仓或当前发布快照取出与记录的文件名和 SHA-256 相符的 APK，验签后独立解包，
按 [开发包摘要](../scripts/native_build/root/metadata.py) 记录 `payload_sha256`。
这套规则跟踪文件路径、内容、模式和符号链接，跳过 APK 自动生成的包管理元数据。
不直接读取 staging 中的 `.dev-hash`。无法取得对应文件时保留该包的原始身份。
编译器摘要、目标、宿主工具和编译参数继续独立参与指纹。

早期格式 1 直接计入 APK 身份。只有匹配的输入缓存或重算出的 Linux 摘要能确认这一表示。
预检分别核对本地批次和已发布批次，对身份变化的包逐个证明载荷等价，再按原表示比较
完整输入。新代始终按当前工具计算。复用时保留原清单，仅更新 support 时保留编译 Linux
所用的 APK 记录。规划与执行之间的 `tools_sha256`、提交前的工具复核仍使用完整的工具记录。
schema 2 的指纹和分配规则保持不变。

### 清单、代次和对象目录

保持 `schema_version` 表示资产布局。新格式另记 `kernel_inputs_version`，
首次使用值 1，旧清单没有此字段。schema 3 增加 `linux_inputs_sha256` 和
`packaging_inputs_sha256`，用格式版本和两项摘要组成排序 JSON，再计算
`kernel_inputs_sha256`。独立的 `support_inputs_sha256` 覆盖版本和 support 输入。
完整输入明细保存在本地，不将工作区绝对路径或纯追溯记录写入资产身份。

计算复用指纹时使用 release 和版本模板，避免把待分配的序号反过来当成升代原因。
实际执行时将分配的序号写入有效配置和 `KERNELRELEASE`，对象键仍绑定序号。
外部模块继续跟踪 `CONFIG_OPENWRT_KERNEL_SEQUENCE`。原生用户态配方只为取得路径或
特性而引入 `kernel.mk` 时不会自动依赖序号。若产物直接使用序号，应将该选项列入
`PKG_CONFIG_DEPENDS`。已有的内核配置摘要和显式编译参数仍单独生效。
例如 `7.3.8-105-amd64` 已经嵌入第 105 代的身份。**仅打包规则改变也需要新代，
不能把旧代二进制、模块或 headers 改名装入新代。**

schema 2 保持整批选包、Kconfig provider、工具和配方的输入模型，独立跟踪其格式版本。
保留 `linux_object_inputs()` 的同代对象复用，校验批次摘要、序号、准备戳和目录归属。
schema 3 继续走独立的 `amd64-phase` 与 support 对象路径，不生搬 schema 2 的缓存轮换。
两种布局均禁止凭旧格式摘要跨格式命中，不回填旧清单。

输入计算位于 [kernel/inputs.py](../scripts/native_build/kernel/inputs.py)。
`PHASE_VERSION`、`COMPOSE_VERSION`、`SUPPORT_VERSION` 和
[沙箱行为版本](../scripts/native_build/runner/sandbox.py)覆盖无法直接表达为参数或文件的行为。
变更生效命令时同步修改共享生成函数，未被记录覆盖的行为变化才递增对应版本。
两种布局均排除仅供介质使用的分区大小和 GRUB 菜单参数。保留决定 GRUB 选包的配置。

## M15.3 对齐预检、构建和发布

1. [发布协调器](../scripts/native-release.py)的 `plan_kernel()` 与预检共用输入计算、
   比较和代次选择逻辑。配置中的序号是下限，核对当前发布、历史批次、本地签名候选及
   隔离开发组的占号。保留相同输入下尚未发布的候选，避免重试时重复升代。
2. 构建端按同一有效配置和工具记录复核计划。只有序号、输入和本地资产验证全部满足，
   才能直接复用。仅 support 变化时，复制已验证的七包、索引、bzImage 和配置原件，
   单独更新固件及 GRUB。没有可信原件时不得在已发布身份下重签替代品。
3. 激活前复核编译、打包、support 输入和工具身份。新字段在计算 `asset_id()` 前写全，
   已提交的清单不得补字段。保持候选校验、`.pending`、统一仓同步、原子替换和恢复顺序。
4. 制镜、冻结、清理和回滚仍可验证历史 schema 2/3 资产，不要求旧清单具备新字段。
   继续拒绝未完成事务和缺正式输入记录的开发组进入发布。正式发布沿用
   [现有预检和同代冲突检查](lan-apk-feeds.md)。

[预检和规划](../scripts/native_build/release/kernel.py)使用同一个 `evaluate()`。
计划文件只存在于协调器的临时目录，由 `NATIVE_KERNEL_PLAN` 传给构建端。
[占号检查](../scripts/native_build/kernel/history.py)会检查发布历史、同一工作区中的另一种布局、
未提交候选和 M12 开发组。相互隔离的工作区不共享本地占号，构建时应分别指定序号下限。
[构建端](../scripts/native_build/kernel/cli.py)核对规划时的原件摘要，提交候选前重新核对工具和输入。

## M15.4 合入与交接

- [x] 在正常内核更新时一起切换旧脚本、输入算法和调用方。仅做诊断时不触碰被哈希的入口。
  若 M14 尚未切换，保留旧 GCC 驱动依赖的 bootstrap 导出。
- [x] 移除 `native-root.py` 中已无调用方的内核兼容导出及对应过渡测试。
  更新 `REUSE_MAKEFILES`，加入实际参与用户态编译的 runner 模块，排除纯内核、制镜和发布代码。
- [x] 按[验收记录](native-build-m15-validation.md)检查两种布局、三份 profile、升代与重试、
  七包原件复用和镜像集成。写明实际使用的提交、工具闭包、配置及验证范围。
