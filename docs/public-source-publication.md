# Publishing the source repository

The public source tree contains no preset personal account. Create users and
passwords on the device using [multiuser setup](multiuser.md). Keep personal
rootfs overlays, signing keys, SSH material, network credentials and backups
outside this tree. The root `files/` directory remains ignored except for the
11 generic integration files already tracked.

The checked-in LAN publication settings use `apk.example.invalid` and
documentation-only `192.0.2.0/24` addresses. Configure the server, service
account, listener, allowed networks and client origin for your installation.
The service example uses the dedicated `openwrt-feeds` account.
[Native publication](lan-apk-feeds.md) checks the signed repositories locally
on the build host. It needs no router SSH target or device credentials.
Run the [device upgrade preflight](apk-upgrade-preflight.md) separately.
On the native build tree, `lan-apk-feeds` ships an empty `base_url=` by default
(`PKG_RELEASE:=1`) so devices never contact an unconfigured feed origin.

Documentation uses anonymized usernames, paths, domains, network addresses,
MAC addresses and device/boot UUIDs. Evidence paths are illustrative locations,
not downloadable artifacts. Historical validation results describe earlier
runs; anonymization does not claim that the changed source has been built or
validated on hardware.

## Submodule repository prerequisites

`.gitmodules` points to sibling repositories under the same hosting account or
organization as the main project:

- `package/custom/luci-theme-argon` → `../openwrt-luci-theme-argon.git`
  (`branch = master`, public GitHub `hnt510-great/openwrt-luci-theme-argon`,
  updated to Argon 3.2.2 release 2 at `57af7e27c9`).
- `package/custom/daed/src` → `../daed.git` (`branch = main`, public GitHub
  `hnt510-great/daed` at `530bab4`).

The main tree, feeds and both submodules can be cloned over HTTPS without
GitHub authentication. See [local build](local-build.md) and the
[repository map](../configs/github-source-repositories.json).

## Publication scope

Publish selected source commits through Git. Do not upload a raw workspace or
its `.git` directory as an archive. Ignored `feeds/` repositories and local Git
configuration are not part of the main repository's tracked source. Review
separately any feed repositories you decide to publish. Preserve author names,
email addresses and attribution trailers when importing commits and patches.

The original cleanup left Git history and commit author metadata unchanged.
Removing personal references from the current tree does not remove them from
older commits. This audit does not certify historical credential safety.
The cleanup itself created no GitHub repository and pushed nothing. The later
GitHub migration and subsequent public visibility are separate from that audit; their settings and checks
are recorded in [GitHub hosting validation](github-source-hosting-validation.md).

See [validation](public-source-publication-validation.md) for audit coverage,
scanner findings and test limitations.
