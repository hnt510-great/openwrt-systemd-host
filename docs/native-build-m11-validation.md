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
