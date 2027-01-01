# x86/64 原生构建与发布

主仓库在 `main` 分支开发、构建和发布。源码推送先由 Jenkins 检查 `ci/main`，通过后快进受保护的 `main`。
各 [Git feed](local-build.md#feed-来源) 在各自的 GitHub 分支开发。

本分支使用顶层 Make、原生工具链和统一签名 APK 仓库。从仓库根目录执行下面的命令。
先按[本地构建指南](local-build.md)核对 feed 检出、配置及输出目录。已有工作区保留
`.config`，用 `NATIVE_CONFIG` 选择其他输入。

日常运行 `build-and-publish` 和失败重试都[复用同一套构建目录](local-build.md#复用同一套构建目录)。
旧验收记录中的隔离路径用于追溯，不能作为每次重建工作区的模板。

## 按任务选择入口

| 任务 | 入口 |
| --- | --- |
| 在已配置的 Gitea 主仓确认合入 | [`git push-and-wait`、退出码与按提交查询 Jenkins 报告](../scripts/tests/README.md#daily-pushes) |
| 准备 feed、选择 router、router-dev、desktop 或 full | [配置与构建](local-build.md#选择配置并构建) · [叠加功能片段](local-build.md#叠加功能片段) |
| 只构建完整镜像 | `python3 scripts/build-and-publish.py build-only -j16 V=s` |
| 只构建包和内核仓所需产物 | [滚动构建](incremental-build-acceleration-validation.md) |
| 开发依赖变化后复用编译结果 | [Ninja、sccache 和重编诊断](native-ninja.md) |
| 按源码路径编译、按 APK 名重建或检查签名依赖 | [构建组件与产物](local-build.md#构建组件与产物) |
| 排查意外重编 | [普通包依赖与复用](native-package-rebuild-plan.md#只读检查) · [M2 工具链输入](native-build-m14-plan.md) · [内核代次](kernel-generation-reuse-plan.md) · [空间回收](local-build.md#内核准备与空间回收) |
| 构建内核、模块、固件和 GRUB | `make native-kernel` · [通用 amd64 内核](native-kernel-m12.md) |
| 制作安装介质并验证同一批产物 | [安装 ISO](installer-iso.md) · [冻结包与 VM 验证](incremental-build-acceleration-validation.md#vm-validation) |
| 核对已有产物的选包结果 | `./scripts/publish-changed-feeds.sh --explain-publish` |
| 提交冻结候选并选定 VM 用例 | [本地 AI 选测](vm-test-selection.md) · [Jenkins 校验、测试与发布](lan-apk-feeds.md#jenkins) |
| 在独立可写目标上预演发布 | `./scripts/publish-changed-feeds.sh --dry-run` |
| 处理同版本冲突及 ABI 变化 | [版本分配与审批](apk-rebuild-release.md) · [ELF 和 ucode 检查](elf-abi-upgrades.md) |
| 正式发布或回滚仓库 | [发布条件](publication-readiness.md) · [主机操作与回滚](lan-apk-feeds.md) |
| 单独检查已安装设备 | [APK 升级预检](apk-upgrade-preflight.md) · [内核与救援](kernel-upgrade.md) · [中断恢复](apk-transaction-recovery.md) |

两个发布脚本默认会请求正式发布。只读选包解释不会执行完整求解，带构建的预演仍可能分配内核代次。
[M16](native-build-m16-plan.md) 的发布、预演、分配重试及仓库回滚在主机本地完成。
正式发布、检查设备、安装升级分别授权。定时维护[保持停用](scheduled-maintenance.md)。

## 开发与验证

- [全仓原生化并行实施方案](native-repo-plan.md)说明 x86/64 全部可用配方的迁移顺序、子 Agent 分工和独立静态验收。
  [迁移前盘点](native-repo-baseline.md)记录基线修订与缺口。[静态验收报告](native-repo-validation.md)列出本地提交、已解决的依赖和剩余限制。
  [迁移清单](native-repo-manifest.tsv)可按源码目录、变体或归类筛选。
  [迁移后本机构建](native-repo-build.md)记录冷启动暴露的依赖问题和实际验证范围。
- [Fedora GCC 16 原生工具链](native-gcc16-plan.md)已通过[全功能镜像本地验收](native-gcc16-validation.md#gcc16-03-system)。见[升级差异与交付限制](native-gcc16-validation.md#gcc16-03-delivery)和[设备上的 GCC 16](native-development.md#gcc-16-与多架构开发)。
- [工具链变化与普通包重编](native-package-rebuild-plan.md)说明如何核对重编原因、复用已验证的包，以及[独立更新用户态 Linux 头文件](native-package-rebuild-plan.md#用户态-linux-头文件)。
- 修改构建系统前先读 [M11 统一构建](native-build-m11-validation.md) 和 [M13 模块划分](native-build-m13.md)。
  [M15 代次判定](native-build-m15-plan.md)和 [M16 发布验收](native-build-m16-validation.md)说明当前检查范围。
- [测试索引](../scripts/tests/README.md)区分主机、来宾和实机检查，并列出仍依赖旧目录的测试。
  功能指南对应的 `*-validation.md` 记录特定批次的结果。复用测试思路前，先核对该批次的构建方式、输入和产物。
- 在已安装的 OpenWrt 上开发程序见[设备原生开发](native-development.md)，在该设备构建发行版见[自托管构建](openwrt-self-host.md)。
- [M17 实施方案](native-build-m17-plan.md)区分现行配置和历史输入。[来源盘点](native-build-m17-baseline.md)列出 M1、M4 的配置与 feed 摘要，以及正式候选清理后还能找回哪些证据。
- [历史归档](archive/README.md)保留早期构建里程碑、分仓发布和迁移证据。日常操作以本页链接的现行指南为准。
