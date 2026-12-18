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

sys.path.insert(0, str(ROOT / 'scripts'))
from native_build import vm_plan
from native_build.vm_plan import ISO_CASES, REQUIRES, guest_checks, select

TESTS = ROOT / 'scripts/tests'
REPORTS = ROOT / 'logs/vm-tests'
MANIFEST = 'openwrt-x86-64-generic-squashfs-combined-efi.manifest.json'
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
        if vm_plan.KBUILD in probes:
            cmd += ['--kernel-manifest', str(IMAGES / ('image-manifest.json' if os.getenv('OPENWRT_FROZEN') else MANIFEST))]
        for probe in probes:
            cmd.extend(['--guest-check', probe])
    if name in ('pppoe', 'iso'):
        cmd.append('--ac-apk')
        for pkg in ('common', 'server'):
            files = list(REPO.glob(f'rp-pppoe-{pkg}-[0-9]*.apk'))
            if len(files) != 1:
                raise ValueError(f'Expected one rp-pppoe-{pkg} APK in NATIVE_REPO_DIR')
            cmd.append(str(files[0]))
        if name == 'pppoe' and 'openwrt-desktop' in {p['name'] for p in media['installed_packages']}:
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
    env = dict(os.environ, OPENWRT_VM_STEPS=str(trace), TMPDIR=str(directory),
               OPENWRT_VM_LINKS=str(directory / 'links.jsonl'))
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
    if listing and not os.getenv('OPENWRT_FROZEN') and (profile or not path.is_file()):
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
    return media, packages, bool(media.get('installer_iso'))


def planned_cases(args, packages, has_iso, summary):
    if not args.plan:
        return select(args.suite, packages, has_iso)
    request = vm_plan.read_plan(args.plan)
    digest = hashlib.sha256((args.frozen / 'manifest.json').read_bytes()).hexdigest()
    baseline = os.getenv('VM_ACTIVE_TARGET')
    if not baseline:
        destination = json.loads((ROOT / 'configs/lan-apk-feeds.json').read_text())['destination']
        active = Path(destination) / 'public/active'
        baseline = os.readlink(active) if active.is_symlink() else None
    cases, reason = vm_plan.decide(request, digest, baseline)
    summary.update(plan_decision=reason, manifest_sha256=digest, baseline=baseline)
    print(f'[vm] plan: {reason}' + (' -> all' if cases is None else ''))
    if cases is None:
        return select(['all'], packages, has_iso)
    return vm_plan.required_cases(cases, packages, has_iso)


def run(args, write_junit, inventory_errors=()):
    started = time.monotonic()
    results = []
    summary = dict(status='RUNNING', results=results)
    report = REPORTS / 'summary.json'
    junit = args.junit or REPORTS / 'junit.xml'

    def save():
        report.with_suffix('.tmp').write_text(json.dumps(summary, indent=2) + '\n')
        report.with_suffix('.tmp').replace(report)
        write_junit(junit, results, time.monotonic() - started)

    def record(name, status, code, step, detail, duration=0, links=None, transfers=None):
        row = dict(suite='vm', name=name, status=status, returncode=code, step=step,
                   output=detail, duration=round(duration, 3))
        if status == 'PASS':
            try:
                vm_plan.check_network_links(name, links)
                smoke = next((r.get('network_links') for r in results if r['name'] == 'network-smoke'), None)
                vm_plan.check_shared_peer(name, links, smoke)
                row['network_links'] = {k: links[k] for k in vm_plan.NETWORK_LINKS[name]}
                detail = 'two-VM traffic verified (' + ', '.join(row['network_links']) + ')'
                if name == vm_plan.PASTA:
                    vm_plan.check_pasta(transfers, links)
                    row['transfers'] = transfers
                    detail += ' 3 x 32 MiB SHA-256, MSS ' + ', '.join(str(t['mss']) for t in transfers)
                row['output'] = detail
            except ValueError as exc:
                status, code, detail = 'FAIL', 2, str(exc)
                row.update(status=status, returncode=code, output=detail)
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
        media, packages, has_iso = metadata(args.profile, args.list)
        plan = planned_cases(args, packages, has_iso, summary)
        if any(plan.get(case) == '' for case in ('services', 'virtualization')):
            plan = {'network-smoke': '', **plan}
        probes = guest_checks(plan, packages)
        summary.update(image=Path(media.get('image_path', '')).name,
                       image_sha256=media.get('image_sha256'), selected=list(plan), guest_checks=probes)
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
            record('setup', 'FAIL', 2, 'VM prerequisites', str(exc))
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
        links = {}
        try:
            with tempfile.TemporaryDirectory(prefix='owrt-vm-', dir='/var/tmp') as tmp:
                directory = Path(tmp)
                cmd = command(name, directory / 'work', media, probes)
                summary.setdefault('reproduce', {})[name] = dict(
                    driver=DRIVERS[name], image=summary['image'], guest_checks=probes if name == 'network-smoke' else [],
                    timeout=args.timeout)
                code, step, detail = execute(cmd, directory, args.timeout)
                evidence = directory / 'links.jsonl'
                if evidence.exists():
                    for line in evidence.read_text().splitlines():
                        item = json.loads(line, object_pairs_hook=vm_plan.unique_fields)
                        if not isinstance(item, list) or len(item) != 2 or not isinstance(item[0], str):
                            raise ValueError('Malformed VM network result')
                        label, pair = item
                        if label in links:
                            raise ValueError('Duplicate VM network result')
                        links[label] = pair
                receipt = directory / 'work/validation.json'
                if name == 'network-smoke' and probes and not code and not receipt.exists():
                    raise ValueError('Missing guest test results')
                if name == 'network-smoke' and probes and receipt.exists():
                    data = json.loads(receipt.read_text(), object_pairs_hook=vm_plan.unique_fields)
                    checks = data.get('guest_checks', {}) if isinstance(data, dict) else {}
                    if not isinstance(checks, dict) or (not code and set(checks) != set(probes)):
                        raise ValueError('Incomplete guest test results')
                    if not isinstance(data, dict) or any(not isinstance(c, dict) or
                            c.get('status') not in ('FAIL', 'PASS') for c in checks.values()):
                        raise ValueError('Malformed guest test results')
                    if not code and not data.get('network_passed'):
                        raise ValueError('Missing network test result')
                    if data.get('network_passed') and set(checks) == set(probes) and (not code or (
                            code == 1 and any(c['status'] == 'FAIL' for c in checks.values()))):
                        probe_time = sum(c.get('duration', 0) for c in checks.values())
                        record(name, 'PASS', 0, 'network complete', '', time.monotonic() - start - probe_time, links)
                        for probe in probes:
                            check = checks[probe]
                            failed = check['status'] != 'PASS'
                            location = probe + (f":{check['line']}" if check.get('line') else '')
                            record(probe, 'FAIL' if failed else 'PASS', int(failed), location,
                                   f'Guest assertion failed at {location}\n{detail}' if failed else '',
                                   check.get('duration', 0), links, data.get('pasta_transfers'))
                        continue
        except (OSError, ValueError, KeyError) as exc:
            code, step, detail = 2, 'driver inputs', str(exc)
        except KeyboardInterrupt:
            record(name, 'FAIL', 130, 'cancelled', 'VM run interrupted', time.monotonic() - start)
            break
        record(name, 'FAIL' if code else 'PASS', code, step, detail, time.monotonic() - start, links)
        if name == 'network-smoke' and code:
            for probe in probes:
                record(probe, 'SKIP', 0, 'network-smoke', 'Shared VM failed before probe results were available')
    summary.pop('current', None)
    summary['status'] = 'FAIL' if any(r['status'] == 'FAIL' for r in results) else 'PASS'
    if all(r['status'] == 'SKIP' for r in results):
        summary['status'] = 'SKIP'
    save()
    return int(summary['status'] == 'FAIL')
