# Native OverlayFS and pasta validation, 2026-10-21

## Build and packages

The x86_64/glibc native-systemd package builds, full image build and strict
Kconfig recursion checks passed. Shell syntax checks, feed patch reverse-apply
checks and source/payload hash checks passed. Existing unrelated work was
preserved; the active configuration gained passt without changing existing
package selections. No commits were performed. The three tested APKs were published to the signed
LAN feeds; see the publication record below.

| Package | Tested version |
| --- | --- |
| podman | 5.8.4-r6 |
| openwrt-podman-rootless | 3 |
| passt | 2026.10.02-r1 |

Passt is pinned to upstream tag `2026_10_02.cba3570`; the source archive SHA256
is `aa75616cc43925f0bd6c05bcfbbaecd77397c03d7bd23591b34ef535be5dfcdc`.
Its package contains the generic and runtime-selected AVX2 binaries, pasta
entry points, and upstream seccomp isolation. The cross-build patch supplies
the target's 4096-byte page size instead of querying host getconf.

Accepted image:
`bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-squashfs-combined-efi.img.gz`

SHA256:
`8de0ccb5f461ac4855d0e9255f7324d678f25de511247d5cb93f2d53687e73dd`

## Disposable VM proof

The exact accepted image was booted with a disposable NVMe ext4 extroot.
Only the VM WAN was adapted from PPPoE to DHCP. A private copy of the
router's Passwall configuration enabled real TPROXY tests inside the VM.

- Native ext4-backed OverlayFS, actual kernel overlay container mounts,
  subordinate UID/GID mappings, ownership changes, DNS and HTTPS passed.
- Published TCP/UDP echo and local IPv6 TCP/UDP echo passed. External IPv6
  was unavailable on the VM's QEMU user network, so Internet IPv6 was verified
  separately on the physical router.
- Pasta worked with point-to-point IPv4 `/32` addressing and multiple host
  interfaces. Existing TPROXY and UDP/443 rejection counters advanced.
- Firewall/Passwall/DHCP config hashes and normalized nftables rule structure
  stayed unchanged. Normalization excludes counters, handles and set elements.
- New account enrollment, repeated enrollment and preservation of a populated
  old store passed. Managed TUN ACL revocation preserved an unrelated ACL.
- After reboot, the native container restarted without login; pasta, kernel
  overlay, the user API/timers and the per-user TUN ACL were active.

Pasta drops supplementary groups during isolation. The original `root:podman`
0660 device policy therefore needed an additional ACL for each enrolled UID.
The boot/setup helper maintains those ACLs without weakening pasta's sandbox
or granting access to all users. No kernel configuration change was needed.

Three-run medians with the same cached Alpine image:

| VM workload | Previous FUSE/slirp | Native overlay/pasta |
| --- | ---: | ---: |
| 256 MiB write, fsync, 3000 small files and removal | 2.282 s | 0.591 s |
| Published TCP echo payload throughput | 3.01 MiB/s | 86.94 MiB/s |

These are controlled VM workload results, not Internet throughput guarantees.

## Physical router

The router verified all three signed APKs. Offline simulation and installation
changed exactly those three packages. Installed Podman/passt binary hashes and
rootless helper hashes match the tested payloads.

A pasta canary passed over the real PPPoE connection with both IPv4 and IPv6
before stopping application services. The services were then recreated from
their existing image IDs with their original bind-mounted application data.
Their Quadlets now explicitly select `Network=pasta`.

- All three applications use actual kernel overlay root mounts with graphroot
  `/overlay/containers/32769/storage`; native overlay diff is enabled.
- Aria2, AriaNg and SearXNG are active with their original published addresses
  and ports. AriaNg and SearXNG health checks returned HTTP 200; ports 6800 and
  6888 accepted TCP connections. A temporary published UDP echo test passed.
- DNS/HTTPS and IPv4/IPv6 requests passed and matched the previous proxy exit
  addresses. TPROXY interception and the existing UDP/443 rejection policy
  were also checked through rule counters.
- No rootless fuse-overlayfs or slirp4netns helpers remain running.
- Boot ID and running kernel remain unchanged:
  `6.18.55-owrt-d7ef8dc7f60b053d6a57a4f73b5dad2b-r1-g21`.
- Firewall, Passwall, network, DHCP, subuid and subgid hashes are unchanged.
  The normalized full nftables structure is unchanged; procd and router
  services remain active. No firewall/Passwall reload, flash or router reboot
  was performed. Physical reboot behavior remains untested.

The old store remains inactive at
`/home/builder/.local/share/containers/storage`; existing containers/internal
volumes were not migrated. The three application images and Alpine were
loaded into the fresh native store. No bind-mounted application data was
removed. Large temporary installation archives were removed from router RAM.
Rollback Quadlets, the native storage config and a user rollback script are
retained on the router under
`~/.local/state/podman-native-20261021-gnZ5Z6/`.

## Evidence

Private build logs, package/source hashes, image receipt, serial logs,
benchmarks, before/after nftables snapshots, config hashes and deployment
checks are retained outside the checkout at:

`/srv/openwrt-validation/podman-native-validation-20261021-ekuri4x2/`

Both task VMs were stopped. Existing host VMs were left alone.

## Feed publication

Published snapshot `20261021T090639.281582Z` contains the exact tested APKs:
`passt-2026.10.02-r1`, `openwrt-podman-rootless-3` and `podman-5.8.4-r6`.
An isolated source tree restricted the dry run and publication to these three
packages. The signed base, custom and packages indexes were refreshed; all
three APK hashes were verified over HTTP and the router's `apk update` passed.

The build ABI is `6.18.55~d7ef8dc7f60b053d6a57a4f73b5dad2b-r1`, matching
the existing kernel channel. Generation g22 was already published. No kernel
publication was needed, and the kernel manifest hash is unchanged. No package
upgrade or router reboot was performed during publication. Publication receipts
and the router index-refresh log are retained under `publication/` in the
evidence directory above.

## Forwarded TCP downloads on the native router, 2026-12-18

The router ran Linux 7.3.9-106-amd64, Podman 6.1.2-r2 and
`passt-2026.12.04-r1`. Jenkins passed its static checks and stalled
fetching a new packages revision via the Gitea SSH port forwarded by
pasta. A fresh depth-one fetch timed out after 25 seconds. The same
fetch over SSH to the router's loopback port took 0.76 seconds.
Changing only the container MTU from 65520 to 1500 did not fix the
stall. The original MTU was restored.

In the container, TCP backed off to 120 seconds while the host TCP
socket had no unacknowledged data. An isolated pasta namespace sending
32 MiB to a LAN client reproduced the stall. A diagnostic build logged
a 2,592-byte write for a 122,880-byte batch. The unwritten tail needed
retransmission. [Upstream's duplicate-data ACK fix](https://passt.top/passt/commit/?id=352b1b3ed9204827fc8405144172416c40298860)
alone still stalled. Patch 003 also limits the window advertised to the
namespace on inbound pasta connections to a quarter of the scaled host
send buffer. The limit trades some potential throughput on high-delay
paths for headroom during bursts. High-delay paths were not tested.

With both patches, seven 32 MiB transfers and one 256 MiB transfer
passed SHA-256 verification. The signed r2 package passed another 32 MiB
check before installation. Only passt was upgraded, APK world stayed
unchanged and the Gitea user service was restarted. Its health endpoint
and both database and cache checks passed.

To repeat the application check, use a fresh bare repository for each
fetch from a separate LAN machine. Fetch the exact revision from the
feed's Gitea origin with `git fetch --depth=1 --no-tags` and compare
`FETCH_HEAD^{tree}` with the recorded tree in
`configs/feed-mirrors-snapshot.json`. Using an existing object cache can
hide the failure. Six direct fetches passed. Packages took 0.66–0.74 s,
LuCI took 1.12–1.20 s and PassWall LuCI took 0.31 s. The container
reported zero TCP timeouts after these checks. This was a direct
device hotfix with no feed publication.

### Forwarded send windows in the OpenWrt VM

Two KVM guests booted the same native desktop image on Linux
`7.3.9-107-amd64`. Their private virtio LAN used a 1500-byte MTU.
The router guest enrolled a disposable Podman user and started
`pasta --config-net` with an inbound TCP port. A Python stream server in
the namespace kept listening until the peer verified the size and SHA-256
of every response. Stopping the namespace immediately after the last
`sendall` can truncate data still queued for forwarding.

The signed r2 build completed three 32 MiB downloads in 11.2–11.8 seconds
each. A direct transfer took 0.038 seconds. On 8 MiB probes the sender's
`TCP_INFO` showed a zero send window even with no retransmissions.
Reducing the namespace MTU to 9000 or 1500 for separate test instances
removed the slowdown. Disabling Nagle alone had no such effect.

Experimental binaries built from the same sources on Fedora ran inside
the OpenWrt guest. Each row used the default 65520-byte namespace MTU
and an 8 MiB checked response.

| Forwarding variation | Seconds |
| --- | ---: |
| r2 control | 2.955 |
| Bound the SYN MSS only | 2.943 |
| Bound the send queue estimate only | 0.046 |
| Bound the small-window threshold only | 2.665 |
| Bound both window calculations | 0.274 |
| Bound both calculations and the SYN MSS | 0.016 |

Patch 004 uses the accepted socket's send MSS as a ceiling for these
three values on forwarded pasta connections. The large tap MSS could
otherwise consume the entire estimated buffer in a single segment.
Patch 003's headroom remains in place. These measurements isolate a VM
performance issue. The physical router ran r2 and completed fresh direct
Git fetches in 0.70 s (packages), 1.18 s (LuCI) and 0.33 s (PassWall LuCI)
with matching Git trees. High-delay paths and the physical router with
patch 004 require separate validation.

The signed r3 image then completed three 32 MiB transfers in 0.036, 0.030
and 0.234 seconds with matching digests. The automated paired regression
in [pasta-forward-guest.py](../scripts/tests/pasta-forward-guest.py) rejected
the signed r2 image with a sender MSS of 8576 on a 1500-byte LAN. The r3
sender reported 1448 on all three connections with the same 65520-byte tap.
The check uses fresh challenges, SHA-256, an application acknowledgement,
byte counters and the negotiated MSS. The timings are diagnostic.

## Forwarded TCP with a host unsent limit

On 2026-12-19, the physical router ran `7.3.9-107-amd64`, Podman
`6.1.2-r2` and the installed `passt-2026.12.04-r3` AVX2 binary. HTTP and SSH
shared one rootless pasta process. The host used BBR and
`net.ipv4.tcp_notsent_lowat=131072`. The sender namespace used the default
4294967295. Its 65520-byte tap and the 1500-byte LAN negotiated a 1448-byte
MSS, so the segment-size correction in r3 was active.

A wired client retrieved 64 small HTTP responses totalling 33.78 MiB in
0.31 s. A single Git response stalled at 19.03 MiB in 75 s. The LAN receiver
had acknowledged all 20,006,924 bytes sent on the host socket. The namespace
sender had retransmitted 4,223,799 bytes and backed off to a 51.456 s timeout.
The same 170.49 MiB pack took 1.45 s over SSH via the router's loopback
listener. Fresh depth-one SSH fetches of packages, LuCI and the main tree
each hit a 50 s timeout on the direct path.

An instrumented build in an isolated pasta namespace reproduced a short
write of 65,160 out of 71,176 bytes with 264,224 bytes of a 1,963,008-byte
socket buffer in use. The first gap on the next batch was exactly 6,016
bytes. Linux can stop a nonblocking write at the unsent threshold even when
the socket still has memory. Removing only that threshold on the test socket
also produced a short write under memory pressure.

Patch 005 budgets both remaining socket memory and remaining unsent bytes,
including when an ACK rides on data. The small-window check sees the scaled
window. Otherwise a nominal full segment could be rounded down to 1280 bytes
without triggering a window update. With the unsent limit disabled only on
the test socket, five 256 MiB transfers took 0.92–0.98 s after this correction.

### Signed r4 checks

The [paired probe](../scripts/tests/pasta-forward-guest.py) now samples
`tcpi_snd_wnd` inside the namespace. The [driver](../scripts/test-image-network.py)
sets the disposable router VM's unsent limit to 32768 before starting pasta
and restores it on exit. The client checks the maximum observed window
against that limit in addition to the MSS, MTUs and payload digest. Two
private KVM guests booted the existing desktop image. The r3 sender timed
out and the peer detected a truncated stream. After an offline upgrade
to the signed r4 APK in the router guest, the three 32 MiB transfers took
0.159, 0.161 and 0.160 s. The original setting was restored in both cases.
The signed downgrade restored the original r3 AVX2 binary.

On the physical router, an isolated port using the unpacked signed r4
binary passed all 27 digest checks (4352 MiB), including four concurrent
connections, a paused receiver, a rate-limited reader and a CUBIC sender.
Two single 1 GiB transfers took 3.662 and 3.664 s with no sender retransmits.
The host sysctl remained at 131072.

### Direct Git checks after deployment

The offline APK transaction upgraded only `passt`. The running binary
matched the signed r4 payload after restarting the Gitea user service.
Its image ID, published endpoints and mounts stayed the same. The system
boot ID, kernel selections, APK world and host sysctl configuration were
unchanged. Gitea, database and cache checks passed. No feed was published.

A wired LAN client seeded each temporary repository with only the previous
revision. It pulled the same 170.49 MiB increment over the normal Gitea
ports without a jump host. All 12 pulls passed `git fsck --full`.

| Test | Elapsed time |
| --- | --- |
| Four individual HTTP pulls | 1.559–1.592 s |
| Four individual SSH pulls | 1.621–4.727 s |
| Two pairs of simultaneous HTTP and SSH pulls | 2.030–2.068 s per pull |

Fresh depth-one fetches also matched all expected trees. While another
task was writing heavily to the router's storage, some SSH commands took
up to 7.32 s. The final repeat took 0.58 s for packages, 1.72 s for LuCI,
1.94 s for the main tree and 0.26 s for PassWall LuCI. Across these checks
the Gitea network namespace recorded 265 retransmitted segments out of
about 1.90 million outgoing segments and **zero TCP timeouts**. The client
was connected at 2.5 GbE. Wireless throughput was not measured.
