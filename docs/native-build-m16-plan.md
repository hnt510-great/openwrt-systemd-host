# M16 原生 APK 发布诊断、发行号分配与事务拆分

**已实现并完成隔离主机验收。** 见[验收记录](native-build-m16-validation.md)、[LAN APK 发布指南](lan-apk-feeds.md)、[同版本重建与分配](apk-rebuild-release.md)和[发布就绪检查](publication-readiness.md)。M16.5 验证了旧暂存件入仓与中断重试两种情形。现有记录无法可靠区分二者，保持构建选包规则不变。

## 背景与边界

[M14/M15 验收](native-build-m14-m15-release.md#发布冲突和保留结果)前两轮因同版本不同摘要被拦下，人工新增 40+3 对保留记录；另有 73 个旧暂存件与工作仓不同，但线上并未采用。目标是发布前区分“真正的冲突”和“只是磁盘上存在”，并把诊断、发行号分配和提交事务分开。先解释，再按证据修复，不预设旧子包都应排除。

默认链路是两个 shell wrapper → `scripts/build-and-publish.py` → `scripts/native-release.py`。M16 不重写 `--legacy`、不改仓库格式、不降低验签/历史身份/人工审批要求，不替换现有 `public/active` 原子提交，不启用自动维护。

[M13](native-build-m13.md) 拆分构建根，[M14](native-build-m14-plan.md) 和 [M15](native-build-m15-plan.md) 解释工具链和内核复用。M16 只处理已有产物的发布决策，不改变编译输入、内核代次规则或设备升级策略。历史配置与复现入口见 [M17 方案](native-build-m17-plan.md)，冻结候选与发布回执的留存范围见[来源盘点](native-build-m17-baseline.md#正式构建留下了什么)。

## 发布与设备升级分开验证

从源码搭建仓库的维护者只需提供自己的签名材料、构建产物和发布配置（`destination`、`base_url`）。首次发布和后续更新都不需要已安装的 OpenWrt、指定局域网、设备凭据或设备状态副本。发布主机直接读取本地候选索引，无需让设备通过 HTTP 访问暂存目录。

| 操作 | 检查范围 | 对外影响 |
| --- | --- | --- |
| `--explain-publish` | 只读解释选包、历史冲突和缺失证据 | 不暂存、不签名、不切换 |
| `--dry-run` | 在本地准备两个签名视图，执行与正式提交前相同的仓库检查 | 清理候选，不激活、不签发正式发布回执 |
| 正式发布（含 rolling、`--artifacts` 和分配重试） | 复核实际候选、发布历史、审批、签名、ABI 和依赖，检查当前批次未变 | 持久化发布回执，原子切换两个视图 |
| `--rollback` | 从本地历史回执、清单、签名和文件摘要核验已发布批次 | 仅切换仓库指针，不更改设备 |
| 设备升级 | 由设备管理员另行授权，在目标上检查 world、已安装包、运行及保留内核、事务日志和升级模拟 | 结果只适用于该设备，不参与仓库发布或回滚 |

- **发布全程零设备访问。** 前四项均禁止连接或探测路由器，不调用 SSH、远端脚本或路由器升级模拟。无需额外开关、模拟设备或外部预检回执。历史 `--legacy` 仅用于复现，不作为正式发布的回退路径。
- **源码分发不绑定设备。** 从随源码提供的 `configs/lan-apk-feeds.json` 移除设备参数，保留实际发布地址和目录，其他站点可用 `--config FILE` 覆盖。即使旧配置仍含 `upgrade_preflight.ssh_target`、`upgrade_preflight.fetch_origin`，发布器也要忽略这些字段。计算发布策略摘要时排除设备字段。

仓库校验通过只说明本批次满足发布要求。它无法证明某台设备能从现有状态升级。保留设备端 APK 事务保护、M12 旧内核迁移以及按变更范围开展的独立运行验证。实机检查须单独授权，不能由发布触发。

## 如何判断一个 APK 是否影响发布

| 观察到的现象 | 要核对的证据 | 预期处理 |
| --- | --- | --- |
| 暂存件与工作仓不同 | 签名索引、producer 记录、冻结清单 | 未入选的暂存件不计入发布冲突 |
| 工作仓与同版本线上原件不同 | `retain-published.json` 的精确摘要对、当前 active 原件、允许的 track | 匹配时只替换隔离候选，不改开发仓；记录失效不能作为授权 |
| 只有外层压缩不同 | 两份签名、已发布摘要、完整解码 ADB 流 | 仅按现行发布器允许的范围复用已发布原件 |
| active 未收录但历史发布过 | 两个视图的所有历史清单 | 回滚或退出保留范围不释放已发布身份 |
| 内容不同且未获准保留 | 可信诊断、审批、producer 和配方版本 | 阻止同版本替换；按责任归属分配新发行号或交回 M2、内核流程 |

## 实施顺序

### M16.0 固定行为基线

- 以本文的范围、接口、退出码和验收条件为基线。先给 `scripts/tests/test-native-release.py` 补特征测试，使用临时签名仓和历史批次，固定两个 wrapper 的默认分派、冻结包、rolling、保留、分配预览、失败恢复及回滚行为。
- 复现三个不同情形：旧暂存件未入仓、同配方刷新后旧件进入工作仓、冲突仅存在于非活动历史批次。保存候选摘要、producer、两个视图的最终选择和失败阶段作为对照，不依赖历史私有工作区。
- 记录本轮有意改变的行为。旧版对设备的依赖只在隔离测试中模拟。新版测试遇到任何路由器调用立即失败，不再用返回成功的 mock 作为通过条件。另加发行号分配后仅版本变化、载荷变化、无关依赖变化三个样本，检查原审批的适用范围。

### M16.1 提取共用的候选与历史判断

- 在 `scripts/native_build/release/` 增加 `candidate.py`、`history.py`。从 `scripts/native-release.py` 迁移 `stage_packages`、`freeze`、`verify_bundle`、`check_make_inventory` 和 `published_hashes`、`verify_release_identities`，保留原 CLI 导出和测试替换点。普通 Python 导入，既有脚本依赖通过 `native_build.compat` 适配，不引入反向 CLI 依赖。
- 把“选择哪个文件”从“复制、重签索引、制镜”中提取成只读决策；复用 `release/retention.py` 的 `reviewed_apks`、`published_replacements`。区分原候选与最终选择，不能仅比较 active，必须覆盖两个视图和回滚后仍存在的历史身份。正式路径仍核验实际冻结和暂存字节。
- 将 `Progress` 移到共享模块，两个 wrapper 默认直接分派到 native，只有显式 `--legacy` 才加载旧编排器。消除 `native-release.py` 对 `build-and-publish.py` 的反向加载。
- 本步不变更选包策略。用 M16.0 的样本比对重构前后 APK 集合、摘要、异常和现有 JSON 返回，确认没有引入 M2、内核代次或用户态 receipt 的无关失效。

### M16.2 拆分诊断、发行号规划与写入

- 在 `release/diagnosis.py` 统一报告冲突，复用 `scripts/allocate-rebuild-releases.py:classify/eligible` 和 `scripts/diagnose-apk-rebuild.py:evaluate_decision`，不另设宽松规则。从 `scripts/publish-lan-apk-feeds.py` 抽取可共享的完整 ADB 流复用判断，保留原适用范围、双验签、历史摘要与 frozen 限制。显式审核保留、自动复用和必须人工处理分别报告。不能把时间戳、Build ID 或 ABI 相同当作复用授权。
- 将 native `allocate_releases()` 拆为 `release/allocation.py` 的只读 plan 和显式 apply。复用当前 recipe/ABI 名称解析、producer 版本与 SHA、track、审批和 `taken_releases` 校验；保留中断后已有 reservation、翻译包实际版本和 `configs/native-apk-releases.mk` 原子写入。M2/Track 1 不走 userspace 分配。
- 预览逐项显示阻塞原因，整批只要有不合格项就不写。实际申请在锁内重新核对历史、producer、审批摘要和账本，变化则重新规划或停止；不能直接执行旧 JSON。保留最多三次重新分配、`rebuild-targets`、产物版本核验、重算内核计划、刷新 rolling 图和重新冻结。构建不持有生产发布锁。
- 根据 M16.0 的样本确认重建差异是否超出获批范围。若存在缺口，对额外载荷或无关依赖变化重新诊断，不能仅凭新发行号沿用旧审批。区分允许的版本元数据与同批精确依赖更新，按完整包名比较。

### M16.3 交付 `--explain-publish`（首个可独立使用的交付点）

- 两个 wrapper 及 `scripts/native-release.py` 支持 `--explain-publish [--package APK名]`，默认 JSON；可对已有 `--artifacts DIR` 解释，不为冻结包提供重建分配。与 dry-run、其他 explain、rollback、写入及构建动作互斥。两个 Python 入口均在导入前禁写 bytecode，分支在创建 scratch、checkout 和 make 前返回。
- `release/plan.py` 对**已有产物**分析，不预测未来编译。工作仓使用已有 `.repo-index.flock` 共享锁和 `IMAGE.load_and_verify_unified_repo()`；冻结包走 `verify_bundle()`，不重套本地保留规则。固定 active 与历史清单，结束前检查漂移；缺输入、未完成批次、并发变化均显式报告。仅允许系统临时目录内的诊断解包，禁止生成索引、签名、写工作仓/生产目录、SSH、预检或修改账本。
- 复用增量保留、amd64 退役规则和 `scripts/publish-kernel-upgrade-feed.py:retained_packages` 等实际选择逻辑。报告 `schema_version`、输入摘要、当前发布批次、各视图覆盖范围、动作计数、阻塞项与缺失证据。逐包列出 producer/track、版本、本地/历史/选中 SHA、原因与下一步。包名过滤仅缩小明细，不隐藏全局阻塞。无可靠来源的暂存件不猜测构建时间或来源。
- `local_status=clear/blocked/unknown` 分别返回 0/1/2，`preflight=not_run`。无法只读复现的视图选择标为 unknown，单列尚未执行的仓库 ELF 和安装求解检查，不输出“可以正式发布”。不将报告作为审批或跳过正式检查的依据。

#### 调用与结果解释

```sh
# 两种入口均只读取已有产物
./scripts/build-and-publish.sh --explain-publish
./scripts/publish-changed-feeds.sh --explain-publish --package netifd
./scripts/publish-changed-feeds.sh --explain-publish --artifacts /path/to/frozen-bundle
```

| 退出码 | `local_status` | 操作者下一步 |
| --- | --- | --- |
| 0 | `clear` | 本地已检查范围内无阻塞；正式提交前仍需完整的本地仓库校验 |
| 1 | `blocked` | 检查冲突证据，决定保留原件、修复输入或申请新发行号 |
| 2 | `unknown` | 补齐缺失输入或等并发操作完成后重新分析，不推断可发布 |

`--explain-publish` 的结果只针对读取到的输入。`--dry-run` 走本地协调发布路径，遇到冲突可能在仓库校验前终止，`allocation-preview` 不代表仓库校验成功。正式发布必须重新验证实际候选。

### M16.4 分离正式事务和重试控制，移除发布对实机的依赖

- 将 `coordinate()`、`rollback()` 和链接/回执辅助函数迁入 `release/transaction.py`；`release/coordinator.py` 管理冻结、捕获冲突、显式分配、重建和重试。事务只接受已冻结输入，不调用 make、不写发行号。保留两个底层发布器的本地仓库检查与 native 联合提交，不把 legacy 的双别名切换移进来。
- 解除 `native-release.py:coordinate` 和两个底层发布器对设备策略的依赖。将 `GUARD.policy/require_coordinator/authorize` 中的发布目录保护和本地校验与 SSH 配置分离。没有设备配置时仍拒绝底层脚本直接切换生产视图。保留 `check_alias` 等本地检查。移除发布路径对 `capture`、远端 `preflight` 和 `same_baseline` 的调用，不再要求设备内核已纳管。
- 在 `.upgrade-publish.lock` 内复核冻结包，准备用户态与内核视图，核验签名、全部历史身份、保留包、内核组和 [ELF/ucode ABI](elf-abi-upgrades.md#build-and-publication)。复用 `validate_snapshot_installability`，在空 APK 根以 `--no-network` 使用两个本地签名索引，分别求解两个视图中的每个 APK 身份。任一检查失败均停止。设备已安装的包不能补足仓库缺失的依赖。
- ELF 检查采用每次求解实际选中的用户态包，覆盖请求包与随依赖带入的消费者。最新请求和新入仓身份必须完整通过。对已在活动批次中的低版本请求，按相同请求、消费者身份、文件和缺失项复核原有不兼容，记录仍存在的缺失并阻止新增缺失。
- 提交前重新核对候选文件摘要、适用策略、发行号账本、别名和 `active`。使用现有私有回执目录和 0600 权限，为本地发布回执定义独立版本，绑定批次、冻结清单、两个视图的文件摘要、复用记录、校验策略和工具摘要。回执先持久化，再单次 `atomic_link(public/active)`。提交前失败保留旧批次，提交后异常不得清理已生效批次。
- 发布结果区分仓库检查与设备检查，设备检查标记为 `not_run`，不返回目标地址或虚构的模拟结果。保留 dry-run、无变化、回滚和预览的状态语义。回滚按版本验证本地回执或已有旧回执，保留旧格式原有必填项，只读历史证据，不重新连接设备。拒绝未知格式、缺失回执、批次不符或文件被改动的目标。
- 在临时目的地注入第二个视图准备失败、历史冲突、签名或摘要变化、依赖无法求解、策略及 active 漂移、回执写入失败、切换前后中断。检查 active、回执和暂存目录，不只核对返回码。

### M16.5 有证据才修复旧子包收录（独立变更）

- 跟踪 `include/native-package.mk:401` 的 `NATIVE_PUBLISH_PKGS` → `scripts/native_build/root/repository/publish.py:publish_apks` 的 `changed_specs` → producer、签名索引、冻结包。用同配方 runtime/dev 多输出样本，分别触发 `.provides` 恢复、仅 dev 更新、真正重编、同版本有效内容变更和工作仓缺件。区分“暂存件存在”和“实际替换”。
- 仅在能证明未重产的兄弟包错误覆盖了有效工作仓原件时，按可验证的逐包产出依据修正最早的错误选择点。不能仅凭 mtime、`.built`、同版本或线上有原件跳过；证据不足维持原行为并记录原因。不得破坏 producer 所有权、旧 ABI 提供者、开发哈希、索引原子性和镜像绑定。若无可靠证据，交付复现记录与诊断即可，不扩展为构建系统改造。

## 验证与交付

1. 每步运行相关子集，末轮执行 `python3 scripts/tests/test-<topic>.py`：`native-release`、新增 `native-publish-plan`、`native-root`、`allocate-rebuild-releases`、`diagnose-apk-rebuild`、`lan-apk-publisher`、`build-and-publish`、`apk-upgrade-preflight`、`native-m2`、`native-amd64`，以及 `git diff --check`。
2. 在隔离目录中创建真实签名小仓。分别使用仅含 `destination`、`base_url` 的配置和残留旧设备字段的配置，覆盖默认与 `--config` 入口。
   - 使用已备齐的本地输入，禁用网络，拦截 SSH 和设备采集调用。通过两个 wrapper 验证解释、试运行、向临时目的地正式提交、再次发布、回滚。覆盖 rolling、冻结包及发行号分配重试。
   - 断言零设备调用、无设备信息写入、两种配置选包一致、新旧回执均可核验、底层直发仍被拒绝。改动旧 SSH 地址不得使本地发布回执失效。
   - 逐包比对解释结果与实际选择，覆盖首次发布、历史回滚、明确保留、ADB 重封装、失效审批、缺输入、分配中断重跑、schema 2/3。
   - 只读测试比较执行前后文件树/摘要并禁止 make、SSH、签名、写锁及网络调用。对默认工作仓仅执行只读解释，与 M14/M15 留存证据对照，不把历史数量作为当前断言。
3. 如改变选包行为，用隔离 profile 重建代表性 recipe、rolling 和镜像，核验工作仓、冻结索引、制镜清单与选中 APK 一致；涉及目标运行内容变化时增加相应 VM 验证。纯主机流程说明未跑 VM 的理由。
4. 实现后同步发布配置、仓库操作指南、设备升级指南和开发约定，移除过渡提示。手写 `docs/native-build-m16-validation.md`，记录命令、结果、样本、证据路径及未覆盖范围。验收不访问真实路由器，不向生产目录发布。生产发布与设备检查、部署分别授权。
