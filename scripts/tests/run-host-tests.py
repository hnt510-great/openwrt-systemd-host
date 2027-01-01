#!/usr/bin/env python3
"""Read-only runner and inventory guard for host-runnable tests in scripts/tests/.

Invokes existing test scripts as unmodified subprocesses from the repository
root. Only --gate vm starts disposable KVM guests.
"""
import argparse
from contextlib import suppress
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import os
import re
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from native_profiles import PROFILES

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parents[1]

COMMIT = {
    'native': [
        'test-native-autoload.py',
        'test-native-host.py',
        'test-native-image.py',
        'test-native-kernel-layout.py',
        'test-native-m14.py',
        'test-native-m15.py',
        'test-native-ninja.py',
        'test-native-package-inputs.py',
        'test-native-prune.py',
        'test-native-run.py',
        'test-native-state-migration.py',
        'test-run-host-tests.py',
        'test-vm-helpers.py',
        'test-vm-runner.py',
    ],
    'publish': [
        'test-apk-hooks.py',
        'test-apk-upgrade-preflight.py',
        'test-firefox-updater.py',
        'test-kernel-build-inputs.py',
        'test-lan-apk-client.py',
        'test-lan-apk-publisher.py',
        'test-main-branch-ci.py',
        'test-mainline-kernel-updates.py',
        'test-parallel-build-staging.py',
    ],
    'systemd': [
        'test-alternatives.sh',
        'test-auxiliary-systemd.py',
        'test-boot-readiness.py',
        'test-dnsmasq-reload.py',
        'test-home-backup-metadata.py',
        'test-merge-usr.py',
        'test-nas-systemd.py',
        'test-preinit-handoff.py',
        'test-procd-units.py',
        'test-samba4-systemd.py',
        'test-sshd-systemd.py',
        'test-systemd-backup-cli.py',
        'test-systemd-udev-boundary.py',
        'test-udev-hotplug-migration.py',
    ],
    'desktop': [
        'desktop-rdp-config.py',
        'test-desktop-audio.py',
        'test-desktop-gpu-coldplug.py',
        'test-desktop-icon-theme-hook.py',
        'test-desktop-ime.py',
        'test-desktop-sessions.py',
        'test-desktop-setup.py',
        'test-flatpak-user-link.py',
        'test-libvirt-audio.py',
        'test-podman-native-storage.py',
        'test-podman-service-setup.py',
        'test-polkit-rules.js',
        'test-rtkit-desktop.py',
        'test-sunshine-gnome.py',
    ],
    'luci': [
        'test-luci-daed-view.js',
        'test-luci-desktop-setup.js',
        'test-luci-desktop-view.js',
        'test-luci-firewall-fullcone.js',
        'test-luci-journal-view.js',
        'test-luci-needrestart.js',
        'test-luci-podman-view.js',
        'test-luci-qemu-view.js',
        'test-luci-status-redraw.js',
        'test-luci-uci-history-view.js',
        'test-sshd-startup-view.js',
    ],
    'installer': [
        'test-installer-components.py',
        'test-openwrt-installer.py',
    ],
    'uci-history': [
        'test-uci-history-units.py',
        'test-uci-history-vm-console.py',
        'test-uci-history.py',
    ],
}

# Only these artifact tests consume the frozen bundle without a build tree.
FROZEN = {'test-native-media.py', 'test-native-repository.py', 'test-installer-artifacts.py'}

ARTIFACT = {
    'native': [
        'test-native-amd64.py',
        'test-native-host-gcc.py',
        'test-native-m2.py',
        'test-native-m3-pipeline.py',
        'test-native-media.py',
        'test-native-producer-handoff.py',
        'test-native-repository.py',
        'test-native-pkg.py',
        'test-native-root.py',
        'test-native-seed.py',
    ],
    'publish': [
        'test-allocate-rebuild-releases.py',
        'test-apk-rebuild-phase2.py',
        'test-apk-release-repack.py',
        'test-apk-source-versions.py',
        'test-custom-package-updates.py',
        'test-diagnose-apk-rebuild.py',
        'test-elf-abi.py',
        'test-ipkg-remove.py',
        'test-kernel-bundle.py',
        'test-kernel-upgrade.py',
        'test-native-publish-plan.py',
        'test-native-release.py',
        'test-package-metadata-kconfig.py',
        'test-ucode-abi.py',
    ],
    'systemd': [
        'test-irqbalance-netdev-cpus.py',
        'test-logd-journal.py',
        'test-needrestart.py',
        'test-network-wait-online.py',
        'test-systemd-router-decoupling.py',
        'test-systemd-service-bridge.py',
    ],
    'desktop': [
        'test-gnome-keyring.py',
        'test-gnome-rdp-audio-latency.py',
        'test-gnome-rdp-listener.py',
    ],
    'luci': [
        'test-luci-desktop.py',
        'test-luci-journal.py',
        'test-luci-needrestart.py',
        'test-luci-podman.py',
        'test-luci-qemu.py',
        'test-luci-uci-history.py',
    ],
    'installer': [
        'test-installer-artifacts.py',
        'test-installer-uci.py',
    ],
}

OPTIONAL = {
    'compiler': ['test-luci-podman-runtime.py'],
    'audit': [
        'test-router-audit-config.py',
        'test-router-audit-connections.py',
        'test-router-audit.py',
    ],
    'legacy': [
        'test-build-and-publish.py',
        'test-desktop-launcher.py',
        'test-legacy-lan-publisher.py',
        'test-scheduled-maintenance.py',
    ],
    'staged': [
        'test-custom-branch-upgrade.py',
    ],
}

ACTIVE_SUITES = tuple(dict.fromkeys([*COMMIT, *ARTIFACT]))
HOST_SUITES = {suite: COMMIT.get(suite, []) + ARTIFACT.get(suite, []) for suite in ACTIVE_SUITES}
HOST_SUITES.update(OPTIONAL)

NON_HOST_TESTS = {
    'manual': [
        'test-amd64-group.py',
        'test-amd64-upgrade.py',
        'test-apk-transaction-journal.py',
        'test-installer-optical.py',
        'test-kernel-apk-policy.py',
        'test-lan-apk-nginx.py',
        'test-native-ninja-sandbox.py',
        'test-native-rootfs.py',
    ],
    'vm': [
        'test-native-plasma-vm.py',
        'test-apk-transaction-vm.py',
        'test-daed-client-features-vm.py',
        'test-daed-vm.py',
        'test-input-hotplug.py',
        'test-installer-components-vm.py',
        'test-installer-iso-vm.py',
        'test-kde-plasma-vm.py',
        'test-systemd-router-pppoe-vm.py',
        'test-uci-history-vm.py',
    ],
    'guest': [
        'test-native-gcc16-guest.sh',
        'test-native-kernel-guest.sh',
        'test-native-rust-guest.sh',
        'test-qt6-native-guest.sh',
        'test-xdg-utils-guest.sh',
    ],
    'target': [
        'test-libvirt-secondary-drivers.py',
    ],
}


def verify_inventory() -> list[str]:
    errors = []
    seen = {}
    for group_kind, mapping in (('host', HOST_SUITES), ('non-host', NON_HOST_TESTS)):
        for suite, names in mapping.items():
            for name in names:
                if name in seen:
                    errors.append(f'Duplicate classification for {name}: {seen[name]} and {group_kind}:{suite}')
                seen[name] = f'{group_kind}:{suite}'
                if not (TESTS_DIR / name).is_file():
                    errors.append(f'Missing file listed in {group_kind}:{suite}: {name}')
    on_disk = sorted(
        p.name for p in TESTS_DIR.iterdir()
        if p.is_file() and p.name.startswith('test-') and p.suffix in ('.py', '.js', '.sh')
    )
    for name in on_disk:
        if name not in seen:
            errors.append(f'Unclassified test-* file in scripts/tests/: {name}')
    return errors


def command_for(name: str) -> list[str]:
    path = str(TESTS_DIR / name)
    if name.endswith('.py'):
        if name == 'test-installer-artifacts.py' and os.getenv('OPENWRT_FROZEN'):
            return [sys.executable, '-B', path, '-v', 'InstallerArtifacts.test_real_apk_iso_preflight_size_and_trusted_keys']
        return [sys.executable, '-B', path] + ([] if name == 'test-irqbalance-netdev-cpus.py' else ['-v'])
    if name.endswith('.js'):
        return ['node', path]
    if name.endswith('.sh'):
        return ['sh', path]
    raise ValueError(f'Unsupported test extension: {name}')


def run_one(suite: str, name: str, timeout: int) -> dict:
    cmd = command_for(name)
    start = time.monotonic()
    try:
        with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True) as proc:
            try:
                stdout, stderr = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                raise
        returncode = proc.returncode
        output = (stdout + stderr).decode(errors='replace').strip()
        status = 'FAIL' if returncode else 'PASS'
        if not returncode and name.endswith('.py'):
            report = stderr.decode(errors='replace')
            summary = re.search(r'^Ran (\d+) tests? in [^\n]+\n\s*OK \(skipped=(\d+)\)\s*\Z',
                                report, re.MULTILINE)
            if summary:
                ran, skipped = map(int, summary.groups())
                # setUpClass skips can add to "skipped" without adding to "Ran".
                passed_case = re.search(r'^[.sx]*[.x][.sx]*$| \.\.\. (?:ok|expected failure)$',
                                        report, re.MULTILINE)
                status = 'PARTIAL' if ran > skipped or passed_case else 'SKIP'
            elif re.search(r'^Ran 0 tests? in ', report, re.MULTILINE):
                status = 'SKIP'
    except subprocess.TimeoutExpired as exc:
        returncode = 124
        status = 'FAIL'
        captured = (exc.stdout or b'') + (exc.stderr or b'')
        output = f'TIMEOUT after {timeout}s\n' + captured.decode(errors='replace').strip()
    except OSError as exc:
        returncode = 1
        status = 'FAIL'
        output = str(exc)
    return dict(suite=suite, name=name, status=status, returncode=returncode,
                duration=time.monotonic() - start, output=output)


# A missing optional tool must not hide an unrelated skip in the same script.
OPTIONAL_SKIPS = {
    'test-parallel-build-staging.py': {'requires host compilation'},
    'test-preinit-handoff.py': {'requires BusyBox ash'},
    'test-uci-history-units.py': {'systemd-analyze is required'},
    'test-native-kernel-layout.py': {'set M11_TEST_V1 to trusted legacy TOPDIR'},
    'test-udev-hotplug-migration.py': {'e06e3a621b not in local git history'},
    'test-systemd-udev-boundary.py': {'udevadm unavailable'},
    'test-procd-units.py': {'udevadm not available', 'udevadm verify not supported'},
    'test-desktop-sessions.py': {'systemd-analyze not available'},
    'test-sshd-systemd.py': {'ssh-keygen is required'},
    'test-openwrt-installer.py': {'host whiptail absent', 'host sfdisk absent'},
    'test-elf-abi.py': {'Host linker lacks 32-bit ELF output'},
    'test-diagnose-apk-rebuild.py': {'real replay APK samples not present'},
}


def enforce_required(result):
    status, name = result['status'], result['name']
    if status not in ('SKIP', 'PARTIAL'):
        return
    reasons = set(re.findall(r" \.\.\. skipped '([^'\n]+)'$", result['output'], re.MULTILINE))
    if reasons and reasons <= OPTIONAL_SKIPS.get(name, set()):
        if status == 'PARTIAL' or name in ('test-preinit-handoff.py', 'test-uci-history-units.py'):
            return
    result.update(status='FAIL', returncode=1,
                  output=f'Required test {status}: {name}\n' + result['output'])


def write_junit(path, results, elapsed):
    suite = ET.Element('testsuite', name='openwrt', time=f'{elapsed:.3f}')
    for result in sorted(results, key=lambda item: item['name']):
        case = ET.SubElement(suite, 'testcase', classname=result['suite'], name=result['name'],
                             time=f"{result['duration']:.3f}")
        status = result['status']
        output = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', result['output'])
        if status == 'FAIL':
            ET.SubElement(case, 'failure', message=f"exit {result['returncode']}").text = output
        elif status == 'PASS' and result.get('network_links'):
            ET.SubElement(case, 'system-out').text = output
        elif status in ('PARTIAL', 'SKIP'):
            if status == 'PARTIAL':
                case = ET.SubElement(suite, 'testcase', classname=result['suite'],
                                     name=result['name'] + ' (skipped checks)', time='0')
            ET.SubElement(case, 'skipped', message=status).text = output
    suite.set('tests', str(len(suite)))
    suite.set('failures', str(len(suite.findall('testcase/failure'))))
    suite.set('skipped', str(len(suite.findall('testcase/skipped'))))
    suite.set('errors', '0')
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding='utf-8', xml_declaration=True)


def resolve_suites(selected: list[str], include_legacy: bool) -> list[str]:
    if not selected:
        suites = list(ACTIVE_SUITES)
    else:
        suites = []
        for item in selected:
            for part in item.split(','):
                part = part.strip()
                if not part:
                    continue
                if part == 'all':
                    suites.extend(ACTIVE_SUITES)
                elif part in HOST_SUITES:
                    suites.append(part)
                else:
                    valid = ', '.join(('all', *HOST_SUITES))
                    raise SystemExit(f'Unknown suite {part!r}; expected one of: {valid}')
    if include_legacy and 'legacy' not in suites:
        suites.append('legacy')
    # Preserve order while deduplicating.
    return list(dict.fromkeys(suites))


def run_plan(plan, jobs, timeout):
    if jobs == 1:
        for suite, name in plan:
            yield run_one(suite, name, timeout)
        return
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(run_one, suite, name, timeout) for suite, name in plan]
        for future in as_completed(futures):
            yield future.result()


def selected_tests(suites, gate, config=None, apk_only=False):
    registry = {'commit': COMMIT, 'artifact': ARTIFACT, None: HOST_SUITES}[gate]
    packages = {'test-irqbalance-netdev-cpus.py': 'irqbalance',
                'test-gnome-keyring.py': 'gnome-keyring',
                'test-gnome-rdp-audio-latency.py': 'gnome-remote-desktop',
                'test-gnome-rdp-listener.py': 'gnome-remote-desktop',
                'test-needrestart.py': 'openwrt-needrestart'}
    plan = []
    for suite in suites:
        for name in registry.get(suite, []):
            if gate == 'artifact' and apk_only and name in ('test-native-media.py', 'test-installer-artifacts.py'):
                continue
            if gate == 'artifact' and config is not None:
                if name == 'test-installer-artifacts.py' and 'CONFIG_INSTALLER_ISO_IMAGES=y' not in config:
                    continue
                if name in packages and not any(f'CONFIG_PACKAGE_{packages[name]}={mode}' in config for mode in 'ym'):
                    continue
            plan.append((suite, name))
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gate', choices=('commit', 'artifact', 'vm'), help='Run one test stage')
    parser.add_argument('--profile', choices=PROFILES)
    parser.add_argument('--frozen', type=Path, help='Run artifact or VM checks on a frozen candidate')
    parser.add_argument('--plan', type=Path, help='VM case plan for a frozen candidate (instead of --suite)')
    parser.add_argument('--apk-only', action='store_true', help='Exclude media checks')
    parser.add_argument('--junit', type=Path, help='Write a Jenkins JUnit XML report')
    parser.add_argument(
        '--suite',
        action='append',
        default=[],
        help='Suite(s) to run or list: all (active suites), ' + ', '.join(HOST_SUITES) +
             '. VM: all (default), smoke, network, systemd, virtualization, desktop, upgrade, installer',
    )
    parser.add_argument(
        '--include-legacy',
        action='store_true',
        help='Also include disabled legacy-recipe tests (legacy suite)',
    )
    parser.add_argument('--list', action='store_true', help='List selected suites and exit without running tests')
    parser.add_argument(
        '--verify-inventory',
        action='store_true',
        help='Verify every test-*.{py,js,sh} in scripts/tests/ is classified and present',
    )
    parser.add_argument('-j', '--jobs', type=int, default=1, help='Maximum parallel test processes (default: 1)')
    parser.add_argument('--timeout', type=int, help='Per-driver seconds (host 300, VM 3600)')
    parser.add_argument('-v', '--verbose', action='store_true', help='Print test output even on pass/skip')
    args = parser.parse_args()
    if args.plan and (args.gate != 'vm' or not args.frozen or args.suite):
        parser.error('--plan requires --gate vm --frozen and cannot be combined with --suite')
    if args.frozen:
        if args.gate not in ('artifact', 'vm'):
            parser.error('--frozen requires artifact or vm')
        bundle = args.frozen.resolve()
        os.environ.update(NATIVE_CONFIG=str(bundle / 'effective.config'), NATIVE_IMAGES_DIR=str(bundle),
                          NATIVE_REPO_DIR=str(bundle / 'packages'), OPENWRT_FROZEN=str(bundle))
    if args.timeout is None:
        args.timeout = 3600 if args.gate == 'vm' else 300
    if args.gate and args.include_legacy:
        parser.error('--include-legacy is for local runs without --gate')
    if args.profile and args.gate not in ('artifact', 'vm'):
        parser.error('--profile requires --gate artifact or vm')
    if args.apk_only and args.gate != 'artifact':
        parser.error('--apk-only requires --gate artifact')

    if args.jobs < 1 or args.timeout < 1:
        parser.error('--jobs and --timeout must be positive')

    def setup_failure(name, message):
        if args.junit and not args.list:
            write_junit(args.junit, [dict(name=name, suite='runner', status='FAIL', duration=0,
                                          returncode=2, output=message)], 0)
        return 2

    errors = verify_inventory()
    if errors:
        for err in errors:
            print(f'INVENTORY ERROR: {err}', file=sys.stderr)
        if args.gate != 'vm' and (args.verify_inventory or not args.list):
            return setup_failure('inventory', '\n'.join(errors))

    if args.gate == 'vm':
        import vm_tests
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        return vm_tests.run(args, write_junit, errors)

    suites = resolve_suites(args.suite, args.include_legacy)
    config = None
    if args.gate == 'commit':
        os.environ.pop('M11_TEST_V1', None)
        os.environ['OPENWRT_COMMIT_TESTS'] = '1'
        # config.guess otherwise compiles dummy.c while parsing Make fixtures.
        os.environ['CC_FOR_BUILD'] = 'false'
    if args.gate == 'artifact':
        from native_test import WORK
        path = (PROFILES[args.profile] if args.profile else
                ROOT / os.environ.get('NATIVE_CONFIG', WORK / 'tmp/.effective.config'))
        if path.is_file():
            config = set(path.read_text().splitlines())
            os.environ['OPENWRT_TEST_CONFIG'] = str(path)
        elif not args.list:
            message = f'Missing {path}. Select --profile or supply NATIVE_CONFIG'
            print(message, file=sys.stderr)
            return setup_failure('config', message)
    plan = selected_tests(suites, args.gate, config, args.apk_only)
    if args.frozen:
        plan = [(suite, name) for suite, name in plan if name in FROZEN]
    if args.list:
        for suite in dict.fromkeys(s for s, _ in plan):
            names = [name for group, name in plan if group == suite]
            print(f'[{suite}] ({len(names)})')
            for name in names:
                print(f'  {name}')
        print(f'\nTotal selected scripts: {len(plan)}')
        if args.verify_inventory:
            print('Inventory verification: OK')
        return 0

    if args.verify_inventory and not args.gate and not args.suite and not args.include_legacy:
        print('Inventory verification: OK')
        return 0

    if not plan:
        parser.error('no tests selected')
    results = []
    start_all = time.monotonic()

    for res in run_plan(plan, args.jobs, args.timeout):
        if args.gate:
            enforce_required(res)
        results.append(res)
        print(f"[{res['status']}] {res['suite']:9s} {res['name']} ({res['duration']:.2f}s)", flush=True)
        if res['output'] and (args.verbose or res['status'] == 'FAIL'):
            print(res['output'], flush=True)

    elapsed = time.monotonic() - start_all
    if args.junit:
        write_junit(args.junit, results, elapsed)
    passed = sum(1 for r in results if r['status'] == 'PASS')
    partial = sum(1 for r in results if r['status'] == 'PARTIAL')
    skipped = sum(1 for r in results if r['status'] == 'SKIP')
    failed = [r for r in results if r['status'] == 'FAIL']
    print(f'\nSummary: {passed} passed, {partial} passed with skips, {skipped} skipped, '
          f'{len(failed)} failed ({len(results)} scripts in {elapsed:.1f}s)')
    if failed:
        print('Failed tests:')
        for r in failed:
            print(f"  - [{r['suite']}] {r['name']} (rc={r['returncode']})")
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
