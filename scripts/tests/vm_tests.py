"""Selection and execution of isolated VM tests. Drivers keep their standalone CLIs."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from native_test import ROOT, IMAGES, REPO
from vm_helpers import GUEST_CHECKS, ovmf_files

TESTS = ROOT / 'scripts/tests'
REPORTS = ROOT / 'logs/vm-tests'
MANIFEST = 'openwrt-x86-64-generic-squashfs-combined-efi.manifest.json'
# Select individual drivers for changes, whole groups for explicit local runs.
GROUPS = {
    'smoke': ('network-smoke',),
    'network': ('pppoe', 'daed', 'daed-client'),
    'systemd': ('services',),
    'virtualization': ('virtualization',),
    'desktop': ('plasma', 'kde-iso', 'gnome'),
    'upgrade': ('apk', 'kernel', 'uci-history'),
    'installer': ('iso', 'components'),
}
DRIVERS = {
    'network-smoke': '../test-image-network.py',
    'pppoe': 'test-systemd-router-pppoe-vm.py',
    'daed': 'test-daed-vm.py',
    'daed-client': 'test-daed-client-features-vm.py',
    'plasma': 'test-native-plasma-vm.py',
    'kde-iso': 'test-kde-plasma-vm.py',
    'gnome': 'test-installer-components-vm.py',
    'apk': 'test-apk-transaction-vm.py',
    'kernel': 'test-installer-components-vm.py',
    'uci-history': 'test-uci-history-vm.py',
    'iso': 'test-installer-iso-vm.py',
    'components': 'test-installer-components-vm.py',
}
REQUIRES = {
    'pppoe': 'ppp-mod-pppoe', 'daed': 'daed', 'daed-client': 'daed',
    'virtualization': 'qemu-x86_64-softmmu', 'plasma': 'plasma-workspace',
    'kde-iso': 'plasma-workspace', 'gnome': 'gnome-shell', 'apk': 'apk-transaction-guard',
    'kernel': 'openwrt-kernel-upgrade', 'uci-history': 'uci-history',
}
ISO_CASES = {'gnome', 'kde-iso', 'iso', 'components'}
RULES = {
    'pppoe': r'network/|ppp|netifd|firewall|dnsmasq|odhcpd|nftables',
    'daed daed-client': r'daed',
    'services': r'systemd|procd|ubus|dbus|logd|journald|/ubox/|udev|boot-readiness',
    'virtualization': r'qemu|libvirt|virt-manager|virtio|spice|virt-headless|virgl|desktop-kernel|kvm',
    'plasma kde-iso': r'plasma|kde|kwin|krdp|konsole|qt6|sunshine|fcitx|flatpak|appimage',
    'gnome': r'gnome|mutter|gdm',
    'plasma gnome': r'openwrt-desktop|luci-app-desktop|desktop[-./]|pipewire|wayland|mesa|xdg-desktop',
    'apk': r'package/system/apk/|apk-transaction|apk-tools|apk-resume|lan-apk-feeds',
    'kernel': r'openwrt-kernel-upgrade|kernelctl|kernel-upgrade|kernel-bundle|native_build/kernel/',
    'uci-history': r'uci-history',
    'iso components': r'installer|native_build/image/|target/linux/x86/image/',
}


def git(root, *args):
    return subprocess.check_output(['git', '-C', root, *args], stderr=subprocess.PIPE, text=True)


def changed_paths(base):
    """Include feed-local source changes when the recorded commit moves."""
    warnings = []
    if base and base == git(ROOT, 'rev-parse', 'HEAD').strip():
        return [], []
    try:
        rev = git(ROOT, 'rev-parse', '--verify', '--end-of-options', (base or 'HEAD^') + '^{commit}').strip()
    except subprocess.CalledProcessError:
        if base:
            raise ValueError('Git comparison base unavailable. Fetch history or set --base.')
        return [], ['No parent commit available. Running network smoke only.']
    paths = git(ROOT, 'diff', '--no-renames', '--name-only', rev, '--').splitlines()
    snapshot = 'configs/feed-mirrors-snapshot.json'
    if snapshot in paths:
        current = json.loads((ROOT / snapshot).read_text())
        try:
            previous = json.loads(git(ROOT, 'show', rev + ':' + snapshot))
        except subprocess.CalledProcessError:
            previous = {}
        for feed, spec in current.items():
            old = previous.get(feed, {}).get('commit')
            if old == spec['commit']:
                continue
            try:
                if not old:
                    raise ValueError
                files = git(ROOT / 'feeds' / feed, 'diff', '--no-renames', '--name-only',
                            old, spec['commit'], '--').splitlines()
            except (ValueError, subprocess.CalledProcessError):
                warnings.append(f'{feed} history unavailable, using snapshot patch paths')
                patch = ROOT / spec['patch']
                files = re.findall(r'^diff --git a/(.*?) b/', patch.read_text(), re.M) if patch.exists() else []
            paths.extend(f'feeds/{feed}/{file}' for file in files)
    return paths, warnings


def select(suites, paths, packages, has_iso):
    names = {s.strip() for item in suites for s in item.split(',')}
    if not names or names == {'auto'}:
        chosen = {'network-smoke'}
        for path in paths:
            if path.startswith('docs/') or path.endswith('.md'):
                continue
            for cases, pattern in RULES.items():
                if re.search(pattern, path.lower()):
                    chosen.update(cases.split())
    else:
        unknown = names - GROUPS.keys() - {'all'}
        if unknown:
            raise ValueError('Unknown VM suite. Choose auto, all, ' + ', '.join(GROUPS))
        chosen = {case for group, cases in GROUPS.items() if group in names or 'all' in names for case in cases}
    if 'components' in chosen:
        chosen.discard('gnome')  # full_desktop already boots GNOME
    plan = {}
    for cases in GROUPS.values():
        for name in cases:
            if name not in chosen:
                continue
            reason = ''
            if name in ISO_CASES and not has_iso:
                reason = 'Profile does not produce an installer ISO'
            elif name in REQUIRES and REQUIRES[name] not in packages:
                reason = f'{REQUIRES[name]} not installed in this image'
            plan[name] = reason
    return plan


def guest_checks(plan, packages):
    checks = []
    if plan.get('services') == '':
        checks.append('systemd-guest-smoke.sh')
        if 'systemd-hostnamed' in packages:
            checks.append('boot-readiness-guest.py')
    if plan.get('virtualization') == '':
        checks.append('libvirt-guest-smoke.sh')
        if 'python3-libvirt' in packages:
            checks.append('test-libvirt-secondary-drivers.py')
        if 'virt-manager' in packages:
            checks += ['virt-manager-smoke.sh', 'virtio-spice-smoke.py', 'desktop-kernel-smoke.py']
    return checks


def command(name, work, media, probes):
    image = IMAGES / Path(media['image_path']).name
    cmd = [sys.executable, '-B', str((TESTS / DRIVERS[name]).resolve())]
    if name in ISO_CASES:
        iso = IMAGES / Path(media['installer_iso']['path']).name
        if not iso.is_file():
            raise ValueError(f'Missing ISO: {iso.name}')
        with iso.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != media['installer_iso']['sha256']:
                raise ValueError('Installer ISO digest does not match the native manifest')
        cmd += ['--iso', str(iso)]
    else:
        cmd += ['--image', str(image)]
    cmd += ['--work' if name in ISO_CASES or name in ('plasma', 'kernel') else '--work-dir', str(work)]
    if name == 'network-smoke':
        for probe in probes:
            cmd.extend(['--guest-check', probe])
    if name == 'pppoe':
        cmd.append('--ac-apk')
        for pkg in ('common', 'server'):
            files = list(REPO.glob(f'rp-pppoe-{pkg}-[0-9]*.apk'))
            if len(files) != 1:
                raise ValueError(f'Expected one rp-pppoe-{pkg} APK in NATIVE_REPO_DIR')
            cmd.append(str(files[0]))
        if 'openwrt-desktop' in {p['name'] for p in media['installed_packages']}:
            cmd.append('--desktop')
    if name == 'apk':
        with (REPO / 'packages.adb').open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != media['repo_index_sha256']:
                raise ValueError('NATIVE_REPO_DIR index does not match this image manifest')
        cmd += ['--repo', str(REPO)]
    if name == 'kernel':
        feed = os.environ.get('VM_FEED_ROOT')
        if not feed or not (Path(feed) / 'kernel-upgrades/packages.adb').is_file():
            raise ValueError('Set VM_FEED_ROOT to a signed fixture with kernel-upgrades/packages.adb and a second kernel')
        cmd += ['--feed-root', str(Path(feed).resolve())]
    if name == 'gnome':
        cmd += ['--case', 'full_desktop', '--check-session-switch']
    if name == 'components':
        cmd += ['--check-session-switch', '--combined', str(image)]
    if name == 'iso':
        cmd += ['--media', 'cdrom']
    if name in ('plasma', 'kde-iso'):
        tools = ['xvfb-run', 'xclip', 'xdotool', 'ffmpeg']
        missing = [tool for tool in tools if not shutil.which(tool)]
        if not (shutil.which('xfreerdp3') or shutil.which('xfreerdp')):
            missing.append('xfreerdp3')
        if missing:
            raise ValueError('Missing desktop test tools: ' + ', '.join(missing))
        if name == 'plasma' and os.environ.get('VM_DESKTOP_FIXTURES'):
            disk = Path(os.environ['VM_DESKTOP_FIXTURES'])
            if not disk.is_file():
                raise ValueError('VM_DESKTOP_FIXTURES is not a file')
            cmd += ['--fixtures', str(disk.resolve())]
    return cmd


def diagnostic(log, step):
    """Export locations and error types only. Commands and console data may contain secrets."""
    lines = log.read_text(errors='replace').splitlines()
    frames, types = [], []
    for line in lines:
        frame = re.match(r'  File ".*/([\w.-]+\.py)", line (\d+), in (\w+)', line)
        if frame:
            frames.append('%s:%s in %s' % frame.groups())
        error = re.match(r'^(?:\w+\.)*(\w*(?:Error|Exception|Expired|Interrupt))\b', line)
        if error:
            types.append(error[1])
    return '\n'.join([step, *frames[-6:], *types[-2:]])


def execute(cmd, directory, timeout):
    log = directory / 'driver.log'
    trace = directory / 'steps'
    env = dict(os.environ, OPENWRT_VM_STEPS=str(trace), TMPDIR=str(directory))
    env.pop('PYTHONOPTIMIZE', None)
    with log.open('wb') as output:
        proc = subprocess.Popen(cmd, cwd=ROOT, start_new_session=True, env=env,
                                stdout=output, stderr=subprocess.STDOUT)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            code = 124
        finally:
            # The entire driver group belongs to this run, including its QEMU children.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                # A console controller may still be stopping a separate PTY child.
                for _ in range(50):
                    proc.poll()
                    os.killpg(proc.pid, 0)
                    time.sleep(0.1)
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    steps = trace.read_text().splitlines() if trace.exists() else []
    # Keep the named phase (e.g. LAN DHCP) separate from the command's source location.
    phases = [item for item in steps if not re.search(r'\.py:\d+ |^guest exit ', item)]
    step = phases[-1] if phases else steps[-1] if steps else 'driver startup'
    details = diagnostic(log, '\n'.join(steps[-8:])) if code else ''
    if code == 124:
        details = f'TIMEOUT after {timeout}s\n' + details
    if code:
        # Serial logs include shell input and credentials. Export only diagnostic events.
        events = []
        for path in sorted(directory.rglob('*.log')):
            for line in path.read_text(errors='replace').splitlines():
                if re.search(r'(?i)password|passwd|token|secret|key[=:]|authorization|cookie|://|[#$>] ', line):
                    continue
                if re.match(r'^(?:\[ *[0-9.]+\] |systemd\[1\]: |qemu-system-x86_64: |[A-Z][a-z]{2} +\d+ .*?\[\d+\]: )', line):
                    events.append(f'{path.name}: {line[:400]}')
        if events:
            details += '\n' + '\n'.join(events[-150:])
    return code, step, details


def metadata(profile, listing):
    path = IMAGES / ('image-manifest.json' if os.getenv('OPENWRT_FROZEN') else MANIFEST)
    if listing and (profile or not path.is_file()):
        if not profile:
            return {}, set(REQUIRES.values()), True
        config = (ROOT / f'configs/x86-64-native-{profile}.config').read_text().splitlines()
        packages = {line[15:-2] for line in config if line.startswith('CONFIG_PACKAGE_') and line.endswith('=y')}
        return {}, packages, 'CONFIG_INSTALLER_ISO_IMAGES=y' in config
    media = json.loads(path.read_text())
    packages = {pkg['name'] for pkg in media['installed_packages']}
    actual = 'desktop' if 'openwrt-desktop' in packages else 'router-dev' if 'gcc' in packages else 'router'
    if profile and profile != actual:
        raise ValueError(f'Requested {profile}, found {actual} image')
    return media, packages, actual == 'desktop'


def run(args, write_junit, inventory_errors=()):
    started = time.monotonic()
    results = []
    summary = dict(status='RUNNING', results=results, warnings=[])
    report = REPORTS / 'summary.json'
    junit = args.junit or REPORTS / 'junit.xml'

    def save():
        report.with_suffix('.tmp').write_text(json.dumps(summary, indent=2) + '\n')
        report.with_suffix('.tmp').replace(report)
        write_junit(junit, results, time.monotonic() - started)

    def record(name, status, code, step, detail, duration=0):
        row = dict(suite='vm', name=name, status=status, returncode=code, step=step,
                   output=detail, duration=round(duration, 3))
        if status == 'FAIL':
            path = REPORTS / (name + '.log')
            path.write_text(f'{name}: {step} (exit {code})\n{detail}\n')
            row['log'] = str(path.relative_to(ROOT))
        results.append(row)
        print(f'[{status}] vm {name} ({duration:.1f}s) {detail}', flush=True)
        save()

    if not args.list:
        REPORTS.mkdir(parents=True, exist_ok=True)
        for old in ('setup', *DRIVERS, *GUEST_CHECKS):
            (REPORTS / (old + '.log')).unlink(missing_ok=True)
    try:
        if inventory_errors:
            raise ValueError('Test inventory: ' + ', '.join(inventory_errors))
        paths = []
        if not args.suite or args.suite == ['auto']:
            paths, summary['warnings'] = changed_paths(args.base)
        media, packages, has_iso = metadata(args.profile, args.list)
        plan = select(args.suite, paths, packages, has_iso)
        probes = guest_checks(plan, packages)
        if probes:
            plan = {'network-smoke': '', **plan}
        summary.update(image=Path(media.get('image_path', '')).name,
                       image_sha256=media.get('image_sha256'), selected=list(plan), guest_checks=probes)
        for message in summary['warnings']:
            print('WARNING:', message)
        for name, reason in plan.items():
            print(f'[vm] {name}' + (f' (skip: {reason})' if reason else ''))
        if args.list:
            for probe in probes:
                print(f'[guest] {probe}')
            return 0
        if not plan:
            raise ValueError('No VM tests selected')
        save()
        if any(not reason for reason in plan.values()):
            image = IMAGES / Path(media['image_path']).name
            with image.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != media['image_sha256']:
                    raise ValueError('Disk image digest does not match the native manifest')
            if not os.access('/dev/kvm', os.R_OK | os.W_OK):
                raise ValueError('KVM unavailable: check /dev/kvm permissions')
            ovmf_files()
            for tool in ('qemu-system-x86_64', 'qemu-img'):
                if not shutil.which(tool):
                    raise ValueError(f'Missing VM tool: {tool}')
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        if args.list:
            print(str(exc), file=sys.stderr)
        else:
            summary['status'] = 'FAIL'
            reason = 'Git comparison failed' if isinstance(exc, subprocess.CalledProcessError) else str(exc)
            record('setup', 'FAIL', 2, 'VM prerequisites', reason)
        return 2

    for name, reason in plan.items():
        if reason:
            record(name, 'SKIP', 0, 'selection', reason)
            continue
        if name in ('services', 'virtualization'):
            continue  # Already part of the router VM.
        if name == 'plasma' and not os.environ.get('VM_DESKTOP_FIXTURES'):
            record('plasma-appimage-flatpak', 'SKIP', 0, 'fixtures', 'VM_DESKTOP_FIXTURES not supplied')
        start = time.monotonic()
        summary['current'] = name
        save()
        print(f'[RUN] vm {name}', flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix='owrt-vm-', dir='/var/tmp') as tmp:
                directory = Path(tmp)
                cmd = command(name, directory / 'work', media, probes)
                summary.setdefault('reproduce', {})[name] = dict(
                    driver=DRIVERS[name], image=summary['image'], guest_checks=probes if name == 'network-smoke' else [],
                    timeout=args.timeout)
                code, step, detail = execute(cmd, directory, args.timeout)
                receipt = directory / 'work/validation.json'
                if name == 'network-smoke' and probes and not code and not receipt.exists():
                    raise ValueError('Missing guest test results')
                if name == 'network-smoke' and probes and receipt.exists():
                    data = json.loads(receipt.read_text())
                    checks = data.get('guest_checks', {})
                    if not code and not data.get('network_passed'):
                        raise ValueError('Missing network test result')
                    if data.get('network_passed') and (not code or (
                            code == 1 and any(c['status'] == 'FAIL' for c in checks.values()))):
                        probe_time = sum(c.get('duration', 0) for c in checks.values())
                        record(name, 'PASS', 0, 'network complete', '', time.monotonic() - start - probe_time)
                        for probe in probes:
                            check = checks[probe]
                            failed = check['status'] != 'PASS'
                            location = probe + (f":{check['line']}" if check.get('line') else '')
                            record(probe, 'FAIL' if failed else 'PASS', int(failed), location,
                                   f'Guest assertion failed at {location}\n{detail}' if failed else '', check.get('duration', 0))
                        continue
        except (OSError, ValueError, KeyError) as exc:
            code, step, detail = 2, 'driver inputs', str(exc)
        except KeyboardInterrupt:
            record(name, 'FAIL', 130, 'cancelled', 'VM run interrupted', time.monotonic() - start)
            break
        record(name, 'FAIL' if code else 'PASS', code, step, detail, time.monotonic() - start)
        if name == 'network-smoke' and code:
            for probe in probes:
                record(probe, 'SKIP', 0, 'network-smoke', 'Shared VM failed before probe results were available')
    summary.pop('current', None)
    summary['status'] = 'FAIL' if any(r['status'] == 'FAIL' for r in results) else 'PASS'
    if all(r['status'] == 'SKIP' for r in results):
        summary['status'] = 'SKIP'
    save()
    return int(summary['status'] == 'FAIL')
