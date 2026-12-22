# 原生构建的内核代次复用

## 现行原生发布

`openwrt_native_build` 使用 [native-release.py](../scripts/native-release.py)
选择代次。启用 `CONFIG_NATIVE_AMD64_KERNEL=y` 时读取
`build_dir/native/kernel-amd64/kernel-manifest.json`，其余配置使用
`build_dir/native/kernel/kernel-manifest.json`。运行
`./scripts/build-and-publish.sh --explain-kernel` 核对本地、已发布和拟用代次。
[M12](native-kernel-m12.md) 分开记录 Linux 与固件、GRUB 输入。
只改固件或 GRUB 选择时可复用签名 Linux 组。两个签名索引由 `public/active`
一次切换。[M16](native-build-m16-plan.md) 在发布主机校验仓库，发布、试运行和回滚均不连接设备。
可先用 `--explain-publish` 只读核对两个视图。针对在用内核的升级模拟属于独立授权的设备升级流程。
见[发布流程](lan-apk-feeds.md)。

amd64（schema 3）按 Linux 的主、次版本分别计数。三个原生配置的
`CONFIG_OPENWRT_KERNEL_SEQUENCE` 默认下限都是 1。首次从 `7.3.10-108-amd64`
升级到 7.4 时，若 7.4 尚无已用或预留的代次，协调器选择 `7.4.0-1-amd64`。
同系列的补丁更新和重新打包接着递增。切换到 7.5 时再从 1 起算。
手动调高的下限仍然有效。旧布局（schema 2）保留原有全局计数。

协调器检查所有发布记录，只在目标系列内计算已用和预留的代次。
回滚不会释放已发布的代次。`--explain-kernel` 中的 `kernel_series`、
`published_sequences` 和 `reserved_sequences` 可用于核对范围。
升级仓库和 `kernelctl` 先比较系列，再比较同系列的代次。
从 7.4 起，内核镜像依赖 `openwrt-kernel-upgrade>=1-r4`。

构建或打包 Linux 的输入有变化时，由协调器分配新代。仅修改镜像组装参数时可沿用已验证的内核。
结果为 `unknown` 时先检查 `missing_inputs`，不要改写清单或给现有模块重新编号。
详见 [M15 输入判定](native-build-m15-plan.md)和[内核准备](local-build.md#内核准备与空间回收)。

[84/85 代分仓发布复盘](archive/release/kernel-generation-reuse.md)保留了迁移前的测试矩阵。
