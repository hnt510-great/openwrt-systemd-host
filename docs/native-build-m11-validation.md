# M11 验收记录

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
