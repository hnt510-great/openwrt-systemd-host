# `scripts/tests/` Test Index

This directory holds host unit tests, LuCI frontend assertions, KVM/VM drivers, disposable guest smoke scripts, and C probes/fixtures. All scripts keep flat top-level paths (except `kernel-upgrade/vm-console.py`) so documentation and validation commands remain stable.

## Running Host Tests

For native release changes, run the focused host checks from the repository root.

```sh
python3 -B scripts/tests/test-native-publish-plan.py
python3 -B scripts/tests/test-native-release.py
```

To check the suite registry, use `python3 -B scripts/tests/run-host-tests.py --list --verify-inventory`.
The runner exits with code 2 before running suites if any `test-*` files
are unclassified. Register new scripts with the appropriate host or non-host suite.
`--list` alone shows registered tests even when inventory errors are present.
In that case, select the relevant host scripts individually. Keep VM and
target-only tests in their documented environments.

Once inventory verification passes, the suite commands include

```sh
python3 -B scripts/tests/run-host-tests.py --suite publish
python3 -B scripts/tests/run-host-tests.py --suite systemd --suite luci -j4
python3 -B scripts/tests/run-host-tests.py --suite all -j4
```

Suites:

- `publish` covers the native release and selection tests alongside packaging, ABI, kernel, device preflight, update tools and legacy publisher and scheduler tests. For M16 changes start with `test-native-publish-plan.py` and `test-native-release.py`. See [M16 validation](../../docs/native-build-m16-validation.md).
- `systemd` covers native systemd/procd/udev boundaries, dnsmasq reloads, hotplug migration, the service bridge, SSH/Samba/NAS/auxiliary units, journald/logd, needrestart, irqbalance, merged `/usr` and the backup CLI.
- `desktop`: GNOME/Plasma session switcher, RDP config/listener/audio latency, keyring bootstrap, PipeWire audio, Fcitx5 IME, Sunshine, GPU coldplug, icon theme hook, rtkit, Flatpak/Podman/libvirt host checks.
- `luci`: ucode RPC backend tests (`test-luci-*.py`), C runtime guard (`test-luci-podman-runtime.py`), and Node.js view tests (`test-luci-*.js`, `test-sshd-startup-view.js`).
- `installer`: whole-disk installer core, optical bootstrap, and 10-component offline catalog.
- `audit`: `router-audit` and `uci-history` host unit tests.
- `staged` (opt-in): `test-custom-branch-upgrade.py` runs Node/npm and GJS with the staged x86_64 desktop libraries and verifies the weather database and calendar server linkage. This suite needs the older staged desktop tree described below.
- `legacy` (opt-in via `--suite legacy` or `--include-legacy`): tests for disabled optional/legacy recipes kept in tree (`test-desktop-launcher.py`).

The summary counts scripts. `PARTIAL` means the script succeeded with a mix of completed and skipped tests. Use `-v` to see the underlying unittest report.

The D-Bus boot-readiness test follows the adapter selected by the package recipe. On systemd, `start`, `restart` and `reload` request a start of `dbus.service`. The `boot` action returns immediately. During offline installation, enablement queries and changes use the installation root.

### Legacy build fixtures

Some tests still assume a cross-build workspace. A native package build
alone will not populate those paths. Report skipped checks, missing inputs
and executed cases separately. Do not bootstrap a cross toolchain or link
unrelated directories into the native workspace to satisfy a test.

| Test or helper | Required input and missing-input behavior |
| --- | --- |
| `test-network-wait-online.py` | Searches `build_dir/target-*/jsonfilter-*/.pkgdir/` and uses target libraries. Missing jsonfilter skips the dependent class. |
| `test-systemd-service-bridge.py` and `test-needrestart.py` | Look for a cross compiler and target staging files. Missing toolchains skip tests. See [bridge checks](../../docs/systemd-service-bridge.md#tests). |
| `build-needrestart-fixtures.py` | Requires the old compiler and target staging tree to generate guest probes. It fails if the compiler tree is absent. |
| `test-logd-journal.py` | C harnesses need the ubox source archive, a host compiler and staged target headers. Missing inputs skip those cases. |
| `test-luci-{desktop,journal,needrestart,podman,qemu,uci-history}.py` | Backend tests call `staging_dir/hostpkg/bin/ucode`. The associated Node view tests are independent. |
| `test-irqbalance-netdev-cpus.py` | Both modes search `build_dir/target-*` and hostpkg GLib headers before any optional integration check. |
| `test-ucode-abi.py` | Looks for `staging_dir/host/bin/apk`, `cc` and `readelf`. Missing tools skip the tests. |
| `test-apk-transaction-journal.py` | Supply a patched executable via `APK_TRANSACTION_APK`. See [journal verification](../../docs/apk-transaction-recovery.md#verification). |
| `test-custom-branch-upgrade.py` | The optional `--suite staged` reads `staging_dir/target-x86_64_glibc/root-x86-systemd`. |

The suite named `legacy` only selects disabled optional recipes. Some tests
with older input requirements remain in other suites. The native packaging
tools under `build_dir/native-host/staging_dir/host/` are still current.

### Legacy Weston IME acceptance

With a staged Weston RDP backend and desktop IME packages, run `python3 scripts/tests/desktop-ime-smoke.py` explicitly. It builds `desktop-ime-entry.c` and `desktop-ime-rdp.c`, drives the Pinyin and English toggles over RDP, checks the committed text `你好abc` and saves a candidate screenshot. The default desktop profile uses GNOME or Plasma. See the [GNOME desktop validation](../../docs/gnome-desktop-validation.md) for the current GNOME input checks.

## Non-Host Test Categories

### KVM / VM Drivers (Host-driven QEMU, disposable disks only)

- `kernel-upgrade/vm-console.py`: JSON-line serial controller for disposable EFI/BIOS OpenWrt VMs (also used by `test-apk-transaction-vm.py`).
- `gnome-desktop-vm.py`: JSON-line serial controller for disposable Q35 GNOME desktop VMs.
- `test-apk-transaction-vm.py`: interrupted APK transaction recovery in a disposable VM.
- `test-daed-vm.py`: core 28-check router + LAN client KVM validation for `daed`.
- `test-daed-client-features-vm.py`: extended KVM validation (V01–V11) for `daed` client policy center, subscriptions, and real VLESS acceptance.
- `test-installer-iso-vm.py`: hybrid USB/CD-ROM installer ISO KVM harness (imported by `test-installer-components-vm.py` and `test-kde-plasma-vm.py`).
- `test-installer-components-vm.py`: disposable KVM acceptance for selectable installer components.
- `test-kde-plasma-vm.py`: disposable KVM validation for KDE Plasma 6.8.4.
- `test-native-plasma-vm.py`: disposable KVM validation for the native M8 Plasma and on-device Qt 6 SDK image.
- `test-systemd-router-pppoe-vm.py` checks UEFI boot, failsafe, PPPoE redial and LAN NAT.
  The default profile enforces pure-router package isolation. Use `--desktop` for a
  desktop image and supply its signed `rp-pppoe-common` and `rp-pppoe-server` APKs.
  See the [native VM example](../../docs/archive/native/native-build-incremental-20261216.md).
- `test-uci-history-vm.py`: exact-image KVM gate for `uci-history` rollback and reboot recovery.
- `test-input-hotplug.py`: procd/libudev input hotplug probe against a running disposable QEMU VM (`--no-desktop` for non-desktop images; pairs with `input-hotplug-monitor.py`).
- `spice-gl-reset.py`: SPICE pending-draw reset and input teardown check in a disposable VM.

### Disposable Guest & Target Smoke Scripts

> **Self-contained rule**: Guest scripts are uploaded individually into disposable VMs or targets. Do not add relative imports to host modules under `scripts/tests/`.

- **Systemd / Supervision / Logging / Services**: `systemd-guest-smoke.sh`, `systemd-permissions-smoke.sh`, `boot-readiness-guest.py`, `procd-units-guest.sh`, `systemd-service-bridge-guest.py`, `systemd-cgroup-guest.py`, `systemd-cgroup-services-guest.py`, `journald-guest-smoke.sh`, `logd-journal-guest.py`, `sshd-systemd-guest.py`, `samba4-systemd-guest.py`, `nas-systemd-guest.py`, `auxiliary-systemd-guest.py`, `needrestart-guest.py`, `podman-systemd-guest-smoke.sh`.
- **Desktop / Browser / Audio / Streaming**: `desktop-kernel-smoke.py`, `gnome-desktop-guest.py`, `gnome-desktop-router-guest.py`, `gnome-desktop-input.py`, `gnome-desktop-renderer.py`, `gnome-desktop-stream-surface.py`, `gnome-desktop-https.js`, `gnome-desktop-runtime.js`, `desktop-audio-guest.py`, `desktop-client-audio.py`, `firefox-smoke.sh`, `firefox-vaapi-guest.py`, `sunshine-stream-probe.py`, `sunshine-stream-metrics.py`, `input-hotplug-monitor.py`.
- **Virtualization / SPICE / Native SDK**: `libvirt-guest-smoke.sh`, `virt-manager-smoke.sh`, `spice-gl-console.py`, `virtio-spice-smoke.py`, `test-libvirt-secondary-drivers.py` (target-only with `sudo`), `test-native-rust-guest.sh` (offline Rust/Cargo sandbox check), `test-qt6-native-guest.sh` (ordinary-user on-device Qt 6 SDK check).

### C Probes & Fixtures

- Host/unit-test C fixtures: `irqbalance-affinity-capture.c` (used by `test-irqbalance-netdev-cpus.py`), `logd-journal-record.c` and `logread-reconnect.c` (used by `test-logd-journal.py`).
- Target/guest C probes: `appimage-probe.c`, `appimage-glx-probe.c`, `desktop-seat-retirement.c`, `distrobox-gtk-probe.c`, `flatpak-portal-probe.c`, `sunshine-stream-client.c`, `virtio-egl-probe.c`.

For Sunshine CPU metrics, run `desktop-capture-snapshot.py` as the desktop user before and after the stream. Save its output as `<prefix>-before.json` and `<prefix>-after.json` alongside the capture consumed by `sunshine-stream-metrics.py`.

### Offline Helpers & Audit Tools

- `audit-firefox.py`: audits ELF dependencies and private library isolation in an extracted target rootfs.
- `build-needrestart-fixtures.py`: builds target ELF fixtures for `needrestart-guest.py`.
- `router-audit-fixtures.py`: builds synthetic `router-audit` puller databases (imported by `test-router-audit.py` and `router-audit-llm-eval.py`).
- `router-audit-llm-eval.py`: scores a local OpenAI-compatible model against `router-audit` fixtures.

## Related Scripts in `scripts/`

- `scripts/test-image-network.py`: shared KVM boot/network harness used by `scripts/scheduled-maintenance.py` and multiple `test-*-vm.py` suites.
- Target smoke scripts documented directly in feature guides: `scripts/test-appimage.sh`, `scripts/test-distrobox.sh`, `scripts/test-full-utils.sh`, `scripts/test-native-app-deps.sh`, `scripts/test-native-build-tools.sh`, `scripts/test-native-libs.sh`, `scripts/test-podman-rootless.sh`.
