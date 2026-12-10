# 可复用的设备配置

通过 SSH 只读对比运行配置、只读根 `/rom`、APK 提供的 `.apk-new` 和仓库默认值。

## 登录终端与 SSH

运行设备为登录终端指定了 `en_US.UTF-8`。镜像采用 `C.UTF-8` 作为通用回退，
在 glibc locale 已安装且 `LANG`、`LC_ALL` 未设置时生效。管理员可在自己的
登录配置中指定 `en_US.UTF-8`，继续使用英语地区格式。

设备通过普通管理员账号和 `sudo` 管理。仓库保存了禁用 SSH root 直登的可选片段，
使用步骤见 [OpenSSH 管理文档](systemd-sshd.md#sign-in-as-a-regular-administrator)。

## 桌面设备的调优参数

- **zram 压缩。** 设备正在使用 `system.@system[0].zram_comp_algo='lz4'`。选用
  LZ4 前，用 `cat /sys/block/zram0/comp_algorithm` 确认内核支持。省略
  `zram_size_mb` 时，`zram-swap` 按约一半物理内存确定设备大小。
- **桌面模式。** Plasma 设备使用 `desktop.main.mode='1920x1080'`。显示器支持该模式时
  可沿用。自动选择显示器首选模式时使用 `preferred`。

各设备自行维护网络地址、挂载 UUID、服务凭据和硬件调优值。
