# Rootless Podman on the native-systemd image

The x86_64/glibc desktop configuration includes Podman (`6.1.2-r5`), matching
glibc `shadow-newuidmap` and `shadow-newgidmap` packages, the TUN kernel module,
and `openwrt-podman-rootless`. The UID/GID helpers are root-owned setuid
executables. Native-systemd builds enable crun's systemd support and build
Podman with the upstream `systemd` tag; Podman selects the systemd cgroup
manager and journald at runtime. See
[Desktop-style Podman](podman-systemd.md) for the native units, socket and
linger behavior.

The packaged containers.conf leaves runtime and network directories to
Podman: rootful networks remain under `/etc/containers/networks`, while
rootless networks use the user's storage and runtime data uses
`$XDG_RUNTIME_DIR`. Rootless containers need a PAM/login session and the
systemd user bus. No per-user hardcoded UID or home path is required.

As root, enroll an existing ordinary account:

```sh
podman-rootless-setup alice
```

The helper retains existing subordinate-ID assignments, allocating 65536
IDs when missing without overlapping allocated ranges or real account IDs.
It rejects malformed subordinate-ID files and insufficient existing ranges
for administrator review. Shadow useradd can allocate mappings for new
accounts once the first-boot initialization creates `/etc/subuid` and
`/etc/subgid`. Both files already participate in multiuser sysupgrade
backups. This checkout's personal account initialization also enrolls
`builder`; the package itself creates no ordinary account.

Enrollment adds the account to the `podman` group. A boot service sets
`/dev/net/tun` to `root:podman`, mode 0660. Native-systemd builds also grant
each enrolled UID a device ACL because pasta drops supplementary groups in
its sandbox. The service tracks its own ACL entries and revokes them when
accounts leave the group, preserving unrelated ACL entries. Re-login to
refresh supplementary groups. No systemd-udevd rules are required. If an administrator unloads
and reloads the TUN module, rerun `/etc/init.d/podman-rootless start` to
restore the group policy on the recreated device.

The package installs `podman-rootless-prepare.service` with a
`user@.service` ordering drop-in. It runs `modprobe tun` explicitly.
The service ordering ensures that
`/dev/net/tun` and per-user UID ACLs are ready before lingering user managers
and `podman-restart.service` start (`pasta` uses `/dev/net/tun`).

On native systemd, enrollment also enables linger for that account:

```sh
loginctl show-user alice -p Linger
# Linger=yes
```

This lets the user manager, `podman.socket`, `podman-restart.service`,
`podman-auto-update.timer` and health check timers run at boot without an
SSH login. `loginctl disable-linger alice` opts the account back out. The
helper prints a warning instead of failing account setup if logind is not
reachable.

After changing mappings, stop your containers and, as the ordinary user,
run `podman system migrate` to restart Podman's existing rootless namespace.
This stops running containers; schedule it accordingly. Do not use
`podman system reset` to repair a cached path: that deletes containers,
images, volumes and networks. Existing user configs or database paths
from older installations need individual migration and are not silently
rewritten by the package.

Validate from a fresh ordinary-user SSH login:

```sh
podman info
podman unshare cat /proc/self/uid_map /proc/self/gid_map
podman run --rm docker.io/library/alpine:3.23 id
podman run --rm docker.io/library/alpine:3.23 sh -c \
  'nslookup example.com && wget -qO /dev/null https://example.com'
```

Normal startup uses the default network and cgroup settings; it should not
need `--network=host`, `--cgroups=disabled`, a single-ID mapping, or a custom
OCI runtime. Native-systemd builds use pasta from the `passt` package;
other builds retain slirp4netns. DNS/HTTPS success alone
does not establish whether PassWall routed the traffic through a proxy.

## Native OverlayFS and pasta

On a native-systemd boot with an ext4 `/overlay`, account enrollment prepares
`/overlay/containers/UID/storage` and a private user `storage.conf`. This is
direct ext4 storage, outside OpenWrt's merged overlay root. Existing user
configuration and populated default stores are retained. Other backing
filesystems retain the previous storage policy and FUSE remains available.
No kernel rebuild is needed when user namespaces and OverlayFS are already
enabled.

For an explicit fresh-store cutover, stop the user's containers, Quadlet
services, Podman API service/socket and automatic update timer first. Preserve
application bind mounts. Retire the stopped store's per-user `containers` and
`libpod` runtime directories so cached FUSE feature probes are not reused.
Prepare the per-user ext4 directory with owner USER,
mode 0700, and configure the user's `storage.conf`:

```toml
[storage]
driver = "overlay"
graphroot = "/overlay/containers/UID/storage"

[storage.options.overlay]
mountopt = "nodev,xino=off"
```

Replace UID with the account's numeric ID. Leave `mount_program` and runtime
paths unset. Initialize a fresh store and recreate containers. Do not copy
FUSE layer directories or delete `.has-mount-program` to convert an existing
store: FUSE whiteouts and extended attributes can differ. Keep the old store
inactive until the new services are verified. A global `podman system reset`
is unnecessary.

`xino=off` selects the kernel's effective rootless behavior explicitly.
Rootless mounts cannot decode file handles in the initial user namespace,
so the kernel's `xino=auto` default otherwise logs a fallback warning on
every mount, including temporary mounts for container size queries.
This does not indicate ext4 corruption. After upgrading
`openwrt-podman-rootless`, rerun `podman-rootless-setup USER` to update an
unchanged generated `nodev` configuration; the helper keeps a
`storage.conf.pre-xino` backup and never rewrites customized configurations.
For a customized native configuration, append `xino=off` to its existing
overlay `mountopt` manually. Restart an active per-user `podman.service`
to reload storage options for API requests. Running containers keep their
existing mounts and need no restart.

The native Podman build also sets `xino=off` on its
temporary rootless capability probes (`020-rootless-overlay-probe-xino.patch`),
including the compatibility and volatile probes that do not use the configured
mount options. The current patch is
`feeds/packages/utils/podman/patches/020-rootless-overlay-probe-xino.patch`.

Existing Quadlets explicitly using `Network=slirp4netns` must change to
`Network=pasta`; changing the default alone does not change their network.
Keep existing `PublishPort` addresses and protocols. Podman disables automatic
port forwarding and supplies pasta's DNS forwarding and host mapping options.
Do not add `--outbound-if4`, `--outbound-if6`, bypass marks, or new firewall
exceptions to make pasta work with PassWall. Its host sockets must remain
subject to the existing local-output proxy policy. DNS forwarding uses the
host resolver, including a loopback resolver protected by PassWall's DNS rules.

### Slow downloads from published TCP ports

Test from a different LAN machine with a fresh Git object store or a single
large response. A localhost connection can use pasta's splice path, and many
small requests can complete without filling the send queue. Compare the host
socket with the sender in the container network namespace during a pause.
Repeated retransmissions inside the namespace while the host has no pending
data point to the forwarding path. See the [paired tests and physical LAN
results](podman-native-validation.md#forwarded-tcp-with-a-host-unsent-limit).

For these forwarded connections, `passt-2026.12.04-r4` reads the host's
`net.ipv4.tcp_notsent_lowat` at startup and accounts for queued bytes when
advertising space to the container. After upgrading, restart the affected
Quadlet so its pasta process loads the new binary. Repeat this step if the
host limit changes. Existing port mappings and the namespace MTU can stay
in place.

### Validation

Validate the optimized configuration from a fresh ordinary-user session:

```sh
PODMAN_EXPECT_NATIVE_OVERLAY=1 scripts/test-podman-rootless.sh
```

The test checks ext4 backing, native overlay selection, pasta, actual kernel
overlay container mounts, subordinate IDs, DNS and HTTPS. Separately check
PassWall proxy/direct routing, IPv6, UDP policy and published-port reachability.
Successful HTTPS alone does not prove proxy routing. Compare nftables rule
structure while allowing counters and dynamic DNS-set elements to change.

The support package changes no firewall or PassWall settings. The upstream
Podman package's existing first-boot firewall integration remains unchanged;
when upgrading an existing router, preserve its UCI files and do not rerun
`90-podman` as part of rootless account enrollment.
The packaged first-boot script now exits immediately during an APK upgrade.

Build the narrow packages, then the full image:

```sh
make defconfig
make package/feeds/packages/shadow/compile V=s
make package/feeds/packages/podman/compile V=s
make package/feeds/packages/crun/compile V=s
make package/custom/openwrt-podman-rootless/compile V=s
make -j4 V=s
```

Rootless support, native systemd integration, Pasta defaults, and the upgrade
guard are maintained in `feeds/packages/utils/podman/`. Set up that feed using
the [native build guide](local-build.md#feed-来源). Passt itself is a local package.
Outputs for native systemd are under `bin/systemd`; install matching signed
glibc APKs from the LAN feed when updating without a router reboot, or replace
full firmware via installation media or offline disk imaging.

See the [2026-10-13 validation record](podman-rootless-validation.md) for
fresh-image, VM reboot and physical-router results.
The [2026-10-21 native storage/network validation](podman-native-validation.md)
records the optimized image, benchmarks and router cutover.

## Separate desktop and service accounts

On a native systemd host, run `podman-service-setup` once as root to create
`containers` with a private home, a locked password and a nologin shell. The
helper refuses to take over an existing account or directory. It uses the
ordinary rootless enrollment path, including subordinate IDs, TUN access,
linger and the ordered shutdown service. Installing the package alone does
not create users or move data. If enrollment fails after account creation,
inspect the account and retry with `podman-rootless-setup containers`.

The service account has its own user manager and D-Bus. Desktop logout can
restart the desktop bus without disconnecting service containers. Keep
interactive tools and development containers on the desktop account.
Allow the new account in LuCI only for administrators who should control
its workload. Grant device and share access only to the workloads that
need them. Restart the new user manager after adding groups, before starting
any workloads.

For migration, inventory bind mounts, volumes, secrets, user namespaces,
host timers and external storage first. Save the original Quadlets and keep
the original image store. Transfer images through Podman and verify image
IDs. Copy application data to separate directories, mapping host owners
and subordinate IDs by offset in each namespace. Never share a writable
graphroot. Stop the old Quadlets, move their definitions out of the search
path, reload the old manager and finish the offline data copy before enabling
the new definitions. Keep remote shares mounted until all users finish.
A mount path must be checked for readiness separately from network-online.

Check `loginctl show-user containers -p Linger`, `systemctl --user -M
containers@.host --failed`, and the LuCI inventory. For rollback, stop and
disable the new definitions first. Reconcile any data written since cutover
before restoring the old configuration and starting the old services.
