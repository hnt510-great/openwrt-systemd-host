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

构建或打包 Linux 的输入有变化时，由协调器分配新代。仅修改镜像组装参数时可沿用已验证的内核。
结果为 `unknown` 时先检查 `missing_inputs`，不要改写清单或给现有模块重新编号。
详见 [M15 输入判定](native-build-m15-plan.md)和[内核准备](local-build.md#内核准备与空间回收)。

[84/85 代分仓发布复盘](archive/release/kernel-generation-reuse.md)保留了迁移前的测试矩阵。
