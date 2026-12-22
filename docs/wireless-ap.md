# Wireless access point

The x86_64 router (Beelink EQ, Raptor Lake-P) has an onboard Intel Wi-Fi 6
AX101 CNVi module (`8086:51f1`, subsystem `8086:0244`, RF `HR1 B3`). The
fragment `configs/wireless-ap.config` selects what it needs to run as an
access point bridged into `lan`, plus management tools:

| Package | Purpose |
| --- | --- |
| `iwlwifi-firmware-ax101` | `iwlwifi-so-a0-hr-b0-89.ucode`; without it iwlwifi binds but creates no `phy` |
| `wpad-mbedtls` | hostapd and wpa_supplicant (WPA2/WPA3/SAE), matching the tree's mbedtls ustream |
| `iwinfo` | `iwinfo` CLI: status, association list, scan |
| `hostapd-utils` | `hostapd_cli` |
| `luci-app-wifischedule` | LuCI *Services → Wifi Schedule* (pulls `wifischedule` and its zh-cn translation) |

With [amd64](native-kernel-m12.md), the Linux tree supplies iwlwifi,
mac80211 and cfg80211. The signed wireless database, firmware, `wifi-scripts`,
`hostapd-common` and `rpcd-mod-iwinfo` remain separate. Check the country,
channel flags and firmware logs on the actual device.
Validation: [wireless-ap-validation.md](wireless-ap-validation.md).

## Native build and release checks

[Merge the fragment](local-build.md#叠加功能片段) `configs/wireless-ap.config`
into the chosen base profile. Check that the wireless packages and firmware
are selected. Use the same profile in the same shell for the kernel decision
and the package build.

```sh
./scripts/build-and-publish.sh --explain-kernel NATIVE_CONFIG="$profile"
python3 scripts/build-and-publish.py build-only --rolling -j16 NATIVE_CONFIG="$profile"
```

The kernel phase supplies the selected firmware. A firmware-only refresh
can reuse verified Linux assets. A change to Linux build or packaging
inputs needs a new generation. Use a full build without `--rolling` for media.

Preview the signed outputs with `./scripts/publish-changed-feeds.sh --dry-run`.
Review the entire batch before [authorized publication](lan-apk-feeds.md).
The device steps below require separate authorization.

## Router setup

```sh
apk add iwlwifi-firmware-ax101 wpad-mbedtls iwinfo hostapd-utils luci-app-wifischedule
modprobe -r iwlmld iwlmvm iwldvm iwlwifi && modprobe iwlwifi   # or reboot
/etc/init.d/wpad enable && /etc/init.d/wpad start
```

Installing `wpad-mbedtls` does not start it. Until the `wpad` rc script runs,
`ubus call network.wireless status` shows `radio0` as `pending` and no
`hostapd.*` ubus object exists. Under native systemd it runs as
`openwrt-wpad@hostapd.service` and `openwrt-wpad@supplicant.service`.

Once the phy exists, `wifi-scripts` writes a disabled, open `radio0`
(`band 5g`, `channel 36`, `HE80`) into `/etc/config/wireless`. The example below uses the tested Singapore settings. Check the radio and
interface section names, use the local country code and substitute your own
SSID and passphrase. Run as root over a wired connection.

```sh
uci-history --json begin --timeout 300 --note 'enable wireless AP'
uci set wireless.radio0.band=2g
uci set wireless.radio0.channel=6
uci set wireless.radio0.htmode=HE20
uci set wireless.radio0.country=SG
uci set wireless.default_radio0.ssid=...
uci set wireless.default_radio0.encryption=sae-mixed
uci set wireless.default_radio0.key=...
uci set wireless.default_radio0.ieee80211w=1
uci delete wireless.default_radio0.disabled
uci commit wireless && wifi reload
uci-history --json status
iwinfo
```

Check that the management connection still works and a wireless client can
associate, obtain a LAN address and resolve names. Then run
`uci-history --json confirm`. If a check fails, use `uci-history --json abort`
or let the timer roll back the change.

LuCI shows the radio under *Network → Wireless*. That menu entry depends on a
`wifi-device` section existing, and LuCI caches its menu, so delete
`/tmp/luci-indexcache.*` if it does not appear after setup. The AP is not a
separate entry on *Network → Interfaces*: `phy0-ap0` is a port of `br-lan`
and appears in the `lan` device and on the *Devices* tab.

## 5 GHz is not available for AP mode

The AX101 is a self-managed regulatory device (Intel LAR). `iw reg get`
shows `phy#0 (self-managed) country 00` regardless of `radio0.country`, and
every 5 GHz rule carries `PASSIVE-SCAN`; hostapd reports
`Frequency 5180 (primary) not allowed for AP mode, flags: ... NO-IR` and the
AP stays `DISABLED`. The `IR-CONCURRENT` rules only relax `NO-IR` for P2P-GO
and station/TDLS interfaces (`cfg80211_ir_permissive_chan`), not for AP mode.

The tested firmware used API 89. Check the loaded version after upgrading.
For 5 GHz AP operation use hardware and firmware that support it under the
local regulatory domain. Check driver availability in the common kernel and
install matching firmware before choosing a replacement such as an M.2
MT7922 (the E-key slot must carry PCIe), a USB
MT7921AU or a USB MT7612U.

The radio supports one AP (`#{ AP, P2P-client, P2P-GO } <= 1`) alongside at
most one managed interface on the same channel.

## Operation

```sh
wifi down | wifi up | wifi reload
iwinfo phy0-ap0 info
iwinfo phy0-ap0 assoclist
hostapd_cli -i phy0-ap0 status
hostapd_cli -i phy0-ap0 all_sta
ubus call network.wireless status
```

With no associated stations, the AP reports no signal quality and *Status →
Overview* shows the grey `signal-000-000.svg` badge; that is expected.
The overview used to rebuild every section on each poll (default 5 s), which
made that badge blink. `feeds/luci` commit `7aa3995f1e` changed the LuCI status
view to replace only the top-level nodes
whose markup changed, so the radio box stays in place while the station list
is rebuilt. Test: `node scripts/tests/test-luci-status-redraw.js`.

Wifi Schedule is installed disabled (`wifi_schedule.@global[0].enabled='0'`).
Keep its "unload modules" option off on this card: unloading iwlwifi forces a
firmware reload on every resume.

## Recovery

`uci-history` reverts an unconfirmed wireless change automatically after the
timeout. To turn the AP off, set `wireless.default_radio0.disabled=1` and run
`wifi reload`, or run `wifi down`. Removing `wpad-mbedtls` stops all AP and
supplicant operation; the firmware package can stay installed.
