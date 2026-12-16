# Native publication records before M16

> **Archived for reference only.** Commands and paths below belong to the original environment.
> Do not run them in a current checkout or against a live destination. See [native builds](../../local-build.md) and [publication](../../lan-apk-feeds.md).

## Native first-release validation

On 2026-12-07 the build host published `7.3.8-92-openwrt` as batch
`native-tnr4jpwi`. The frozen ISO passed a fresh offline installation
with 1,526 packages and guest DHCP, LuCI HTTPS and SSH checks. The
physical router fetched both signed indexes, and its coordinated
upgrade simulation passed with zero changes. After the confirmed LAN
DNS and source change, nginx recorded HTTP 200 for the router's
`colrm-2.42.2-r1.apk` download. The package count moved from 1,526 to
1,527, the command returned the expected output, and the kernel remained
at generation 92. The succeeding release is the baseline-upgrade test
candidate.

## Native GCC kernel publication on 2026-12-10

Batch `native-f1uy0gne` advanced the feed from generation 94 to 95. The
physical router passed the upgrade simulation while running generation 93
and subsequently booted `7.3.8-95-openwrt`. The release coordinator verified
both signed indexes before promotion, and their HTTP-served copies matched
the published hashes. [Build and physical boot record](../native/native-kernel-build-plan.md#第-95-代正式发布与实机启动2026-12-10)

## Native upstream-sync publication on 2026-12-10

Batch `native-h6v1dh0s` published the OpenWrt, packages and Passwall LuCI
sync as `7.3.8-96-openwrt`. The SPI patch removal and TPM TIS package split
required one Track 1 build with 304 signed APKs and 278 kmods. Both
revision retries reused that generation. The M2 inputs, LLVM and Rust
build stamps and 50 toolchain APK identities matched the pre-build state.

The kernel sequence also invalidated the GRUB PC, EFI and userspace build
stamps. Rebuilding them took about 126 seconds in total and produced the
same APK and boot-file hashes. Lua 5.1 and 5.4 share a native build state
directory and took about six seconds to rebuild during the last retry.

The release reserved new revisions for 17 userspace APKs. The six optional
systemd service packages now pin the effective `systemd=262-r3` release.
The exact frozen disk image passed 11 UEFI QEMU checks, including TPM 2.0,
Passwall and the rebuilt userspace packages. The router passed the
coordinated upgrade simulation while running generation 95. Both HTTP
indexes verified against the signing key and matched the promoted hashes.

## Native generation 97 publication on 2026-12-11

Batch `native-gs2ebmiv` published the OpenWrt and feed sync with
`7.3.8-97-openwrt` and 52 new userspace APK identities. The candidate
retained the published bytes of 164 same-version APKs, including seven M2
outputs from the separate host GCC build validation. The updated upstream
Wi-Fi scripts shipped as `wifi-scripts 1.0-r3`.

UEFI QEMU booted the exact frozen disk image and verified systemd, PAM
OpenSSH, mac80211 and Realtek module loading, hostapd, and WireGuard watchdog
start and stop. The installer ISO was built from the same signed index.
The physical router passed both publication simulations while running
generation 96. Both HTTP indexes verified against the signing key and
matched the promoted hashes. The router still ran generation 96 after
publication.

## Native amd64 publication on 2026-12-14

Batch `native-zy_qit6a` published `7.3.8-105-amd64`. It supersedes
`native-ch6e7hz0` and keeps the generation 98 and 99 images available
for rollback. The candidate contained 1,630 signed APKs and retained
the existing published bytes for 133 same-version identities. Compared
with the previous active release, it introduced 83 userspace APKs, the
seven-package Linux group and wireless-regdb. The channel includes the
`kmod` utilities and no individual `kmod-*` drivers. See the
[upgrade and VM results](../../native-kernel-m12.md#generation-105-validation)
before migrating a legacy device. The physical router ran generation 99
and passed the coordinated upgrade simulation with 81 planned changes.
Publication did not install the upgrade on the router.

Verifying the two signed indexes alone missed HTTP 403 responses for
15 kernel-channel APKs. They had inherited `user_tmp_t` from the frozen
bundle. Restoring the configured `httpd_sys_content_t` file contexts
left the package hashes intact. All 2,168 userspace and 35 kernel-channel
downloads then matched the published hashes. The publisher now copies
the file contents into the feed directory with mode 0644, preserving
the destination's SELinux labeling. An isolated replay from the temporary
bundle reproduced the signed kernel index and served-file labels.

## Follow-up releases on 2026-12-14

The physical router subsequently adopted generation 105, with 99 as
fallback and 92 as rescue. Batch `native-sl3kwz46` updated eight identities
including the [boot and audio fixes](../../native-kernel-m12.md#follow-up-boot-policy).
Batch `native-jd5rrze9` updated only [base-files](../../base-files-upgrade.md).
Both reused generation 105 and passed the router preflight. The active
software selection on a device also depends on its installed packages and
APK world constraints.

## Native generation 106 publication on 2026-12-15

Batch `native-m6keu7xp` replaced `native-p1xv_cyi` with Linux
`7.3.9-106-amd64` and userspace built at `77fc6b9fe4`. The coordinator
retained 51 reviewed signed files. It added 78 userspace versions and
seven kernel APKs. The kernel channel kept generations 99, 105 and 106.
The router simulation planned 55 changes, reported no blockers and passed
the baseline recheck. The router was not upgraded.

Both signed indexes and all 2,256 userspace and 39 kernel-channel APKs
matched the published SHA-256 values over HTTP. See the
[M14 and M15 release checks](../../native-build-m14-m15-release.md) for the
frozen package selection, media checks and build reuse results.

## Loader split on 2026-12-15

Batch `native-1hapyeuq` replaced `native-m6keu7xp` and reused generation 106.
New amd64 media exclude the loader. The physical router retained a generation
92 rescue kernel, so it received `kmodloader-compat` before promotion and the
remaining 13 upgrades from the published feeds. See the
[media, recovery boot and router checks](../../native-kmodloader-validation.md).
