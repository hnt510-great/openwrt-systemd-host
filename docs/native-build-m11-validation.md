# M11 验收记录

以下路径用于还原当时的后端对照。日常构建和重试[复用同一套构建目录](local-build.md#复用同一套构建目录)。

## M11.0 对照组

[基线数据](native-build-m11-baseline.json)记录 2026-12-12 的主树、各 feed、差异、配置、公钥、代次、工具闭包、内核包、GRUB 及镜像校验值。现有工作区启用了 GNOME 和 Plasma，按本地桌面配置单列，不假定和 desktop 快照相同。已有文件只读抽样，未重建对照组。空间为字节，父子目录不累加。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|708621f4d1|本地桌面|基线，见下方命令|native 210137190400，upper 99875450880，kernel-tree 16496152576，空闲 640295280640|未计时|无|7.3.8-98-openwrt，见基线|已采集|未运行|未运行|未运行|

每个后端和配置使用独立空目录，固定源码、文件系统及并行度。以仓库根为起点，设置以下参数。确认宿主工具匹配时复用默认目录，更新时另设 NATIVE_HOST_ROOT 并沿用原公钥身份。禁止在默认仓验证。

```bash
profile=router
backend=legacy
out="$PWD/build_dir/m11/$backend/$profile"
args=(NATIVE_KERNEL_BACKEND="$backend" NATIVE_CONFIG="$PWD/configs/x86-64-native-$profile.config"
      NATIVE_WORK_DIR="$out/work" NATIVE_KERNEL_DIR="$out/kernel"
      NATIVE_KERNEL_MANIFEST="$out/kernel/kernel-manifest.json" NATIVE_REPO_DIR="$out/repo"
      NATIVE_IMAGES_DIR="$out/images" NATIVE_ROOT_DIR="$out/root" NATIVE_ROOT_MANIFEST="$out/root.json")
du -x -B1 --max-depth=1 build_dir/native build_dir/kernel-tree
du -x -B1 -sc build_dir/native/pkg-state/*/overlay/upper | tail -1
df -B1 .
```

依次执行三次 `make -j16 V=s "${args[@]}"`、同参数单包重编、清理与 images。每次用 time 计时，从启动起每 30 秒采集 df 和候选目录 du，结束补采一次，记录并发写入和采样峰值。可用时补充 compsize -x。对照详细日志中的实际编译、overlay-install、签名仓索引及 APK 的 SHA-256，分别记录逻辑回收量和 df 差值。VM 使用对应镜像 SHA-256。未完成三批验收前保持 legacy 默认，禁止发布。

## M11.1 覆盖层

基线提交 d823283bc7。prepare、configure、compile 和 Build/Install 在 package.mk 的原刷新范围内。package-pack.mk 的 .pkgdir 和 APK 规则还会调用 feeds/luci/luci.mk 的 JsMin、翻译等安装钩子。两个入口共享首次执行标志。subdir_make 外层在所有分包、publish-apks 和 LLVM 缓存回执处理返回后才释放。失败标记保留，NATIVE_KEEP_OVERLAYS=1 保留成功现场。内核工具批次、自举、quilt 与 M2 实验不自动回收。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|M11.1|本地桌面|make native-prune NATIVE_DRY_RUN=1|候选 97854345216，实际未删|未计时|无|495 个候选，未确认项跳过|通过|未运行|未运行|未运行|
|M11.1|临时工作区|native_overlay.py 包装 overlay-install --build-only --dev-depends libattr-dev，模拟发布戳|872448 → 0|未计时|无|两次 tool-sources 摘要均为 45bae059b561ab0474578213f7856d6176c266b7a14beca2f598ac0d0ef64051|通过|仅依赖安装|未运行|未运行|
|M11.1|临时工作区|python3 scripts/tests/test-native-prune.py|未计|0.76 s|无|4 项通过，含并发、失败、保留、幂等、链接及摘要|通过|未运行|未运行|未运行|

首轮计划内原有测试通过 117 项。kernel-apk-policy 缺独立 KERNEL_POLICY_APK 跳过 15 项，build-and-publish 按传统 staging_dir/host/bin/apk 路径跳过 78 项。完整重打包及三配置矩阵待验。

## M11.2 工具来源

覆盖层实现提交 78c843365c。三个配置共用原生根中的 GCC、binutils、make、bc、bison、flex 和签名批次中的 rsync、cpio、kmod、elfutils-dev。启用 BTF 时加入 pahole。native-host 提供 tar、xz、zstd、patch、quilt、sed、mkhash、apk、fakeroot、patchelf、grub-mkimage 和 iucode_tool。制镜沿用原有 squashfs、FAT、mtools、ptgen 和 grub-bios-setup。旧树两个新增命令的 ldd 只列出 libc、加载器及 vDSO。逐配置动态执行证据待补。

## M11.3 ～ M11.5 隔离验证

工具提交 c5d709fa90。候选路径为 build_dir/m11。初次源码自举完成后临时 TOPDIR 已释放。第一次重跑 native-pkg 与宿主自举争用 checkout 锁，15 秒超时。锁释放后 13 项全部通过。下列选包比较针对有效配置和阶段配置的 kernel-selection 全量映射，含来源与变体。尚未完成相同配置的独立旧树实编。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|c5d709fa90|共用|python3 scripts/native-host.py --bootstrap-from-source --output-dir build_dir/m11/host --key-dir build_dir/native-host/keys --jobs 16|空 → 28 个摘要|未计时|宿主工具|公钥 81702d53112ccbb8…，校验通过|通过|通过|未运行|未运行|
|候选|router|native-effective-config 和 normalize_phase|独立工作区|未计时|无|302 项一致，阶段配置 638ffcf472f8b8b0c01dd2af52b506e135f2fc85b813c3d65f3a2fbd0ed10c17|通过|待验|未运行|未运行|
|候选|router-dev|同上|独立工作区|未计时|无|302 项一致，阶段配置 f48ceec8f3f71979f94f1234abb1a4d6220b385058cfe838e59a3b5007a38648|通过|未运行|未运行|未运行|
|候选|desktop|同上|独立工作区|未计时|无|302 项一致，阶段配置 b805b9160b5e0d659b48d1e66f90028fb4f146617d3787d248d634063bd9489b|通过|未运行|未运行|未运行|
|候选|本地桌面|M11_TEST_V1=build_dir/kernel-tree python3 scripts/tests/test-native-kernel-layout.py|独立资产约 476 MiB|23.7 s|无|4 项通过，覆盖重复迁移、越界、缺工具、破坏两个配置、release、BTF、GRUB、bzImage、索引与 APK|通过|仅验签|未运行|未运行|

复验命令为 `python3 scripts/native-kernel-track.py --verify-only --output-dir build_dir/m11/migration`。迁移的 305 个包含 278 个 kmod，仍使用原始输入指纹。该结果不代表新规则与旧指纹相同。正式选代和三批切换仍待验。

## M11.6 空间管理与 M11.7 首轮回归

主仓内核调度和构建批次共用驱动，提交 22b15c8b29 合并了调度、批次入口及清单写入。409a2be741 接入消费者及迁移测试。两者一起回退。内核编译目录与分包缓存登记设备、inode 和清单摘要。普通包按实际 Make 路径登记，深度清理保留 staging_root、仓库、ABI 和签名回执。未登记的编译目录不删。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|409a2be741 前后|router|make -j16 V=s，独立 batch/router|工作区 4096 → 93978624，另有 M1 临时目录|约 287 s|M1|构建期间修改主树，M1 身份检查正确拦截，未激活|有变动|失败，需固定源码重试|未运行|未运行|
|M11.6|临时目录|python3 scripts/tests/test-native-prune.py|测试后释放|1.34 s|无|6 项，含旧版本、深度清理及独立清单保护|通过|未运行|未运行|未运行|
|M11.7|临时 chroot|KERNEL_POLICY_APK 指向独立解包的 apk-openssl，LIBRARY_PATH 指向独立 libc-static，运行 test-kernel-apk-policy.py|测试后释放|1.66 s|测试辅助程序|15 项通过，测试副本设置 libuclient 和 libubox 的搜索路径|通过|仅测试工具|未运行|未运行|
|M11.7|隔离历史测试树|test-build-and-publish.py，映射 native-host 到历史工具与密钥路径|测试后释放|13.66 s|测试夹具|78 项通过。补全 openwrt-kernel-upgrade 依赖并显式使用 --legacy|通过|仅测试夹具|未运行|未运行|

锁冲突或测试前置条件缺失时的首次失败不计入通过次数。未触及 LAN 正式发布指针。

## M11.6 实测与首轮内核分段验证

空间管理提交 deb36b2e8f，历史发布测试修复 9523f72d43。使用工作区内的 Btrfs reflink 副本，未改原始工作区。原始占用取相同路径集合的 du 总和。测量时另有内核和分包构建，df 可用量减少 62115840 字节。此差值不能外推真实回收量。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|9523f72d43|本地桌面副本|make native-prune，独立 NATIVE_WORK_DIR，先预览后执行两次|99875450880 → 2021105664|56.44 s，含等待锁|无|释放 97.98%，495 项，17 项保留。预览与实际逐字节相同，重复为 0|通过|未运行|未运行|未运行|
|9523f72d43|本地桌面配置|独立仓和工作区，内部 Make package/feeds/packages/acl/compile 三次，NO_DEPS=1|upper → 0|未计时|acl 第一次|37 个 APK 摘要连续一致，安装次数 1、0、0，acl、libacl、libacl-dev 均归仓|通过|单包通过|未运行|未运行|
|9523f72d43|router|独立 build_unified 复用已验证只读根及工具批次|空 → 编译树|未计时|Linux、模块、固件、headers|7.3.8-1-openwrt，M2 GCC 15.3.0，BTF 存在，vermagic d6a262c1198c6fd2522f40a480fe92db|通过|分段通过|未运行|未运行|

单独调用 kernel-bundle 时初次没有工具仓索引，指定只读已签名索引后通过。PC GRUB 初次因缺少 Bison 的 m4sugar 数据失败。补充分发 Bison、Flex、M4、pkg-config 及运行数据，使用已验证的旧宿主构建结果在独立 host2 目录重建工具集，PC 和 EFI 两个变体都能生成启动文件。这些分段结果没有用于签发完整新批次的输入证明。

## 首轮顶层构建

使用上文参数，后端 unified，改用 `out="$PWD/build_dir/m11/accept/$profile"` 和 `NATIVE_HOST_ROOT="$PWD/build_dir/m11/host2"`。host2 从本地已验证的旧宿主输出重定位，包含解析器数据，共 62 个工具和运行文件摘要。使用已有签名身份。根和统一仓从空目录启动，共用已验证 M2。下表的增量次数只计实际构建或打包，跳过 stamp 检查。VM 命令的 image 为该批首次生成的 combined EFI，work-dir 取该批独立临时目录。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|af61aaa75a|router|make -j16 V=s|4096 → 21617647616，df 空闲 632701710336 → 625551417344|1551.777 s|完整批次|699 个 APK，镜像安装 226 个，内核仓 305 个含 278 个 kmod|通过|通过|见下行|未运行|
|af61aaa75a|router|python3 scripts/test-image-network.py --image IMAGE --work-dir WORK|已释放临时盘|未计时|无|58c2659d3f3ea639414316b243fcdd3149e0cd1b3b4222311ddaf77a66ef45d4|通过|首次镜像|双机 9 项通过|未运行|
|af61aaa75a|router|连续两次 make -j16 V=s|未单计|53.316 和 46.089 s|首次 luci-app-firewall 重打包，第二次无|overlay 安装 1、0，699 个 APK 及内核清单 SHA-256 不变|通过|通过|未重复|未运行|
|af61aaa75a|router|native-prune-kernel 两次，--verify-only --sync-repo 至空仓，images|移除 14108004352，第二次 0|首次回收 4.058 s，制镜 12.767 s|无内核重编|预览一致，恢复 305 个 APK，离线制镜成功|发现边界问题|通过|未运行|未运行|
|af61aaa75a|router|rolling-packages|未单计|47.171 s|base-files、GRUB none|复用内核，无镜像，仓库摘要保持，误清用户态对象须修复|待复测|完成|未运行|未运行|

router 根代次 root-ceef7802ebe13fb4。内核 7.3.8-1-openwrt，vermagic d6a262c1198c6fd2522f40a480fe92db。bzImage SHA-256 为 c0225cb4535e310386c0f3043c9c1157995229fe3b0ffe9d1c8b4e21125d4ea8，输入为 b9f410ec7ffa8f3b1751b4cc4c9f2412a4e81e0fb708ed725084bb963ef9951c。9 项覆盖 systemd、路由服务、WAN/LAN DHCP、DNS、NAT、LuCI 登录及 HTTP、ubus。重组镜像的摘要分别以 8056d6b17b5a、3da5810d6ec0 开头，不沿用首次 VM 结论。采样曾因构建期间文件消失而中断，报告的首次占用仅为采样下界，未包含自举临时目录。同盘存在并发写入。

原 router 配置没有选中用户态 iptables，直接 make package/network/utils/iptables/compile 返回成功但不产生该包。该命令不计入单包验收。内核清理原先认领整个板级目录，滚动构建暴露了两个用户态消费者。该批数据保留为修正前对照。

## 目录隔离修正与路由配置复验

7a4262611a 将内核对象限制到 work/build_dir/linux-x86_64/kernel-phase，沿用父 Make 的 FIFO，补充旧清单路径透传。09160ea454 拒绝发布和根准备读取未提交的批次，冻结前重新验证 v2。router-dev 从 af61aaa75a 启动，M1 已封存后应用上述修改，内核和用户态实际在修正后构建，父 Make 未重新启动。router 从 09160ea454 干净重跑，独立目录改为 build_dir/m11/replay/router。两者均使用 host2、原 M2 和 -j16 V=s。采样峰值为候选目录内 du 的最大值，不含工作区外的临时自举目录。df 为同盘读数。测试时无正式发布或物理设备操作。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|09160ea454|两配置|test-native-prune、test-native-kernel-layout 带 M11_TEST_V1、test-kernel-build-inputs、test-native-release|临时|未合计|无|7、6、14、10 项通过，含 FIFO、首次提交中断与旧清单恢复模拟、pending 阻断|通过|未运行|未运行|未运行|
|09160ea454|router|make|4096 → 峰值 21632741376，df 627217571840 → 620156416000|1531.989 s|完整批次|699 APK，226 个装入镜像|固定|通过|见下行|未运行|
|09160ea454|router|test-image-network.py|临时盘已释放|85.441 s|无|8bcd6980229049d0736e64975b43b747e29c67bc4b7f494cc04ff96486aec8f4|固定|首次 EFI|9 项通过|未运行|
|09160ea454|router|连续 make 两次|未单计|51.880、45.784 s|重打包一次、无|overlay 安装 1、0，所有 APK 与清单摘要不变|固定|通过|未重复|未运行|
|09160ea454|router|native-prune-kernel、images、rolling-packages|回收 14005829632，复跑 0|制镜 12.698 s，滚动 32.803 s|无内核编译|仅内核子目录和独立缓存，base-files 和 grub-none 的 .built inode 及时间不变|固定|通过|未重复|未运行|
|09160ea454|router|独立配置 CONFIG_PACKAGE_libxtables=m，独立工作区和仓副本，package/network/utils/iptables/compile|未单计|66.140 s|iptables 及依赖|没有 Linux 编译树，产出 libxtables12-1.8.10-r1.apk|固定|通过|未运行|未运行|
|09160ea454|router|native-prune-deep、images|另回收 5465755648，复跑 0|5.233、12.702 s|无|预览与执行相同，离线制镜通过|固定|通过|未重复|未运行|
|af61 → 09160|router-dev|make|4096 → 峰值 25733066752，df 629912195072 → 620465246208|1844.575 s|完整批次|712 APK，379 个装入镜像|自举后改动|通过|见下行|未运行|
|09160ea454|router-dev|test-image-network.py 传 --kernel-manifest|临时盘已释放|96.363 s|客体外部模块|199dfa275fd709065a752c77e1fff5c56d7cae0b929b9fc7d5e62e6e2ac36769|已核对|首次 EFI|9 项及 BTF、头文件、objtool、模块编译和加载卸载通过|未运行|
|09160ea454|router-dev|连续 make 两次|未单计|68.841、58.910 s|重打包一次、无|overlay 安装 1、0，所有 APK 与清单摘要不变|固定|通过|未重复|未运行|
|09160ea454|router-dev|native-prune-kernel、images、rolling-packages|回收 14005866496，复跑 0|制镜 23.609 s，滚动 35.286 s|无内核编译|用户态对象戳不变，滚动未安装覆盖层|固定|通过|未重复|未运行|
|09160ea454|router-dev|native-prune-deep、images|另回收 8695513088，复跑 0|7.558、23.918 s|无|预览与执行相同，离线制镜通过|固定|通过|未重复|未运行|
|09160ea454|两配置|native-release.py build-only --explain-kernel，临时目的地，freeze 和 verify_bundle|冻结副本已释放|冻结及复核 router 12.934 s，dev 14.399 s|无|均计划序号 1，缺失输入为空，篡改冻结包被拒绝|通过|无介质冻结通过|升级未运行|未运行|

两配置均从清理后的持久资产复验并同步到空测试仓，305 个 APK 中有 278 个 kmod。两份实际 Linux 配置摘要及 vermagic 相同。工具闭包的 73 个记录仅 rsync 不同。按真实输入分别保留两份指纹，不可互换。router 的输入为 9453ba62ad4185d9192d48de26838df9909248d22a5d43d238350040cf10ae17，bzImage 为 f608656410bac7b58ad48f2e2a70b05544f7b2e3ab6af5e94753cf07716ebadf。router-dev 的输入为 cca2a442c81078ee9a125504abf9e6430d0ddad837af08583d2163841883e047，bzImage 与首轮 router 一致。重组后的镜像不沿用首次 VM 回执。

## 桌面冷构建、虚拟机与升级模拟

本轮共用 09160ea454 和各 feed 基线。输出 build_dir/m11/accept/desktop。安装器宿主检查使用系统 unsquashfs，OVMF 由网络测试的同一查找函数提供。安装盘和 combined EFI 的测试均在本机临时 KVM 磁盘进行。首次安装后因 QEMU 串口套接字路径过长未能启动，缩短 TMPDIR 后从空盘重跑。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|09160ea454|desktop|make -j16 V=s|4096 → 122211065856，峰值 126593101824，df 625960570880 → 587711033344|6809.991 s|完整批次|7.3.8-92-openwrt，1907 个 APK，1529 个装入镜像，0 个普通 upper|通过|通过|见下行|未运行|
|09160ea454|desktop|test-image-network.py|临时盘|311.616 s|无|3f6e4749a7df554864798bb9316c63c075a5821ef4fd0f40a4a7378623d783d4|通过|首次 EFI|双机 9 项通过|未运行|
|09160ea454|desktop|test-installer-components-vm.py --offline-only --case full_desktop，追加 --check-session-switch|空盘，XFS|188.167、232.77 s|无|bfc093d19d2a1ee74e0f81681043c8d5b11b2ca7bd23dbe06a78f22303e57588|测试器更新|首次 ISO|安装、首次启动、1529 包版本、GNOME、虚拟化、LAN、Plasma 切入切回通过|未运行|
|09160ea454|desktop|test-daed-vm.py|临时盘|465.24 s|无|同上 EFI|通过|首次 EFI|28 项通过，含 BTF|未运行|
|09160ea454|desktop|freeze(include_media=True)、verify_bundle|临时副本已释放|62.92 s 用户 CPU|无|两项介质与 1907 个包通过，破坏 APK 后被拒绝|通过|通过|未运行|未运行|
|09160ea454|desktop|连续 make 两次|未单计|320.676、217.200 s|首次安装 9 层，第二次 0 层，仍有 Lua 与地理数据重编|全仓 APK 摘要一致，增量条件未通过|需修复|产物通过|未重复|未运行|
|09160ea454|desktop|native-prune-kernel，空仓恢复、images、rolling-packages|回收 14005891072，复跑 0|制镜 125.281 s|无内核重编|305 个包可独立恢复，用户态板级对象戳未变，滚动未制镜|通过|通过|未重复|未运行|
|09160ea454|router|临时 active 和冻结仓，plan_kernel、prepare_generation，客体 apk --simulate upgrade|临时盘及冻结仓已释放|52.922 s|无|538d8b4fe987ca92150e48593dc527a76903317f2b5498fd4197daefe334cf18，识别 699 项，保留 226 个安装包|通过|拒绝同序号不同内核|同代模拟通过|未运行|
|09160ea454|router|真实仓库副本，切入另一批次后模拟进程中断，recover_assets|临时副本已释放|8.495 s|无|pending 阻断读取，恢复上次清单的 699 条生产者及包摘要|通过|通过|未运行|未运行|

screen 生成文档时缺 makeinfo，上游忽略了 screen.info 生成失败。M8 专用 Plasma 测试要求没有 GNOME，在双桌面镜像上未通过。改用同用户完整安装场景验证切换，不计 M8 单桌面、Qt SDK、RDP 专项。升级模拟最初缺少索引文件名和 LAN，后使用隔离网卡、只读签名仓的 packages.adb 及客体 kernelctl migrate、kernelctl check。没有执行真实发布预检或修改生产配置。

ea95de57c9 改为按配方目录及变体区分状态，避免 Lua 5.1 和 5.4 同名冲突。passwall_packages 的 openwrt_native_build 分支 29b9bc21a9d940da9b35207399acd1e1647138d1 把 v2ray-geodata 的 Download 定义移出 Build/Prepare，确保准备戳写入。其他 feed 提交见基线。旧的冲突状态在桌面试验目录单独保留。

## M11.7 增量复测、切换和回退

修复后的桌面测试使用 84411253ac 和 passwall_packages 的 29b9bc21a9d940da9b35207399acd1e1647138d1。首次转换状态路径时 LLVM、Qt Quick 等配方重新编译。与修复前相比，base-files 随 Git 版本更名，另有 26 个 Qt 包重新构建后字节不同。均为独立测试仓，未作为同版本更新发布。以下连续两次使用修复后新基线。

|版本|profile|场景及命令|前后占用|用时|重编目标|产物摘要与结论|源码|构建|VM|物理机|
|---|---|---|---|---|---|---|---|---|---|---|
|84411253ac|desktop|make -j16 V=s|原测试树内|1553.053 s|一次性状态切换|复用内核，桌面包及镜像完成|通过|通过|见下行|未运行|
|84411253ac|desktop|test-installer-components-vm.py --offline-only --case full_desktop --check-session-switch|临时盘已释放|234.86 s|无|ISO 6f8ee64c74f1f4eb22540a2e6db56dab71613a9ed3f2e6df37b919b78dbc57f0|通过|通过|离线安装、GNOME → Plasma → GNOME 通过|未运行|
|84411253ac|desktop|连续两次 make -j16 V=s|同工作区|226.283、218.641 s|均无|普通 overlay 安装 0、0，1907 项 SHA-256 和内核清单不变|通过|通过|未重复|未运行|
|276101ae14|本地桌面|native-host.py --from-seed，--migrate-from build_dir/kernel-tree，--verify-only|新 v2 保留原输入|未计时|无|62 个宿主摘要通过，原公钥，7.3.8-98-openwrt，305 个包，278 个 kmod|通过|迁移通过|未运行|未运行|
|708621f4d1|本地桌面|git archive 提取切换前脚本，--repo 指向原仓，--verify-only 指向 v1|只读|约 5.5 s|无|切换前后均可用旧驱动验签，回退读取演练通过|通过|仅验签|未运行|未运行|
|8b6cb9059a|本地桌面|默认 make native-prune，先预览再执行两次|upper 99875450880 → 2021105664，df 576408092672 → 617176592384|首次执行 28.914 s|无|495 项，预览与执行一致，复跑 0，逻辑下降 97.98%，同盘可用量增加 40768499712 字节|通过|无需编译|未运行|未运行|
|8b6cb9059a|本地桌面|make images，仅覆盖 NATIVE_IMAGES_DIR|临时制镜目录已释放|127.304 s|无|EFI a337e683ed722984101d180e739465f34340d7b36be6d8f6a2723848a076cee6，ISO 85af70f5ba78e74d0bbb00f24bbcd6d7b965c6545eef9b945a065c10b8024ccb|通过|从默认 v2 成功制镜|未重复|未运行|

旧版回退点为 708621f4d1，feed 取基线版本。用独立历史 checkout 和对应 v1 工作树，不能把 v2 目录当作传统 TOPDIR。日常入口在 276101ae14 切换，8b6cb9059a 移除旧驱动的 TOPDIR 初始化、重复工具安装和双后端分支，保留 native-host 源码自举与旧资产读取。改动后重跑 kernel-build-inputs、kernel-bundle、native-image、native-release 和带真实 v1 的 native-kernel-layout，分别通过 14、8、12、10、6 项。对照文件 12 项哈希复核一致。验证副本回收不算入架构节省数字。物理机、正式发布、生产预检和调度变更均未执行。

### 退役清单

- 旧构建入口已退役。默认 v2 清单及其资产独立于旧树。
- 暂留 `build_dir/kernel-tree`。原有 `bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-squashfs-combined-efi.manifest.json` 的 `kernel_manifest_path` 仍明确指向该目录的 v1 清单。此次未覆盖这份既有镜像及回执。下次正常生成替代介质后重新检查引用，再回收旧目录。不把该目录计入已回收量。

### 退役后最终检查

在原 router 候选目录传入独立路径，使用默认 native-host 和单后端代码 8b6cb9059a。先运行 `make -j16 V=s native-kernel`，用时 592.285 s（含等待另一个制镜命令释放锁）。构建规则变化后重新生成 305 个包，输入 b72579752699e2d609084231690791c3bb10378028a9ca6116568abd2e3fbd2e。随后 `make -j16 V=s kernel-tree` 用时 21.671 s，报告复用 7.3.8-1-openwrt。多目标 `package/utils/lua/compile package/feeds/packages/lua5.4/compile` 用时 20.102 s，验证调度返回成功，未把未选中的包计作实编。回收测试目录后再次独立验签默认 98 代成功。

退役后另复跑 native-prune、native-pkg、native-m2、parallel-build-staging、native-run，分别通过 7、13、22、17、6 项。合计退役后复跑 115 项。主仓和 passwall_packages 的 diff --check 通过。最终同盘可用量抽样 678930571264 字节，含其他写入，不能作为单项回收量。验收工作区保留日志、回执和初次失败诊断，已释放成功批次的可再生对象、临时仓、虚拟盘和介质。三批 VM 对应上文列出的镜像，未在最终移除过渡分支后重新冷构建三份配置并重跑所有 VM。

## M11 默认工作区的增量构建修复

2026-12-13 在原桌面工作区观察到两次不同的缓存失效。

- 从 `llvm-project` 迁到 `llvm` 时，新的 `flags.stamp` 比已配置的目录新，触发了 `Native/CleanBeforeReconfigure`。用原工作区编译前的戳和实际参数回放，旧规则进入 configure 和 compile。新规则仅在同一变体的参数逐字节相同、旧状态未被其他配方登记、准备到发布的戳顺序完整时沿用原参数戳时间。新目录独立维护所有权、覆盖层和发布戳。源代码、ABI、编译器依赖以及失败重试仍由 Make 检查。
- 第 99 代第一次重试只改变了内核批次中的固件来源字段规则。对两轮输入回放，单独替换 `include/package.mk` 就能还原完整指纹从 `29ef963e` 到 `9fdca2b1` 的变化。原先这个指纹还决定是否删除 Linux 树。现在 `kernel/cache/inputs.json` 保存整批输入，跨批次先核验其摘要和代次，再比较 Linux 相关输入。匹配时只保留对应的 Linux 树，其余包对象和 staging 随批次轮换。Kbuild 仍检查实际命令和源码。缺少可核验的旧输入时按新批次准备。发布和代次分配仍使用整批指纹。

回归检查使用 `scripts/tests/test-native-state-migration.py`、`test-kernel-build-inputs.py`、`test-native-kernel-layout.py` 和 `test-native-release.py`。实际重试还需比较 .built、Linux 对象文件和编译器进程。仅看到包的 compile 目标不足以判定发生了重编。
