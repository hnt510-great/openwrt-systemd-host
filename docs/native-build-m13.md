# M13 原生构建根脚本模块化

Make 继续调用 [native-root.py](../scripts/native-root.py) 的 22 个子命令。
已迁移的 Python 调用方直接从 [native_build](../scripts/native_build/) 导入实现。
从仓库外运行时，使用原脚本的绝对路径即可，无需安装 Python 包。
本轮沿用现有工作区、签名仓库、APK 身份、构建根和清单格式。

## 从哪里改起

| 需求 | 实现位置 |
| --- | --- |
| 增加命令或调整参数 | `root/cli.py` 注册参数和处理函数，统一处理异常和退出码 |
| 调整自举批次或允许安装的包 | `root/policy.py` 和 `root/bootstrap/` |
| 调整构建根的组装和审核 | `root/assembly.py`、`root/verification.py` |
| 检查工具变更与 UAPI 单包更新 | `root/build_inputs.py` 比较工具来源，`root/assembly.py` 在临时副本中更新头文件并保留工具基线。见[复用条件](native-package-rebuild-plan.md#用户态-linux-头文件) |
| 恢复工作区和生成 ABI、开发包戳 | `root/workspace.py`、`root/metadata.py` |
| 安装依赖和记录工具来源 | `root/overlay.py` 处理统一仓，`root/bootstrap/overlay.py` 处理分阶段自举。生命周期管理仍归 `scripts/native_overlay.py` |
| 发布、撤包或导入其他批次 | `root/repository/` 中的 `publish.py` 和 `imports.py` |
| 检查 APK、计算摘要或操作文件 | `apk.py`、`hashing.py`、`filesystem.py`、`paths.py` |

自举仍依赖初始根和 Wave1。保留 M3 快照和迁移命令。运行时系统的
`/etc/apk/world` 策略独立于构建根的版本约束。

## 修改时的检查点

- 统一仓写入方持有排他锁，先检查生产者归属，再生成候选索引。变更的同版本 APK
  用 `.staged` 文件名，避免 `mkndx -x` 复用旧记录。事务最后替换索引。
  撤走最后一个包时自动索引模式删除索引，关闭自动索引时保留原索引。
- 按文件名加载旧脚本的过渡逻辑集中在 `compat.py`。M15 的调用方直接导入
  `runner/`、`kernel/` 和 `image/`，`native-root.py` 已移除内核兼容导出。
  变更有效命令、挂载或载荷生成规则时，核对两种内核布局的输入和行为版本。
- M14 已完成 GCC 驱动迁移。检查时使用实际的 `tmp/.effective.config`，
  对照 `native_build/m2/recipes.py` 的 `effective_build_inputs()` 和
  `m2-manifest.json` 里的 `build_inputs`，包括配方的 `rules` 文件摘要。
- `include/native-package.mk` 将模块路径按稳定顺序写入 `REUSE_MAKEFILES`。
  LLVM 的旧回执摘要会变化。新增目录层级时核对匹配范围，避免遗漏实际实现。
  用户态回执包含 runner 实现和 `native_flags.py`，排除内核、制镜和发布模块。
- [入口和事务测试](../scripts/tests/test-native-root.py) 覆盖 CLI、
  根和覆盖层切换失败、空仓撤包与回执输入。签名 APK、ABI 保留和自举回滚见
  [M3 流水线测试](../scripts/tests/test-native-m3-pipeline.py)。

## 拆分时的源码验证

基线为 `4a15c47703`。对比 22 个子命令的帮助、参数、必选项和默认值，结果一致。
使用固定的空选包映射和 `tools={"host": {}}` 分别计算内核输入摘要，
router 快照的 schema 2 和本地 `.config` 的 schema 3 均与基线一致。
此检查只覆盖源码与配置输入，未重新生成工具闭包或内核产物。

宿主测试覆盖 root、pkg、seed、run、kernel-layout、prune、amd64、host-gcc、
state-migration、m3-pipeline 和 5 项 M2 检查。102 项通过，1 项因未指定
`M11_TEST_V1` 跳过。未选择需要编译 C 夹具和在构建根中执行 GCC 的两个用例。
以上为实编前的检查。

## 顶层构建复测（2026-12-14）

使用本地 `.config` 和标准工作区运行 `./scripts/build-and-publish.sh -j16 V=s`。
首次运行在 M1 编译 binutils 时中止。七个 M2 配方中只有 GCC 的
`scripts/native-host-gcc.py` 摘要变化。恢复该输入并补上兼容导出后，
M2 摘要恢复为 `ccbc634faad6dc71…`。后续若需重建，日志在准备 M1 前报告原因。

第二次完成制镜，发布阶段拒绝了 133 个同版本、本地内容不同的 APK。对比构建前的
生产者记录和最近三个发布批次，126 个用户空间包与 7 个 M2 包的差异都早于本次构建。
逐对验签后，在本工作区按[已发布包复用流程](lan-apk-feeds.md#retaining-reviewed-development-rebuilds)
保留线上原件。本机的摘要选择文件不随源码分发，其他工作区仍需独立核对。

完整预演与正式构建使用相同的 1,630 条生产者记录和相同的签名索引。
两次运行间检查的 1,550 个构建戳全部一致。M2 的 32 个 APK、编译器输入、
LLVM 和 Rust 构建戳、内核清单、`vmlinux` 和 `bzImage` 均与首次运行前一致。
第 105 代内核在 ESP 与根文件系统中的 SHA-256 均为 `410e74c13cefdad5…`。
对比上一批发布，只有 `base-files` 新增版本。解包核对 121 个文件，
差异限于四个文件中的构建日期和版本信息。构建端兼容修复没有改变目标机行为，
未启动 VM，未在物理机安装或重启。

正式流程用时 327 秒。批次 `native-p1xv_cyi` 通过安装性检查、路由器升级模拟与
发布前基线复核。HTTP 下载的两个签名索引、新的
`base-files-1798.25.74665~b2072df5e0.apk` 和 7 个内核包均与发布记录一致。
用户空间索引从 2,177 条增至 2,178 条，内核索引保持 36 条，字节未变。
EFI 镜像的 1,251 个包与冻结清单一致。压缩镜像、解压后的原始镜像和安装 ISO
分别通过 SHA-256 复核。发布后再次运行 `./scripts/publish-changed-feeds.sh --dry-run`，
候选清单与线上批次逐字节一致，升级模拟和基线复核再次通过。

本轮宿主测试覆盖 native-root、native-release、host-gcc、M2、M3、pkg、run、
seed、prune、state-migration、image、amd64、kernel-layout、kernel-build-inputs
和 apk-upgrade-preflight，共 213 项通过。其中 kernel-layout 用
`M11_TEST_V1=build_dir/kernel-tree` 在临时目录中复测第 98 代旧布局的迁移和损坏检测。

## 后续交接

下表记录最初的隔离验证。两个指纹已于 2026-12-15 在
[默认工作区完成切换](native-build-m14-m15-release.md)。

| 里程碑 | 切换窗口 | 交接条件 |
| --- | --- | --- |
| [M14 工具链与自举](native-build-m14-plan.md) | 隔离冷启动 | GCC feed 与主树已协调切换，见 [M2 验收](native-build-m14-validation.md) |
| [M15 内核与制镜](native-build-m15-plan.md) | 隔离升代 | 已迁移 runner、内核及制镜调用方，见[两种内核布局验收](native-build-m15-validation.md) |

旧清单继续支持历史验证，不改写摘要以跨格式复用。
[M16](native-build-m16-plan.md) 分离 APK 诊断、发行号分配与发布事务。[M17](native-build-m17-plan.md) 梳理历史配置和复现入口，保留已发布版本记录。
