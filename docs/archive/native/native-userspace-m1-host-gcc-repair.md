# 宿主 GCC 自举修复与验证

> **历史记录，仅供复现。** 文中命令、目录及验收条件只对应当时的检出和产物。
> 当前分支请使用[原生构建](../../local-build.md)和[主机本地发布](../../lan-apk-feeds.md)。

实施在同级工作树 `openwrt_native_build_m1_hostgcc`，分支为 `native-m1-host-gcc`。GCC、Python 和 zstd 配方在该工作树的 `feeds/packages` 独立仓库。主工作树保留设计文档和[首次独立审查](native-userspace-m1-host-gcc-independent-review.md)。

## 日常构建

`make native-bootstrap` 使用宿主 GCC 启动 Stage 1。Stage 1 重建 glibc 启动对象，后续用目标编译器完成 Stage 2/3 和 GCC compare。工具链输入一致且根验证通过时，走已有的增量准备路径。历史 M1 仍可通过对应里程碑的源码复现。

M3 的两批工具按真实包依赖构建。临时 Perl 使用其签名 APK 声明的版本。`ldd` 全局依赖 bash，随 M2 签出，由有 bash 的构建根安装。保留了 GCC 插件开发头文件、LTO 路径映射、Python 静态库汇编调试路径映射，以及清除正式构建根中占位命令和宏的配方改动。

候选批次在激活前检查 APK 签名、目标路径、ELF 架构、解释器、加固和动态依赖。已删除逐包三次采集、沙箱执行追踪、全局链接器追踪、手写动态加载器和激活回执绑定。迁移验收由 `scripts/verify-bootstrap-migration.py` 手动执行。[命令和输入](native-userspace-m1-host-gcc-bootstrap.md#3-一次性迁移验收矩阵)

## 本轮验证

| 对象 | 实际结果 |
| --- | --- |
| 已有较新 M2 | 独立重读 GCC 构建目录和编译日志，Stage 2/3 比对、签名仓检查和零 M1 探针通过。Stage 2/3 共有 2,504 个对象，逐文件内容一致。用安装的 GCC 插件头文件编译共享插件，GCC 加载插件编译出的程序成功运行。 |
| 已有完整批次和本轮重建包 | 用冻结的 M3 构建根重新编译并签出 Python 和 which，从该签名仓另装消费根。`which sh` 返回 `/usr/bin/sh`。旧 Python 静态库能复现构建路径，新包通过同一扫描。M2 的 32 个 APK 有 374 个 ELF 或归档，M3 的 174 个 APK 有 438 个，静态检查问题数均为零。 |
| 独立旧 ABI 快照 | 对照旧签名包检查 34 项 M2 和 49 项 M3 公共库记录，未发现 SONAME 或导出缺失。旧 GCC 默认、0、1 三种 C++ ABI 消费程序在候选 M2 中运行成功。旧 Perl、Python、CMake/Ninja 和新 M3 下游构建探针通过，libthread_db 和 flex 回调探针实际编译并执行。 |
| 仓库测试 | 7 个相关测试套件共 99 项通过，包含包配方实际输出的 ldd 依赖、签名包 ABI 回归、M3 依赖处理及持锁沙箱内运行 GCC。实施仓和 packages feed 的 `git diff --check` 通过。 |

已清除本轮和前几轮调试产生的追踪记录、失败候选和包工作目录。`build_dir/hostgcc-repair` 从约 95 GiB 降到 9.3 GiB，保留最近已核验的 M1、签名 M2、对应配置和宿主签名工具。

本轮顶层 `native-bootstrap` 做了 Make 干运行，实际包重建使用包级 Make 入口。较新 M2 与用于重建 Python、which 的完整批次分属两次构建。清理后从空目录开始的同一批 M1→M2→M3 全程构建，以及对该批次执行完整手动迁移命令，仍未经验证。
