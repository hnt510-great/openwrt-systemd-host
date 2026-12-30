# M14 验收记录

[实施计划](native-build-m14-plan.md) · [M13 原始构建记录](native-build-m13.md) · [M15 验收记录](native-build-m15-validation.md)

**2026-12-14 已通过隔离冷启动和两轮增量。** [切换记录](#隔离验收)与[逐包摘要](native-build-m14-results.json)见下。
2026-12-15 已完成[默认工作区切换](native-build-m14-m15-release.md)，下文保留当时的隔离验收记录。
日常重试[沿用默认工作区](local-build.md#复用同一套构建目录)，无需重建历史目录。
以下摘要只用于定位本次工作区，不得用作其他工作区的复用白名单。

## 切换前基线

| 记录 | 值 |
| --- | --- |
| 采集时主仓 / packages feed | `8b906812006e3db9ef5f25788ab0e40b91da7f59` / `c3bcebc79b7567a0e5b6336ee097879e164f6532` |
| M2 清单记录的构建主仓 / packages feed | `9ecc2eb832b861484570c09ae187f18d4baad7c4` / `1972e7dc3ae8062c8f256698869561682277bc17` |
| 清单与代次 | `build_dir/native-m2/m2-manifest.json`，外层 schema 1，`m2-0c733210a5374973` |
| 清单中的输入 | 7 个配方，12 条规则文件记录，32 个 APK |
| `build_inputs.sha256` | `ccbc634faad6dc71e00a9916d94624df266793766c5e1c514237f231ac44b394` |
| 清单中的 `root_tree_sha256` | `cb12ef0906090ab74ba5480bb685b97a8e306c620bc03ab78edcf8ce47a5b380` |
| 采集时 `build_dir/native/tmp/.effective.config` SHA-256 | `32b9e09d56ab43b92bc77430e9c1b131d2a9ffe0f253981ad88f9b1155649259` |
| 普通工作区和 kernel-tools 的 `tmp/.compiler-inputs` 文件 SHA-256 | 两份相同，均为 `e8392a4882054116eb7cf53b96e848421f60d60863b33be1dceb4b7920daa451` |

重算保存的 `packages` 得到清单中的输入摘要，12 条规则文件摘要均与采集时磁盘内容一致。
未重新解析 Make、重算根目录树或验签。表中的当前有效配置不代表生成该批 M2 时的配置。

## 单变量回放

用旧清单固定其余字段，只替换 GCC 的 `scripts/native-host-gcc.py` 文件摘要。
这里使用各提交的完整脚本，M13 重构同时改了导入和调用路径。

| 主仓提交 | 驱动 SHA-256 前缀 | 重算的 M2 摘要前缀 |
| --- | --- | --- |
| `4a15c47703` 拆分前 | `ff949943b525ef9e` | `ccbc634faad6dc71` |
| `b2072df5e0` 拆分后 | `3ea7c487d4ca32b6` | `8fdbbfaa9b20d238` |
| `baf52cc3c7` 恢复驱动 | `ff949943b525ef9e` | `ccbc634faad6dc71` |

在仓库根目录用上述旧清单副本回放。将 `M14_OLD_MANIFEST` 指向历史文件。
下列命令只在内存中替换摘要，不检出历史源码。

```sh
python3 -B - <<'PY'
import hashlib
import json
import os
from pathlib import Path
import subprocess

record = json.loads(Path(os.environ['M14_OLD_MANIFEST']).read_text())['build_inputs']
packages = record['packages']

def digest():
    return hashlib.sha256(json.dumps(packages, sort_keys=True).encode()).hexdigest()

assert 'schema' not in record and digest() == record['sha256']
driver = 'scripts/native-host-gcc.py'
rule, = (r for r in packages['package/feeds/packages/gcc']['rules'] if r[0] == driver)
for rev in ('4a15c47703', 'b2072df5e0', 'baf52cc3c7'):
    source = subprocess.check_output(['git', 'show', f'{rev}:{driver}'])
    rule[1] = hashlib.sha256(source).hexdigest()
    print(rev, rule[1][:16], digest()[:16])
PY
```

## 源码验收用例

在临时配方、模拟工具和清单副本上逐项变更。对每个命中用例同时断言决定和实际调用次数，
避免日志显示复用却仍进入自举。修改一个输入后还原，再测下一项。

| 用例 | 通过条件 |
| --- | --- |
| M14.0 诊断接入旧格式 | 原清单和 Make 输入不变。能解释上表的 GCC 路径变化，输出早于首次 M1 调用 |
| 预检与正式路径 | 相同有效配置得到相同输入判断。缺扫描文件时列明缺项，无自举、导包或签名副作用 |
| 新格式下仅改通用入口导入、日志、帮助、等价调用路径 | 指纹不变。M2 和 root 均有效时不调用 M1、M2 构建 |
| 改 GCC 补丁顺序、CRT 集合、交接命令、行为版本 | 每次均命中正确差异项并触发 M2 重建 |
| 只在 `m2-base` 生效的配方参数变化 | 查询与实际构建阶段一致，能识别变化 |
| 更新普通 UAPI、zstd CLI、无关选包或并行度 | M2 不变。UAPI 仍可独立更新 |
| 独立全流程指定相同 seed，但配方已变 | 拒绝跳过。分阶段无可信来源时不产生可复用输入记录 |
| 旧格式、缺摘要、明细与摘要矛盾、APK 或根损坏 | 拒绝复用并给出具体原因。原签名身份缺失时停止 |
| M2 有效，root 损坏 | 优先复用核心工具恢复。仅在补建工具时允许调用 M1，M2 保持原样 |
| 候选构建中输入漂移、验签或激活失败 | 拒绝激活或回滚，原 M2、root 和仓库仍一致 |
| 下游回执 | 只改自举编排时普通包回执不变。改变实际编译器输入能使相关戳失效 |

回归入口位于 [scripts/tests](../scripts/tests/)，覆盖 `test-native-host-gcc.py`、
`test-native-seed.py`、`test-native-m2.py`、`test-native-m3-pipeline.py`、
`test-native-root.py`、`test-native-run.py`、`test-native-pkg.py` 和
`test-native-release.py`。仅做源码检查时逐项筛选，单列需要 C 夹具、沙箱或真实仓库的用例。

## 隔离验收

使用隔离输出和相同的有效配置，记录主树和各 feed 提交、命令、耗时、M1/M2 调用次数、
generation、签名索引、逐包 SHA-256、根和编译器摘要。按新配方核对实际选包及数量，
本次 32 个 APK 只是对照值。

| 阶段 | 通过条件 | 结果 |
| --- | --- | --- |
| 新格式冷启动 | M1 封存，GCC Stage 2/3 比较、签名仓、ABI 和根审核通过 | 通过 |
| 连续两轮增量 | 第一轮原样，第二轮只改通用编排。均跳过 M1/M2，签名原件、根及编译器输入不变 | 通过 |
| VM / 物理设备 | 按[发布要求](publication-readiness.md)分别记录范围、镜像摘要和结果或跳过原因 | 均未运行 |

本轮只验证工具链与构建根，未制镜、运行 VM、部署设备或发布 APK。当时默认 M2 保持旧格式。

### 复现与结果

主树 `cc59317ded`，packages feed `3ab3891cb`。使用本地桌面配置、现有 native-host 和签名身份。
[记录文件](native-build-m14-results.json)列出各仓提交、有效配置、M1、M2、root、编译器输入、签名索引及全部 M2 APK 的 SHA-256。
从空输出目录开始，连续执行以下命令三次。第三次仅临时修改
`scripts/native-host-gcc.py` 的帮助说明和 `bootstrap/pipeline.py` 的命中日志，运行后已恢复。

```bash
out="$PWD/build_dir/m14"
args=(NATIVE_WORK_DIR="$out/work" NATIVE_ROOT_DIR="$out/root"
      NATIVE_ROOT_MANIFEST="$out/root.json" NATIVE_M2_DIR="$out/m2"
      NATIVE_KERNEL_DIR="$out/kernel" NATIVE_KERNEL_MANIFEST="$out/kernel/kernel-manifest.json"
      NATIVE_REPO_DIR="$out/repo" NATIVE_IMAGES_DIR="$out/images"
      NATIVE_CONFIG="$PWD/.config" NATIVE_JOBS=16)
make -j16 V=s native-bootstrap "${args[@]}"
python3 scripts/native-release.py build-only --explain-m2 "${args[@]}"
```

| 场景 | Make 秒数 | M1 / M2 构建次数 | 结果 |
| --- | ---: | --- | --- |
| 冷启动 | 1364.90 | 1 / 1 | `m2-4513bc425a0f0e4b`，32 个 APK，26 个安装进 M2 根 |
| 原样增量 | 9.73 | 0 / 0 | M2 和 root 均复用 |
| 调整入口说明及日志 | 5.63 | 0 / 0 | M2 和 root 均复用 |

三次构建后的摘要文件逐字节相同。GCC Stage 2/3 比较 2504 个对象，差异与缺失均为零。
独立运行 `python3 scripts/native-m2-audit.py --output-dir build_dir/m14/m2` 的 compare、repo 和 root 检查全部通过。
M2 根和全部 APK 与旧批次一致。预检与 Make 使用相同有效配置，输入摘要为
`d8e93c967d87046a80c2752c3bdb57d03529d6959734c6e66cdcefc1a9fcfa11`。
预检在输入相同时检查 M2 根和 APK 签名，不检查宿主签名身份或普通 root。
缺现有 Kconfig 扫描资料时返回 `unknown` 并列出缺项。

### 失败与修复

首次尝试在核心工具依赖扫描报 `Missing amd64 kernel group`。仅在工具选包图中排除
`CONFIG_NATIVE_AMD64_*`，保留实际构建配置。第二次尝试在 OpenSSL 安装 Perl 时失败。
把临时 Perl 限定给 libcrypt-compat，其他消费者等待正式 Perl。用保留的 M2 和封存 seed
重试 root 恢复通过，随后从空目录进行上表验收。扫描仍有历史 host 依赖警告。

源码测试覆盖前列八个入口和 `test-native-m14.py`，合计 114 项通过。未对所有故障情形做真实构建注入。
隔离验收时使用默认旧清单。2026-12-15 已用历史清单副本重放，三组摘要与表中一致。

### 隔离 M2 的 ABI 和宿主路径复查

对 `m2-4513bc425a0f0e4b` 重新运行签名仓、安装根和批次审核。复查命令如下。

```bash
out="$PWD/build_dir/m14"
python3 -B scripts/native-m2-audit.py --output-dir "$out/m2"
python3 -B scripts/native-batch-audit.py --m2-dir "$out/m2" \
    --repo-dir "$out/repo" --root-manifest "$out/root.json"
```

32 个 M2 APK 的 2,005 条库版本引用全部满足。352 个 ELF 和 17 个非空归档的检查通过，
4,225 条编译器标识均来自 OpenWrt GCC 15.3.0。逐包复算新旧仓库的 SHA-256，结果一致。
未发现指向宿主工作区、M1 或自举挂载点的有效路径，也未发现异常解释器或动态库搜索路径。

另用只读隔离根的加载器执行 `--inhibit-cache --list`，检查根内 328 个动态对象及仅在仓库中
提供的 7 个动态对象。335 项均成功，未挂载宿主库。按符号表核对 8,096 条非弱引用，
GCC 的两个插件分别由 cc1 和 cc1plus 提供 57 和 193 个符号。
libthread_db 的 8 个调试器回调均在 proc_service.h 中声明。未执行插件加载或调试器连接测试。

**后续修复已验证。** 隔离批次的 gcc-15.3.0-r1 中，`plugin/libcc1plugin.la` 和
`plugin/libcp1plugin.la` 都引用了缺失的 `/usr/lib/libstdc++.la`。对应插件的动态依赖
`libstdc++.so.6` 在 M2 内可解析。packages 提交 `92fc73e8a` 修正两处元数据，
`df88ba8f7` 将发行号升至 r2。默认工作区验收已对照两组签名包并复核 Make 依赖。
