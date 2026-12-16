# amd64 移除 kmodloader 的发布验收

> 本文记录当时的设备迁移。保留旧内核的设备仍需[检查兼容包](native-kernel-m12.md#legacy-module-loader)。
> [M16 主机发布](lan-apk-feeds.md)与设备预检独立。

2026-12-15 从主树 `1654b9046f` 构建，发布批次 `native-1hapyeuq`，上一批为
`native-m6keu7xp`。沿用工作区的 x86/64 desktop 配置、M2、构建根和
`7.3.9-106-amd64`。内核清单与上一批逐字节一致。有效配置选中
`CONFIG_PACKAGE_kmod=y` 和 `CONFIG_PACKAGE_kmodloader-compat=m`。

## 镜像和构建检查

使用 [LAN 发布流程](lan-apk-feeds.md#native-m10-publishing) 的
`build-only --vm-artifacts` 构建并冻结。正式输出在
`bin/systemd/targets/x86/64-glibc/`，以下 SHA-256 与冻结副本一致。

| 文件 | SHA-256 |
| --- | --- |
| `openwrt-x86-64-generic-squashfs-combined-efi.img.gz` | `f0760feef73fc42715f253788a1bb7d83381c148215748159b846dd10ed0a0d4` |
| `openwrt-x86-64-generic-installer.iso` | `deeab9d1a76f329cdd5d574cd672592b23fe13203704b85257966149978f1ed8` |
| 发布批次的 `manifest.json` | `6523c9e8bafd903d285079420c4b77a62d7135c5da104da5a0cdfb3300ac658f` |

EFI 镜像的 1,251 个包、安装盘基础系统的 598 个包和离线仓库的 713 个包均排除
`kmodloader-compat`。检查过离线索引和包签名、实际 `init` 与 `libfstools.so`，
以及新系统的模块工具链接和启动钩子。

构建后复跑 APK 预检、安装器组件、内核升级、amd64、模块自动加载、制镜、
内核布局和发布共八组测试，168 项全部通过。两项按环境跳过的测试单独补跑，
真实 ISO 预检映射现有 host APK 和 unsquashfs，历史布局迁移测试使用
`M11_TEST_V1=build_dir/kernel-tree` 中的第 98 代清单。
`test-amd64-upgrade.py` 在临时用户命名空间内使用正式客户端和第 106 代包，
制包与建索引使用 host APK。保护缺失、混合依赖、模拟、迁移和重复升级检查均通过。

## VM 启动

- 用 OVMF 从正式 ISO 以 USB 方式启动，离线安装基础系统到 NVMe，使用 ext4
  overlay。冷启动后客户端通过 DHCP、LuCI HTTPS 登录和 SSH 检查。
  failsafe 中挂载并写入 overlay 后成功恢复正常启动。
- 正式 EFI 镜像通过 `scripts/test-image-network.py` 的九项检查，覆盖 systemd、
  路由服务、WAN 和 LAN DHCP、DNS、NAT、LuCI 与 ubus。外部模块用配套头文件
  编译，加载和卸载通过。
- 在该镜像的临时写层上冷启动两次。第二次启动前，在
  `/etc/modules-boot.d/` 放入断链模拟日志中的场景。两次 `dmesg` 均无
  `kmodloader:`。六个模块命令指向 `/usr/sbin/kmod`，e1000、virtio_net 和
  nf_conntrack 均已加载。为 e1000 生成的 amd64 引导归档使用 modprobe。
- 从上一版 ISO 安装并按[旧设备迁移步骤](native-kernel-m12.md#legacy-module-loader)
  升级。另在克隆盘内安装原签名 `7.3.8-92-openwrt`，还原与路由器逐个摘要
  匹配的 291 份规则。用 GRUB 单次启动第 92 代，确认从保存目录加载规则，
  e1000、VFAT、两种 NLS 模块、ext4、SSH 和 WAN 正常。下次启动自动返回第 106 代，
  systemd 模块服务正常，旧规则目录未启用。VM 未模拟两种硬件监控芯片，
  旧内核报告 it87 和 nct6775 未加载。

## 发布和路由器

1. 实机保留第 92 代救援入口，首次发布预检按预期拒绝。从冻结批次取签名包，
   先备份配置、APK 数据库、旧包、救援规则和引导文件。用原客户端显式
   `apk add kmodloader-compat`，同时升级 `ubox` 和 `systemd-openwrt`。
   world 从 390 项增至 391 项，仅新增兼容包。此步无需 `--upgrade`。
2. 对同一冻结目录重新执行 dry run 和正式发布。预检、实机基线复查和内核复用
   检查均通过。1,631 个候选 APK 中，相比上一批新增一个包、更新 16 个版本，
   其余 1,614 个文件哈希不变。两个已签名索引通过验签。通过 HTTP 下载的
   2,273 个用户态和 40 个内核仓库文件分别与发布清单一致。
3. 实机在线模拟与发布回执的 13 个包名、版本和摘要一致。执行 `apk upgrade`
   后核对本次两笔事务涉及的 16 个已安装包及 307 个文件路径。六个本地文件
   沿用原有内容，九个首次启动脚本在升级前后都已移除，未新增差异。
   `base-files` 为 `1801.25.74719~1654b9046f`，系统版本信息匹配签名包。
   另有一笔独立桌面应用更新，未计入本批。复查升级计划为零变更、零阻塞。
4. 单独重启仍在使用旧库的 `blockd`，验证新库映射和挂载 ID。SSH、LuCI 登录页、
   LAN、WAN、DNS 和 systemd 状态正常。UCI 差异为空，保护事务已确认。
   `needrestart` 未列出待重启服务，Podman 和 passt 的覆盖限制与之前一致。

实机未重启或刷写 ROM。第 106 代仍是运行中的默认内核，第 105 代为回退，
第 92 代为救援。三者均通过 `kernelctl verify`。引导文件、救援规则、账号、
UCI 文件和只读 ROM 的启动程序摘要不变。旧 ROM 在挂载 overlay 之前运行
原有加载器，本次启动已有的 44 条打开失败日志仍在。消除早期日志需更换完整镜像。
