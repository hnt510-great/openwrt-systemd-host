# 发布前由本地 AI 选择 VM 测试

在[冻结候选批次](lan-apk-feeds.md#jenkins)之后、运行 `submit-candidate.sh` 之前，
由了解这次开发过程的本地 AI 评估风险，写出用例和理由。Jenkins 校验并执行计划，
通过后进入正式发布。源码推送和普通本地构建不触发这个流程。提交候选、启动发布任务和
升级设备各自遵循已有授权范围。

## 判断范围

1. 确认当前正式批次和候选摘要。读取正式批次的 `manifest.json`、`current/manifest.json`
   和 `kernel-manifest.json`，对照候选的 `manifest.json`、`image-manifest.json`、
   `effective.config` 和冻结仓库。检查新增、替换、保留和移除的 APK，以及镜像中实际安装的版本。
2. 从正式批次开始，梳理所有累计行为变化，包括 feeds、配置和间接依赖。结合开发目的、
   测试记录、实际代码及历史回归，追踪启动顺序、升级路径、共享库或服务消费者受到的影响。
   Git 历史可用作证据。不要按文件名、路径正则、提交标题或最后一次提交自动分配用例。
   旧批次可能没有 `git_commit`，此时以正式产物和可核实的构建记录为依据。
3. 逐项说明要验证的行为、能观察该行为的用例和舍弃其他相关用例的理由。
   同一个包的文案调整与启动时策略加载变更可能需要不同的检查。判断不清、影响广泛或
   用户要求全量时，选择所有适用用例。缺少硬件、客户端或专用数据时单列覆盖缺口，
   继续遵守[专项验收要求](publication-readiness.md)。
4. 用冻结清单预览计划。核对实际用例和共享的访客检查，再向用户说明选择、理由和剩余风险。
   不要在计划中写入凭据、原始终端日志、私人配置或命令。

## 用例目录

| 用例名 | 覆盖行为及适用条件 |
| --- | --- |
| `network-smoke` | 必跑。客户端、路由器、WAN 端分别启动，检查 DHCP、DNS、NAT、LuCI 和 ubus。装有 passt 与 openwrt-podman-rootless 时另测 rootless pasta。装有 amd64 头文件、gcc、binutils、make 和 kmod 时编译、检查、加载并卸载外部模块 |
| `services` | 共用基础 VM，检查 systemd 服务，有 hostnamed 时检查启动就绪 |
| `virtualization` | 共用基础 VM，检查 libvirt，并按安装情况检查驱动、virt-manager、SPICE 和嵌套虚拟化 |
| `pppoe` | 三机验证拨号、LAN 客户端通过 DNS 访问接入端及 NAT。需要 PPPoE 模块及测试端 APK |
| `apk` | 中断 APK 事务后离线恢复，从另一台 VM 确认管理服务可用。需要 apk-transaction-guard |
| `kernel` | 切换和回滚内核，每次启动后从另一台 VM 验证 DHCP、SSH、LuCI。需要 openwrt-kernel-upgrade 和另一套签名内核 |
| `plasma` | 原生 Plasma 启动，独立客户端建立一次 RDP 会话并收到图像更新和桌面剪贴板标记 |
| `iso` | 光盘安装一次，使用 BIOS、SATA、Btrfs 和静态 WAN，检查首次启动、管理和转发 |
| `components` | USB 离线安装一次，使用 UEFI、VirtIO、XFS 和 DHCP，检查完整桌面、GNOME 与 Plasma 切换、管理和转发 |

全量发布最多执行 7 个独立驱动，`services` 和 `virtualization` 复用基础 VM。
安装只跑 `iso/b` 和 `components/full_desktop`。需要验证 GNOME 或会话切换时选择
`components`。daed 专项、UCI 多轮恢复、独立 KDE 安装、其余安装组合、救援重启、
PPPoE 重拨和桌面应用细节保留在独立脚本中，发布计划不接受这些专项。
旧计划如包含已移除的名称，需按新目录重新选测。详见[运行环境及数据要求](../scripts/tests/README.md#run-vm-tests)
和[用例注册表](../scripts/native_build/vm_plan.py)。

## 发布并行度

Jenkins 在同一个任务内使用 `-j3`，本地默认 `-j1`。并发只改变调度，选测范围和
网络凭证要求保持不变。两种并行配置都给宿主机预留 6 GiB 内存。

| 队列数 | 启动要求 | 同时运行上限 | 队列顺序 |
| --- | --- | --- | --- |
| 3 | 16 线程、可用 24 GiB、1 分钟负载不超过线程数减 12 | 16 vCPU、18 GiB、8 台 | kernel → apk，components → pppoe，network-smoke → plasma → iso |
| 2 | 12 线程、可用 20 GiB、1 分钟负载不超过线程数减 8 | 12 vCPU、14 GiB、6 台 | kernel → apk → components，network-smoke → iso → plasma → pppoe |

启动时逐级降到可用的并发数，必要时串行。每次接续任务前复核内存和并发上限，
两种安装互斥。查看 `vm/vm-tests/summary.json` 中的 `lanes`、`running`、`timings`
可核对实际并发。任一驱动或必需凭证失败时停止派发，取消在跑的其他组并阻止发布。

## 网络测试的双机要求

每条网络链路至少连接两台独立启动的 VM。路由转发采用独立的 LAN 客户端、路由器和
WAN 服务端，PPPoE 使用独立接入服务器。宿主机只提供隔离的虚拟网线和测试控制。
Jenkins 在独立网络命名空间中运行所有驱动，只有命名空间内部的回环接口可用。
安装盘及组件测试从 LAN 客户端访问新装系统，再经该系统访问第三台 VM，
由对端核对 NAT 后的来源地址。桌面测试中，宿主机上的 Xvfb 和 FreeRDP
负责图形交互，客户端 VM 通过独立接口接收会话，发起到桌面的 TCP 连接并校验 X.224 握手。

用例在协议断言前后采集两端内核启动 ID 和网卡计数。结果保存在
`vm/vm-tests/summary.json` 的 `results[].network_links` 中。
每个已选择的用例必须交齐注册表中的链路记录。两端同源、任一端在测试时重启、
没有双向流量或缺少记录都会失败。同一次转发的 LAN 和 WAN 必须连接同一路由器和不同对端。
本地探针分别报告结果，完成后共用一次 `services` 链路检查。客户端检查 SSH，
有 libvirt 探针时同时确认管理端口未开放。内核切换和回滚须提供不同的启动记录。
新增用例时同步更新 `NETWORK_LINKS`、驱动和测试。
修改规则后需同步主机的 Jenkins 启动器及 `native_build/vm_plan.py`。

`pasta-forward-guest.py` 由冻结镜像中的已安装包决定，跟随必跑的网络检查。
独立 LAN 客户端建立三次连接，每次接收并校验 32 MiB 数据，核对命名空间内的 TCP MSS、
路径 MTU 和 LAN 实际收发量。用时只作诊断。Jenkins 会独立核验该结果和所有链路记录。

## 写出计划

将 `candidate` 指向本次冻结目录，先取得两个绑定值并预览全量用例。以下命令不会启动 VM。

```sh
sha256sum "$candidate/manifest.json"
readlink /srv/openwrt-feeds/public/active
python3 -B scripts/tests/run-host-tests.py --gate vm --frozen "$candidate" --suite all --list
```

将 JSON 保存到冻结目录之外。AI 串行操作时复用 `plan=logs/ai-native-current/vm-test-plan.json`，
写入前确认父目录存在。每次都核对当前冻结包摘要和发布基线，变化时重新生成计划。
提交后保留 Jenkins 收到的批次记录。使用 UTF-8，最大 64 KiB。
下面假设只改变了拨号配置，提交前应替换摘要、批次名和判断内容。

```json
{
  "schema": 1,
  "mode": "selected",
  "manifest_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "baseline": "releases/native-example",
  "risk": "medium",
  "summary": "只调整 PPPoE 拨号配置",
  "cases": ["network-smoke", "pppoe"],
  "reasons": {
    "network-smoke": "确认路由器启动和基础转发正常",
    "pppoe": "确认拨号成功且客户端能访问接入端"
  },
  "excluded": {
    "upgrade": "升级工具和内核没有变化",
    "desktop": "本批次为路由镜像，没有桌面组件"
  }
}
```

- `baseline` 使用链接原始目标，保留 `releases/` 前缀。`manifest_sha256` 为小写十六进制。
  `risk` 可取 `low`、`medium` 或 `high`，仅供审阅。
- `selected` 需要非空、不重复的用例名列表，`reasons` 为每项给出解释。
  `excluded` 记录未选的用例或整组的理由，无需排除时写 `{}`。省略基础用例时门禁自动补入。
- 需要归档全量理由时用 `"mode": "all"`，只保留示例中的前六个字段。
  也可直接使用 `submit-candidate.sh "$candidate" --all`。省略选项同样清除该候选之前的计划。

## 预览、提交与核对

```sh
python3 -B scripts/tests/run-host-tests.py --gate vm --frozen "$candidate" --plan "$plan" --list
./scripts/submit-candidate.sh "$candidate" --plan "$plan"
```

`--plan` 与 `--suite` 互斥。提交脚本会再次预览，将计划单独保存为
`/srv/openwrt-ci/incoming/<name>.vm-test-plan.json`，打印 Jenkins 候选名称。
启动 [openwrt-release](lan-apk-feeds.md#jenkins) 才请求正式发布。

- Jenkins 使用已部署的校验代码，固定本轮所用的正式批次，将有效选测计划只读挂载给候选提交的执行器。
  缺少计划、摘要不匹配或基线已改变时运行全量。格式非法、空选、未知用例和显式要求却不适用的用例会报错。
- 在 `/var/lib/openwrt-ci/logs/<number>/` 对照 `vm-test-plan.json`（如有）、
  `summary.json` 的 `plan_decision`、`vm_mode`、`required_results` 和
  `vm/vm-tests/summary.json` 的实际结果。区分未选、镜像不适用与测试失败。
  必跑结果缺失、重复、跳过或失败都会阻止发布。选测后正式批次改变时，发布锁内的检查会拒绝切换，
  应重新评估并运行门禁。
- 改动计划协议或用例目录时，同步更新候选源码和 `/opt/jenkins/openwrt` 下的受信任部署。
  老版本执行器使用全量入口，支持 `--plan` 的候选才能执行精确选测。
