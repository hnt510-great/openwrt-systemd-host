# Fedora GCC 16 原生工具链升级计划

**全功能配置本地验收已通过。** 03 只用当前 `.config` 加选 `gcc-full` 的副本，复用 02 的工具链。
M2 只冻结必要的构建根包。各语言、Multilib 和其他扩展由用户态按需签名出包。
[验收记录](native-gcc16-validation.md)是进度和恢复位置的唯一依据。当前候选存在
[同版不同内容的 APK](native-gcc16-validation.md#gcc16-03-delivery)，不可直接发布。

## 实施顺序

| 分册 | 执行范围 | 完整 GCC 自举 |
| --- | --- | --- |
| [01　源码与基线](native-gcc16/01-bootstrap.md) | 保留 GCC 15 回退资产、已验证源码和 GCC 16 C/C++ 对照 | 已完成，沿用原证据 |
| [02　完整工具链](native-gcc16/02-toolchain.md) | 合并全部语言、卸载目标和 Multilib 输入，统一构建后逐项验收 | 已有通过比较的候选，后续复用，实际次数见验收记录 |
| [03　系统与最终验收](native-gcc16/03-system.md) | 构建全功能镜像和安装 ISO，完成 ABI、VM、升级、恢复和最终核对 | 输入匹配时 0 次 |

一次自举包含 Stage 1、2、3 及比较。两轮增量要求零次 GCC 重编。
独立构建设备后端、晚建库、测试程序、内核和镜像的工作量另计。
[编译器自身的 LTO／PGO 实验](native-gcc16/02-toolchain.md#可选附录)按需另做，默认使用普通自举。

### 继续执行

1. 用户说“下一步”时按进度表取下一篇未通过的分册。一次处理整篇，分册内的表格只用于核对。
   指定只做文档、静态检查或某项验证时，遵守指定范围。旧编号见[对照表](native-gcc16-validation.md#进度表)。
2. 系统复核从 [03 的实际产物](native-gcc16-validation.md#gcc16-03-media)接续。
   核对修订、签名身份、配置和摘要。工具链沿用 [02](native-gcc16-validation.md#gcc16-02-build)，
   01B、原 02A 和含额外包的旧仓只作历史对照。
3. 任何构建前先按下表确定范围。完成后按[逐次记录](native-gcc16-validation.md#逐次记录)登记证据，
   将失败或尚未覆盖的项目列明。输入变化只撤销受影响的验收结论，历史证据保留。
   遵守仓库约定，保护默认配置、已有签名资产和回退批次。VM、实机与发布按各自授权执行。

## 何时重建 GCC

[现行 M14](native-build-m14-plan.md)对 M2 整批判定。GCC 安装规则、分包脚本和选包也可能改变
[有效输入](../scripts/native_build/m2/recipes.py)。通过合并修改、推迟正式构建和复用已验证批次减少自举次数。
不删指纹字段，不改旧清单或代次，不跳过签名和来源验证。

| 变化或任务 | 处理 |
| --- | --- |
| 文档、测试、审计规则 | M2 有效输入不变时，在已有产物上复核受影响项。审计不通过时保留原始失败证据 |
| 用户态工具链子包的归属、依赖、链接、裁剪 | 校验同代次安装树，按需重新分包和签名，核对实际消费者。独立分包规则不进入 M2 指纹 |
| 核心选包或分包规则 | 复核编译输入、比较和来源证据，用留存的 `ipkg-install` 回放。只有能证明已编译文件适用，且通过正式组装、签名和审计时才能在独立目录重建冻结集合 |
| 主 GCC 来源、补丁、语言、配置、引导工具、目标 ABI | 先集中修正并验证所有可预检项，再启动一次完整自举 |
| 日常配方、设备后端、晚建运行库或其消费者 | M2 输入未变时只构建受影响的包及消费者，重新核对统一仓、签名和安装闭包 |
| 新配置、增量或最终验收 | 先与已验收 M2 对照，签名和根校验通过且输入一致才复用。空目录显示首次构建，不能据此决定重编 |

若正式构建后又出现 M2 输入变化，先列出实际差异和可合并的修复。
[协调器](../scripts/native_build/bootstrap/pipeline.py)仍要求重建时，记录原因和新增次数，重新验证受影响的整批产物。
缺依赖、签名异常、预检未知或中断时先查原因，不循环重试。

## 升级后的系统

用 Fedora 45 稳定更新仓的 GCC 16.2.1 源码和适用补丁替换 M2 的 GCC 15.3.0。
M2、原生构建根、内核构建和设备开发共用一套 GCC。保持 `/usr/bin/gcc`、`/usr/bin/g++` 和现有 APK 升级路径，
无需切换 PATH 或 alternatives。GCC 15 只留在历史记录和回退资产中。

| 项目 | 目标 |
| --- | --- |
| 平台与 ABI | `x86_64-openwrt-linux-gnu`，CPU 基线 `x86-64`，`-mtune=generic`，保留 glibc 2.44 和 binutils 2.46.1 |
| 安装布局 | 前缀 `/usr`，64 位库放在 `/usr/lib`，GCC 私有目录为 `/usr/lib/gcc/x86_64-openwrt-linux-gnu/16/` |
| 语言 | C、C++、Fortran、Objective-C、Objective-C++、Ada、Go、D、Modula-2、COBOL、Algol 68 |
| 保留能力 | POSIX 线程、LTO 及 zlib/zstd 压缩、插件、OpenMP、C++ 双 ABI、GNU IFUNC、GNU Unique Object、GNU Hash、Build ID |
| 新增或显式启用 | ISL/Graphite、CET、GNU2 TLS、libstdc++ 回溯和系统时区、十进制浮点、libitm、ASan、UBSan、TSan、LSan |
| 程序加固 | 保留默认 PIE、RELRO、BIND_NOW 和现有原生编译参数策略 |
| 同批功能 | 主 GCC 同时启用 NVIDIA 与 AMD 卸载目标及 i686 Multilib。设备后端和 32 位开发组件按需安装 |

完整配置下，`gcc -v` 的关键字段应包含以下信息。实际功能按[系统回归矩阵](native-gcc16/03-system.md#回归矩阵)核对。

```text
OFFLOAD_TARGET_NAMES=nvptx-none:amdgcn-amdhsa
OFFLOAD_TARGET_DEFAULT=1
Target: x86_64-openwrt-linux-gnu
Thread model: posix
Supported LTO compression algorithms: zlib zstd
```

保留 OpenWrt 的编译器标识和 `native-m2` 来源标记。版本为 `16.2.1`，源码日期为 `20261029`。
开启 `--with-gcc-major-version-only` 后，分别核对主版本目录、`-dumpfullversion` 和 APK 完整版本。

## 通用检查

以下命令按分册选用。02 统一执行工具链检查，03 仅在确认复用后执行系统构建。
记录退出码、起止时间、关键诊断和输入摘要。重试覆盖同名日志，保留需要比较的结果。
命令被终止、清单缺失或审计未完成均不能标为通过。

### 主机测试

分别在主仓和实际修改的 feed 执行 `git diff --check`。在 [scripts/tests](../scripts/tests/README.md)
下扩展以下入口，先跑临时夹具，再跑依赖真实仓库或沙箱的用例。逐项记录通过、失败、跳过和前置条件。

| 测试入口 | 必须覆盖的故障 |
| --- | --- |
| `test-native-host-gcc.py`、`test-native-seed.py`、`test-native-m14.py` | 错签或缺失的内层源码、补丁顺序变化、引导挂载漂移、旧配置未迁移、只读预检与实际选择不一致 |
| `test-native-m2.py`、`test-native-run.py` | 保留 15.3.0 历史夹具，增加 16 的目录和包集。缺前端、错版本、对象差异、伪造比较标记、混用优化模式均失败 |
| `test-native-m3-pipeline.py`、`test-native-root.py`、`test-native-repository.py` | 可选包混入 M2 仓或根、安装树与代次不符、重复出包、签名或根验证失败、激活中断，验证原批次仍完整 |
| `test-native-pkg.py`、`test-native-package-inputs.py`、`test-native-m15.py` | 编译器实际载荷变化能触发相关包重建及内核重新判定。等价路径调整不引入无关重编 |
| `test-elf-abi.py`、`test-native-release.py`、`test-allocate-rebuild-releases.py` | 缺版本符号、私有库越界、同名异架构、已发布身份冲突和错误生产者 |

### 隔离预检

**仅用于用户明确要求的隔离验收。** 日常构建和重试走[默认工作区](local-build.md#复用同一套构建目录)，
不要套用本节的路径覆盖。专项验收按配置固定一套输出，已有候选优先沿用原路径。
在仓库根目录的同一 Bash 会话中分段执行，每段先检查结果。
按[本地构建指南](local-build.md)准备 feed 和已有 `native-host` 签名身份。示例复用宿主工具，
仅为新的功能候选创建空的 M2 目录。清除其他批次的输出覆盖值。
以下示例用于 02。03 按[全功能配置的构建顺序](native-gcc16/03-system.md#全功能配置的构建顺序)准备配置副本和 M2 路径。

```bash
set -euo pipefail
unset NATIVE_SEED_DIR
profile=router-dev
out="$PWD/build_dir/checks/gcc16-$profile"
mkdir -p "$out"
if [[ ! -e "$out/profile.config" ]]; then
    cp "configs/x86-64-native-$profile.config" "$out/profile.config"
fi
m2="$out/m2"
args=(NATIVE_CONFIG="$out/profile.config" NATIVE_JOBS=16
      NATIVE_WORK_DIR="$out/work" NATIVE_M2_DIR="$m2"
      NATIVE_ROOT_DIR="$out/root" NATIVE_ROOT_MANIFEST="$out/root.json"
      NATIVE_REPO_DIR="$out/repo" NATIVE_IMAGES_DIR="$out/images"
      NATIVE_KERNEL_DIR="$out/kernel" NATIVE_KERNEL_MANIFEST="$out/kernel/kernel-manifest.json")
make defconfig "${args[@]}"
cp "$out/profile.config" "$out/normalized.config"
make defconfig "${args[@]}"
cmp "$out/normalized.config" "$out/profile.config"
grep -Fx 'CONFIG_GCC_VERSION="16.2.1"' "$out/profile.config"
grep -Fx 'CONFIG_NATIVE_AMD64_KERNEL=y' "$out/profile.config"
python3 scripts/native-release.py build-only --explain-m2 "${args[@]}" | tee "$out/m2-before.json"
./scripts/build-and-publish.sh --explain-kernel "${args[@]}" | tee "$out/kernel-before.json"
```

`defconfig` 会写回候选配置，不要直接传版本库快照。空目录预期 M2 为首次构建。
另用相同配置把 `NATIVE_M2_DIR` 指向保留的对照批次，仅跑 `--explain-m2`，检查 `changes` 中的版本、规则、参数和选包。遇到 `unknown` 要逐项核对
`missing_inputs`。尚未生成的内核工具可在工具准备后复查，已有资产冲突或签名异常先解决。

**续跑已有候选**时，从验收记录恢复 `out`、`m2` 和 `profile`，只重建上面的 `args` 数组。
先核对路径、签名身份、源码修订和配置摘要。预检结果覆盖同名文件，保留原 `profile.config`。
若输入已变，按[重建规则](#何时重建-gcc)处理。

### 自举与审计

后续仅在 02 的[构建前检查](native-gcc16/02-toolchain.md#构建前检查)齐备且确需新候选时执行第一条命令。
构建期间固定主仓和各 feed，避免封存时检出状态漂移。事先安排在临时 M1 清理前留存本批 seed、
安装树、比较目录和回执。新候选的 seed 默认留存在构建期间的临时目录，须在清理前保存。
复核已有候选时，先按[验收记录](native-gcc16-validation.md#gcc16-02-build)指定同批 `seed`。

```bash
python3 scripts/build-and-publish.py build-only -j16 V=s native-bootstrap "${args[@]}" \
    2>&1 | tee "$out/bootstrap.log"
```

复核已有批次从以下审计命令开始，复用审计日志路径。先确认存在完整清单和同批 seed。

```bash
test -s "$m2/m2-manifest.json"
test -s "${seed:?请先指定同批 seed 的路径}/m2-inputs.json"
python3 scripts/native-m2-audit.py --output-dir "$m2" --seed-dir "$seed" \
    --all --userspace-repo "$out/repo" --json-out "$out/audit.json"
python3 scripts/native-batch-audit.py --m2-dir "$m2" --repo-dir "$out/repo" \
    --root-manifest "$out/root.json" | tee "$out/batch.json"
python3 scripts/native-release.py build-only --explain-m2 "${args[@]}" | tee "$out/m2-after.json"
```

- `--all` 包含 compare、repo、root 和不挂载 M1 的探针。开发头文件探针使用签名用户态仓。
  完整 desktop 仓就绪后，把 `--userspace-repo` 指向该仓并加 `--check-extensions` 复核所有独立分包。
  缺失的完整性证据单列，不能用其他批次的 seed 代替。
- `native-batch-audit.py` 覆盖 M2 和 M3 核心包，晚建包另做统一仓检查。

### 两轮增量

02 只做一组工具链增量。先确认 `m2-after.json` 为 `reuse`。同一候选保持相同 `out` 和 `args`。先记录冷启动结果，再连续运行两次，不插入源码、配置或工具变更。

```bash
for round in 1 2; do
    python3 scripts/native-release.py build-only --explain-m2 "${args[@]}" \
        | tee "$out/m2-pre-repeat-$round.json"
    jq -e '.decision == "reuse" and .current != null and .previous == .current' "$out/m2-pre-repeat-$round.json" >/dev/null
    python3 scripts/build-and-publish.py build-only -j16 V=s native-bootstrap "${args[@]}" \
        2>&1 | tee "$out/bootstrap-repeat-$round.log"
    python3 scripts/native-release.py build-only --explain-m2 "${args[@]}" \
        | tee "$out/m2-repeat-$round.json"
    jq -e '.decision == "reuse"' "$out/m2-repeat-$round.json" >/dev/null
    grep -F 'Root: reuse' "$out/bootstrap-repeat-$round.log"
    if grep -Eq 'Preparing M1|M2: rebuild' "$out/bootstrap-repeat-$round.log"; then exit 1; fi
done
```

两轮均要求 `decision=reuse`、`Root: reuse`、M1/M2 构建次数为零。对照 generation、根摘要、
索引和逐个 APK 摘要及两份编译器输入文件。预检本身不验证普通 root。

### 系统构建

仅用于 03。在准备内核工具、完整构建及增量前均先确认 `--explain-m2` 为 `reuse`。完整构建也做两轮增量，
结合 [Make 戳与签名载荷](native-package-rebuild-plan.md)逐项解释仍有变化的配方。

```bash
python3 scripts/native-release.py build-only --explain-m2 "${args[@]}" | tee "$out/m2-system.json"
jq -e '.decision == "reuse" and .current != null and .previous == .current' "$out/m2-system.json" >/dev/null
python3 scripts/build-and-publish.py build-only -j16 V=s kernel-tools "${args[@]}"
./scripts/build-and-publish.sh --explain-kernel "${args[@]}" | tee "$out/kernel-ready.json"
```

按 [M15](native-build-m15-plan.md)检查实际 Kbuild 工具包和编译器文件。Linux 编译或打包输入变化
由协调器分配新代，模块和头文件必须同代重建。仅支持包变化才考虑 `support`。
确认无阻断且再次预检 M2 为 `reuse` 后执行 `python3 scripts/build-and-publish.py build-only -j16 V=s "${args[@]}"`。

核对本轮有效配置、签名索引、镜像摘要和包集，再用同一组参数重复完整构建两次，
在同一工作区保留本组对比所需的三份摘要，重跑覆盖对应日志。按[系统回归矩阵](native-gcc16/03-system.md#回归矩阵)验证本批产物。

### 失败处理

- **候选激活前失败**，保留失败日志和输入差异，核对原 M2、根清单、仓库索引及生产者记录未改变。
  **隔离候选激活后失败**，停止晋级，切回上一组配套源码和输出。用旧批次重新验签并运行留存样例。
  已升级的测试系统从升级前快照整批恢复，避免仅降级 libstdc++ 后遗留依赖新符号的程序。
- **版本冲突**，遵守[已发布身份规则](apk-rebuild-release.md)。普通用户态、M2 和内核分别走对应流程。
  已冻结产物有误时重新构建并冻结。生产仓回滚按[发布指南](lan-apk-feeds.md)独立处理，
  仓库回滚不会自动恢复设备。
