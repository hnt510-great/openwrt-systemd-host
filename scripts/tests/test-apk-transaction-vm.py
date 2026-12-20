#!/usr/bin/env python3
"""Cut an APK transaction off in a disposable VM and check boot-time recovery.

Boots an exact image through the shared network Guest (qcow2 over the immutable
raw image, isolated LAN) and attaches the build's signed package feeds on a
read-only ext4 disk. Never touches the physical router.

Scenarios, in one boot sequence:
  caller   apk runs inside a KillMode=mixed service (as LuCI runs it inside
           rpcd); stopping that service must not kill it; ordinary reboot is
           refused while it commits.
  power    a large transaction is hard-reset (QMP system_reset) partway
           through; apk-resume.service must finish it offline before
           openwrt-services.service starts.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
import time

from vm_helpers import extract_base, free_port, repository_disk, step

TREE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TREE / 'scripts'))
from native_build.compat import load_script

network = load_script('test-image-network')
FEEDS = TREE / 'bin/systemd/packages/x86_64'
# Core packages whose interruption is not the subject of this test.
SKIP_PREFIXES = ('kmod-', 'linux-image-', 'linux-headers-', 'kernel', 'libc', 'glibc', 'apk-',
                 'busybox', 'base-files', 'systemd', 'procd', 'ubus', 'libubox', 'ld-',
                 'openwrt-kernel-upgrade', 'apk-transaction-guard', 'grub2')


def packages(installed, repo, count):
    sizes = {path.name: path.stat().st_size for path in repo.rglob('*.apk')}
    chosen = []
    for name, version in installed:
        if name.startswith(SKIP_PREFIXES):
            continue
        size = sizes.get(f'{name}-{version}.apk')
        if size:
            chosen.append((size, name))
    chosen.sort(reverse=True)
    # Spread the transaction across package sizes. Replaying the 80 largest
    # desktop packages plus their cached payloads exhausts the writable overlay.
    if count < 1:
        raise ValueError('--count must be positive')
    count = min(count, len(chosen))
    names = [chosen[i * len(chosen) // count][1] for i in range(count)]
    if 'rpcd' not in names:
        names.append('rpcd')
    return names


def boot_libraries(vm, installed):
    """Exercise early users of the overlay even when APK sizes change."""
    owners = json.loads(vm.run(r"""
paths=$(ldd "$(command -v ubusd)" "$(command -v ip)")
libs=$(printf '%s\n' "$paths" | awk '$2 == "=>" && $3 ~ /^\// {print $3}' | sort -u)
test -n "$libs"
apk --no-network --no-cache --repositories-file /dev/null query --match owner --fields name --format json $libs
"""))
    names = {pkg['name'] for pkg in owners if not pkg['name'].startswith(SKIP_PREFIXES)}
    if not names or not names.issubset(dict(installed)):
        raise RuntimeError('Cannot identify installed boot libraries for APK recovery')
    return names


def management_boot(vm):
    """Export fixed labels only. A later restart must not hide a broken loader."""
    status, log = vm.run('journalctl -b --quiet --no-pager -o cat '
                         '-u openwrt-ubusd.service -u openwrt-procd.service', check=False)
    problems = []
    if status or not log:
        problems.append('missing boot journal')
    if 'error while loading shared libraries' in log or 'invalid ELF header' in log:
        problems.append('shared library load failed')
    if 'start-limit-hit' in log:
        problems.append('restart limit reached')
    for unit in ('openwrt-ubusd', 'openwrt-procd'):
        if vm.run(f'systemctl is-active --quiet {unit}.service', check=False)[0]:
            problems.append(unit + ' inactive')
    if problems:
        step('APK recovery: ' + ', '.join(problems))
    return not problems, ', '.join(problems)


def offline_resume(vm):
    # apk-resume logs the source before reinstalling packages. Even a successful
    # replay can push that message far out of the journal's last few lines.
    status, log = vm.run("journalctl -b -u apk-resume.service --no-pager -o cat "
                         "--grep='finishing the interrupted transaction'", check=False)
    offline = 'finishing the interrupted transaction offline from the journal'
    online = 'finishing the interrupted transaction from the configured repositories'
    return status == 0 and offline in log and online not in log, log.strip()[-800:]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--image', type=Path, required=True, help='exact *-combined-efi.img.gz')
    parser.add_argument('--work-dir', type=Path, required=True, help='new empty directory')
    parser.add_argument('--repo', type=Path, default=FEEDS, help='signed package repository used by the image')
    parser.add_argument('--count', type=int, default=80, help='packages to reinstall in the power-cut transaction')
    args = parser.parse_args()
    if args.work_dir.exists() and any(args.work_dir.iterdir()):
        parser.error('--work-dir must be new or empty')
    if not any(args.repo.rglob('packages.adb')):
        parser.error('--repo must contain a signed package index')
    image_sha256 = network.sha256(args.image)
    manifest = args.image.with_name(args.image.name.removesuffix('.img.gz') + '.manifest.json')
    frozen = args.image.parent / 'image-manifest.json'
    if frozen.is_file() and (args.image.parent / 'manifest.json').is_file():
        manifest = frozen
    if manifest.is_file():
        native = json.loads(manifest.read_text())
        index = args.repo / 'packages.adb'
        if not index.is_file() or native['image_sha256'] != image_sha256 or native['repo_index_sha256'] != network.sha256(index):
            parser.error('image and unified repository must match the image manifest')
        installed = [(pkg['name'], pkg['version']) for pkg in native['installed_packages']]
    else:
        legacy = args.image.parent / 'openwrt-x86-64-generic.manifest'
        installed = [(name, version) for name, _, version in
                     (line.partition(' - ') for line in legacy.read_text().splitlines())]
    names = packages(installed, args.repo, args.count)
    if len(names) < 3:
        parser.error('At least three installed packages must be available for the interruption test')
    args.work_dir.mkdir(parents=True, exist_ok=True)
    raw = args.work_dir / 'image.raw'
    extract_base(args.image, raw)
    results = {'image': str(args.image), 'image_sha256': image_sha256, 'repo': str(args.repo),
               'packages': names, 'checks': {}}

    def check(name, passed, detail=''):
        step('APK check: ' + name)
        results['checks'][name] = {'pass': bool(passed), 'detail': detail}
        print(('PASS ' if passed else 'FAIL ') + name + (': ' + detail if detail else ''), flush=True)

    step('prepare offline APK disk and boot')
    disk = args.work_dir / 'feeds.raw'
    repository_disk(args.repo, disk)
    port = free_port()
    devices = [
        '-drive', f'if=virtio,format=raw,readonly=on,file={disk}',
        '-netdev', f'socket,id=lan,listen=127.0.0.1:{port}', '-device', 'virtio-net-pci,netdev=lan',
        '-netdev', 'user,id=wan,restrict=on', '-device', 'virtio-net-pci,netdev=wan',
    ]
    with tempfile.TemporaryDirectory(prefix='owrt-apk-') as runtime:
        vm = network.Guest('apk', args.work_dir, Path(runtime), raw, devices, 2048, rebootable=True)
        try:
            libraries = boot_libraries(vm, installed)
            names.extend(sorted(libraries.difference(names)))
            results['boot_libraries'] = sorted(libraries)
            results['system_state'] = exercise(vm, names, check, libraries)
            network.recovery_lan('apk-recovery', vm, args.work_dir, raw, port)
            check('LAN management after offline recovery', True)
            vm.run('systemctl is-active --quiet openwrt-services.service')
            check('router services active after offline recovery', True)
        finally:
            vm.close()
            (args.work_dir / 'validation.json').write_text(json.dumps(results, indent=2) + '\n')
    failed = [name for name, check_result in results['checks'].items() if not check_result['pass']]
    if failed:
        step('APK failed: ' + ', '.join(failed))
    print('FAILED: ' + ', '.join(failed) if failed else 'All checks passed', flush=True)
    return 1 if failed else 0


def exercise(vm, names, check, libraries):
    caller_packages = ' '.join(dict.fromkeys([*names[:3], 'rpcd']))
    boot_id = vm.run('cat /proc/sys/kernel/random/boot_id')
    mount = 'mkdir -p /mnt/feeds && mount -o ro /dev/vdb /mnt/feeds'
    vm.run(mount)
    vm.run('find /mnt/feeds -maxdepth 2 -name packages.adb -type f | sort > /root/feeds.list; '
           'test -s /root/feeds.list && cat /root/feeds.list')
    apk = 'apk --repositories-file /root/feeds.list --no-network --no-cache --no-progress'
    version = vm.run('apk --version; ls /usr/lib/apk/commit_hooks.d/; systemctl is-enabled apk-resume.service')
    check('image carries APK transaction recovery', '00-transaction-scope' in version and 'enabled' in version,
          version.strip())

    # --- caller: a KillMode=mixed service stops while its apk commits ------
    vm.run(f"systemd-run --unit=fake-rpcd -p KillMode=mixed -p TimeoutStopSec=5s /bin/sh -c "
           f"'{apk} add --force-reinstall {caller_packages} >/root/caller.log 2>&1; "
           f"echo exit=$? >>/root/caller.log'")
    apk_pid = ''
    for _ in range(300):
        status, out = vm.run('ls /lib/apk/db/transaction/journal 2>/dev/null && pgrep -x apk', check=False)
        if status == 0:
            apk_pid = out.split()[-1]
            break
        time.sleep(0.2)
    if not apk_pid.isdigit():
        raise RuntimeError('APK did not reach the commit phase')
    _, cgroup = vm.run(f'cat /proc/{apk_pid}/cgroup; COLUMNS=400 systemd-inhibit --list --no-pager --no-legend', check=False)
    check('apk moved into its own scope', f'apk-transaction-{apk_pid}.scope' in cgroup, cgroup.strip())
    check('shutdown block inhibitor held', 'Package transaction in progress' in cgroup)
    # Guest.run captures output in a file. systemctl checks inhibitors by default
    # only when both stdout and stderr are terminals, as on the original console.
    status, detail = vm.run('test -t 0 && ! systemctl reboot >&0 2>&1', check=False)
    check('systemctl reboot refused while committing', status == 0, detail)
    vm.run('systemctl stop fake-rpcd', check=False)
    for _ in range(1200):
        if vm.run('pgrep -x apk >/dev/null', check=False)[0] != 0:
            break
        time.sleep(0.5)
    log = vm.run('cat /root/caller.log')
    status, _ = vm.run('apk-resume --status', check=False)
    check('apk survived its caller service stopping', 'OK:' in log and status == 0, log[-600:])

    # --- power: hard reset partway through a large transaction ------------
    audit = 'apk audit --system --packages -q 2>/dev/null'
    before = vm.run(audit, timeout=900)
    command = f'{apk} add --force-reinstall {" ".join(names)}'
    vm.run(f'{command} </dev/null >/root/power.log 2>&1 &')
    total, done = len(names), 0
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        _, out = vm.run("grep -E '^\\( *[0-9]+/[0-9]+\\) (Reinstalling|Installing) ' /root/power.log; "
                        "test -f /lib/apk/db/transaction/journal && echo journal", check=False)
        started = re.findall(r'^\( *\d+/\d+\) (?:Reinstalling|Installing) (\S+) ', out, re.M)
        done = len(started)
        # The next package's progress line confirms that its predecessor finished.
        if 'journal' in out.splitlines() and done >= total // 3 and libraries.issubset(started[:-1]):
            break
        if done >= total:
            raise RuntimeError('APK reached the end before the required interruption point')
        time.sleep(0.5)
    else:
        raise TimeoutError('APK did not finish staging the boot libraries with a live journal')
    _, journal = vm.run('grep -c ^change /lib/apk/db/transaction/journal; '
                        'grep -E "^(payloads|attempt)" /lib/apk/db/transaction/journal', check=False)
    check('cut point reached with a journal', done >= total // 3 and 'payloads 1' in journal,
          f'{done}/{total} packages started; {journal.split()}')
    step('hard reset during APK commit')
    vm.qmp_reset()
    try:
        vm.reconnect_after_reboot(timeout=1800)
    except network.UbusUnavailable:
        try:
            management_boot(vm)
        except (RuntimeError, TimeoutError, OSError):
            step('APK recovery: boot diagnostics unavailable')
        raise
    check('management services started without loader failures', *management_boot(vm))
    new_boot = vm.run('cat /proc/sys/kernel/random/boot_id')
    if not boot_id or not new_boot or new_boot == boot_id:
        raise RuntimeError('APK recovery requires a new boot after hard reset')
    for _ in range(360):
        _, state = vm.run('systemctl is-active apk-resume.service', check=False)
        if state.strip() not in ('activating', ''):
            break
        time.sleep(5)
    show = vm.run('systemctl show -p Result -p ExecMainStatus apk-resume.service')
    check('apk-resume.service succeeded', 'Result=success' in show and 'ExecMainStatus=0' in show, show.strip())
    resume_done = vm.run('systemctl show --value -p ExecMainExitTimestampMonotonic apk-resume.service')
    services_start = vm.run('systemctl show --value -p InactiveExitTimestampMonotonic openwrt-services.service')
    resume_done, services_start = int(resume_done.strip() or 0), int(services_start.strip() or 0)
    check('resume finished before openwrt-services started',
          resume_done and services_start and resume_done <= services_start,
          f'resume exited at {resume_done}us, services started at {services_start}us')
    check('resume ran offline from the journal', *offline_resume(vm))
    status, status_out = vm.run('apk-resume --status && test ! -e /lib/apk/db/transaction', check=False)
    check('no journal remains', status == 0, status_out)
    after = vm.run(audit, timeout=900)
    problems = sorted((set(after.split()) - set(before.split())) & set(names))
    check('reinstalled packages match their installed checksums', not problems, ' '.join(problems))
    vm.run('mountpoint -q /mnt/feeds || (' + mount + ')')
    status, simulate = vm.run('apk --repositories-file /root/feeds.list --no-network --no-cache fix --simulate', check=False)
    check('apk fix finds nothing broken', status == 0 and 'Reinstalling' not in simulate, simulate.strip()[-400:])
    state = vm.run('systemctl is-system-running || :; systemctl --failed --no-legend --no-pager')
    print(state, flush=True)
    return state


if __name__ == '__main__':
    sys.exit(main())
