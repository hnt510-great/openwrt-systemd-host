# M17 构建来源盘点：历史输入与正式批次留存

2026-12-19，主仓 `6f722e888f2aa508774ea9e14b6a7c8f73bbfcb4`。这是 [M17 方案](native-build-m17-plan.md)的**实施前调查**，不是验收报告。依据仓库源码、归档记录和本地 Git 对象；未读取生产回执或私人配置，未运行构建、补丁重放、VM 或发布，未访问设备。

**结论：现有链路能把正式发布与受测候选关联起来，但没有证明候选清理后仍能取回完整构建输入。** 优先保留已经产生、却只存在于工作区或候选里的少量关键文件。不要把摘要当成备份，也不要用这次冻结时的 HEAD 解释所有复用包的来源。

## 正式构建留下了什么

审计对象是本机[正式候选流程](lan-apk-feeds.md#jenkins)，不把所有 `make` 或 `build-only` 都称为正式构建。

1. [coordinator.run()](../scripts/native_build/release/coordinator.py) 第 28–62 行：普通 `build-only` 在 Make 后即可返回；`--vm-artifacts` 才按正式候选路径生成 Make inventory、冻结仓库并包含介质。内核规划还可能把 `NATIVE_CONFIG` 改为临时生成的配置。
2. [candidate.freeze()](../scripts/native_build/release/candidate.py) 第 119–173 行：持工作区锁核对仓库和内核清单，复制选中的文件，逐文件计算摘要，生成 `manifest.json`。`git_commit`、`effective.config` 和镜像清单属于包含介质的分支。
3. [Jenkins 验证](../scripts/jenkins-release.py) 第 33–65、147–155 行：校验候选关联，按候选提交检出测试代码，发布前再次核对清单摘要。[Jenkinsfile](../Jenkinsfile) 显式归档 `logs/**`，不能据此推定整个候选永久保留。
4. [transaction.coordinate()](../scripts/native_build/release/transaction.py) 第 234–269 行：发布批次根目录保留两个仓库视图、`manifest.json` 和 `kernel-manifest.json`。私有回执将批次与 `frozen_manifest_sha256`、策略、视图文件摘要和复用记录绑定。**清单内列出的所有文件并没有因此都被复制到发布目录。**

下表假定工作区已被下一次构建复用、临时候选按[工作区规则](../AGENTS.md#build-test-and-development-commands)清理，但对应发布批次及其回执仍在。这里只判断源码明确保证的内容，不断言实际服务器还有哪些额外备份。

| 证据 | 已有记录与源码依据 | 清理后还缺什么 |
| --- | --- | --- |
| 主仓源码 | `freeze()` 记录冻结时的 `git_commit`；[提交脚本](../scripts/submit-candidate.sh)检查它已进入目标分支。 | 有提交标识，不证明实编期间工作树干净或前后未漂移。未见随批次记录暂存、未暂存及影响构建的未跟踪输入状态。 |
| feed 与子模块 | [M2 清单](../scripts/native_build/m2/toolchain.py) 第 1727–1764 行记录该工具链批次的 `repo_commit`、`packages_feed_commit`。主仓 gitlink 给出预期子模块修订。 | 不等于本次所有 feed、子模块的实际 commit、tree、工作树状态。当前 `feed-mirrors-snapshot.json` 也不是实编采样。 |
| 原始 profile 与有效配置 | [入口](../scripts/native-release.py)解析 `NATIVE_CONFIG`；[镜像清单](../scripts/native_build/image/media.py)记录 `config_path` 和 `config_sha256`；带介质候选复制 `effective.config`。 | 未见冻结原始输入副本。正式批次的 `manifest.json` 可比对有效配置摘要，但不提供原件。原始输入与最终有效配置不能互相替代。 |
| Linux 配置与内核输入 | [amd64 打包](../scripts/native_build/kernel/packaging.py) 第 58–89 行把 Linux `.config` 放进 `linux-base-<release>` 的 `/usr/lib/linux/<release>/config` 和 headers；发布保留内核清单。[输入模块](../scripts/native_build/kernel/inputs.py) 第 145–189 行区分摘要和本地明细。 | 有匹配且验签通过的 amd64 APK 时可取回 Linux 配置并核对摘要。不能由此还原完整输入明细或 OpenWrt profile；`cache/inputs.json` 不是按发布批次保管的档案。不能把该结论直接套给 schema 2。 |
| 工具链、bootstrap 与宿主工具 | [M2 清单](../scripts/native_build/m2/toolchain.py)有代次、seed 身份、Stage 2/3 比对证据，以及提供时的 `build_inputs`、`bootstrap_uapi_inputs`。[制镜](../scripts/native_build/image/media.py) 第 380–418 行记录宿主工具，条件满足时记录 M2 代次和 UAPI。 | 冻结清单中有 `image-manifest.json` 的摘要，不等于保留其正文；未见按正式批次归档完整 M2 和 bootstrap 证据。复用旧代次时尤其不能用新版工作区清单代替。 |
| 外部源码、补丁和配方 | [M2 配方](../scripts/native_build/m2/recipes.py) 第 149–174 行记录源码校验值、补丁顺序和规则摘要；[内核输入](../scripts/native_build/kernel/inputs.py)也采集相关文件。普通包有 [Make 复用输入](../include/native-package.mk)、producer 归属和冻结 inventory。 | 归属、版本和 APK 摘要不证明每个用户态 APK 使用了哪些源码和补丁。[重建诊断](../scripts/diagnose-apk-rebuild.py)的 `build_provenance` 依赖另行提供的冷建证据，不是正式构建自动覆盖全仓。 |
| 最终产物与已发布身份 | 冻结清单含候选文件摘要；[发布事务](../scripts/native_build/release/transaction.py)绑定实际视图、策略和回执；[历史检查](../scripts/native_build/release/history.py)覆盖非活动批次。 | 可核对候选与实际发布的 APK，不表示镜像、ISO、原始镜像摘要所在的 `image-manifest.json` 和所有输入原件都长期可用。须区分工作仓产物、候选保留件与最终视图。 |

### 下一阶段建议：先能找回，再谈重建

以下是 **M18 待办，不是 M17 的新增写入点**。优先复用现有清单和回执，不建立第二套发行号、签名或发布数据库。

1. **先保住已有证据。** 以冻结 `manifest.json` 的 SHA-256 关联一次正式候选，在候选清理前私有保留有效配置、镜像清单、匹配代次的 M2 清单、内核输入明细和必要的来源记录。用已有 `frozen_manifest_sha256` 从发布回执反查；同一源码提交可对应多个不同候选，不能只按 Git SHA 归档。能从签名内核包提取的配置不用再复制一份。
2. **只补没有采集的事实。** 在配置归一化前识别原始 profile；记录主仓、实际 feed 和子模块的提交、tree、变更状态，构建后复核漂移。脏状态只说明不能单靠 Git 重建，不等于保存了差异。区分本轮新编、复用和保留的 APK，能引用已有来源记录就引用；无法追到原生产批次则标明未知。补齐普通包的源码和有序补丁摘要前先量化覆盖率。
3. **先界定保密和保留策略。** 原始配置、路径和差异可能泄密。仅保存经过审查的必要输入，私有存放并限制访问，不将 `files/`、私钥、凭据、环境变量或全量工作树差异打包进公开仓。不能留原件的项目明示“仅有摘要”。证据保存失败如何处理、保存期限及清理顺序须单独决定；不得向已经冻结的目录追加文件或绕开 M16 的文件集合检查。
4. **用一次脱离工作区的回查验收。** 在隔离环境选同一主仓提交、不同 profile 或 feed 的两个候选。保留测试发布批次和拟议私有证据，不依赖原工作区或冻结目录，从回执分别找回记录并复算摘要。交叉替换配置必须报冲突，移走必要文件必须报缺失；另测复用 M2、旧 APK 和未产生新批次的情形。不要为演练删除真实候选或生产资产。

## 仍在使用的输入

| 容易误判的对象 | 当前消费者和处理意见 |
| --- | --- |
| `configs/native-seed.config` | [host/tools.py](../scripts/native_build/host/tools.py) 第 419–428 行在源码冷建时使用。现行 [get_m1()](../scripts/native_build/bootstrap/pipeline.py) 走 host-GCC；[seed.py](../scripts/native_build/bootstrap/seed.py) 仍共享校验函数。旧 `seed-manifest.json` 不等于 `m2-inputs.json` 和 `scaffold-manifest.json`。保留路径。 |
| `configs/apk-elf-rebuilds.mk`、`configs/native-apk-releases.mk` | [include/package.mk](../include/package.mk) 第 100–120 行区分构建阶段；[M2 审计](../scripts/native_build/m2/audit.py)仍读旧账。`uwsgi 2.0.30-r1` 在旧账映射到 `r5`，原生账映射到 `r3`。不能合账或删除 `# reserved:`。两本映射都不是完整发布史。 |
| `configs/apk-migrations.json`、`configs/elf-abi-policy.json` | [内核兼容包](../include/kernel-compat.mk)、[升级预检](../scripts/apk-upgrade-preflight.py)和[发布策略摘要](../scripts/native_build/release/transaction.py)仍依赖这些规则。保留路径和内容。 |
| 功能片段与 amd64 内核片段 | [systemd 解耦测试](../scripts/tests/test-systemd-router-decoupling.py)仍使用 GNOME、Podman 等片段；[amd64 配置合成](../scripts/native_build/kernel/amd64.py)按顺序读取 `configs/kernel/`。不能因为片段注释指向旧 router 就一并归档。 |

## 首批历史输入

以下可直接用作后续轻量核验器的数据来源。完整 SHA 来自本地 Git 对象；里程碑归属按[交叉 seed 迁移记录](archive/native/native-userspace-m1-host-gcc-bootstrap.md)第 16 行、[M4 配置约定](archive/native/native-userspace-m4-plan.md)第 127 行和[历史验收记录](archive/native/native-userspace-build-validation.md)核对。行号针对本次扫描基线。

| ID | 主仓提交 | 当时的源输入 | 依据与限制 |
| --- | --- | --- | --- |
| `m1-cross` | `c676f188223ea4ac3700ac84ec79eaba10f9cddc` | `configs/native-seed.config` | 旧编排器固定点，非最初的 M1 验收批次，不挪用初版有效配置摘要。 |
| `m4.0` | `cee4bd5e0746ba52cdd672648f1297f416561c2b` | `configs/native-router/m4.0.config` | 第 385、419、429–431 行。收敛前基线；本机未找到 `native-m4.0-dual-baseline` 标签，未验证标签指向。 |
| `m4.1` | `e13cb151e53574cea521ed3cf5fc88078f70ae08` | `configs/native-router/m4.1.config` | 第 455、488 行。叠加到 M4.0 有效配置。 |
| `m4.2` | `1bfd6513fe0eecef029a446c693aa83fbfb48ad5` | `configs/native-router/m4.2.config` | 第 509、543 行。叠加到 M4.1 有效配置。 |
| `m4.3` | `e51bc215cf10f5feeda63433aa571a3c6735dce2` | `configs/native-router/m4.3.config` | 第 564、597–598 行。叠加到 M4.2 有效配置。 |
| `m4.4` | `33c1c34593016360720ee9a21640924344847dd1` | `configs/x86-64-native-router.config` | 第 665–672 行。冻结上一阶段的有效配置，今天同名文件已不同。 |

### 配置 SHA-256

源文件从对应历史提交读取；有效配置一列来自验收记录。M4.0–4.3 当时输出路径不在 Git 中，未查找外部原件。M4.3 的结果另有 M4.4 受版本控制的同摘要文件可作交叉核对，但不能证明早期阶段已经重跑。

| ID | 源文件 | 有效配置 |
| --- | --- | --- |
| `m1-cross` | `efb0e50eea8efb4cf99caf84df1af19786c639834b5e4f82ef0841916ed58542` | 未为此固定点指定 |
| `m4.0` | `8b2d5874eceef9d6aa14089385c6667e136e36078fda8b4e38f196eb0fd4389b` | `b61538359a5c8cbe715ea2b4b09870111000155d73aa2ac93f6259c92deacf7d` |
| `m4.1` | `76883c0393a44b859ccb7916aa4ae182ae4e8b1462504228c136b2782743fc44` | `8b678b044fa7a1598c46a7e1ba3291cdcf30e54e872ae417f8866dda6c140d6e` |
| `m4.2` | `c69cc8ef5edc3860d02fdbc77d4efd8ac747bfe89fb8bb2b9ffd341f9cedd9d9` | `8bb5fe57804c851f59266d1d5ab69a9b16552339a6dc6590e624dc6c97c20c1b` |
| `m4.3` | `ed11675d1de19fab8e5bbc443efe83a8257d0c6db63aa3cfa1674745e2132309` | `26f85455e6d04d3bb7a61df3b065ef0eb82902f44d264a48711accce676878d7` |
| `m4.4` | `26f85455e6d04d3bb7a61df3b065ef0eb82902f44d264a48711accce676878d7` | 与冻结源文件相同 |

另外两份历史蓝本 `configs/x86-64-systemd-router.config` 和 `configs/x86-64-systemd-desktop.config` 的 SHA-256 分别为 `28b1eb683fae5110d4d78540b0270a37b5ba25de64419c909e11d343a28613f6`、`e8ed47e80531524c63d37abdfbfa292cc61b62510682958dfadc6d5cf514be9e`。它们与四份 M4 阶段输入在本次扫描基线和 `33c1c34593` 中的 Git blob 一致，模式均为 `100644`。

### Feed 交接与快照差异

`configs/feed-mirrors-snapshot.json` 在 `m1-cross` 的 blob 是 `d4b1fa0d5c09a262285757f9a4e8c029ae0f6439`；**M4.0–M4.4 五个提交的该文件却都是 `ea1e7ad797ed49d4e17ac2d8e341b10f3f35f8d0`**。仅看它会遗漏 packages 三次变更及 LuCI 变更。下表 commit 按历史快照或明确交接记录选取，tree 从对应 feed 本地提交读取，不声称验收文档为每项都另存了 tree。

| 适用记录 | feed | commit | tree |
| --- | --- | --- | --- |
| `m1-cross` | packages | `900bff6a0397d80c9f95f787fbce32cc63d112e0` | `e2d4f92e3a25b734f4984d88a51fbb81b62a5200` |
| `m4.0` | packages | `ab6cef0377f0809a609238c243838a73ccfdd399` | `70776d4749b079ff330b27c761d5e75b199a9c75` |
| `m4.1` | packages | `5f716348357e0523b43e198d72dc63700f776c53` | `b7f05034f44fa696ba4d25b009d4bca5b68dcf42` |
| `m4.2` | packages | `c3d7c53ee9ddbe7a9b752833aba4a2d131ce27db` | `cb50f68090e9ea116ed4dcde4849c7992f17fee3` |
| `m4.3`、`m4.4` | packages | `c9516c2d4aa0be6a9e7a02ff487afc04c81cbb6a` | `c84899869e382404a173a5522dd7f605b52e4702` |
| `m4.3`、`m4.4` | luci | `d5739d0f843e81c1f5ddf2f8c5814404f636cda4` | `525e0263394653f2e82e46df4ab7a761ca5d7839` |

其余镜像信息按相应提交中的清单查阅，区分“快照记录”和“另有验收交接”。不要把 M5.0 第 713 行的其他 feed 提交倒推为 M4 的输入。子模块同理：主仓的 gitlink 可以核对预期提交，不能证明实编时的嵌套工作树没有本地变更。

### 现在就能做的只读抽查

在主仓根目录使用支持 `--no-lazy-fetch` 的 Git。以下只读取固定对象，不检出、不更新 feed。管道失败时不能采用 `sha256sum` 对空输入给出的结果。

```bash
set -o pipefail
rev=33c1c34593016360720ee9a21640924344847dd1
git --no-lazy-fetch cat-file blob "${rev}:configs/x86-64-native-router.config" | sha256sum
git --no-lazy-fetch rev-parse "${rev}:configs/feed-mirrors-snapshot.json"
git --no-lazy-fetch -C feeds/packages show -s --format='%H %T' c9516c2d4aa0be6a9e7a02ff487afc04c81cbb6a
```

依次对照 M4.4 的源文件 SHA-256、M4 快照 blob、packages 的 commit 和 tree。三者都一致，也只证明这些对象可定位，不证明历史镜像已复现。
