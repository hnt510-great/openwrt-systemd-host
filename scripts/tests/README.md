# `scripts/tests/` Test Index

This directory holds host unit tests, LuCI frontend assertions, KVM/VM drivers, disposable guest smoke scripts, and C probes/fixtures. All scripts keep flat top-level paths (except `kernel-upgrade/vm-console.py`) so documentation and validation commands remain stable.

## Daily pushes

This workflow applies to a configured Gitea and Jenkins installation.
A GitHub checkout of `main` uses ordinary Git pushes. It has no preconfigured
`ci` remote, push alias or Jenkins report directory.

For Gitea status updates, set `GITEA_REPOSITORY` to `owner/repository` in
the Jenkins job environment and configure the `gt` client. Jenkins supplies
`BUILD_URL` for console links. Without a repository setting the job records
a reporting error and continues checking the candidate.

In that installation, commit locally on the main repository's `main`
branch. The [pre-commit hook](#running-host-tests) checks the staged snapshot.
Once authorized to push, run the repository-local alias for
[`scripts/push-and-wait.py`](../push-and-wait.py).

```sh
git push-and-wait
```

The command sends the current commit to `ci/main` on Gitea
and waits for that exact SHA. Jenkins
[polls](../jenkins-push.groovy) every 30 seconds for the latest candidate.
[Source CI](../../Jenkinsfile.ci) reports `jenkins/openwrt-ci` on the Gitea
commit, starting with `pending`. After static checks and the full commit suite
pass, Jenkins fast-forwards the protected `main` branch and
reports `success`. This job never builds or publishes APKs. See the separate
[release workflow](../../docs/lan-apk-feeds.md#jenkins).

| Exit | Meaning | Next step |
| --- | --- | --- |
| 0 | Jenkins confirmed the merge | Check the reported SHA. Run `git fetch origin` to refresh the local tracking branch if needed. |
| 1 | A check failed | Read the failed stage and any test names printed in the terminal. Inspect the logs, fix the cause, commit and repeat `git push-and-wait`. |
| 2 | Push, CI, report or timeout error | Check the candidate SHA, Jenkins run and protected branch before retrying. A newer push may have superseded the candidate. |

After static checks and dependency restoration, Jenkins checks the full diff
from `main` to the candidate SHA. If every changed path is a non-executable
regular document, Jenkins skips Gemini and sets `review.skipped` to
`docs-only` in `summary.json`. Static checks, host tests and merge rules
still apply. No review report is expected for a skipped build.

Recognized documents include `.md`, `.markdown`, `.rst`, `.adoc`, plain
`README`, `CHANGELOG`, `CONTRIBUTING`, `AUTHORS`, `NEWS` and `.txt` files
under `docs/`. Both paths of a rename must qualify. Mixed changes, scripts,
configuration files, symlinks and executable mode changes still get reviewed.

For other changes Jenkins queues the base and candidate SHAs in
`/var/lib/jenkins/openwrt-reviews/`. The host tests and
merge proceed immediately. A serial [worker](../../configs/openwrt-review.service)
restores a separate checkout and asks the [reviewer](../jenkins_review.py)
to run Gemini Neon in the background. The default reasoning effort is `high`.
Gemini receives the full cumulative diff, candidate messages, commit subjects,
source and pinned feeds. The prompt asks it to skip unchanged upstream patches
and review local changes, conflict resolutions and integration risks. It asks
for concrete examples of brittle hardcoding, duplicated logic that could reuse
an existing implementation and workarounds that leave the root cause intact.
Findings with one root cause should be grouped together. It reviews
changes of uncertain origin. A pure upstream sync still uses quota and can
return `approve` with a summary explaining that upstream code was skipped.
The worker escapes invalid UTF-8 bytes and NUL as `\xNN` in `changes.diff`,
`commits.txt` and `history.txt` so the reader can open them as text.
Files in `tree/` retain their original bytes. The source snapshot excludes
symlinks and Git metadata. Bubblewrap mounts it read-only at `/workspace/tree`
and provides a private `/tmp`. The reviewer can run shell commands in
[agy's terminal sandbox](https://antigravity.google/docs/sandbox/?tab=cli)
to check assumptions with small, independent examples. For instance, it
can feed a minimal rule to `make -f -` and inspect the expanded value.
The instructions prohibit running untrusted repository or website code.
The worker asks for evidence and distinguishes unverified hypotheses from
findings that warrant changes.

The CLI uses `--sandbox` and `proceed-in-sandbox` without a blanket command
grant. Commands outside the sandbox cannot be approved interactively in
the background. The terminal cannot read the reviewer's login profile.
The [URL read permission](https://antigravity.google/docs/permissions/)
allows documentation lookup on any domain, including HTTPS requests from
the terminal. The reviewer relies on prompt instructions to limit queries
to public technical terms, avoid intranet access and keep private inputs
out of requests to websites. Browser actions, browser downloads, direct file
edits and MCP remain disabled. The Google account used by `owrt-review`
consumes Antigravity quota and review materials can be sent to Google.
Only submit code suitable for that service.

To edit the defaults, sign in to [openwrt-review-settings](http://192.0.2.119:8080/job/openwrt-review-settings/)
and choose **Build with Parameters**. Edit the multiline `GEMINI_PROMPT` and
select `high`, `medium`, `low` or `xhigh` under `GEMINI_EFFORT`. Click **Build**
to save. This settings job does not start a review, source build or release.
Select `RESET_DEFAULTS` to restore the shipped prompt and `high`. The form
reloads saved values within ten seconds of a successful save and on restart.
The prompt must contain text and fit in 32 KiB of UTF-8. Keep secrets out of
it, since Jenkins retains build parameters and the CLI sends the prompt to Gemini.
The reviewer always adds the candidate SHA instructions, the rule to treat
repository contents as untrusted data and the response format.

The queue snapshots the prompt and effort when each review is enqueued.
Subsequent settings changes apply to new reviews. Compare the `model`, `effort`
and full `prompt_sha256` in `summary.json` under `review` with `review.json`.
The source CI reports omit the configured prompt text.

Read `review.md` or `review.json` under `/var/lib/openwrt-ci/checks/<sha>/`.
The Jenkins build page shows the advisory verdict, finding count and
elapsed time in its description. Open `logs/review.md` or `logs/review.json`
in the build artifacts for details. Refresh the page if the review is still
pending. The [controller hook](../../docs/lan-apk-feeds.md#controller-job-definitions)
attaches these files after the worker finishes. The CI summary
records queue submission only. Match the build number in `review.json`
before using a result for a retried SHA. Check `journalctl -u openwrt-review`
for worker errors.
`request_changes` is advice. `incomplete` includes authentication errors,
timeouts (20 minutes for the CLI) and invalid responses. The review service
has 25 minutes total for checkout, dependency restoration, review and reporting.
Its cgroup limits the worker and child commands to two CPUs worth of
processing time, 4 GiB of memory and 256 tasks.
Neither verdict blocks the existing checks or merge. Static failures skip review entirely.

The Jenkins node runs the root-owned copies of `jenkins-push.py` and
`jenkins_review.py` in `/opt/jenkins/openwrt/scripts`. Install the helper
before switching the push script. Keep the official CLI at `/opt/jenkins/agy`
and Bubblewrap at `/usr/bin/bwrap`. Sandboxed commands require nested user
namespaces and `/proc/self/exe` inside Bubblewrap. When upgrading agy,
verify a read-only checkout, a working scratch file in `/tmp` and a public
documentation query with synthetic input before processing new reviews.
The system user `owrt-review` has a
private home and traverse-only ACL on `/var/lib/openwrt-check`. The sudoers
entry in `/etc/sudoers.d/openwrt-review` grants Jenkins just this command:

```text
jenkins ALL=(owrt-review) NOPASSWD: /usr/bin/python3 -I -B /opt/jenkins/openwrt/scripts/jenkins_review.py
```

Create the queue directory owned by Jenkins (0700). Install both
`configs/openwrt-review.{service,path}` under `/etc/systemd/system/`,
run `systemctl daemon-reload` and enable `systemctl enable --now openwrt-review.path`.

To renew authorization on the Jenkins host, run
`cd /tmp && sudo -Hu owrt-review /opt/jenkins/agy login --no-browser`
in a private terminal. Keep the authorization code out of build logs.

The default wait is 600 seconds. Use `git push-and-wait --timeout 900` to
allow 15 minutes. A timeout leaves Jenkins running. The poller skips the
last scheduled SHA, so pushing the same commit again may reuse its report.

### Inspect a source check

Use the full SHA printed at push time, even if local HEAD has moved.
Run the following from the submitted revision.

```sh
sha=$(git rev-parse HEAD)
report=/var/lib/openwrt-ci/checks/$sha
cat "$report/summary.json"
```

Agents should match `commit` to the submitted SHA, check `target == "main"` and require both
`status == "success"` and `merged == true` before reporting a merge.
For `failure` or `error`, inspect `failed_stage`, `error`, `failed_tests`
and `console_url`. Check `static.log` for source errors and `host-tests.log`
and `junit.xml` for test failures in the same directory. Early failures can
leave later reports absent. If Gitea feedback is missing, check
`status_update_error` and the Jenkins console.

### Asynchronous pushes

With a push refspec targeting the candidate branch, `git push` returns immediately.
From another checkout with Gitea as `origin`, the equivalent command is
`git push origin HEAD:refs/heads/ci/main`. Check the submitted
SHA on Gitea or Jenkins to confirm the merge. The synchronous alias depends
on this host's `ci` remote and local report directory. The checkout directory
remains `~/openwrt_native_build`. Use the `main` branch there.
The main repository uses `branch.main.pushRemote=ci` and
`remote.ci.push=refs/heads/main:refs/heads/ci/main`. Keep the existing
`openwrt_native_build` branch as a protected historical reference.

## Running Host Tests

The native commit gate includes `test-native-ninja.py`. The separate
[signed sandbox check](../../docs/native-ninja.md#真实沙箱回归) needs a verified
native root, the signed sccache tool and both development APKs. It creates its
own short-lived test key and never publishes its fixture packages.

The project hook runs `git diff --cached --check`, [changed-file checks](static_checks.py)
and the full commit suite on the staged snapshot. The checks use Python AST,
Ruff undefined-name rules, shell syntax, ShellCheck errors, Node syntax, JSON parsing,
LuaJIT loadfile and Ucode parsing. The host provides Ruff, ShellCheck and Ucode in
`/opt/jenkins/checks`. Enable it once per checkout with `git config core.hooksPath .githooks`.
The hook needs the local feed checkouts, Python, Node, Git, Make and OpenSSL.
The libvirt audio checks need `getfacl`, `setfacl`, `virt-xml-validate` and the
libvirt domain schemas. On Ubuntu 26.04 these come from `acl`, `libvirt-clients`
and `libvirt-common`. The validator also uses `xmllint` from `libxml2-utils`.
Running `test-libvirt-audio.py` directly reports missing ACL tools or the
validator as skips for the affected cases. The commit gate requires those cases.

Compiler-dependent fixtures stay available by running `test-luci-podman-runtime.py`
and `test-parallel-build-staging.py` directly.

```sh
python3 -B scripts/tests/run-host-tests.py --gate commit -j4 --junit logs/host-tests.xml
python3 -B scripts/tests/run-host-tests.py --gate artifact -j4 --junit logs/host-tests.xml
```

The second command runs the local build-workspace tests. For the Jenkins release
job see [candidate submission](../../docs/lan-apk-feeds.md#jenkins).
[Jenkinsfile](../../Jenkinsfile) takes only `CANDIDATE`. The local AI prepares a
[case plan](../../docs/vm-test-selection.md) before submission. The installed
launcher validates the plan and calls the candidate commit's runner with
`--gate vm --frozen /bundle`. Missing or stale plans fall back to all applicable
cases. Invalid plans block the job.
The artifact gate remains available locally. Register artifact checks that can
run on a frozen bundle in both `ARTIFACT` and `FROZEN`.

[Native profiles](native_profiles.py) come from `configs/x86-64-native-*.config`.
`router` and `router-dev` check the disk image. Both `desktop` and `full` also
check the installer ISO, its offline repository and preflight behavior.
`--apk-only` skips the media checks in artifact jobs.

Choosing a profile does not rebuild the workspace. The artifact media test compares
the profile with the effective configuration and verifies digests against the image
manifest. The VM gate checks the installed packages and ISO in that manifest.
Both checks use ISO availability and the presence of `gcc`, `gcc-full`,
`openwrt-desktop` and `openwrt-build-deps`. The self-hosting package
`openwrt-build-deps` distinguishes `desktop` from `full`. Both include `gcc-full`.
Local VM previews with `--profile` use the snapshot. With `--frozen` even a
preview checks the supplied image manifest.

```sh
python3 -B scripts/tests/run-host-tests.py --gate artifact --profile router --list
python3 -B scripts/tests/run-host-tests.py --gate artifact --profile full --list
python3 -B scripts/tests/run-host-tests.py --gate artifact --profile router-dev --apk-only -j4
python3 -B scripts/tests/run-host-tests.py --gate commit --suite systemd,luci -j4
python3 -B scripts/tests/run-host-tests.py --verify-inventory
python3 -B scripts/tests/run-host-tests.py --gate vm --list
```

Use `--suite` to narrow the commit or artifact gate to `native`, `publish`, `systemd`, `desktop`,
`luci`, `installer` or `uci-history`. Without a gate, `--suite all` selects both
sets of active tests without profile filtering. The `publish` tests exercise
local fixtures. For focused [M16 checks](../../docs/native-build-m16-validation.md)
run `test-native-publish-plan.py` and `test-native-release.py`.

Register each new `test-*.py`, `test-*.js` or `test-*.sh` once in
[the runner](run-host-tests.py). Inventory errors exit with code 2. Failures,
timeouts (default 300 seconds per host script, 3600 seconds for VM tests) and unexpected skips in a gate exit
with code 1. Known optional checks such as BusyBox ash, whiptail, an old Git
commit or replay APKs remain visible as `SKIP` or `PARTIAL`. Run with `-v` to see
individual cases. JUnit records a separate skipped entry for partial scripts.

### Native fixtures

- Reuse the [existing native workspace](../../docs/local-build.md#复用同一套构建目录) with native-host tools,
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
| `--suite compiler` | LuCI Podman runtime fixture. Run the parallel staging script directly for its compiler checks. |
| `--suite audit` | Router audit tests. The desktop profile includes the package with collection off by default. UCI history stays in the commit gate. |
| `--suite legacy` | Old build/publish wrapper, split feed layouts, legacy scheduler and desktop launcher fixtures. |
| `--suite staged` | Custom branch upgrade check for an older staged desktop. |
| Manual | Privileged checks, patched APK journal, nginx, optical tests and upgrade drivers with explicit inputs. See `NON_HOST_TESTS` in the runner. |

### Coverage notes

The commit tests include the desktop setup backend, its LuCI view and dnsmasq reloads.
They cover host-tool relocation and integrity, kernel package
metadata, installer overlay isolation, APK hooks, and polkit and Flatpak
administrator rules. The service and RPC checks use native dependencies.
Remaining focused LuCI view gaps include ttyd `term.js`, status `10_system.js`,
system `flash.js` and `openssh.js`. Add small Node fixtures when those views change.

Run the Sunshine GPU matrix only in `test-sunshine-gnome.py`. Both checkout lock
entry points are exercised by `test-native-run.py`. The component ISO driver
includes the base ISO checks. Pass `--combined` to only one installer driver.
The standalone Plasma driver without `--smoke` runs the Qt guest probe, and `scripts/test-image-network.py`
with `--kernel-manifest` includes the kernel probe.

Run `sh test-native-gcc16-guest.sh` inside a disposable x86_64 guest with
`gcc-full`, binutils, i686 execution enabled and no GPU passthrough. The probe
builds and runs all 11 front ends in 64-bit mode and all except COBOL in
32-bit mode. It also checks LTO, both OpenMP offload images, CPU fallback
and the diagnostic when a target device is mandatory. Hardware execution
requires a separate GPU test.

### Legacy Weston IME acceptance

With a staged Weston RDP backend and desktop IME packages, run `python3 scripts/tests/desktop-ime-smoke.py` explicitly. It builds `desktop-ime-entry.c` and `desktop-ime-rdp.c`, drives the Pinyin and English toggles over RDP, checks the committed text `你好abc` and saves a candidate screenshot. The default desktop profile uses GNOME or Plasma. See the [GNOME desktop validation](../../docs/gnome-desktop-validation.md) for the current GNOME input checks.

## Non-Host Test Categories

### Run VM tests

Jenkins runs the VM gate before publication. Locally, use the same
entry point from the repository root. The commit and APK-only gates never boot
guests. Each profile uses its own image for the router checks.

```sh
python3 -B scripts/tests/run-host-tests.py --gate vm --list
python3 -B scripts/tests/run-host-tests.py --gate vm
python3 -B scripts/tests/run-host-tests.py --gate vm --suite smoke
python3 -B scripts/tests/run-host-tests.py --gate vm --suite virtualization,systemd
python3 -B scripts/tests/run-host-tests.py --gate vm --suite all --profile router --list
python3 -B scripts/tests/run-host-tests.py --gate vm --profile full --list
```

Without a selection the VM gate runs all applicable suites. Use `--suite`
for a focused local run. For a frozen candidate use `--plan` to select exact
case names instead. Preview without KVM from the repository root.

```sh
python3 -B scripts/tests/run-host-tests.py --gate vm --frozen "$candidate" --plan "$plan" --list
```

Plans always include `network-smoke` in the effective selection. Jenkins
blocks publication if a required case is skipped or missing. For full runs,
the image's installed packages and ISO support determine applicability.
See the [selection guide](../../docs/vm-test-selection.md) for case IDs and
the [submission guide](../../docs/lan-apk-feeds.md#jenkins) for archived
plans and effective decisions.

| Suite | Coverage |
| --- | --- |
| smoke | LAN client, router and private WAN VMs check DHCP, DNS, NAT, LuCI and ubus. With passt and openwrt-podman-rootless installed, test rootless TCP forwarding. With amd64 headers and build tools, build, check, load and unload an external kernel module. |
| network | Smoke plus one PPPoE dial and a LAN DNS and forwarding check through the router to the access concentrator. |
| systemd, virtualization | Share the smoke guests. Check services, boot readiness, libvirt, virt-manager, SPICE and nested KVM as applicable. Check SSH and, for libvirt, management port isolation once after the probes. |
| desktop | Start native Plasma and verify one RDP session using received graphics updates and a clipboard marker. |
| upgrade | Recover an interrupted APK transaction, switch kernels and roll back. Verify each recovered system from a separate LAN guest. |
| installer | One BIOS optical install with static WAN (`b`) and one UEFI USB offline install with DHCP (`full_desktop`). Verify GNOME and Plasma switching on the latter. Both check remote access and forwarding with separate LAN and WAN guests. |

The release catalog excludes daed, UCI history, separate KDE and GNOME installs,
extra disk combinations, failsafe, redial and desktop application checks.
Their standalone drivers remain available for targeted development work.

Use Linux with writable `/dev/kvm`, QEMU x86_64, qemu-img, OVMF, Python 3.11+
and scratch space in `/var/tmp`. The runner verifies the media against the native
manifest in `NATIVE_IMAGES_DIR`. Local runs default to one driver. Use `-j2` or
`-j3` with bubblewrap for isolated parallel drivers. Each has disposable
disks and a timeout of 3600 seconds (override with `--timeout`).
Jenkins requests three lanes in one job. Available memory, CPU affinity
and load can reduce the lane count. Each lane runs one driver at a time.
The two installation drivers never overlap. Parallel drivers have private
loopback, PID and temporary namespaces and separate writable overlays.
The verified disk image is unpacked once and mounted read-only for reuse.
The runner records lanes, active drivers and start/end offsets in
`summary.json`. A failure stops dispatch and cancels other drivers.
Cancelled work is `SKIP` with step `cancelled`, not a second failure. A driver
that exits 130 on its own still fails. The first failure always blocks publication.
Full runs report absent profile features as SKIP. Missing required inputs
fail the selected driver. Only provision the inputs for the cases you run.

Every driver and shared check has required network links in
[`vm_plan.NETWORK_LINKS`](../native_build/vm_plan.py). Call `track_link` before
an actual protocol exchange and its returned function afterward. Both guests
must keep distinct, stable kernel boot IDs and show positive RX and TX deltas.
Local probes share one `services` link record. The runner and installed Jenkins launcher check the records in
`results[].network_links`. Protocol assertions still determine success.
The graphical FreeRDP client runs under Xvfb on the host. Its only connection
is to the LAN client VM, which checks X.224 and opens the desktop TCP connection.
The standalone KDE ISO driver also checks LuCI and Sunshine from that guest.
Jenkins isolates the entire VM runner in its own network namespace. QEMU
uses private loopback sockets as dedicated point-to-point links.

- PPPoE needs rp-pppoe-common and rp-pppoe-server APKs in `NATIVE_REPO_DIR`.
  The standalone ISO driver also accepts both files via `--ac-apk` for case c.
- Virtualization needs nested KVM. Plasma RDP uses FreeRDP 3, xvfb-run,
  xclip and xdotool. The standalone Plasma driver additionally uses ffmpeg
  and accepts a read-only ext4 disk via `--fixtures` for AppImage and Flatpak.
- APK recovery attaches the matching signed `NATIVE_REPO_DIR` as a read-only
  virtio disk. Like PPPoE, it uses the shared `Guest` serial protocol in
  `scripts/test-image-network.py`. A reset must reach a new kernel and a new
  boot ID. Console corruption can trigger a reread of saved output, never a
  replay of the command.
  Kernel rollback needs a second same-family release in
  `$VM_FEED_ROOT/kernel-upgrades/packages.adb` with its signed packages.
  These tests and the KDE ISO case use mkfs.ext4 to attach read-only data.
- Live VLESS, hotplug against an existing SSH/QMP guest and the GPU reset
  harness with a separate kernel/initrd remain manual.

Keep the image's frozen `packages.adb` and its APKs together until the VM
stage finishes. A later rebuild of the development index can change its
digest. Use the frozen repository as `NATIVE_REPO_DIR` for the VM stage only.
For kernel tests, point `VM_FEED_ROOT` at a fixed local snapshot containing
the signed `kernel-upgrades` directory. No publication is needed. The driver
prefers the active kernel from the fixture manifest when it differs from
the candidate and belongs to the same family. Otherwise it chooses the newest
other generation of that family. An older kernel tests switching and rollback.

Agents read `logs/vm-tests/summary.json` locally or `/var/lib/openwrt-ci/logs/<number>/vm/vm-tests/summary.json` on the Jenkins host for status, image digest, failed step,
source location, exit code and log path. Jenkins archives that file,
`logs/vm-tests/junit.xml` and the filtered failure logs even on failure.
Raw serial output, commands and disks stay in the disposable directory.
After recording results and stopping the VM, remove your own disposable
test disks. Preserve the frozen bundle and the incremental build workspace.
A driver failure exits 1 and setup errors exit 2.

### KVM / VM Drivers (Host-driven QEMU, disposable disks only)

- `kernel-upgrade/vm-console.py`: standalone JSON-line serial controller for disposable EFI/BIOS OpenWrt VMs (requires pexpect).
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
- `test-uci-history-vm.py`: standalone exact-image KVM check for `uci-history` rollback and reboot recovery.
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
