# M13 原生构建根脚本模块化

Make 继续调用 [native-root.py](../scripts/native-root.py) 的 22 个子命令。
Python 调用方直接从 [native_build](../scripts/native_build/) 导入实现。
从仓库外运行时，使用原脚本的绝对路径即可，无需安装 Python 包。
本轮沿用现有工作区、签名仓库、APK 身份、构建根和清单格式。

## 从哪里改起

| 需求 | 实现位置 |
| --- | --- |
| 增加命令或调整参数 | `root/cli.py` 注册参数和处理函数，统一处理异常和退出码 |
| 调整自举批次或允许安装的包 | `root/policy.py` 和 `root/bootstrap/` |
| 调整构建根的组装和审核 | `root/assembly.py`、`root/verification.py` |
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
- 旧脚本按文件名加载的过渡逻辑集中在 `compat.py`。内核跟踪器和运行器按需加载，
  避免导入时递归。内核输入包含 `native-run.py`、`native-amd64.py`，部分 schema 2
  输入还包含 `native-kernel-track.py`。这三个文件保留原样。下次协调内核更新时，
  将其调用迁移至对应模块，再移除入口的兼容导出。
- `include/native-package.mk` 将模块路径按稳定顺序写入 `REUSE_MAKEFILES`。
  LLVM 的旧回执摘要会变化。新增目录层级时核对匹配范围，避免遗漏实际实现。
- [入口和事务测试](../scripts/tests/test-native-root.py) 覆盖 CLI、内核兼容导出、
  根和覆盖层切换失败、空仓撤包与回执输入。签名 APK、ABI 保留和自举回滚见
  [M3 流水线测试](../scripts/tests/test-native-m3-pipeline.py)。

## 首轮验证

基线为 `4a15c47703`。对比 22 个子命令的帮助、参数、必选项和默认值，结果一致。
使用固定的空选包映射和 `tools={"host": {}}` 分别计算内核输入摘要，
router 快照的 schema 2 和本地 `.config` 的 schema 3 均与基线一致。
此检查只覆盖源码与配置输入，未重新生成工具闭包或内核产物。

宿主测试覆盖 root、pkg、seed、run、kernel-layout、prune、amd64、host-gcc、
state-migration、m3-pipeline 和 5 项 M2 检查。102 项通过，1 项因未指定
`M11_TEST_V1` 跳过。未选择需要编译 C 夹具和在构建根中执行 GCC 的两个用例。
本轮未实编，未进行 VM、物理机或发布验证。

## 后续顺序

M14 整理 M2、自举和宿主工具，逐步移除适配器。M15 在正常内核更新时迁移内核及制镜调用方。
M16 分离 APK 诊断、分配与发布事务。M17 梳理历史配置和复现入口，保留已发布版本记录。
