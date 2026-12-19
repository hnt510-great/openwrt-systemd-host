# 构建与发布历史归档

这里保留原始设计、命令和验收证据，便于复查当时的行为。日常工作从[原生文档索引](../README.md)进入。
历史示例可能使用已退役的工具链、配置和仓库布局。相同的脚本名在当前分支可能直接触发正式发布。
复现时使用记录对应的提交、feed、隔离工作区和隔离发布目录，不能针对现行发布目录或设备照抄旧步骤。

核对旧交叉 seed 或 M4 时，先查 [M17 历史输入表](../native-build-m17-baseline.md#首批历史输入)。M4.1 起部分 feed 的验收提交与当时主仓内的快照不同。

## 原生构建演进

| 阶段 | 记录 | 当前参考 |
| --- | --- | --- |
| M1–M2 自举 | [M1](native/native-userspace-m1-plan.md) · [自举修复](native/native-userspace-m1-host-gcc-repair.md) · [M2](native/native-userspace-m2-plan.md) | [M14 工具链输入](../native-build-m14-plan.md) |
| M3–M5 原生包和镜像 | [M3](native/native-userspace-m3-plan.md) · [M4 原始配置](native/native-userspace-m4-plan.md) · [M5](native/native-userspace-m5-plan.md) | [当前六组件](../local-build.md#构建组件与产物) |
| M6–M9 桌面迁移 | [M6](native/native-userspace-m6-plan.md) · [M7](native/native-userspace-m7-plan.md) · [M8](native/native-userspace-m8-plan.md) · [M9](native/native-userspace-m9-plan.md) | [当前配置](../local-build.md#选择配置并构建) |
| M10 及以前的交接 | [路线图](native/native-userspace-build-redo-plan.md) · [验收记录](native/native-userspace-build-validation.md) | [统一构建](../native-build-m11-validation.md) |
| 早期内核构建 | [实施计划](native/native-kernel-build-plan.md) · [独立实验](native/native-kernel-build-validation.md) | [amd64 内核](../native-kernel-m12.md) |
| 交叉构建和增量测量 | [上游快速入门](build/upstream-quickstart.md) · [并行暂存](build/parallel-build-staging-plan.md) · [早期滚动构建](build/rolling-validation.md) | [包构建与冻结产物](../incremental-build-acceleration-validation.md) |

## 发布和设备迁移

主机发布曾经依赖设备预检。包括早期原生构建在内，这些记录中的实机检查只描述当次验收。
现行规则见[主机发布](../lan-apk-feeds.md)、[升级预检](../apk-upgrade-preflight.md)和[内核迁移](../kernel-upgrade.md)。

- **发布与服务**　[旧分仓、服务和回滚](release/per-feed-publication.md) · [原生早期批次](release/native-publications.md) · [历史发布验证](release/publication-readiness.md) · [2026-12-16 增量编译与 VM](native/native-build-incremental-20261216.md)
- **版本和 ABI**　[分仓诊断与旧账本](release/per-feed-rebuilds.md) · [分配验收](release/apk-rebuild-release-validation.md) · [base-files](release/base-files-version-validation.md) · [ELF 迁移](release/elf-migration.md) · [ucode 修复](release/ucode-abi-repair.md)
- **内核与设备**　[内核代次复盘](release/kernel-generation-reuse.md) · [历史内核包](release/kernel-packages-validation.md) · [设备迁移](release/schema-1-migration.md) · [升级验证](release/kernel-upgrade-validation.md) · [中断恢复](release/apk-transaction-recovery-validation.md)
- **定时维护**　[旧运行器](release/scheduled-maintenance.md)和[测试记录](release/scheduled-maintenance-validation.md)仅供追溯。[当前状态](../scheduled-maintenance.md)为停用。
