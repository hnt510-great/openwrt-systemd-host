# M16 原生 APK 发布验收

2026-12-16 在 x86_64 主机完成[计划](native-build-m16-plan.md)的隔离验收。
两个 wrapper 的默认发布、试运行、分配重试和回滚均只读取主机上的仓库证据。
所有写入、签名和切换测试均使用临时目录和临时密钥。默认工作仓只运行了只读解释。
未向生产目录发布，未连接路由器，未执行设备检查或部署。

## 默认工作仓的只读结果

使用独立网络命名空间。下方是当时的跟踪命令，临时目录只放报告。
日常检查[沿用原工作区](local-build.md#复用同一套构建目录)，AI 报告写入 `logs/ai-native-current/`。

```sh
out=$(mktemp -d)
unshare --user --map-current-user --net \
  strace -f -qq -s 120 -e trace=execve,flock,connect,sendto -o "$out/default.trace" \
  ./scripts/build-and-publish.sh --explain-publish > "$out/readonly.json"
```

两个 wrapper 都得到 `local_status=clear`、`preflight=not_run`，退出码 0。
本次批次为 `releases/native-251ppegq`，内核为 `7.3.9-106-amd64`。
再用 `./scripts/publish-changed-feeds.sh --explain-publish --package netifd`
得到 4 行明细。把完整报告的 `packages` 按包名过滤后，两份 JSON 逐字段一致。
跟踪中只有一次 `LOCK_SH|LOCK_NB`，未调用 make、SSH、mkndx 或签名操作，
也没有 connect 或 sendto。另一次在修改发布配置期间进行的读取报告了漂移，
返回 `unknown` 和退出码 2。配置稳定后重新读取通过。

按视图取报告中选中摘要非空的文件，以文件名为键，逐一比对
`public/active/current/manifest.json` 的 `apk_files` 和
`public/active/kernel-upgrades/manifest.json` 的 `packages[*].sha256`。
两边的文件集合与全部摘要相同。

| 视图 | 与 active 相同 | 增量沿用 | 审核保留 | 最终文件数 |
| --- | ---: | ---: | ---: | ---: |
| current | 1,528 | 791 | 96 | 2,415 |
| kernel-upgrades | 15 | 25 | 0 | 40 |

- current 的 `selection_sha256` 为 `91575c7560309487705ec4b858c0fa27e6a3ab43b9f0591c81329871cdd88dbc`。
- kernel-upgrades 的 `selection_sha256` 为 `b9227c6137152e56223cc99d3fb3b0d3aa05e10da8db6c987953517106724c5d`。

两个视图共享部分支持包。按文件名去重后，本次有 producer 的输入为 1,631 个。
[M14/M15 当时的记录](native-build-m14-m15-release.md#发布冲突和保留结果)是
1,630 个输入、51 对有效保留，其中 40+3 对为当轮新增。另有 73 个暂存件未入仓。
这些历史数量没有写入断言。解释器从统一签名索引取包，不扫描暂存目录推测来源。

只读结果不涵盖独立内核资产树、重建索引比对、仓库级 ELF/ucode ABI、
两个视图的签名组装、空根依赖求解和提交前复核。正式检查仍需使用
[本地发布流程](lan-apk-feeds.md#native-publication)。验证时的 `base_url` 与该批次的用户态清单一致。
公开示例使用 `http://apk.example.invalid:8088`，部署时需替换为实际地址。

## 改动前后对照

将 `708026790247` 的 `scripts/` 导出到临时目录，给两版发布器使用同一批临时签名输入、
独立的空发布目录和相同的增量操作。仅旧版使用模拟的设备基线和预检回执。
新版遇到设备调用即失败。逐项比较冻结 APK、索引摘要、demo 的 producer、
两个视图的实际文件和摘要、状态与冲突异常。下表列出这次采样的 SHA-256 前 12 位。
每次测试生成新密钥，断言比较同轮完整摘要。

| 样本 | 冻结索引 | 冻结 demo | 两版结果 | 生效的用户态 / 内核文件数 |
| --- | --- | --- | --- | --- |
| 已有旧暂存件，试运行 | `668a776ea9ef` | `e9c21ccc02d0` | dry-run | 0 / 0 |
| 首次发布，随后再次运行 | `668a776ea9ef` | `e9c21ccc02d0` | published、unchanged | 1 / 3 |
| 新增 other，随后回滚 | `882cb5d8f8b4` | `e9c21ccc02d0` | published、rolled-back | 2 / 3 → 1 / 3 |
| 回滚后更换同版本 other | `b821ba8b463b` | `e9c21ccc02d0` | SameVersionRebuildError | 1 / 3 |
| 同配方刷新带入旧 demo | `986a1cb9e6f3` | `5a54a20645b0` | SameVersionRebuildError | 1 / 3 |
| 精确审核保留 demo，加入 demo-dev | `bfb79155a917` | `e9c21ccc02d0` | published | 2 / 3 |

demo 的 producer 为 `package/demo`，track 为 `userspace`，版本为 `1-r1`。
other 的历史原件为 `51708602798d`，冲突件为 `aa2a1eef1de5`。
旧版在用户态视图准备阶段发现 demo 冲突，在内核视图准备后发现非活动历史的 other 冲突。
新版在冻结包复核和历史选包阶段就能报告两者。失败时 active 仍选择原始 demo。
审核保留只替换隔离仓里的文件和 producer 摘要，开发仓保留 `5a54a20645b0`。

## 临时签名仓覆盖范围

[签名样本](../scripts/tests/native_release_fixture.py)使用 native-host 的 apk、
临时 OpenSSL 密钥和独立的工作仓、配置、账本及发布目录。
[发布基线测试](../scripts/tests/test-native-release.py)和
[解释与事务测试](../scripts/tests/test-native-publish-plan.py)可重复运行。

- **只读接口**。检查两个 wrapper 和 Python 入口的退出码、互斥参数、按精确包名过滤、
  全局阻塞、共享锁争用、缺失文件、未完成批次及 active、签名索引与历史清单漂移。比较文件树、修改时间和摘要，
  检查脚本没有生成 bytecode，禁止创建索引、签名和写锁。子进程拦截网络、SSH 和设备函数。
- **选择与历史**。使用默认配置加目录和地址覆盖，以及带或不带旧设备字段的
  `--config`。逐包核对解释和实际签名视图。覆盖显式保留、完整 ADB 流相同的重封装、
  冻结包禁止自动替换、回滚后的冲突、两个视图共用同一份审批摘要、APK 版本排序和保留上限。
  schema 2 和 3 使用临时签名内核组。构造样本时替代独立资产树检查，实际验证冻结包、
  内核组、amd64 退役包、兼容加载器、ELF 和依赖。
- **发行号**。验证翻译包实际版本、M2 和内核归属、混合批次拒绝、已预留版本、
  真实二进制差异、过期审批、审批文件变化、producer 与账本漂移。
  重建后只允许版本元数据、对应 ELF 清单版本以及同批完整包名的精确依赖更新。
  额外载荷、相似包名、无关依赖和错误预留均停止。第四次冲突不再写入。
- **重试**。使用预先签好的小包代替编译，替代内核计划生成器。
  真实执行冻结、分配、验签、求解和临时指针切换，确认 make 期间可取得生产发布锁。
  每轮刷新 rolling 清单。用测试文件模拟磁盘镜像与 ISO，验证完整构建重试后两者绑定新索引。
  另一批次在重建期间先发布 `1-r2` 时，本次重新分配 `1-r3`，保留两份各自的签名原件。
  第二次预留后中断，只有前一次重建的签名摘要仍符合预留记录时才能恢复。
- **事务**。对空 APK 根使用两个签名索引和 `--no-network`。缺依赖、签名或摘要变化、
  缺少 ELF 清单、ucode 解释器缺失、第二视图失败、策略或 active 漂移均阻止提交。
  无变化路径也重跑 ABI 与求解。改写保留文件不会修改当前批次。只改旧 SSH 字段不影响结果。
- **提交与回滚**。注入回执写入、目录同步和切换前后中断，检查 active、暂存目录、
  历史目录与 0600 私有回执。切换前失败清理候选，切换后异常保留已生效批次。
  校验 schema 1 和 2，拒绝未知版本、缺失回执、批次不符、缺失旧基线、替换链接与校验期间的文件变化。
  直接调用底层发布器不能切换生产别名。

## M16.5 同配方多输出

`SiblingPublicationTests` 从 [native-package.mk](../include/native-package.mk) 和
[package-pack.mk](../include/package-pack.mk) 读取实际的发布规则和依赖展开。
仅把打包动作替换为复制预签名文件。make 调用真实的
[publish_apks](../scripts/native_build/root/repository/publish.py)，随后逐包对照
`.repo-producers.json`、签名索引、冻结清单和发布结果。

| 触发方式 | 本次执行的打包目标 | 结果 |
| --- | --- | --- |
| 仅暂存目录有另一份 runtime | 无 | 工作仓和冻结包保持原件 |
| 恢复 dev 的 `.provides` 或只重打 dev | dev | 发布规则同时提交 runtime，摘要不同就进入 changed_specs |
| 两个输出均重打 | runtime、dev | 新内容进入工作仓，同版本变化在发布前被拦下 |
| 工作仓缺 runtime | 无 | 从已有暂存件恢复 |
| 上一轮打包完成后、入仓前中断，本轮重试 | dev | 必须收录上一轮已完成的 runtime |

仅刷新 dev 和中断后重试时，本轮都只执行 dev 打包。这个信号无法区分旧件和有效重试。
`published.stamp` 记录整份配方，producer 描述已入仓文件，缺少能在中断后核对的逐包产出记录。
按 mtime、`.built`、同版本或本轮未执行打包推断，会丢失有效重试。
因此保留现有 Make 和工作仓选包逻辑。发布侧继续按签名、历史摘要与明确审核决定。

## 测试命令与结果

```sh
for topic in native-release native-publish-plan native-root allocate-rebuild-releases \
    diagnose-apk-rebuild lan-apk-publisher build-and-publish apk-upgrade-preflight \
    native-m2 native-amd64 native-m14 native-m15 native-image apk-rebuild-phase2
do
    unshare --user --map-current-user --net python3 "scripts/tests/test-$topic.py"
done
git diff --check
```

| 测试 | 主工作区结果 | 独立旧布局复测 |
| --- | --- | --- |
| native-release / native-publish-plan | 25 / 42 通过 | — |
| native-root / native-m2 / native-amd64 | 12 / 22 / 13 通过 | — |
| native-m14 / native-m15 / native-image | 8 / 26 / 15 通过 | — |
| apk-upgrade-preflight | 44 通过 | — |
| allocate-rebuild-releases | 26 通过，1 跳过 | 27 通过 |
| diagnose-apk-rebuild | 15 通过，6 跳过 | 19 通过，2 跳过 |
| lan-apk-publisher | 7 通过，另一个测试类跳过 | 31 通过 |
| build-and-publish / apk-rebuild-phase2 | 78 / 10 跳过 | 78 / 10 通过 |

旧版测试依赖 `staging_dir/host`、旧目录的签名材料和 kernel APK。在临时副本中
链接现有 native-host 的 apk 与 fakeroot，生成临时密钥和小型 kernel APK 后复测。
仅在隔离网络命名空间内启用回环接口供 fakeroot 使用。两项历史重放需要特定的
librsvg 与 resources 旧版、重建版 APK 对，本机缺少完整样本，保留跳过。
合并同一套件的复测结果，14 个套件共 372 项通过，2 项跳过。
另用临时运行目录和站点目录执行 `nginx -t`，原生配置语法通过，未启动服务。
`git diff --check` 通过。

本机临时证据在 `/tmp/m16-verification/`。其中 `comparison.json` 保存同输入前后对照，
`readonly.json`、`filtered.json`、`default.trace`、`readonly.log` 保存只读结果与逐包比对，
`host-final.log`、`legacy-final.log` 和各套件的 `*.log` 保存测试结果。
这些文件可随临时目录清理。仓库内保留复现测试和本记录，不提交密钥或生成物。

此次改动限于主机发布流程，未改编译输入、内核代次、构建选包或目标运行内容。
未实际编译包、工具链、内核或镜像，未启动 VM。测试中的临时仓库通过不代表任一设备可升级。

## 2026-12-16 独立审计后的 ABI 复验

按 `bin/validation/m16-review-20261216/README.md` 复测 ABI 和内核依赖反例。
[签名仓测试](../scripts/tests/test-native-publish-plan.py)使用真实动态库、临时密钥和临时发布目录。
可在仓库顶层单独复现本轮用例。

```sh
unshare --user --map-current-user --net python3 -B scripts/tests/test-native-publish-plan.py \
    RepositoryABITests PlanTests.test_amd64_signed_group_and_retired_consumers
```

- 同 SONAME 删除已用强符号、删除所需 GNU 版本、保留标签但删掉对应符号均被拒绝。
  无关库的同名导出不能补足依赖。删除未用导出、弱引用的目标、保留宿主回调或把符号移到可达依赖时通过。
- 普通包名的 ucode 模块、嵌入 libucode 的程序缺锁时被拒绝。
  新版取消依赖后，旧版锁由独立的 APK 求解检查。首次加入低版本也核对清单、依赖和自身的 ABI 锁，
  可使用精确锁定的旧私有库。
- 缺少内核升级能力和 headers 工具依赖时，试运行和临时发布均失败，active 不变。
  原审计的 `test_amd64` 假定错误发布成功再单独求解，因此现在会在第一步得到退出码 1。
  新回归测试断言当场拒绝，补齐依赖后再验证发布成功。
- 对批次 `native-251ppegq` 只读复验，1,624 个最新包、3,580 条 ELF 记录和 17 个
  ucode 包的报告与已有清单一致。原审计脚本另查 11,229 条 GNU 非弱版本需求，未跳过、未见缺失。
  两个视图的 2,415 和 40 条索引记录均能单独求解。检查前后发布状态一致。
  另跑默认 `--explain-publish` 得到 `clear`，逐包选取结果与审计的 `default.json` 相同。

按上节的隔离方法复跑 14 个套件，另跑 `elf-abi` 和 `ucode-abi`。
`native-publish-plan` 共 52 项通过，16 个套件合计 414 项通过，2 项因缺少历史 APK 对跳过。
未发布到生产目录、构建 OpenWrt 产物、启动 VM 或连接设备。
[检查范围](elf-abi-upgrades.md#build-and-publication)限于已解析的库、符号及可验证的版本约束。

## 2026-12-16 按 APK 实际选版复核 ABI

依据 `bin/validation/m16-recheck-20261216/README.md` 复测。原检查丢弃了每次
`apk add --simulate` 选出的依赖版本，另取各包最高版本检查符号，导致精确锁定的
旧库既可能被误拒，也可能由未选中的新库补足。原符号集合还丢掉了类型，检查插件时
只能看到直接提供包的次新版本，无法识别先迁移到间接依赖、随后被删除的导出。

现由两个暂存视图共用一次逐身份求解。每个解按签名索引还原完整包身份，复用
`ELF.Context`、`ELF.validate_record` 和重建分析器，检查请求包和一并选入的用户态
消费者。活动批次的解只作对照。对旧请求逐项比较消费者身份、ELF 路径和缺失项，
不允许扩大。回执中的历史缺失记录仅供诊断，下次检查仍从签名索引和载荷计算。
[检查规则与边界](elf-abi-upgrades.md#build-and-publication)列出了符号类型、GNU
兼容导出、插件回调的处理方式及静态检查范围。

- 在隔离网络中运行上节的签名仓测试。18 项 `RepositoryABITests` 全部通过，包含
  嵌套依赖改变选版、首次加入低版本、保留包受新库影响、同文件新增缺失、
  提供包退出、求解输出不完整、IFUNC、TLS 和非默认 GNU 导出。
- 另用临时副本调整独立审计中 7 个 ABI 实验的预期。试运行与临时提交均拦截
  错误锁版、低版本客户端缺失版本、函数变数据、直接与间接丢失导出。
  正确锁版与兼容导出通过。未执行仓库内的目标程序。
- 只读检查活动批次 `native-251ppegq`，两个索引共 2,436 个不同身份。
  用户态 2,415 个身份含 5,838 条 ELF 记录。最新 1,624 个身份的 3,580 条
  ELF 记录和 17 个 ucode 相关包与原清单一致。已有 34 个旧身份的 54 条记录
  仍缺少所需版本或符号，逐包版本与受影响路径数和审计的 `affected.tsv` 一致。
  检查前后发布状态相同。
- 按审计的隔离方式重跑 `native-release`、`native-publish-plan`、
  `apk-upgrade-preflight` 及 `suites.sh` 中的 6 个补充套件。共 316 项通过，
  2 项因缺少 librsvg 和 resources 的历史 APK 对跳过。
- 在隔离网络中仅复制活动批次及三个别名到临时目的地，执行
  `./scripts/publish-changed-feeds.sh --dry-run --destination "$dest"`。
  96 项审核保留生效，返回 `repository_checks=passed`、
  `retained_abi_incompatibilities=54` 和 `preflight=not_run`。临时目的地的活动指针
  未变，未生成回执，暂存目录为空。此试运行未复制非活动批次，不涵盖全量历史回执。
  生产仓只读，未编译 OpenWrt 产物、启动 VM 或连接设备。
