# Desktop-style Podman validation, 2026-10-18

The x86_64/glibc native-systemd image was rebuilt from this checkout and booted
in a disposable KVM/UEFI VM. No physical router was flashed and no packages
were published.

| Package | Version |
| --- | --- |
| podman | 5.8.4-r5 |
| conmon | 2.2.1-r3 |
| docker-compose | 5.6.0-r2 |
| crun | 1.28-r2 |
| libsystemd | 262-r3 |
| openwrt-podman-rootless | 2 |
| kernel | 6.18.55~1e6d3a41204c57acfef0c7a584b7cc0e-r1 (generation g17) |

Image:
`bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-squashfs-combined-efi.img.gz`

SHA256:
`a166a38e9773d9325e66303441d70b8d6d6fc149c7422d343684c1bc9f721f07`

## Build

The full image was built with:

```sh
make CONFIG_OPENWRT_KERNEL_SEQUENCE=17 -j16 V=s
```

The workspace's compiled kernel was generation g17 while `.config` carried
`CONFIG_OPENWRT_KERNEL_SEQUENCE=16`; the explicit override selected the existing
matching kernel generation and avoided an unrelated kernel rebuild. The Podman,
conmon and docker-compose changes are userspace-only.

The Podman compile used
`-tags "seccomp exclude_graphdriver_devicemapper apparmor systemd"` and emitted
no "compiled without the systemd build tag" warning. The APK contains both
system and user unit trees, the Quadlet generator symlinks and
`/usr/lib/tmpfiles.d/podman.conf`. `conmon` was rebuilt with meson finding
libsystemd 262 and links `libsystemd.so.0`. `docker-compose` no longer depends
on the Docker CLI.

The original per-feature feed patch, from feed base
`454b8c82dd468b3896bcabe50d34871f7614b103` to local commit
`ad79cb8b4cad6a77b8d9449a2f6704c1768d6242`, is now part of the cumulative
`patches/feeds/0056-packages-local-snapshot.patch`, with the feed manifest in
`configs/feed-mirrors-snapshot.json`.

## VM results

The guest booted from the image above, created the ordinary account, enrolled
it with `podman-rootless-setup` (including linger) and loaded an offline Alpine
3.23 image from a separate ext4 disk. The full smoke script ran as that account.

| Check | Result |
| --- | --- |
| System and user Podman units, generator links and tmpfiles installed | pass |
| System-side units disabled by default | pass |
| Rootful `podman info`: `journald journald systemd` | pass |
| `loginctl` linger and user bus for the ordinary account | pass |
| Rootless socket and `podman info`: `journald journald systemd` | pass |
| Compose with `depends_on: condition: service_healthy` | pass |
| Transient container-ID healthcheck timer | pass |
| `podman events` (journald backend) | pass |
| Direct `docker-compose` over the rootless Podman API | pass |
| Quadlet user service from `~/.config/containers/systemd` | pass |
| `restart: unless-stopped` container restarted after a reboot | pass (`boot-test` up, `podman-restart.service` active) |
| Old `events_logger = "none"` / `cgroup_manager = "systemd"` conffile migration | pass (`MIGRATION_OK`) |
| procd recovery: PID 1 is procd, `cgroupfs file`, rootful API socket | pass |

The healthcheck-gated Compose stack is the audit's failing case:
`podman compose up -d` with a database healthcheck and an application
`depends_on: service_healthy` now starts both services. The transient timer is
named from the container ID, as upstream Podman 5.8 does.

The reboot check created a rootless container on the default slirp4netns
network and rebooted the VM. `podman-restart.service` started it without a
login because linger was enabled. This also exercises the early
`/etc/modules-boot.d/30-podman-tun` autoload: without it, slirp4netns fails
with `open("/dev/net/tun"): No such file or directory` when the user manager
starts before the OpenWrt boot module loader.

## procd recovery

The procd check used a direct kernel boot of the same image with
`openwrt.init=procd`, because the image's 2-second GRUB timeout makes automated
menu selection unreliable. The guest reported:

```text
procd
PROCD_MODE
cgroupfs file
srw------- 1 root root 0 /run/podman/podman.sock
CONTAINER ID  IMAGE  COMMAND  CREATED  STATUS  PORTS  NAMES
```

`/etc/init.d/podman start` still starts the rootful API, and the rootless
healthcheck timers and user units are absent in this mode. This is the
documented recovery behavior.

## Scope

- The VM was disposable; the physical router at `192.0.2.1` was not flashed,
  rebooted or modified.
- The test VM had no external network. The Alpine image was loaded from an
  offline docker-archive on an ext4 disk because the kernel does not build the
  virtio 9p transport.
- Rootful remote clients, registry auto-update traffic, physical NICs, Wi-Fi
  and PPPoE were not exercised.
- The image's GRUB timeout is part of the existing configuration; the procd
  check booted the same kernel and root filesystem directly rather than
  changing the menu timeout for the validation.

Evidence, including the VM driver log, serial logs and the offline image, is in
`/srv/openwrt-validation/podman-systemd-validation-20261018/`.

## Rootless shutdown regression on 2026-12-08

A disposable KVM guest running `7.3.8-93-openwrt` upgraded to the signed
`openwrt-podman-rootless-2` and `openwrt-desktop-base-2` APKs while its user
manager and containers were active. The regenerated Quadlet units and the
existing pause scope took the new ordering. The existing desktop service also
picked up the PAM-free stop hook on reload.

On reboot, two Quadlet containers stopped before `podman-restart.service`
stopped the standalone container with `--restart=unless-stopped`. All three
recorded a graceful stop before the user D-Bus service and pause scope stopped,
and all three started again after reboot. The user manager stopped in 1.51 s.
The test desktop session ran its cleanup as its ordinary user while the bus
was active, with no PAM failure for the stop hook. This regression used an
offline container fixture and a test session plugin. Physical-router deployment
and application-specific container shutdown were outside this validation.

## VM-backed storage and rootless shutdown on 2026-12-10

The retained December 8 VM journal shows that the old stop hook's two
`systemctl --user --machine=…` queries failed during the reboot transaction.
The shell treated each failed query as an inactive unit. The old acceptance
check saw the container exit markers and a clean user-manager exit even
though the hook had skipped both stop commands. On the physical router,
GNOME also requested a user bus restart, and the CIFS mount and the QEMU
scope stopped before the container services.

An isolated KVM host upgraded the signed `openwrt-podman-rootless-3` and
`libvirt-daemon-12.9.0-r2` packages with live containers and a running
nested QEMU/vTPM guest. The fixture used an SMB 3.1.1 loopback server, a
late mount under `/mnt`, a rootless Pod with a writable CIFS volume, two
additional Quadlets and a standalone restart-policy container. It invoked
GNOME's real logout-time D-Bus service during host shutdown. The nested
guest recorded receipt of the ACPI power button and powered itself off.

| Final reboot, monotonic seconds | Observed event |
| --- | --- |
| 151.865 | GNOME skipped its user bus restart during host shutdown. |
| 152.957–154.621 | All four workload containers recorded their stop markers. The Pod's marker was readable from the SMB server after reboot. |
| 154.699 | The user's system-level Podman stop service finished. |
| 154.711 | The kernel CIFS mount finished unmounting. |
| 154.716 | The libvirt guest shutdown helper began. |
| 157.789–158.746 | The QEMU guest exited and the helper finished. |

The final run used catatonit as the Pod's infra process. An earlier fixture
used `sleep` as PID 1 and Podman had to kill that fixture process after its
10-second timeout. The final journal contained no forced kill during the
tested shutdown. The lingering user's enabled containers returned after boot.

The physical router then upgraded only the two packages using a local signed
index. Its boot ID and APK world hash stayed the same. The existing
`windows-guest` scope acquired the libvirt target ordering and the active CIFS
mount acquired the Podman storage ordering. Existing media services retained
their service invocation IDs. The real Windows guest's next host shutdown
remains a separate physical validation. After that reboot, check the previous
boot with the [journal regression test](../scripts/tests/guest-storage-shutdown.py):

```sh
sudo python3 guest-storage-shutdown.py desktop-user /mnt/vm-storage windows-guest
```
