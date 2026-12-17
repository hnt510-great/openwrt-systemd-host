# `scripts/tests/` Test Index

This directory holds host unit tests, LuCI frontend assertions, KVM/VM drivers, disposable guest smoke scripts, and C probes/fixtures. All scripts keep flat top-level paths (except `kernel-upgrade/vm-console.py`) so documentation and validation commands remain stable.

## Running Host Tests

Run from the repository root. [Jenkinsfile](../../Jenkinsfile) uses the same commands.
The pipeline tests the checkout or its existing outputs. It never builds images,
publishes feeds, requests approval, starts a VM or connects to a device.

```sh
python3 -B scripts/tests/run-host-tests.py --gate commit -j4 --junit logs/host-tests.xml
python3 -B scripts/tests/run-host-tests.py --gate artifact -j4 --junit logs/host-tests.xml
```

Use a Linux Jenkins agent with Pipeline and JUnit. Configure the job from SCM.
Prepare the feeds in the workspace at the [recorded revisions](../../configs/feed-mirrors-snapshot.json).
The runner leaves those checkouts alone. Select one test run per job.

| Jenkins parameter | What runs |
| --- | --- |
| `GATE=commit` (default) | Source checks, host fixtures and Node views. Requires Python 3, Node.js, Git, GNU Make, a host C compiler, OpenSSL and standard Linux utilities. No generated config, package links, native root, keys or images are needed. |
| `GATE=artifact` | Native packaging, service and RPC checks against a prepared native build workspace. Includes a signed index check. Run after the build in that workspace. |
| `PROFILE=auto` | Select tests using `NATIVE_CONFIG` or the build's `build_dir/native/tmp/.effective.config`. Explicit `router`, `router-dev` and `desktop` use the corresponding config snapshot for selection. |
| `APK_ONLY=true` | Omit disk and ISO checks. The native tool, repository and sandbox tests still run. |

The two router profiles check the disk image. Desktop also checks the installer
ISO, its offline repository and preflight behavior. Media tests compare the
effective config and output digests to the image manifest. Choosing a profile
does not rebuild the workspace. Profile and APK settings apply only to artifacts.

```sh
python3 -B scripts/tests/run-host-tests.py --gate artifact --profile router --list
python3 -B scripts/tests/run-host-tests.py --gate artifact --profile router-dev --apk-only -j4
python3 -B scripts/tests/run-host-tests.py --gate commit --suite systemd,luci -j4
python3 -B scripts/tests/run-host-tests.py --verify-inventory
python3 -B scripts/tests/run-host-tests.py --gate vm --list
```

Use `--suite` to narrow either gate to `native`, `publish`, `systemd`, `desktop`,
`luci`, `installer` or `uci-history`. Without a gate, `--suite all` selects both
sets of active tests without profile filtering. The `publish` tests exercise
local fixtures. For focused [M16 checks](../../docs/native-build-m16-validation.md)
run `test-native-publish-plan.py` and `test-native-release.py`.

Register each new `test-*.py`, `test-*.js` or `test-*.sh` once in
[the runner](run-host-tests.py). Inventory errors exit with code 2. Failures,
timeouts (default 300 seconds per script) and unexpected skips in a gate exit
with code 1. Known optional checks such as BusyBox ash, whiptail, an old Git
commit or replay APKs remain visible as `SKIP` or `PARTIAL`. Run with `-v` to see
individual cases. JUnit records a separate skipped entry for partial scripts.

### Native fixtures

- Use the [native workspace](../../docs/local-build.md) with native-host tools,
  signed M2 and unified repositories, a native root, package metadata and the
  relevant source archives. Sandbox tests use `scripts/native-run.py` and require
  bubblewrap and user namespaces. Test signatures use temporary keys.
- [native_test.py](native_test.py) resolves the usual `NATIVE_HOST_ROOT`,
  `NATIVE_WORK_DIR`, `NATIVE_REPO_DIR` and `NATIVE_IMAGES_DIR` paths. The sandbox
  accepts `NATIVE_ROOT_DIR` and `NATIVE_ROOT_MANIFEST` overrides.
- Service bridge, needrestart and logd use native C harnesses. Logd also needs
  the ubox archive in `dl/`. Network wait uses native jsonfilter. LuCI RPC tests
  use native ucode. The installer UCI matrix uses native UCI.
- IRQ balance uses the patched native source and built daemon. Its harness and
  the RDP listener use host GLib development files and pkg-config. The optional
  hardware probe (`--native`) is manual. ISO checks use xorriso and unsquashfs.
- `test-installer-components.py` tests planning on source inputs.
  `test-installer-artifacts.py` reuses the VM driver's static media checks.
  For installed service adapters, run `test-native-rootfs.py` separately with
  `INSTALLER_TEST_ROOT` pointing to an extracted rootfs.

### Legacy build fixtures

The following are opt-in local checks. Use these suite flags without `--gate`.
Do not populate the native workspace with cross-toolchain links.

| Selection | Scope |
| --- | --- |
| `--suite audit` | Disabled router-audit feature only. UCI history stays active. |
| `--suite legacy` | Old build/publish wrapper, split feed layouts, legacy scheduler and desktop launcher fixtures. |
| `--suite staged` | Custom branch upgrade check for an older staged desktop. |
| Manual | Privileged checks, patched APK journal, nginx, optical tests and upgrade drivers with explicit inputs. See `NON_HOST_TESTS` in the runner. |

### Coverage notes

The commit tests cover host-tool relocation and integrity, kernel package
metadata, installer overlay isolation, APK hooks, and polkit and Flatpak
administrator rules. The service and RPC checks use native dependencies.
Remaining focused LuCI view gaps include ttyd `term.js`, status `10_system.js`,
system `flash.js` and `openssh.js`. Add small Node fixtures when those views change.

Run the Sunshine GPU matrix only in `test-sunshine-gnome.py`. Both checkout lock
entry points are exercised by `test-native-run.py`. The component ISO driver
includes the base ISO checks. Pass `--combined` to only one installer driver.
The Plasma driver runs the Qt guest probe, and `scripts/test-image-network.py`
with `--kernel-manifest` includes the kernel probe.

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
- `test-installer-components-vm.py` tests selectable installer components offline by default.
  For an upgrade test pass `--feed-root` pointing to a prepared public fixture
  containing `current/native/packages.adb` and `kernel-upgrades/packages.adb`.
  The base case needs a second kernel of the same family. The fixture is served
  on loopback. Use `--static-only` to inspect an ISO without starting a VM.
- `test-native-plasma-vm.py` exercises Plasma and the installed Qt SDK.
- `test-kde-plasma-vm.py`: disposable KVM validation for KDE Plasma 6.8.4.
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
