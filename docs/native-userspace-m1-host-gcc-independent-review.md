# M1 宿主 GCC 自举独立验收与修复方案

2026-12-11，x86_64 / glibc，Fedora 45 宿主。**整体验收不通过。** 已激活的 M2 有真实的三阶段 GCC，自举后的编译器、LTO 和受测旧二进制可以工作。拒绝放行的主要依据是机器码来源检查存在可复现的漏报，实际候选与独立冷建 M1 的输入身份不同，以及正式 M3 确实装入了会对占位输出返回成功的工具。

审查对象是同级目录 `openwrt_native_build_m1_hostgcc` 的实际工作树，主仓基点 `c465a12af3`、packages feed `fa0339a3ff`。实施脚本包含未提交文件。以下源码行号均指该工作树。审查使用现存 APK、签名索引、构建树、原始日志和只读根，探针及故障注入使用独立临时目录。本轮未从空目录重编整个 M1→M3，未做 VM 或物理设备验证。验收标准见[原计划第 2–4 节](native-userspace-m1-host-gcc-bootstrap.md)。

## 实物与 ABI 复核

| 检查 | M2 | M3 |
| --- | --- | --- |
| 候选与旧基线 | `m2-305d993a4f8a5ff0` 对 `m2-dcd0e539c6581e33` | `root-d72ba8fc0d004581` 对 `root-cc410d1897aca213` |
| 签名与覆盖 | 独立验签索引及 32 个 APK，逐包 SHA-256 与清单相符 | 合并仓索引及 206 个 APK 通过验签。174 个 M3 工具 APK 逐包匹配。另查了 userspace 重签出的 UAPI，其 APK 与 M2 同名包逐字节相同 |
| 实际解包 | 352 个 ELF、22 个归档 | 435 个 ELF、3 个归档 |
| 单包依赖 | 32 个精确版本全部可在空 APK 数据库中离线求解。8 个含动态程序的包共 45 个带解释器的 ELF 通过加载检查 | 175 个 userspace 条目含 UAPI 全部可求解。90 个含动态程序的包共 259 个带解释器的 ELF 通过加载检查 |
| 旧库导出 | 从对应旧签名包补查到 33 个顶层库 SONAME，含未装入旧根的 7 个 | 补查到 49 个，含旧根以外的 `libltdl.so.7`、`libpcre2-16.so.0`、`libpcre2-32.so.0`、`libpython3.so` |
| 运行 | 旧、新 G++ 各构建 default、ABI 0、ABI 1 的跨 DSO 程序，传递长 `std::string` 并跨库抛接异常。6 组在候选 M2 中成功。两个 slim LTO 翻译单元经本批 `gcc-ar` 归档、默认分区链接并运行，日志出现目标 `lto1` 和插件 | 旧 Perl 加载 GDBM_File，旧 Python 加载 ssl、sqlite3、ctypes。将旧 CMake、Ninja 只读挂回标准路径后，用候选 GCC 实际配置、构建并运行了 C 程序 |

四个根的树摘要均重新计算并匹配清单。加载检查按每个包的求解结果取文件，在临时 usr-merge 布局内使用目标加载器，开启立即绑定和未解析符号诊断。304 个程序均未报告缺库或未定义符号。该数字仅覆盖带解释器的 ELF。旧库对比保留了符号默认版本标记、类型、可见性、绑定和导出数据对象大小。上述 82 个 SONAME 未发现旧导出丢失或这些属性改变。插件回调、结构体布局和未执行的应用路径仍需各自的消费者验证。

### GCC 三阶段与宿主残留

- 原始 GCC 日志第 34400–34401 行有实际比较和 `Comparison successful.`。Stage 1 执行记录可见私有宿主加载器和 GCC 前端，后续 bootstrap 的挂载参数已撤掉 stage1-driver，链接跟踪中可见 `prev-gcc/crtbeginS.o` 和上一阶段的 `libstdc++.a` 成员。
- 我从磁盘枚举 `prev-*` 及对应的最后一轮目录，对 **2,504 对共同的 .o 比较全部字节**，差异为 0，共用 inode 为 0。末轮单有的对象包括 fixincludes 7 个，libatomic、libitm、libquadmath 分别 174、44、228 个。没有把这些计入“相同”。在实际目录重跑构建树到安装树的核验，21 项匹配。另有 Stage 3 `xgcc` 链接 `fixincl` 的原始命令。这些支持 GCC 确实完成自举。
- 对全部签名载荷检查了本机 checkout 路径、Fedora 三元组、宿主 GCC 16 目录及临时构建路径。未命中本机 `/home/example/` 和 `x86_64-redhat-linux`；单独提取的 ELF 未见 Fedora/Red Hat 编译器注记。只读 M2 的 G++ 有效头文件路径为目标 GCC、目标 C++ 目录和 `/usr/include`。旧消费者加载的 libstdc++、libgcc_s、libc 均在候选根内。此范围内未观察到对 Fedora 目录的实际运行依赖。
- **M2 有构建路径残留。** 12 个 ELF 安装路径（含驱动别名）内有 `/work/src/configure`，可在 GCC 的配置记录中复查。GCC 插件 SDK 的 `gtype.state`、`tm-preds.h`、`configargs.h` 另有源树绝对路径。普通编译和链接成功；需要原始路径的插件生成工作流仍无验收证据。
- **M3 有归档残留。** `python3-dev-3.14.10-r1.apk` 中 `libpython3.14.a` 的 190 个 ELF 成员有 **118 个**含 `/work/src`，包括 `getbuildinfo.o`、`token.o` 和 `pegen.o`。可见调试或 LTO 调试数据。未据此认定 Python 导入了宿主库。CMake 手册中的示例目录和 libtool 上游 URL 的匹配已剔除。
- M2 有 24 个带解释器的 GCC 安装路径为 ET_EXEC，含别名；旧 GCC 驱动也是 ET_EXEC。M2 的现行包审计检查 RELRO 和 NOW，编译器输出的 PIE 另测。独立 C 探针打印 UAPI 7.3.8，使用显式硬化选项编译，生成的 PIE 含 RELRO、NOW、RELR 和 SSP 引用。两批动态 ELF 的 RELRO/NOW 扫描未发现缺项。不能用样例程序的 PIE 结果替所有工具本体背书。

## 拒绝放行的发现

### 1. 宿主对象可以通过 M2 的打包来源检查【阻断】

我用宿主 `/usr/bin/gcc` 编译一个返回常数的对象，删除 `.comment`，同时保留独立 `.o` 和含该成员的 `.a`。在生成安装清单**之前**放入两者，正常生成 install、pre-strip、post-strip 三份清单，使用一次性密钥签出真实 APK，再调用实际的 `scan_batch`。结果为 `host x86_64-redhat-linux objects 2 problems []`。故障注入限于夹具，这个结果证明审计会漏报；现有证据不足以断言正式 APK 已含该对象。

`native-m2-provenance.py:110` 从安装文件摘要开始建立来源；打包前已污染时，后续各份摘要仍然一致。`:141` 按执行日志汇总程序名，甚至把私有加载器执行当作宿主前端出现的证据；`:183` 按配方汇总成功尝试的 CRT 和归档成员路径。二者均未把具体输出、实际编译器摘要、链接时实际读取的对象和宿主/目标挂载身份逐项关联。zstd、pkgconf 回执的归档成员集合为空；七个配方中四个的链接回执来自历史重试日志。历史日志可以有效，但目前缺少从这些日志到该次签名输出的关联。现有负例在安装清单与待打包文件之间制造差异，所以能发现打包期间的替换。

### 2. 正式候选与冷建复核使用了两份不同的 M1【阻断】

激活 M2 清单的 seed 根摘要为 `fb7a28caaa16ab92…`，候选检查点绑定 `native-host-gcc/m2-inputs.json` 的摘要 `1a7b0931ded69402…`。该清单只列出 Python、zlib、zstd 三份源码，没有 `build_input_identity` 和 `file_inventory_sha256`。独立冷建 M1 的根摘要为 `896ae90720f1dccc…`，清单摘要为 `0896dbf254e5199e…`，列出 31 项来源。两套根都能通过当前 seed 校验，外置补录的逐文件清单没有被实际 M2 输入清单引用。

`native-seed.py:549–560` 允许索引绑定或逐文件清单字段缺失。`native-bootstrap.py:546–558` 的已有产物路径也在检查旧 ABI 基线之前返回，没有验证上次批审计的身份。后续顶层 Make 成功复用和单独重建一次 M1，不能证明最终实现从空输出一次贯通到当前 M3。

### 3. Stage 1 交接以文件存在跳过上游依赖检查【高】

`native-host-gcc.py:686–715` 直接改写已生成的 GCC Makefile。封存后，`stage1-bubble` 只检查 `.openwrt-stage1-sealed` 并打印成功。我在空目录仅复制该 Makefile、创建标记，用 `make -o Makefile stage1-bubble` 排除 Makefile 自身重生成，目录内没有 Stage 1 对象，该目标仍返回 0。这个负例针对阶段目标；后续 Stage 2 真编译仍需要可用的编译器。

实际只读交接层有七个 glibc CRT/归档文件。GCC 的 `crtbegin*`、`crtend*`、`libgcc*` 另记于 JSON、实际从构建树解析。`resume_stage1_handoff()` 核对 glibc 层和四个编译器文件，未重验这份 GCC 运行库清单或整套 Stage 1 产物。初次构建的真实 compare 与恢复路径的完整性应分别验收。

### 4. 正式 M3 确实安装占位命令，部分脚本的运行依赖缺失【高】

在候选根中执行 `makeinfo --version` 得到 `makeinfo (OpenWrt stub) 9.99`。给它真实 Texinfo 输入，生成文件只有 `Dummy output for review.texi`。执行 `help2man -o review.1 /usr/bin/ls` 成功，内容只有 `Dummy man page.`。五个 texi 命令别名指向同一实现。签名包还安装全局 `fake-gtk-doc-check.m4` 和 `fake-intltool.m4`，分别关闭 GTK 文档条件、用精简宏满足 intltool 检测。这些来自历史提交 `7370ea553a` 中的 M3 配方，本次候选继续交付。未发现它们参与生成 GCC 的 compare 结果。来源可查[占位工具配方](../package/devel/missing-macros/Makefile)和[生成占位输出的实现](../tools/missing-macros/src/bin/makeinfo)。

`missing-macros` 的脚本要求 `/usr/bin/env perl`，单独求解只安装 libgcc1、libc、missing-macros。`libtoolize` 要求 `/usr/bin/env sh`，单独求解只增加 m4、libtool。完整 M3 恰好提供这些解释器，因而整根冒烟看不出缺边。M2 另有已安装的 `/usr/bin/ldd` 以 `#!/bin/sh` 开头，独立 M2 根缺 `/bin/sh`，实跑 `ldd /usr/bin/gcc` 在 exec 阶段失败；同一根可用实际加载器检查 GCC。应明确 M2 中承诺可用的脚本工具及其提供者。

### 5. 依赖处理有真实构建，也有人工声明【高】

M3 的 sed 实际需要 `libacl.so.1` 和 `libattr.so.1`，grep 实际需要 `libpcre2-8.so.0`。我在正式根中运行得到 `aOKb` 和 `g42`。早期试点日志有真实编译；最后一次试点日志多项命中戳。正式 gawk 确实依赖 libmpfr 和 libgmp。临时 Perl 使用独立工作目录和仓库，正式 Perl 可以执行 crypt 并加载 GDBM_File。

另一方面，`native-host-gcc.py:513–562` 通过手列顺序构建 M1 工具，显式清空 `NATIVE_DEV_DEPENDS`、`NATIVE_TOOL_DEPENDS`，将选中的已签名包累计解入可写 sysroot。`:42–48` 让这批构建可读整个宿主 `/usr`。`:247–286` 和 `:407–460` 创建真实 GCC 的 wrapper，显式选择临时 CRT、私有加载器及目标头文件。Stage 1 允许使用宿主编译器，这些 wrapper 最终确实执行 GCC；全局可见目录和累积 sysroot 则使未声明的依赖难以暴露。M1 还显式配置了 gawk `--without-mpfr`、Python `py_cv_module__bz2=n/a` 等临时能力裁剪。

`native-bootstrap.py:291–298` 把 `installed_packages['perl']='bootstrap'` 写进一份合成清单供 Wave 2 依赖图使用。临时 Perl APK 实物存在，libcrypt-compat 的安装适配器也接收该临时仓；合成条目自身没有版本、摘要与文件归属，不能单独证明依赖已满足。

### 6. 已复现的测试假阳性与覆盖缺口【高】

| 门禁 | 独立复核 |
| --- | --- |
| 禁止 shim | `test-native-m2.py:1188` 只在 GCC 配方文本中排除两个字面量。新增的 Python wrapper、Stage 1 规则改写和 M3 已安装的 stub 均不在测试范围内 |
| M1 工具冒烟 | `native-bootstrap.py:271` 的流水线没有 pipefail，也不比较输出。最后的 gawk 在无输入或无匹配时可返回 0。本次日志确有 `seed`，但门禁允许空输出 |
| 环境隔离负例 | `native-batch-audit.py:576` 的 M2 缺头文件、缺库检查会核对诊断。M3 的 `! command -v`、`! pkg-config --exists` 后面继续执行其他命令，Bash 的 errexit 对取反命令有例外。哨兵 .pc 只有注释，CMake 哨兵没有真正调用 find_package。检查 env 和 mountinfo 仍有价值 |
| 旧 CMake | `native-batch-audit.py:487` 把旧程序拷到 `/work`，只执行 `--version`，公共命令封装丢弃成功进程的 stderr。我复现了退出 0 同时报告 `Could not find CMAKE_ROOT`。将旧程序只读挂回 `/usr/bin` 后，真实 CMake + Ninja 工程构建成功，说明此处有测试缺陷，受测版本可用 |
| ABI 和路径 | `public_sonames()` 只枚举旧已装根的顶层库，漏掉上表 11 个库。版本化引用按全批次 SONAME 合并导出；无版本引用又去掉导出的版本后缀，可能接受非默认版本。ELF/归档主要按字节 token 表查路径，文本分支才对选定格式应用构建挂载路径正则，插件 SDK 状态文件也不在其中 |
| 普通包与回滚 | which 的独立工作目录确有 `which.o` 的编译、链接和 mkpkg。新工作目录 APK、探针仓 APK 的 SHA-256 均为 `43463d06e1548cc8…`；消费根文件与解包文件摘要均为 `dd8f7e27d9e065fa…`，实跑返回 `/usr/bin/sh`。验收脚本仍可改进，直接用新工作目录输出作为唯一输入，逐项断言 stdout 和 alternative |

本轮重跑 seed 12/12、host-gcc 6/6、M2 25/25。M3 流水线原样执行为 15 通过、1 跳过，签名仓回滚测试硬编码了当前 checkout 不存在的 `build_dir/native-m3/repo`。在独立夹具中把该位置接入本批已签 M3 仓，单独再跑该测试通过。ELF ABI 套件运行 24 个测试方法，报告 49 个失败断言和 2 个错误；在设计基线只适配 APK 工具与测试密钥位置，复现同一组 51 项。它们涉及 release 保留号、glibc 伴随包版本和戳等。应保留失败状态，另行修复或逐项跟踪。它们不能直接推翻已实测的动态 ABI 结果。

## 修复顺序与复验标准

1. **先封住来源漏报。** 在沙箱内按输出记录实际前端、汇编器、链接器、插件、输入对象/归档成员及摘要，解析路径时记录可见挂载层。给每次构建和重试分配独立身份，连接输出 → 安装 → strip → 签名 APK。纯汇编、无注记和 LTO 成员都必须有生产记录。将本次的“安装清单之前注入”用例加到签名批次门禁，再测试跨尝试借用成功日志；两者都须指出具体包、对象或归档成员并拒绝激活。
2. **修正阶段交接与复用。** 在受版本控制的配方或 GCC 补丁中定义交接，验证完整 Stage 1 清单后才允许复用。只读交付或逐项复核 glibc CRT、GCC CRT、libgcc、参与链接的 libstdc++、前端和插件。分别删除或替换一个真实输入，阶段回访须失败。将 M1 两份清单、全部源码/补丁、宿主工具、配置、旧基线和审计器版本绑定到候选及复用回执；缺项、过期、失败回执均不得命中验收快路径。
3. **用真实依赖替换隐式依赖与占位能力。** 将 M1 每个配方的阶段特有 dev/tool 依赖写入可解析清单，只暴露其签名闭包。以真实 Perl APK 的版本、摘要和安装结果生成 Wave 2 可用工具清单。M3 把辅助 m4 宏与假命令拆开，需要文档或翻译的配方引入真实 Texinfo、help2man、intltool 等，关闭相关功能的配方显式传配置选项。为保留的可执行脚本声明解释器、env 及所需命令。M2 的 ldd 应配齐依赖，或移到具备 shell 的消费集合，并同步更新工具契约。复验使用最小安装根运行命令，核对实际生成的文档内容。
4. **扩大二进制和 ABI 门禁。** 对 APK 的 ELF 节、所有归档成员、GCC 插件 SDK、脚本解释器和配置正文分类检查。修正 GCC 配置记录与插件生成路径，处理 Python 静态库的调试/LTO 路径映射，保留符号与插件实际功能。区分构建目录、有效搜索目录、诊断信息和上游文档样例。旧 ABI 从冻结签名仓中属于本批的包枚举，逐个验证实际加载者与提供者、版本默认性和对象大小；运行旧工具时维持安装路径。
5. **完成一次有判别力的冷验收。** 修复上述负例及空输出、错误命令、错误旧基线和失败后重试的断言。冻结最终主仓与 feeds，在新的私有输出和签名身份下从顶层入口启动，起点没有 seed、目标 APK、M2/M3 根或可复用的戳。保留原始阶段记录、同一批输入输出摘要、M2/M3 的独立扫描报告和新的 which 消费结果。以这次实际产物重跑全套验证，再判定计划完成。

本机独立取证的[扫描结果](../build_dir/hostgcc-review-20261211/audit.log)、[完整对象比较](../build_dir/hostgcc-review-20261211/stage-compare.log)、[占位工具和交接探针](../build_dir/hostgcc-review-20261211/shim-probes.log)、[UAPI 与硬化探针](../build_dir/hostgcc-review-20261211/uapi.log)、[签名负例脚本](../build_dir/hostgcc-review-20261211/signed-negative.py)、[负例输出](../build_dir/hostgcc-review-20261211/signed-negative.log)、[旧库导出对比](../build_dir/hostgcc-review-20261211/oldabi.log)、[加载检查](../build_dir/hostgcc-review-20261211/closure.log)与[旧 CMake 实际构建记录](../build_dir/hostgcc-review-20261211/cmake-old.log)保存在原工作区的本地构建目录。负例脚本可从实施 checkout 用 Python 直接运行，自行创建并销毁测试密钥及临时 APK。

[独立探针源码归档](../build_dir/hostgcc-review-20261211/review-probes.tar.gz)可解到新的临时目录。以实施 checkout 为当前目录，先运行归档中的 `audit.py` 解包；在探针目录内建立 `solver/`，用测试 APK 工具的 `--root <solver目录> --usermode --initdb --arch x86_64 --repositories-file /dev/null --no-network --no-scripts add` 初始化空数据库，即可运行 `solver.py` 和 `closure.py`。这些目录仅用于复核。
