# M17 历史配置整理与构建来源核验

**状态：实施方案，尚未迁移配置或实现命令。** 2026-12-19 已完成[历史输入盘点与正式构建留存审计](native-build-m17-baseline.md)。日常操作仍按[本地构建指南](local-build.md#选择配置并构建)执行。

## 目的与取舍

[M13](native-build-m13.md) 要求梳理历史配置和复现入口、保留已发布版本记录；[M14](native-build-m14-plan.md) 留下历史交叉 seed 入口；[M16](native-build-m16-plan.md) 将复现与发布事务分开。`23374fa9fd` 已归档旧文档，M17 要解决的是读者仍会遇到的三个问题：今天该选哪份配置，当年用了哪些输入，今天的正式构建将来还能找回哪些证据？

**当前最重要的缺口是能查到摘要，却未必能找回原件。** 例如正式候选冻结时有 `effective.config`，发布批次保存的冻结清单也有它的摘要，但发布事务没有把该文件一并归档。删除候选后，仅凭摘要不能还原有效配置。

M17 保持离线、只读核验边界。历史部分以有据可查为限，差异写进数据，不为单个里程碑写分支或开发通用复现框架。本阶段审计后续正式构建需要的证据，**自动采集、长期存放和清理策略留给 M18**。不改 Make、自举、构建指纹、冻结格式、Jenkins 或 M16 的发布、审批和回滚流程。

## M17.1 区分日常配置与历史参考

- [ ] 在 `configs/README.md` 按用途说明日常 profile、叠加片段、内部构建输入、历史蓝本和版本策略。三份 `x86-64-native-{router,router-dev,desktop}.config` 沿用原路径；不限制 `NATIVE_CONFIG` 选择自定义文件。片段叠加仍用[可写副本](local-build.md#叠加功能片段)。
- [ ] 原样移动下表六个文件，核对模式和 Git blob 与[基线](native-build-m17-baseline.md)一致。给外部使用者列出路径迁移，只修 Markdown 链接目标，保留旧命令、阶段路径文字和验收结论。不要建兼容软链：[defconfig](../include/native-prep.mk) 会写回所选文件。

| 原路径 | 计划中的新路径 | 用途 |
| --- | --- | --- |
| `configs/x86-64-systemd-{router,desktop}.config` | `configs/archive/x86-64-systemd-{router,desktop}.config` | 两份功能蓝本，不是当前 profile |
| `configs/native-router/m4.0.config` | `configs/archive/native-router/m4.0.config` | M4.0 初始输入，不是归一化结果 |
| `configs/native-router/m4.{1,2,3}.config` | `configs/archive/native-router/m4.{1,2,3}.config` | 各自叠加到上一阶段的有效配置，不能独立构建 |

- [ ] 仅修正 `configs/{distrobox,gnome-desktop-core,podman,virt-headless}.config` 第 2 行旧 router 提示。不改选包或 Kconfig，不把功能片段和 `configs/kernel/` 一并归档。
- [ ] **保留 `configs/native-seed.config`**。[宿主工具冷建](../scripts/native_build/host/tools.py)仍会复制它；[现行自举](../scripts/native_build/bootstrap/pipeline.py)走 host-GCC 或 `NATIVE_SEED_DIR`。在 [seed CLI 帮助](../scripts/native_build/bootstrap/seed.py) 标清历史交叉 seed 的用途，保留原命令、退出码和兼容导出。新工具不调用旧 `--verify`，它会运行探针；也不调用可能清空输出的重建逻辑。
- [ ] 两本发行号账、迁移表和 ABI 策略原路径、原字节保留。它们仍有消费者，且不等于发布历史。见[现行依赖](native-build-m17-baseline.md#仍在使用的输入)。

**完成条件：** 六份历史文件未变字节，当前入口没有失效路径，历史原文仍能追溯。现行配置、选包、工具链和版本映射不变。

## M17.2 一份清单、一个只读入口

首批登记 `m1-cross`、`m4.0` 至 `m4.4`。其余阶段仍从[原始交接记录](archive/README.md)查阅，不追补缺失的旧工作区。以下为拟议接口，当前尚不能运行：

```sh
python3 scripts/native-history.py --list
python3 scripts/native-history.py --check m4.4
python3 scripts/native-history.py --check m4.0 --effective-config /path/to/m4.0.config
```

### 实现范围

1. **数据。** 在 `docs/archive/native/inputs.json` 以 ID 为键登记出处、完整主仓提交、当时的配置路径与 SHA-256、可选的外部有效配置摘要、已知 feed 提交与 tree、未覆盖项。由[历史输入表](native-build-m17-baseline.md#首批历史输入)转录。只存最终有依据的值，记录其来源；不在运行时解析 Markdown、猜标签或计算跨批次覆盖优先级。能直接引用的镜像清单用固定提交中的 `commit:path`，不要重复维护相同数据。
2. **核对。** `scripts/native-history.py` 做参数和输出，通用比较放在 `scripts/native_build/history.py`，与发布模块分开。`--list` 只列范围。`--check` 从本地主仓和 `feeds/<name>` 读取固定 Git 对象，比较源配置和 feed tree。复用 [historical_source() 的原始对象读法](../scripts/native_build/kernel/target.py)和 [sha256_file()](../scripts/native_build/hashing.py)。外部有效配置只读显式指定的普通文件，不搜索工作区。
3. **限制。** 只接受登记过的对象、相对路径和 feed；禁止 Git 自动拉取，确认缺失的 feed 目录不会向上解析为主仓。不能保证离线就报证据不足。禁写 bytecode，不建索引、不检出、不执行旧代码、签名、编译或重放补丁。已有 [audit-feed-mirrors.py](../scripts/audit-feed-mirrors.py) 服务于补丁重放，允许跳过缺失 checkout，不用它代替历史核验。
4. **输出。** 一份 JSON，包含 ID、总体结论、逐项来源、期望值、实测值或缺失原因、未覆盖项。只报标识和摘要，不输出配置正文、凭据或私有路径。没有数据库、插件、自动补齐或逐里程碑处理器。**添加同类记录只改数据，不改 Python。**

| 退出码 | 结论 | 判定 |
| --- | --- | --- |
| 0 | `verified` | 登记的必要证据全部匹配，仅对列明范围有效。 |
| 1 | `mismatch` | 有明确冲突，例如 SHA-256 或 tree 不符。即使另有缺失也返回 1，并列出缺失项。 |
| 2 | `unknown` | 缺必要对象、外部有效配置或可信依据。指出需要补什么，不用当前文件代替。 |

比如 M4.0 的标签在本地缺失，但交接文档另有完整提交可定位。标签只作历史备注，不新增标签管理逻辑。若有效配置原件已遗失，就保留该项 `unknown` 和其他项的核对结果，不重新运行今天的 `defconfig` 伪造历史输入。

## M17.3 审计正式构建的证据留存

本阶段交付的是[留存矩阵和缺口](native-build-m17-baseline.md#正式构建留下了什么)，不是新采集服务。按正式 `build-only --vm-artifacts`、Jenkins 验证、M16 发布和候选清理后的顺序，逐项回答：

- 主仓、feed、子模块是否记录**实编时**的提交、tree 和未提交变更状态？
- 原始 profile、有效配置、最终 Linux 配置分别保存了原件、摘要还是机器上的路径？
- 工具链和 bootstrap、外部源码与补丁能追溯到哪个批次？增量复用的包能否区分于本次新编的包？
- 产物、签名索引、冻结清单、正式批次和回执如何关联？工作区复用、候选移除后还能核对什么？

**完成条件：** 每个结论有代码出处，分清“可取得原件”“只能比对摘要”“未见自动留存”。没有实测的生产保留期不得推定。涉及新增写入、保留期限、敏感输入处理或发布边界的改动统一列入 M18，不在 M17 顺手实现。

## M17.4 最小验收与交接

- [ ] `scripts/tests/test-native-history.py` 用小型临时 Git 仓覆盖三态、缺失与冲突并存、同名工作树文件不能替代旧对象、缺 feed 不回退主仓、无网络和仓库写入。检查六份归档内容、改过的链接和当前入口。新测试登记在 [COMMIT 的 native 组](../scripts/tests/run-host-tests.py)，不依赖完整历史、旧 staging 或本机密钥。
- [ ] 运行 `python3 -B scripts/tests/test-native-history.py`、`python3 -B scripts/tests/run-host-tests.py --verify-inventory` 和 `git diff --check`。对比本次改动前后的受保护文件，单独验证改过的旧 CLI 帮助。仅在触及实际消费者时追加相关回归，不要求为文档和历史索引跑全量构建、发布或 VM。
- [ ] 参照 [M16 隔离验收](native-build-m16-validation.md)，在只读、断网环境下至少核对一条有完整源码证据的记录和一条缺有效配置的记录。用合成样本验证冲突。记录实测退出码和缺口，不把预期的 `unknown` 计作历史输入已通过。
- [ ] 实施后手写 `docs/native-build-m17-validation.md`，记录实际基线、逐项结果、仓外证据位置和未覆盖范围。镜像路径及 SHA-256 注明本次不适用。只更新直接受影响的导航和使用说明。

若发现现行输入漂移、误报匹配或意外写入，停止交付并查因。回退仅撤本次配置移动、核验入口和文档变更，不改历史对象、工作仓、feed 分支、设备或发布指针。
