# 在 OpenWrt 上构建 OpenWrt

`openwrt-build-deps` 由 x86_64/glibc 原生桌面版、桌面安装器 ISO 的基础系统和开发版
路由配置预装。它通过 `native-build-deps` 安装 GCC/G++、binutils、glibc 开发头、
GNU Make、Flex、Bison、
Perl、Python 及常用构建工具。`native-libs-dev` 提供 ncurses、zlib、OpenSSL、
libelf 等库的头文件和链接文件。

| 用途 | 补充依赖 |
| --- | --- |
| 获取 feeds 和源码、展开归档 | Git HTTPS、CA 证书、curl、GNU wget、rsync、UnZip |
| 本分支包构建、内核 BTF 和 ISO | Bubblewrap、GNU cpio、GNU time、pahole、xorriso |
| 上游部分 U-Boot 目标的前置检查 | SWIG |

上游 Buildroot 的主机检查直接编译 C/C++ 和 ncurses 测试程序，并检查 GNU 工具和
Perl/Python 模块。Linux 的构建说明还列出 BTF 所需的 pahole 和签名所需的 OpenSSL。
[OpenWrt 主机前置检查](https://github.com/openwrt/openwrt/blob/main/include/prereq-build.mk) ·
[OpenWrt U-Boot 前置检查](https://github.com/openwrt/openwrt/blob/main/include/u-boot.mk) ·
[Linux 内核构建依赖](https://docs.kernel.org/process/changes.html)

上游 README 也列出 Subversion。该工具供使用 `src-svn` 的 feeds 或需要从 SVN 获取
源码的配方使用。本分支配置的 feeds 使用 Git 或本地链接。本文覆盖本分支 x86_64 和
上游 x86_64 的主机构建环境。[OpenWrt README](https://github.com/openwrt/openwrt#requirements)

## 构建本分支

在区分大小写的可写文件系统上使用普通用户。将源码、`dl/`、`build_dir/` 和输出放在
有足够空间的磁盘上。开发版路由镜像默认根分区只有 1 GiB，可以用单独的 ext4 或
btrfs 分区存放工作树。沙箱要求内核支持非特权用户命名空间和 OverlayFS。

准备带历史记录的主仓库和匹配的 feed checkouts。干净构建会从本地 Git 历史取出
M1 的源码和对应 feed 提交。按[本地构建文档](local-build.md#feed-来源)准备现行 feed 修订。历史快照用于复现其对应里程碑。

```sh
umask 022
./scripts/feeds update -i -a
./scripts/feeds install -a
cp configs/x86-64-native-router.config .config
make defconfig
make -j8 V=s
```

这里使用纯路由作为第一份构建产物。要生成包含开发环境的下一代镜像，可用
`configs/x86-64-native-router-dev.config`。要生成桌面镜像，可用
`configs/x86-64-native-desktop.config`。顶层 `make` 会按需准备签名、宿主打包工具、
原生构建根和内核。旧工具链或签名仓需要与同一签名身份配套复用。

## 构建上游 OpenWrt

在上游 checkout 中用 `./scripts/feeds update -a` 和 `./scripts/feeds install -a`
准备上游 feeds。在 `make menuconfig` 选择 **x86 → x86_64 → Generic x86/64**，再用
`make prereq` 检查主机环境，通过后执行 `make -j8 V=s`。

实测进度见[验证记录](openwrt-self-host-validation.md)。
