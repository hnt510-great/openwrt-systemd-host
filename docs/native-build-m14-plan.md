# M14 工具链自举、模块拆分与 M2 复用

**2026-12-15 默认工作区已切换到 M2 输入格式 2。**
[隔离验收](native-build-m14-validation.md)保留旧格式回放与冷启动数据。
[默认工作区验收](native-build-m14-m15-release.md)记录与 M15 一起切换时的实际重建范围。
在其他工作区可先运行 `python3 scripts/native-release.py build-only --explain-m2`。
遇到旧格式时，下一次构建会创建并验证新候选。

## 要解决的问题

[M13](native-build-m13.md) 拆分构建根时，GCC 驱动改用新模块并调整调用路径。
GCC 配方把整个 `native-host-gcc.py` 列在 `NATIVE_INPUT_FILES` 中。
[输入采集](../scripts/native_build/m2/recipes.py)把路径写进 Make 文本，又把文件摘要放入
`packages[配方].rules`。[顶层自举](../scripts/native_build/bootstrap/pipeline.py)发现总摘要不同，
在没有指定 seed 时从 M1 开始构建。即使只改入口注释也会走这条路径。
反过来，入口不动、被调用模块改了 CRT 生成方式，旧指纹可能看不到变化。

M14 的验收标准是普通模块移动、导入和日志修改能复用已验证的 M2，
真正改变工具链的输入仍自动触发重建。日常 Make 先说明原因，随后继续构建，
不增加人工确认开关。保持 M2 整批重建，不引入常驻 M1 缓存或分阶段增量编译。

## M14.0 先交付诊断

- [x] 保持当前 `build_inputs` 的内容、序列化和摘要不变。将输入比较从
  `ensure()` 拆出，比较保存的配方与当前解析结果。按包名、字段、规则路径排序，
  标出新增、删除与变更。补丁保留顺序，Make 多行规则按完整段比较。
- [x] 顶层在调用 `get_m1()` 前报告原因、旧新摘要前缀和下一步。区分首次构建、
  清单缺失或损坏、格式变化、实际输入变化、M2 校验失败。签名身份缺失、宿主工具
  校验失败等现有阻断条件仍直接报错，不用重建掩盖。
- [x] 分别报告 M2 和 root 的决定。M2 可复用时，先从签名仓恢复 root。
  若核心工具不全或冒烟检查失败，仍可能需要 M1 补建核心工具。日志应说明这个原因，
  避免把每次出现 M1 都解释成 M2 指纹变化。
- [x] 在 [native-release.py](../scripts/native-release.py) 增加只读预检
  `python3 scripts/native-release.py build-only --explain-m2`。
  复用路径解析、现有 Kconfig 扫描结果和内核配置投影，在临时目录生成有效配置，
  只查询 Make 的 `native-build-inputs`。使用与正式构建相同的比较函数，
  JSON 报告决定、变化项、验证范围和缺失输入。资料不足时返回无法判断，
  不猜测命中。不得进入 Make 的自举目标、导包、写签名仓或修改工作区。

## M14.1 按职责移动实现

在 [native_build](../scripts/native_build/) 下按下表组织实现。现有脚本保留命令名、
参数、退出码及从仓外按绝对路径运行的能力。依赖方向从编排层指向配方、构建和校验，
底层不再导入 CLI 获取共享函数。

| 模块 | 职责 | 现有入口 |
| --- | --- | --- |
| `host/` | 宿主工具构建、定位、校验和签名身份 | `native-host.py` |
| `bootstrap/` | M1 seed、临时 sysroot、工具闭包、GCC 驱动、Stage 1 交接、候选激活和回滚 | `native-seed.py`、`native-host-gcc.py`、`native-bootstrap.py` |
| `m2/` | 配方、输入、阶段构建、Stage 2/3 比较、签名仓与根组装、验证 | `native-m2.py`、`native-m2-audit.py` |

沿用 `hashing.py`。公共输入比较函数放在 `inputs.py`，由 M14 和 M15 共享。
各自定义输入范围，不自动扫描 Python 导入树，不做 AST 归一化。历史 seed 复现入口
见 [M17 方案](native-build-m17-plan.md)。仍按文件名加载的旧调用方集中在 `compat.py`。

## M14.2 定义哪些输入决定复用

### 按实际阶段查询 Make

切换前 `effective_build_inputs()` 查询时沿用 `build_make_cmd()` 的默认阶段 `m1`，
而 `run_m2_2()` 的后五个配方实际使用 `m2-base`。将阶段、选包和额外 Make 变量
放入同一份配方描述，供查询和构建共同使用。M1 临时工具查询仍使用自己的上下文。

| 阶段 | 配方 | 需要特别核对的输入 |
| --- | --- | --- |
| `m1` | GCC | GMP、MPFR、MPC，三阶段参数，驱动和交接规则 |
| `m1` | glibc | configure 参数、启动对象、nsswitch 和安装规则 |
| `m2-base` | zlib、zstd、pkgconf | 最终 libc 覆盖层、编译参数和库选择。zstd 继续只跟踪自举库规则 |
| `m2-base` | binutils、make | 链接器补丁、目标参数、基础库和工具选包 |

七个配方保留源码版本与校验值、应用顺序明确的补丁、有效 Make 配置、依赖及规则。
普通 Linux UAPI 更新仍走用户态包。冷启动用的 UAPI 单列在 `bootstrap_uapi_inputs`，
候选激活前复核，不加入日常 M2 重建判断。详见[六组件约定](local-build.md#构建组件与产物)。

### 处理会影响产物的 Python 逻辑

1. 优先让执行和指纹计算读取同一份参数。覆盖 Stage 1 驱动的目标与搜索路径、
   编译和链接参数、glibc 配置、CRT 列表、`libc_nonshared.a` 生成命令及覆盖层顺序。
   规范化工作区路径，保留沙箱内有意义的路径及参数顺序。
2. 在 `feeds/packages` 的 `openwrt_native_build` 分支修改 `devel/gcc/Makefile`。
   从 `NATIVE_INPUT_FILES` 移除通用驱动，检查 Make 文本和 `rules` 两处。
   继续哈希 `host-gcc-handoff.patch` 和进入沙箱的 `native-stage1-handoff.py`。
   这类小型关键规则文件即使只改注释也可能失效，保留这个保守边界。
3. 剩余难以参数化的行为使用所属模块的整数版本，例如改变沙箱挂载优先级时
   同步升级对应版本并补回归测试。等价重构不升版本。共享运行器在 M15 移动时
   复用同一份行为定义，不能因换了模块路径再次重建 M2。
4. CLI、日志、帮助、诊断、Git 提交、并行度和临时目录不直接参与复用判断。
   继续保留 M1 的 `source_record()`、工具挂载回执、seed 完整性和构建期间的
   前后复核。跨次复用与一次构建中的输入漂移检查各自独立。

## M14.3 切换清单和复用判断

外层 `m2-manifest.json` 保持 `schema_version=1`。新 `build_inputs` 保存
`schema=2`、`packages`、`bootstrap` 和 `sha256`。对前三项按现有排序 JSON
约定计算摘要。校验时先重算保存记录的摘要。追溯字段不参与该摘要。

- [x] 顶层自举、预检、[迁移探针](../scripts/verify-bootstrap-migration.py)和独立
  `native-m2.py --phase all` 共用输入判断。独立全流程还要核对指定 seed，
  保留显式强制重建语义。仅 seed 相同不能跳过输入比较。
- [x] 全流程保存实际构建前采集的输入并在激活前复核。分阶段实验若缺少可核对的
  阶段来源，组装结果不得标记为可供日常流程复用。禁止给旧产物补写当前摘要。
- [x] 旧清单可做历史验证。切换后遇到旧格式，报告格式变化并自动建候选。
  候选通过签名、根、工具链比较和批次审核后再激活，失败保留原批次。
- [x] 下游保留 `.compiler-inputs` 逐文件清单供内核与审计使用。普通目标架构包用
  `.compiler-inputs.stamp` 判断是否重新配置。它排除 GCC 插件目录内的 libtool
  `.la` 描述文件，保留插件二进制、工具、库和头文件。仅当新旧有效输入逐项一致时
  才沿用原清单的时间戳。核对 [Make 回执](../include/native-package.mk) 中
  `REUSE_MAKEFILES` 的匹配范围，覆盖实际执行模块，排除纯自举、内核和发布代码。

## M14.4 合入与交接

诊断和不改变旧摘要的测试可以先合入。涉及 GCC 配方、被哈希的驱动和新格式的提交
留到同一次计划重建，按主树与 feed 分别记录可恢复的提交。切换后移除
`native-bootstrap.py` 为旧驱动提供的 `SimpleNamespace` 和 `bootstrap.seed/m2/root`
依赖，用正式模块调用测试替换旧兼容导出测试。若 M15 尚未切换，保留旧运行器和
内核跟踪器使用的接口，包括 `write_compiler_inputs()`。

按[M14 验收记录](native-build-m14-validation.md)完成源码、冷启动和两次增量验证。
新候选不得覆盖已发布的同版本 APK。发布和部署按[独立流程](lan-apk-feeds.md)处理。
