# Full cone NAT (NAT1)

firewall4 can masquerade IPv4 UDP with endpoint-independent mapping and
filtering (RFC 4787, "full cone" or NAT1). Once a LAN host has sent from a
UDP port, any remote host can reach that host through the router's external
port, which games, VoIP and peer-to-peer applications use for direct
connections. The feature is backported from coolsnowwolf/lede and ported to
Linux 7.4. It is **off by default**.

## Enable

In LuCI, open *Network → Firewall* (`luci/admin/network/firewall`), tick
**Enable full cone NAT** under *General Settings* and click *Save & Apply*.
The checkbox writes `fullcone='2'` when ticked and removes the option (the
same as `0`) when cleared; it is shown only on firewall4 systems. Any other
value, such as a leftover `fullcone='1'`, shows as unticked and is removed the
next time that page is saved.

From the shell:

```sh
uci set firewall.@defaults[0].fullcone='2'
uci commit firewall
fw4 reload
```

`fw4 reload` enables fullcone rules and `nft list ruleset` shows
`meta nfproto ipv4 masquerade fullcone` in `srcnat_wan`. Disable with
`fullcone='0'` (or delete the option) and reload. Changing the mode does not
affect connections that are already tracked.

## Installing on a router

1. Check the [amd64 kernel inputs](native-kernel-m12.md) and the effective
   Linux configuration for `CONFIG_NF_NAT_MASQUERADE_FULLCONE=y`. A change
   to the Linux build requires a new kernel generation. Inspect the decision
   with `./scripts/build-and-publish.sh --explain-kernel`.
2. Use `python3 scripts/build-and-publish.py build-only -j16 V=s` to build.
   Follow the [host publication workflow](lan-apk-feeds.md) after authorization.
3. For the separately authorized device upgrade, [simulate the transaction](apk-upgrade-preflight.md).
   If installing a new kernel, reboot into the trial and confirm it with
   `kernelctl check`. See [kernel upgrades](kernel-upgrade.md).
4. Enable full cone NAT as described above.

The userspace packages are safe on the old kernel: fullcone is off by default,
and an old kernel ignores the `fullcone` attribute and masquerades normally.

## Options (`config defaults`)

| Option | Values | Meaning |
| --- | --- | --- |
| `fullcone` | `0` | Ordinary masquerading (default). |
| | `2` | Broadcom-style full cone: `masquerade fullcone` on IPv4; UDP gets full cone, TCP and other protocols are masqueraded as usual. |
| | `1` | Not supported (out-of-tree `nft_fullcone` is not carried); fw4 warns and falls back to ordinary masquerading (`0`). |

## How mode 2 works

- The kernel (`target/linux/generic/hack-7.4/982-…`, `983-…`) adds a
  `BCM-NAT` conntrack helper that is registered while a masquerade user
  (nft or iptables) is loaded.
- The first UDP flow of an internal `address:port` picks an external port,
  keeping the internal port when it is free and otherwise the next free port
  of the same parity, and installs a permanent expectation for
  `external-address:port` from any remote host. Later flows from the same
  internal endpoint reuse the port.
- An unsolicited packet from any host to that port matches the expectation
  and is forwarded to the internal endpoint; no port forward is needed. The
  mapping lasts as long as the first flow's conntrack (UDP timeouts, refreshed
  by traffic).
- If no port is free, the helper is unavailable or the expectation table is
  full, the flow is masqueraded normally rather than dropped.

## Operational notes

- **Exposure.** Any internet host can send UDP to an active mapping. This is
  the point of NAT1, but it is weaker filtering than the default
  port-restricted behaviour. The `wan` input/forward policies still apply to
  everything else.
- **Expectation limit.** Each active internal UDP endpoint uses one
  conntrack expectation. Check `sysctl net.netfilter.nf_conntrack_expect_max`
  (the kernel default is four times the expectation hash size, often only a
  few thousand); when it is reached new endpoints silently fall back to
  ordinary masquerading. Raise it if needed, for example
  `echo 'net.netfilter.nf_conntrack_expect_max=16384' > /etc/sysctl.d/90-fullcone.conf`.
- **Flow offloading.** Software and hardware flow offloading skip conntracks
  with a helper, so the flow that creates a mapping stays on the slow path.
  Later flows that reuse the mapping can still be offloaded.
- **Inspection.** `cat /proc/net/nf_conntrack_expect` (as root) lists
  mappings as `PERMANENT BCM-NAT` entries with the external port in `dport`.
  Do not rely on a `helper=` field in `/proc/net/nf_conntrack`.
- **Proxies.** Traffic that passwall (or another tproxy) intercepts never
  reaches the router's masquerade, so it gets the proxy's NAT behaviour, not
  full cone. Only directly routed UDP uses the router's mapping.
- **Upstream NAT.** If the WAN address is private (carrier-grade NAT), the
  NAT type seen from the internet also depends on the ISP's NAT. Check with a
  STUN NAT-type test from a LAN host, using a server that is routed directly.
- **Older kernels.** Userspace runs on a kernel without patch 983, but the
  kernel ignores the `fullcone` attribute there and masquerades normally.
  Install the matching kernel generation before relying on NAT1.

## Not carried from LEDE

- `hack-6.18/984-netfilter-reserve-unconfirmed-nat-tuples.patch` adds a global
  lock and allocation to every NAT setup on the router; mainline resolves the
  race it targets when the conntrack is confirmed.
- The `fullconenat-nft` (`kmod-nft-fullcone`) module and the
  `952-…conntrack-events…` hack it needs for chained conntrack notifiers;
  without that hack it would take the single conntrack event notifier slot.
- LEDE's firewall4 default of `fullcone 1` and its `flow_offloading`
  defaults.

## Sources

| Component | Change |
| --- | --- |
| Kernel | `hack-7.4/982-netfilter-add-bcm-fullcone-masquerade.patch` (ported to the refcounted helper API; LEDE 982 + 985; adds `CONFIG_NF_NAT_MASQUERADE_FULLCONE`), `983-netfilter-nft_masq-add-fullcone-attribute.patch` (LEDE 983) |
| Kernel config | `CONFIG_NF_NAT_MASQUERADE_FULLCONE=y` is the patch default when `NF_NAT_MASQUERADE` is enabled. Verify it in the generated amd64 kernel `.config`. The legacy build sets it in `target/linux/generic/config-7.4`. |
| libnftnl | `002-libnftnl-add-masquerade-fullcone-flag.patch` |
| nftables | `103-nftables-add-masquerade-fullcone-flag.patch` |
| firewall4 | `001-firewall4-add-brcm-fullcone-mode.patch` (Broadcom `fullcone=2` only, shipped disabled) |
| LuCI | `feeds/luci` commit `51551b1c9c` (`luci-app-firewall` `view/firewall/zones.js`: *Enable full cone NAT* checkbox, with zh_Hans/zh_Hant strings), mirrored in `patches/feeds/0057-luci-local-snapshot.patch` (`configs/feed-mirrors-snapshot.json`); test `scripts/tests/test-luci-firewall-fullcone.js` |

See the [validation record](fullcone-nat-validation.md).
