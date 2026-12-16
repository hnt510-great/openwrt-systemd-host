# Native build source sync, 2026-12-16

The public tree at `7302b716e0` gained 94 commits from `openwrt_native_build`
between `5186020caa` and `23374fa9fd`. The import keeps 60 OpenWrt commits
unchanged. The other 34 commits carry `Gitea-source` trailers and retain the
original author and committer names, email addresses, dates and attribution
trailers. The private branch is outside the public merge ancestry.

All three native profiles now select the common amd64 kernel. See the
[module loader migration](native-kernel-m12.md#legacy-module-loader) before
upgrading devices with older rescue kernels. [M16 publication](lan-apk-feeds.md)
checks signed repositories on the build host. Device preflight remains separate.

## Matching source revisions

Use the [public repository map](../configs/github-source-repositories.json)
to locate these revisions. The [snapshot manifest](../configs/feed-mirrors-snapshot.json)
records the source trees used to verify the feed recovery patches.

| Checkout | Source revision | Public revision |
| --- | --- | --- |
| `feeds/packages` | `cb355c7f78` | `697bc3dea9` |
| `feeds/luci` | `afd8ca6340` | `e06a82a334` |
| `feeds/passwall_luci` | `9939859373` | `3a1b2bb44f` |
| `feeds/video` | `361caee71b` | `0e827fbd6a` |
| `package/custom/luci-theme-argon` | `8edc43a133` | `626a0a0e85` |

The remaining feeds and the daed submodule keep their previous revisions.
The six recovery patches reproduce the recorded Git trees from their declared
bases. Only the top-level public READMEs differ in those six feed checkouts.
The Argon 3.2.2 tree matches its source exactly.

## Static checks

The review covered outgoing commit messages and file contents, including
intermediate revisions and archived guides. Private paths, accounts, network
addresses and device identifiers were replaced with examples. The public feed
URLs, submodule URLs and desktop setup integration remain in place.

The test inventory lists 103 active host scripts, including the dnsmasq
reload and native publication checks. All 14 hotplug JSON classifications
matched. The changed Passwall interface hook received a shell syntax check.
No package, toolchain or image build, runtime test, VM, device operation or
APK publication was performed for this sync.
