# Intel HuC on Gen9–Gen11 GPUs

Mainline i915 leaves GuC and HuC off on every GPU before Gen12, so Skylake
through Ice Lake / Jasper Lake (e.g., an N5105 Gen11 host) boot without the
HuC media microcontroller. Their low-power VDENC encoders need HuC for
bitrate control, which VA-API encoders such as Sunshine, GNOME Remote
Desktop, and KDE Plasma KRdp use. Without it, `VAEntrypointEncSliceLP` encoding
is missing or limited to constant QP. (Gen12+ hosts such as Raptor Lake-P are
untouched by this patch and keep their upstream defaults.)

`target/linux/x86/patches-7.4/992-drm-i915-load-huc-on-gen9-11.patch` changes
only the driver's default (`enable_guc=-1`):

| Graphics version | Upstream default | With this patch |
| --- | --- | --- |
| < 9 | `0` | `0` (unchanged) |
| 9–11 | `0` | `2`: load GuC only to authenticate HuC; submission stays on execlists |
| 12+ (TGL, RKL, ADL, RPL, MTL, DG2…) | per platform | unchanged |

It is adapted from coolsnowwolf/lede `x86/patches-6.18/992-enable-intel-guc.patch`,
which also turned on GuC *submission* for Gen11; upstream does not support
that, so it is not carried. An explicit `i915.enable_guc=` value still
overrides the default. The [kernel patch review](mainline-kernel-patch-review.md)
lists the patch with the other local Linux 7.4 changes.

The i915 profile selection pulls in `i915-firmware-guc` and `i915-firmware-huc`
(about 10 MB compressed together, every platform's blobs) next to
`i915-firmware-dmc`. If the firmware is missing, i915 logs that GuC is
uninitialized and keeps running without it, as before.

## Deployment

The patch changes the kernel, so it needs a new kernel generation; do not
rebuild a published generation with plain `make`:

```sh
python3 scripts/build-and-publish.py build-only -j12 V=s
./scripts/publish-changed-feeds.sh --dry-run
```

The amd64 group ships i915 in `linux-modules-<release>`. Verify that
both firmware packages are installed separately. The new driver default
takes effect after booting the new kernel.

## Check on the device

```sh
dmesg | grep -iE 'guc|huc'
# On a Gen9-Gen11 host (e.g. Jasper Lake), expect ehl_guc/ehl_huc loaded,
# "HuC: authenticated" and "GuC submission disabled"
cat /sys/kernel/debug/dri/*/gt*/uc/huc_info 2>/dev/null | head
vainfo 2>/dev/null | grep -E 'EncSliceLP'
```

`/sys/module/i915/parameters/enable_guc` keeps showing `-1`; the driver
resolves the default per device.

## Recovery

To return to the upstream behaviour, boot once with `i915.enable_guc=0`
added to the kernel line in GRUB (`e` on the entry). To make it persistent,
set `options i915 enable_guc=0` in `/etc/modprobe.d/i915-guc.conf`
for amd64. Older OpenWrt generations using kmodloader also read
`/etc/modules.conf`. Check for existing overrides before editing either file.

The previous kernel generation stays available as the GRUB fallback.

See [the validation record](i915-huc-validation.md).
