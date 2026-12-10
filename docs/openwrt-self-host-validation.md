# OpenWrt 自托管构建验证

范围为 x86_64/glibc。环境准备与构建入口见[功能文档](openwrt-self-host.md)。

## 源码与包

- 桌面和开发版路由配置均通过独立 `make defconfig`。两者都选择 `openwrt-build-deps=y`
  及其全部主机工具。普通路由版将开发工具作为可选包。
- `swig-4.5.1-r1.apk` 与 `openwrt-build-deps-1-r1.apk` 通过原生包编译、签名、
  索引更新以及 `apk verify`。`feeds/packages` 的原生 SWIG 改动有独立提交和可重放快照。
- `test-custom-package-updates.py` 运行 59 项，跳过 1 项。`test-native-image.py`
  通过 10 项。`test-installer-components.py` 运行 13 项，跳过 1 项。
  `git diff --check` 通过。
- 桌面和开发版路由镜像均从隔离的签名仓组装。两个镜像清单记录了
  `openwrt-build-deps` 与 `swig`，APK 系统审计均为 0 项差异。
- 从重建后的桌面安装器 ISO 的 SquashFS 分区读取 APK 数据库，确认基础系统含有
  `openwrt-build-deps`、`native-build-deps`、`swig`、`git-http`、`bubblewrap`、
  `pahole` 和 `xorriso`。

## QEMU

QEMU/KVM 直接启动镜像的 Linux 7.3.8-92-openwrt 内核，使用镜像 SquashFS 作为
根文件系统，以 UID 1000 在独立 ext4 工作盘验证。

- 上游 OpenWrt v25.12.6 的 x86/64 Generic 配置通过 `make defconfig` 和 `make prereq`，
  成功链接 `scripts/config/mconf`。上游默认目标的包级检查报告缺少 SWIG。
- Bubblewrap 创建了非特权用户和网络命名空间，成功挂载并写入 OverlayFS。
  GCC 使用 `libz.a` 完成静态 zlib 链接并运行探针，`pkg-config` 能找到 libelf 和
  OpenSSL。`pahole` 和 `xorriso` 可执行。
- 更新后的桌面和开发版路由镜像均重复通过上述探针。上游默认目标通过 SWIG
  前置检查，两份镜像都用 SWIG 4.5.1 生成了 Python 绑定的 C 源码。
- 原桌面镜像中的独立本分支 checkout 通过 feed 索引生成、链接安装及 `make defconfig`。
  `make -j8 NATIVE_GENERATE_NEW_KEYS=1 native-host` 从源码编译宿主工具并通过校验，
  包括主机 APK 工具、制镜工具和 `grub-bios-setup`。

## 验收范围

完整的 `make world` 冷构建和物理设备测试待验证。
