# Updating base-files

Refresh the matching signed feeds, then inspect the live world and solver.
The OpenWrt glibc runtime is named `libc`. A dependency such as `gcc` may
be installed without appearing in world.

```sh
sudo apk update
grep -E '^(base-files|libc|gcc)([<>=~@]|$)' /etc/apk/world
apk policy base-files libc gcc
sudo apk upgrade --simulate
sudo apk upgrade --simulate base-files
```

A plain name follows compatible updates from the configured indexes.
An exact version (`base-files=VERSION`) or direct-file checksum constraint
(`base-files><…`) can cause even a targeted upgrade to skip a newer APK.
Back up `/etc` and `/usr/lib/apk/db` privately before installing. After
reviewing the plan, use `sudo apk upgrade base-files` for an unrestricted
selection. To replace an existing base-files pin with the package name,
review and apply the following targeted transaction.

```sh
sudo apk add --simulate --upgrade base-files
sudo apk add --upgrade base-files
grep '^base-files' /etc/apk/world
apk list --installed base-files
cat /usr/share/doc/openwrt/system-description.md
sudo kernelctl check
```

Avoid adding dependency-only packages to world. Preserve repository tags,
unrelated constraints and protected kernel identities. Verify SSH, LuCI,
interfaces and local configuration after installation.

## Building the package and images

The version includes the checkout commit count and HEAD hash. Commit
the source change locally before building. Before submitting a
[release candidate](lan-apk-feeds.md#jenkins), confirm that the exact build
commit passed [source CI](../scripts/tests/README.md#daily-pushes) and landed
on the protected branch. The embedded OpenWrt revision may use
a merge base. Compare the installed package version and file hashes with
the signed APK. The build expands `@OPENWRT_FEATURES@` in
[the system description](../package/base-files/system-description.systemd.md).

The combined image and offline installer select exact base-files and libc
versions during assembly. Both use `scripts/apk_world.py` to remove exact
build constraints for `base-files`, `libc` and `gcc` from the generated world
while keeping the original package selection. This does not edit existing
devices or change the M2 build toolchain. See [release checks](publication-readiness.md).

## Read-only firmware mount

APK builds retain the `/rom` mountpoint but omit the informational `rom/note`
placeholder. On a running SquashFS system, `/rom` is read-only; attempting to
extract that placeholder made earlier package installs fail and left
`base-files` marked broken. The corrected package uses a higher version so a
normal targeted upgrade selects it. No writable `/rom` workaround is needed.

This is a packaging correction. It does not replace the firmware mounted at
`/rom` or update the running kernel. Changes to boot, init, or filesystem layout
still require validation of the complete firmware and its recovery path.

## Protected configuration

An `.apk-new` file is a proposed package default alongside a locally modified
file. Review and merge these individually; do not replace all of them at once.

- Keep local users, service accounts, groups, and password hashes in `passwd`,
  `group`, and `shadow`.
- Preserve extra entries in `shells` and local tuning in `sysctl.conf`.
- Review `banner` and `openwrt_release` before accepting updated metadata.
- Inspect scripts under `uci-defaults/` before running them on an existing
  router; first-boot defaults can change live configuration.

Archive superseded candidates in the private backup after review. A successful
transaction reports `OK`; `.apk-new` messages alone are not installation errors.

## Sysctl output during upgrades

The post-upgrade hook reapplies sysctl configuration. The init script redirects
normal output to `/dev/null`, keeping stdout open and leaving stderr visible.
Closing stdout with `>&-` caused procps `sysctl` to report
`write error: Bad file descriptor`, even though the APK transaction completed.
The `.2` packaging revision includes this correction. Read-only queries on the
router reproduced the old warning and verified the corrected script returned
success without it.

## Native router upgrade on 2026-12-14

Batch `native-jd5rrze9` changed only `base-files`. The router had an
exact `1786.24.73992~3362fc91e1` pin. Both full and targeted upgrade
simulations skipped the available update. A reviewed name-based add
installed `1798.25.74662~76e42e6e6e` and removed that one constraint.
`libc` was already unrestricted and GCC remained a dependency. The
boot ID, kernel 105 and 51 protected file hashes stayed unchanged.
The installed guide and release metadata matched the signed APK. LAN,
WAN, IPv6, SSH and the LuCI login page were reachable. The six proposed
defaults matched those in the old package and were archived privately.

The candidate differed from the preceding feed package only in the guide
and build metadata. The release used the coordinated preflight and
targeted physical upgrade. No VM or new installation media were needed
for this package publication.

## Packaging validation

The 2026-10-16 correction was built with
`make package/base-files/compile -j4 V=s`. Tests used the old and corrected signed
APKs in disposable roots inside a private mount namespace, with `/rom` bound
read-only. The old package reproduced the extraction failure both with and
without an existing marker. Upgrading to the corrected package and reinstalling
it both passed, cleared the broken-file flag, and preserved local account,
shell, sysctl, and network files. Signatures, version ordering, and the retained
mountpoint were checked. Package scripts and commit hooks were disabled in these
fixtures; no full-image boot or physical-router upgrade was part of this test.

The subsequent `1730.1` to `1730.2` update was installed on the physical router
using normal `apk upgrade base-files`, with package scripts and commit hooks
enabled. Its post-upgrade hook completed without the stdout warnings. All 54
tracked account, shell, sysctl, SSH, sudo, and router-configuration paths stayed
unchanged; the installed kernel and boot ID also stayed unchanged. SSH/sudo,
procd/ubus service units, and LuCI HTTPS were checked afterward. This was a
userspace package upgrade, not a new firmware boot validation.
