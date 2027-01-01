# 原生用户态 Ninja 增量构建

[本地构建](local-build.md) · [普通包重建条件](native-package-rebuild-plan.md) · [实编验收](native-ninja-validation.md)

开发包摘要变化仍会让 Make 进入消费方。日常用户态构建会安装并核对新的签名依赖，
清空安装暂存目录，在原路径重新配置，再判断哪些对象可以交给 Ninja 复用。
无变化构建沿用 Make 戳，不扫描对象目录。仅打包规则变化沿用原有的打包入口。

## 使用

| Make 参数 | 默认值 | 作用 |
|---|---|---|
| `NATIVE_NINJA_INCREMENTAL` | `1` | 为适用的配方写入成功记录，开发文件变化时尝试保留对象 |
| `NATIVE_CPP_CACHE` | `1` | 通过签名 sccache 工具缓存 C/C++ 编译结果 |
| `NATIVE_EXPLAIN_REBUILD` | `0` | 重新配置时打印触发输入、复用统计和回退原因 |

```sh
make -j16 V=s NATIVE_EXPLAIN_REBUILD=1 package/feeds/video/qt6base/compile
python3 scripts/build-and-publish.py build-only -j16 V=s NATIVE_NINJA_INCREMENTAL=0 NATIVE_CPP_CACHE=0
```

第二条命令同时关闭两层优化，只在本机构建。已使用编译启动器的配方在关闭缓存时需
重新配置一次，清除旧启动器和 Meson 本机配置文件引用。重新开启时随正常失效建立新记录。
已经存在的对象没有相应的成功记录时，仍由原先的 Make 规则决定何时构建。
下一次实际构建保存记录并填充缓存，之后的开发文件变化才有可复用的对象。
无需删库、清空工作区或调整 `.config`。这些开关独立于传统交叉编译的 `CONFIG_CCACHE`
和 Rust 配方的 `CONFIG_RUST_SCCACHE`。

Qt 的 `rcc` 会把 `SOURCE_DATE_EPOCH` 写入资源表。仅修正构建顺序、需要复现已签名的
资源时，配方可用 `PKG_SOURCE_DATE_EPOCH/版本-r发行号` 记录原始 Git 配方日期。
这里匹配 `PKG_VERSION` 和 `PKG_RELEASE`。两者任一变化时恢复按当前配方取值。
实际日期参与 Ninja 成功记录和编译缓存的校验，Make 的成功戳仍由原来的构建步骤生成。

## 范围与判定

- 仅处理日常用户态子 Make 的公共 CMake/Ninja 和 Meson/Ninja 命令。
  沙箱内的逻辑源码路径固定为 `/work/src`。外部源码、额外只读绑定、非标准构建器、
  自举、内核、专用宿主工具都保留原有路径。常见的 `build` 等自定义 CMake 目录还要
  确认是空目录或由当前构建器管理，避免误清理上游源码。
- 配置、编译和非空的安装步骤都要直接调用同一套公共适配器。保留辅助步骤时，
  把 `$(call Build/Compile/Meson)` 或 `$(call Build/Compile/Default)` 单独写在首个或
  最后一个非空行。指定目标或选项时放在首个非空行，参数只用字母、数字、空白和
  `@ / . : = + - _`，例如 `$(call Build/Compile/Default,app tools/helper)`。
  Make 只检查未展开的步骤。重复调用适配器、用变量或函数传参、在同一行串接命令，
  都会停用两层优化。包装步骤中另有直接的 `cmake`、`meson`、`ninja` 调用，
  或配置命令的构建目录不符合公共适配器约定时，也会停用两层优化。
  只有实际启用启动器的配置命令成功生成 `build.ninja` 后，沙箱才写入
  `.openwrt-sccache`。切换到自定义步骤时，已有标记会触发一次重新配置，
  避免后续沙箱引用过期的工具或本机配置文件。
- 在仓库读锁内核对已安装的 APK 身份和签名索引。按签名 APK 的 SHA-256
  在 `$NATIVE_WORK_DIR/ninja-manifests/` 共享文件清单。首次读取签名包的路径、
  类型、权限、链接目标和文件摘要，按原有规则同 Make 的 `.dev-hash` 交叉核对。
  记录实际选中的传递依赖，含带 ABI 后缀的提供者。
- 仅在上次整个配方成功、准备戳、配置、工具链、根、工具和 ABI 都匹配时考虑复用。
  验证原有源码、生成文件、对象和 Ninja 日志的内容。新增或删除路径、遮蔽、模式变化、
  链接变化、签名工具变化、上次失败或记录损坏都走完整重建。开发包升级带来的文件
  修改按内容判断，即使安装文件时间戳回退也会使使用它的对象失效。
- 旧二进制目录移到本次子 Make 的临时目录，配置时不可见。CMake 重新生成缓存，
  Meson 重新执行 setup。只有接下来的 Ninja 进程能只读访问旧目录。使用
  `ninja -t compdb -x`、`targets all`、`deps` 和 `graph` 核对规则、命令、有效的
  系统头文件依赖和生成顺序。保留旧依赖数据库，执行日志只带入匹配对象的原始记录。
  这样即使配置期间已经创建了输出目录，其资源生成命令仍会执行。分批请求生成
  前置目标，保留原 jobserver。
  每项已生成输入的类型、模式和内容相同时才恢复原时间戳。其余对象交给编译器。
  预处理器只检查文件是否存在时，依赖日志可能没有对应的行。配置和生成两个阶段
  都要检查目录内的路径、类型、权限及软链接目标。如果已复用对象后才发现布局变化，
  在安装之前清理并重新构建，避免早期编译的生成工具留下过期结果。
  GCC 可通过普通 `#include` 隐式加载预编译头，依赖记录甚至可能省略顶层头文件。
  检查新旧 Ninja 目标和两棵构建目录中的 `.gch` 文件及变体目录。存在预编译头时，
  只复用能将 `-include`、`--include` 或 `--include=` 对应到唯一普通依赖、
  且该预编译头已通过命令和输入检查并恢复的对象。绝对路径必须直接匹配。
  相对路径只接受工作目录，或 Meson 在编译器首个参数中指定且未被遮蔽的 `-I` 目录。
  无法排除 `-I` 或 `-include` 是其他选项的参数时，重新编译该对象。
  GCC 会把同时出现在 `-I` 和 `-isystem` 的目录移到系统搜索阶段，因此相对路径
  只接受解析到 `/usr/` 下的绝对 `-isystem` 目录。遇到 `-I-`、`-iquote`、
  `-iwithprefixbefore` 等搜索方式，或依赖中混有 `.gch/` 变体，交给编译器处理。
  仅有顺序依赖（`||`）或间接经 `phony` 目标调度的预编译头也不能单独证明对象可以复用。
  所有库和可执行文件重新链接，包括同名静态库替换。最后执行配方原有 Ninja 目标和安装，
  继续跑 ELF、分包和签名校验。只在成功后提交下一次可用的记录。
- 构建图已选 Rust 时，自动补选 `package/custom/sccache` 工具包。递归排除该工具自身
  和它的全部构建依赖。未选 Rust 的小配置仍可使用 Ninja 层，避免单为编译缓存
  引入 Rust 和 LLVM。sccache 随已验证的离线工具一起安装，CMake 通过 C/C++
  compiler launcher 使用，Meson 通过临时 native file 使用。保持原有编译器和 PATH。
  Make 按适配器的真实路径匹配扫描清单。启用 `PKG_PARALLEL_VARIANTS` 的配方
  只向选中变体的编译子 Make 传递缓存工具变量，其他依赖按各自的条件选择缓存。
- 每个配方和变体单独挂载 `pkg-state/<变体>/cpp-cache`，上限为 1 GiB。缓存键另含
  根、编译器、标志、源码时间基准和工具身份。使用 `SCCACHE_DIRECT=false` 重新预处理。
  各沙箱有独立 PID 空间和 Unix 套接字。Ninja 启动脚本在这个空间中作为 PID 1
  启动前台服务，退出前读取计数并等待服务结束，保证 Make 收到编译器的 CPU 时间。
  收到 `SIGTERM` 时脚本终止子命令、回收缓存服务并返回 143。上层运行器异常退出时，
  bwrap 会一同终止该 PID 空间。取消的构建不生成成功记录。
  损坏的缓存条目需重新编译。构建失败仍由 Make 负责重试。
- 原生工具 `sccache 0.18.0-r3` 对创建预编译头、`-fpch-preprocess` 和显式使用
  Clang 预编译头的命令交回原编译器处理。普通预处理输出可能不含宏定义，
  或者只记录了预编译头路径。同路径替换文件时，单靠 `SCCACHE_DIRECT=false`
  仍可能命中旧代码。缓存键还保留输入文件、输出文件和工作目录，避免预处理后均为空
  的两个源文件混用 ELF 文件符号。工具会把 `SOURCE_DATE_EPOCH` 传给编译器并纳入键，
  使 `__DATE__` 与 `__TIME__` 在缓存内外保持一致。更新工具时需保留修复或通过下面
  的实编验证确认上游已经解决。

## 诊断

```sh
work="$PWD/build_dir/native"
python3 -m json.tool "$work/pkg-state/qt6base/ninja-last.json"
```

[只读检查](native-package-rebuild-plan.md#只读检查) 的 `native-build-inputs` 也会输出
`NINJA_BUILD_DIR` 和 `NINJA_LAST_RESULT`。这些值对应最近一次实际运行，空跑不会覆盖。
变体按状态目录区分，例如 `mesa-virtualization`。工作区刚启用或未使用这些适配器时可无记录。

| 字段 | 含义 |
|---|---|
| `triggers`、`reason`、`changes` | Make 触发项、复用或清理原因和变更路径 |
| `eligible`、`restored`、`reused` | 命令和外部输入匹配、实际恢复及经 Ninja 最终判定仍可用的对象数 |
| `compiled`、`recompiled`、`linked` | Ninja 执行的对象目标、扣除缓存命中后的对象数和链接目标数 |
| `pch_valid`、`pch_reused`、`pch_compiled` | GCC 预编译头的有效记录、复用和重新生成数，和普通对象分开统计 |
| `cache_hits`、`cache_misses`、`cache_hit_rate` | 编译缓存的命中、未命中和两者中的命中比例，无查询时比例为空 |
| `configure_cache_*`、`cache_errors` | 配置探测的独立计数和编译缓存错误 |
| `check_ms`、`configure_ms`、`build_ms`、`install_ms`、`snapshot_ms` | 输入检查、配置、构建、安装和保存记录的毫秒数，`migration_ms` 已计入构建 |

`development-files` 表示走过文件判定，具体节省的编译数看 `reused`。
`unchanged-development-files` 表示开发包触发了重新配置，但内容已回到上次成功时的状态。
`other-input` 可结合 `triggers` 查看准备戳、编译参数或 ABI 输入。
`provider-set`、`path-set`、`link-or-type` 等会放弃旧对象。
`development-pch` 表示开发 APK 替换了预编译头或其中的变体，无法从本地构建图核对生成过程。
`configured-layout`、`new-generated-path` 和 `generated-layout` 表示有配置或生成文件
的可见性可能改变。`no-receipt` 常见于第一次接入或关闭过增量的配方。
`invalid-state`、`modified-tree` 和 `ninja-query` 表示无法验证原有证据。
`failed-build` 后先检查日志中最早的失败命令，再用同一工作区重试。
中途被强制终止的子 Make 可能留下保存旧目录的临时目录。可先运行
`make native-prune NATIVE_DRY_RUN=1` 查看处置计划。清理前会核对归属、锁、挂载和目录 inode。

## 真实沙箱回归

```sh
python3 -B scripts/tests/test-native-ninja.py
python3 -B scripts/tests/test-native-ninja-sandbox.py "$signed_repo" "$xorgproto_2026_1" "$xorgproto_2026_2"
```

第二条命令接收含 sccache 的签名仓目录和前后两版签名开发 APK 的路径。它在临时目录
为两种构建器分别编译一个实际使用变更头文件的程序，同时改变可选特性探测、生成器输入和
静态库，并把输入时间戳置零。检查程序退出值、对象复用、缓存命中与损坏恢复，使用一次性
测试密钥签名并逐字节对照全新编译的 APK。还会让两个版本的宏和内联函数分别经过
预编译头，核对退出值及签名结果，并检查空翻译单元、编译日期、沙箱 CPU 记账和
前台缓存服务运行时的 PID 1 取消行为。
该检查需要已验证的原生根、宿主 APK 工具和 bwrap，
不向工作仓或发布仓写包。
