#!/usr/bin/env python3
"""VM selection and CI output tests. Never boot a guest."""
import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
import subprocess
from pathlib import Path
import runpy
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import vm_parallel as parallel
import vm_tests as vm
from vm_helpers import track_link

write_junit = runpy.run_path(str(vm.TESTS / 'run-host-tests.py'))['write_junit']


def endpoint(number):
    return dict(boot_id=f'00000000-0000-4000-8000-{number:012d}', rx=104857600, tx=104857600)


def link_evidence(case):
    links = {}
    for i, label in enumerate(vm.vm_plan.NETWORK_LINKS[case]):
        if label in ('wan', 'ac') or label.endswith('-wan'):
            links[label] = [endpoint((i-1)*3 + 1), endpoint(i*3)]
        else:
            links[label] = [endpoint(i*3 + 1), endpoint(i*3 + 2)]
    return links


def smoke_evidence():
    lines = ''.join(json.dumps(item) + '\n' for item in link_evidence('network-smoke').items())
    return f"import os\nopen(os.environ['OPENWRT_VM_LINKS'], 'w').write({lines!r})\n"


class Selection(unittest.TestCase):
    def test_manifest_matches_only_the_requested_profile(self):
        desktop = {'gcc', 'gcc-full', 'openwrt-desktop'}
        images = {
            'router': (set(), False),
            'router-dev': ({'gcc', 'openwrt-build-deps'}, False),
            'desktop': (desktop | {'openwrt-build-deps'}, True),
            'full': (desktop, True),
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(vm, 'IMAGES', Path(tmp)), \
                patch.dict(os.environ, OPENWRT_FROZEN=tmp):
            manifest = vm.IMAGES / 'image-manifest.json'
            for name, (packages, iso) in images.items():
                media = dict(installed_packages=[dict(name=pkg) for pkg in packages])
                if iso:
                    media['installer_iso'] = dict(path='installer.iso')
                manifest.write_text(json.dumps(media))
                with self.subTest(image=name):
                    self.assertEqual(vm.metadata(name, True)[1:], (packages, iso))
                    self.assertEqual(vm.metadata(None, False)[1:], (packages, iso))
                    for other in vm.PROFILES.keys() - {name}:
                        with self.assertRaisesRegex(ValueError, 'Image differs'):
                            vm.metadata(other, False)
            for missing in (*desktop, 'installer ISO'):
                incomplete = dict(installed_packages=[dict(name=p) for p in desktop - {missing}])
                if missing != 'installer ISO':
                    incomplete['installer_iso'] = dict(path='installer.iso')
                manifest.write_text(json.dumps(incomplete))
                with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, missing):
                    vm.metadata('full', True)

    def test_network_coverage_and_pasta_selection(self):
        packages = {'passt', 'openwrt-podman-rootless'}
        plan = vm.select(['network'], packages, False)
        self.assertIn('network-smoke', plan)
        self.assertEqual(vm.guest_checks(plan, packages), ['pasta-forward-guest.py'])
        self.assertIn(vm.vm_plan.PASTA, vm.vm_plan.required_results(plan, packages))
        for pkg in packages:
            self.assertNotIn(vm.vm_plan.PASTA, vm.guest_checks(plan, {pkg}))
        self.assertTrue(set(vm.vm_plan.GROUPS['network']) <= vm.vm_plan.NETWORK_LINKS.keys())
        self.assertEqual(set(vm.GUEST_CHECKS), {vm.vm_plan.PASTA, *vm.vm_plan.SERVICE_CHECKS})
        self.assertEqual(set(vm.DRIVERS) | set(vm.GUEST_CHECKS), vm.vm_plan.NETWORK_LINKS.keys())

    def test_module_probe_needs_headers_and_build_tools(self):
        packages = {'gcc', 'binutils', 'make', 'linux-headers-amd64', 'kmod'}
        plan = vm.select(['smoke'], packages, False)
        self.assertIn(vm.vm_plan.KBUILD, vm.vm_plan.required_results(plan, packages))
        for missing in packages:
            self.assertNotIn(vm.vm_plan.KBUILD, vm.guest_checks(plan, packages - {missing}))

    def test_pasta_requires_all_bytes_and_bounded_segments(self):
        links = {'pasta': [endpoint(1), endpoint(2)]}
        row = dict(bytes=32 << 20, seconds=0.25, lan_mtu=1500, tap_mtu=65520, mss=1448)
        vm.vm_plan.check_pasta([row] * 3, links)
        for invalid in (None, [row], [dict(row, bytes=1)] * 3, [dict(row, mss=65360)] * 3,
                        [dict(row, tap_mtu=1500)] * 3):
            with self.assertRaises(ValueError):
                vm.vm_plan.check_pasta(invalid, links)
        links['pasta'][1]['rx'] = 1
        with self.assertRaises(ValueError):
            vm.vm_plan.check_pasta([row] * 3, links)

    def test_network_requires_distinct_kernels_and_both_directions(self):
        for case, labels in vm.vm_plan.NETWORK_LINKS.items():
            links = link_evidence(case)
            vm.vm_plan.check_network_links(case, links)
            for invalid in (None, [], [endpoint(1)] * 2, [endpoint(1), dict(endpoint(2), tx=0)],
                            [endpoint(1), dict(endpoint(2), rx=True)]):
                with self.subTest(case=case, invalid=invalid), self.assertRaises(ValueError):
                    vm.vm_plan.check_network_links(case, dict(links, **{labels[0]: invalid}))

    def test_reject_wrong_roles_or_reused_boot(self):
        for case, label, pair in [('network-smoke', 'wan', [endpoint(1), endpoint(2)]),
                                  ('pppoe', 'ac', [endpoint(4), endpoint(3)]),
                                  ('iso', 'b-wan', [endpoint(1), endpoint(2)]),
                                  ('components', 'full_desktop-wan', [endpoint(4), endpoint(3)]),
                                  ('kernel', 'rollback', [endpoint(1), endpoint(4)])]:
            links = link_evidence(case)
            links[label] = pair
            with self.subTest(case=case), self.assertRaises(ValueError):
                vm.vm_plan.check_network_links(case, links)

    def test_guest_link_measures_deltas(self):
        class Guest:
            def __init__(self, number, values):
                self.boot = endpoint(number)['boot_id']
                self.values = iter(values)

            def run(self, command):
                return self.boot + ' ' + next(self.values)

        with patch.dict(os.environ, {'OPENWRT_VM_LINKS': ''}):
            finish = track_link('lan', Guest(1, ['10 11', '15 17']), Guest(2, ['12 13', '18 18']))
            self.assertEqual(finish()[0], dict(endpoint(1), rx=5, tx=6))
            with self.assertRaises(RuntimeError):
                track_link('lan', Guest(1, ['0 1', '1 2']), Guest(2, ['1 1', '1 2']))()
            with self.assertRaises(RuntimeError):
                track_link('lan', Guest(1, ['0 1']), Guest(1, ['2 3']))

    def test_default_runs_all_applicable_cases(self):
        packages = {'ppp-mod-pppoe', 'openwrt-kernel-upgrade'}
        plan = vm.select([], packages, False)
        self.assertEqual(plan, vm.select(['all'], packages, False))
        self.assertEqual({case for case, reason in plan.items() if not reason},
                         {'network-smoke', 'pppoe', 'services', 'kernel'})
        self.assertEqual(vm.select(['smoke'], packages, False), {'network-smoke': ''})

    def test_full_release_has_only_basic_drivers(self):
        packages = set(vm.REQUIRES.values()) | {'daed', 'uci-history', 'gnome-shell'}
        plan = vm.select(['all'], packages, True)
        self.assertEqual(set(vm.DRIVERS), {'network-smoke', 'pppoe', 'apk', 'kernel',
                                           'plasma', 'iso', 'components'})
        self.assertEqual(set(plan), set(vm.DRIVERS) | {'services', 'virtualization'})
        self.assertEqual(vm.select(['network'], packages, True), {'network-smoke': '', 'pppoe': ''})
        self.assertEqual(vm.vm_plan.INSTALLATIONS, {'iso': 'b', 'components': 'full_desktop'})
        for probe in vm.vm_plan.SERVICE_CHECKS:
            self.assertEqual(vm.vm_plan.NETWORK_LINKS[probe], ('services',))
        self.assertEqual(vm.guest_checks(plan, set()), ['systemd-guest-smoke.sh', 'libvirt-guest-smoke.sh'])
        with self.assertRaises(ValueError):
            vm.select(['typo'], set(), False)

    def test_router_skip(self):
        plan = vm.select(['desktop,virtualization'], set(), False)
        self.assertTrue(all(plan.values()))
        self.assertFalse(vm.guest_checks(plan, set()))


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / 'candidate'
        self.bundle.mkdir()
        self.plan = self.root / 'plan.json'
        manifest = json.dumps({'git_commit': 'a' * 40}).encode()
        (self.bundle / 'manifest.json').write_bytes(manifest)
        (self.bundle / 'image-manifest.json').write_text(json.dumps(dict(
            installed_packages=[dict(name='apk-transaction-guard'), dict(name='ppp-mod-pppoe')])))
        self.request = dict(schema=1, mode='selected', manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                            baseline='releases/native-test', risk='medium', summary='APK recovery',
                            cases=['apk'], reasons={'apk': 'Interrupted transaction recovery changed'},
                            excluded={'pppoe': 'Dialer unchanged'})
        self.env = dict(os.environ, VM_ACTIVE_TARGET=self.request['baseline'])

    def preview(self, *args, **changes):
        self.plan.write_text(json.dumps(dict(self.request, **changes)))
        return subprocess.run([sys.executable, '-B', str(vm.TESTS / 'run-host-tests.py'), '--gate', 'vm',
                               '--frozen', self.bundle, '--list', '--plan', self.plan, *args],
                              env=self.env, text=True, capture_output=True)

    def test_exact_preview_and_stale_fallback(self):
        preview = self.preview()
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(preview.stdout.splitlines(), ['[vm] plan: selected', '[vm] network-smoke',
                                                      '[vm] apk'])
        for changed in (dict(manifest_sha256='0' * 64), dict(baseline='releases/native-other')):
            preview = self.preview(**changed)
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn('-> all', preview.stdout)
            self.assertIn('[vm] pppoe', preview.stdout)
        self.assertIn('cannot be combined', self.preview('--suite', 'smoke').stderr)
        self.assertIn('unavailable', self.preview(cases=['iso'], reasons={'iso': 'install'}).stderr)

    def test_guide_example(self):
        guide = (vm.ROOT / 'docs/vm-test-selection.md').read_text()
        example = json.loads(guide.split('```json\n', 1)[1].split('```', 1)[0])
        vm.vm_plan.validate(example)
        for case in vm.vm_plan.CASES:
            self.assertIn(f'| `{case}` |', guide)

    def test_invalid_plans(self):
        for change in (dict(schema=True), dict(cases=[]), dict(cases=['apk'] * 2),
                       dict(cases=['network']), dict(cases=['--help']), dict(reasons={}),
                       dict(excluded={'upgrade': 'Not needed'}),
                       dict(command='false'), dict(baseline='../other'), dict(risk='')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                vm.vm_plan.validate(dict(self.request, **change))
        self.plan.write_text('{"mode":"selected","mode":"all"}')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            vm.vm_plan.read_plan(self.plan)
        self.plan.write_bytes(b' ' * 65537)
        with self.assertRaisesRegex(ValueError, '64 KiB'):
            vm.vm_plan.read_plan(self.plan)
        self.plan.unlink()
        self.plan.symlink_to(self.bundle / 'manifest.json')
        with self.assertRaises(OSError):
            vm.vm_plan.read_plan(self.plan)

    def test_submit_sidecar_and_force_all(self):
        # Run the real submission script against a private incoming tree and a stub mirror.
        scripts = self.root / 'scripts'
        scripts.mkdir()
        (scripts / 'tests').symlink_to(vm.TESTS)
        script = scripts / 'submit-candidate.sh'
        script.write_text((vm.TESTS.parent / script.name).read_text().replace(
            'root=/srv/openwrt-ci', 'root="$TEST_CI"'))
        git = scripts / 'git'
        git.write_text('#!/bin/sh\nexit 0\n')
        git.chmod(0o755)
        self.env.update(TEST_CI=str(self.root), PATH=str(scripts) + ':' + self.env['PATH'])
        incoming = self.root / 'incoming'
        incoming.mkdir()
        self.plan.write_text(json.dumps(self.request))
        dest = incoming / 'candidate'
        sidecar = incoming / 'candidate.vm-test-plan.json'
        for option in ([], ['--all']):
            source = dest if dest.exists() else self.bundle
            subprocess.run(['sh', script, source, '--plan', self.plan], check=True, env=self.env, capture_output=True)
            self.assertEqual(sidecar.read_bytes(), self.plan.read_bytes())
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ['image-manifest.json', 'manifest.json'])
            subprocess.run(['sh', script, dest, *option], check=True, env=self.env, capture_output=True)
            self.assertFalse(sidecar.exists())


class Scheduling(unittest.TestCase):
    def test_host_limits_and_coverage(self):
        self.assertEqual(set(vm.DRIVERS), set(parallel.COST))
        for jobs, gib, cpus, load, expected in ((1, 25, 16, 0, 1), (8, 24, 16, 0, 3),
                (3, 23, 16, 0, 2), (3, 20, 12, 0, 2), (3, 19, 16, 0, 1),
                (3, 25, 16, 7, 2), (3, 25, 16, 15, 1)):
            self.assertEqual(parallel.capacity(jobs, gib * 1024, cpus, load), expected)
        for count, lanes in parallel.LANES.items():
            self.assertEqual(sorted(n for lane in lanes for n in lane), sorted(vm.DRIVERS))
            with patch.object(parallel, 'capacity', return_value=count):
                selected = parallel.lanes_for(['kernel', 'network-smoke'], count)
                self.assertEqual(sorted(n for lane in selected for n in lane), ['kernel', 'network-smoke'])

    def test_phase_changes(self):
        self.assertTrue(parallel.fits(3, ['kernel', 'components'], 'network-smoke', 12000))
        self.assertTrue(parallel.fits(3, ['kernel', 'components'], 'plasma', 30000))
        self.assertFalse(parallel.fits(3, ['kernel', 'pppoe'], 'iso', 30000))
        self.assertFalse(parallel.fits(3, ['components'], 'iso', 30000))
        self.assertFalse(parallel.fits(2, ['kernel'], 'network-smoke', 9000))
        self.assertTrue(parallel.fits(2, [], 'kernel', 9000))

    def test_failure_cancels_peers_and_pending_work(self):
        barrier = threading.Barrier(3, timeout=5)
        completed = {}

        def worker(name, directory, stop):
            barrier.wait()
            if name == 'kernel':
                return 1
            self.assertTrue(stop.wait(5))
            return 130

        def finish(name, start, directory, result):
            completed[name] = result
            return False

        with patch.object(parallel, 'available_mib', return_value=25000):
            remaining = parallel.schedule([list(lane) for lane in parallel.LANES[3]],
                                          lambda name, running: None, worker, finish)
        self.assertEqual(completed, {'kernel': 1, 'components': 130, 'network-smoke': 130})
        self.assertCountEqual(remaining, ('apk', 'pppoe', 'plasma', 'iso'))


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for mock in (patch.multiple(vm, ROOT=root, IMAGES=root, REPORTS=root / 'reports', REPO=root),
                     patch.object(vm.os, 'access', return_value=True), patch.object(vm, 'ovmf_files'),
                     patch.object(vm.shutil, 'which', return_value='tool')):
            mock.start()
            self.addCleanup(mock.stop)
        (root / 'disk.img.gz').write_bytes(b'test')
        self.media = dict(image_path='disk.img.gz', image_sha256=hashlib.sha256(b'test').hexdigest(),
                          installed_packages=[], repo_index_sha256='old')
        (root / vm.MANIFEST).write_text(json.dumps(self.media))
        self.args = argparse.Namespace(suite=['smoke'], plan=None, junit=None, timeout=5, list=False, profile=None)

    def run_vm(self, script, status):
        with patch.object(vm, 'command', return_value=[sys.executable, '-c', script]), redirect_stdout(io.StringIO()):
            self.assertEqual(vm.run(self.args, write_junit), status)
        self.xml = ElementTree.parse(vm.REPORTS / 'junit.xml')
        return json.loads((vm.REPORTS / 'summary.json').read_text())

    def test_parallel_receipts_and_shared_base(self):
        self.args.jobs = 3
        self.args.suite = ['smoke', 'upgrade']
        self.media['installed_packages'] = [{'name': vm.REQUIRES[n]} for n in ('kernel', 'apk')]
        (vm.ROOT / vm.MANIFEST).write_text(json.dumps(self.media))
        barrier = threading.Barrier(2, timeout=5)
        directories = set()

        def execute(cmd, directory, timeout, stop):
            self.assertIn('--unshare-net', cmd)
            self.assertIn('--unshare-pid', cmd)
            self.assertIn(directory.parent / 'base.raw', cmd)
            directories.add(directory)
            if directory.name != 'apk':
                barrier.wait()
            lines = [json.dumps(item) for item in link_evidence(directory.name).items()]
            (directory / 'links.jsonl').write_text(chr(10).join(lines))
            return 0, 'complete', ''

        with patch.object(parallel, 'capacity', return_value=3), \
                patch.object(parallel, 'available_mib', return_value=25000), \
                patch.object(vm, 'execute', execute), patch.object(vm, 'decompress_base') as extract:
            summary = self.run_vm('pass', 0)
        extract.assert_called_once()
        self.assertEqual(summary['running'], [])
        self.assertEqual({r['name'] for r in summary['results']}, {'kernel', 'apk', 'network-smoke'})
        self.assertEqual(len(directories), 3)
        self.assertFalse(any(d.exists() for d in directories))

    def test_cancelled_peer_ignores_partial_receipt(self):
        self.args.jobs = 2
        self.args.suite = ['systemd', 'upgrade']
        self.media['installed_packages'] = [{'name': vm.REQUIRES[n]} for n in ('kernel', 'apk')]
        (vm.ROOT / vm.MANIFEST).write_text(json.dumps(self.media))
        execute = vm.execute

        def worker(cmd, directory, timeout, stop):
            if directory.name == 'kernel':
                return 1, 'kernel rollback', 'failed'
            self.assertEqual(directory.name, 'network-smoke')
            (directory / 'links.jsonl').write_text('["lan",')
            self.assertTrue(stop.wait(5))
            return execute([sys.executable, '-c', 'import time; time.sleep(60)'], directory, timeout, stop)

        with patch.object(parallel, 'capacity', return_value=2), \
                patch.object(parallel, 'available_mib', return_value=25000), \
                patch.object(vm, 'execute', worker), patch.object(vm, 'decompress_base'):
            summary = self.run_vm('pass', 1)
        rows = {row['name']: row for row in summary['results']}
        self.assertEqual(summary['status'], 'FAIL')
        self.assertEqual(rows['kernel']['status'], 'FAIL')
        for name in ('network-smoke', 'systemd-guest-smoke.sh', 'apk'):
            self.assertEqual((rows[name]['status'], rows[name]['step']), ('SKIP', 'cancelled'))
        self.assertEqual(self.xml.getroot().get('failures'), '1')
        self.assertEqual(self.xml.getroot().get('skipped'), '3')

    def test_independent_exit_130_is_a_failure(self):
        summary = self.run_vm('raise SystemExit(130)', 1)
        row, = summary['results']
        self.assertEqual((row['status'], row['returncode']), ('FAIL', 130))
        self.assertNotEqual(row['step'], 'cancelled')

    def test_failure_redaction_and_cleanup(self):
        summary = self.run_vm("""import os
open(os.environ['OPENWRT_VM_STEPS'], 'w').write('WAN DHCP\\nrouter driver.py:50 run\\nguest exit 1')
print('Authorization: Bearer private-data')
print('systemd[1]: Failed to start dnsmasq.service')
print('systemd[1]: token=private-data')
raise ValueError('private-data')""", 1)
        failure = self.xml.find('testcase/failure')
        self.assertIn('ValueError', failure.text)
        self.assertIn('Failed to start dnsmasq.service', failure.text)
        self.assertEqual(summary['reproduce']['network-smoke']['timeout'], 5)
        self.assertEqual(summary['results'][0]['step'], 'WAN DHCP')
        self.assertTrue((vm.ROOT / summary['results'][0]['log']).exists())
        for file in vm.REPORTS.iterdir():
            self.assertNotIn('private-data', file.read_text())
        self.assertEqual(self.run_vm(smoke_evidence(), 0)['status'], 'PASS')
        self.assertIn('two-VM', self.xml.find('testcase/system-out').text)
        self.assertFalse(list(vm.REPORTS.glob('*.log')))

    def test_empty_success_cannot_pass_network_driver(self):
        summary = self.run_vm('pass', 1)
        self.assertEqual(summary['status'], 'FAIL')
        self.assertIn('two-VM', self.xml.find('testcase/failure').text)

    def test_invalid_evidence_fails_cleanly(self):
        for evidence in ('[[], []]', 'null', '["lan", []]'):
            script = smoke_evidence() + f"open(os.environ['OPENWRT_VM_LINKS'], 'a').write({evidence!r})"
            self.assertEqual(self.run_vm(script, 1)['status'], 'FAIL')

    def test_probe_failure_separate_from_network(self):
        self.args.suite = ['systemd']
        summary = self.run_vm(smoke_evidence() + """from pathlib import Path
import os, json
work = Path(os.environ['TMPDIR']) / 'work'
work.mkdir()
(work / 'validation.json').write_text(json.dumps({'network_passed':True,
  'guest_checks':{'systemd-guest-smoke.sh':{'status':'FAIL','line':42}}}))
raise SystemExit(1)""", 1)
        self.assertEqual([r['status'] for r in summary['results']], ['PASS', 'FAIL'])
        self.assertIn('systemd-guest-smoke.sh:42', self.xml.find('testcase/failure').text)

    def test_timeout(self):
        self.args.timeout = 0.1
        self.args.suite = ['systemd']
        summary = self.run_vm('import time; time.sleep(60)', 1)
        self.assertEqual(summary['results'][0]['returncode'], 124)
        self.assertEqual(summary['results'][1]['status'], 'SKIP')
        self.assertIn('TIMEOUT', self.xml.find('testcase/failure').text)

    def test_driver_inputs(self):
        root = vm.ROOT
        for name in ('installer.iso', 'packages.adb', 'rp-pppoe-server-4.0-r1.apk',
                     'rp-pppoe-common-4.0-r1.apk', 'kernel-upgrades/packages.adb'):
            (root / name).parent.mkdir(exist_ok=True)
            (root / name).write_bytes(b'test')
        digest = self.media['image_sha256']
        self.media.update(installer_iso=dict(path='installer.iso', sha256=digest),
                          installed_packages=[dict(name='openwrt-desktop')], repo_index_sha256=digest)
        with patch.dict(vm.os.environ, {'VM_FEED_ROOT': str(root)}):
            for name in vm.DRIVERS:
                with self.subTest(name=name):
                    cmd = vm.command(name, root / 'work', self.media, vm.GUEST_CHECKS)
                    self.assertTrue(Path(cmd[2]).is_file())
                    self.assertIn('--iso' if name in vm.ISO_CASES else '--image', cmd)
                    self.assertEqual('--desktop' in cmd, name == 'pppoe')
                    self.assertEqual('--ac-apk' in cmd, name == 'pppoe')
                    self.assertEqual('--smoke' in cmd, name in ('pppoe', 'plasma'))
                    if name in vm.ISO_CASES:
                        self.assertEqual(cmd[cmd.index('--case') + 1], vm.vm_plan.INSTALLATIONS[name])
                    self.assertEqual('--kernel-manifest' in cmd, name == 'network-smoke')
                    self.assertNotIn('--combined', cmd)
                    self.assertEqual('--check-session-switch' in cmd, name == 'components')
                    self.assertEqual('--feed-root' in cmd, name == 'kernel')
                    self.assertNotIn('--vless-file', cmd)

    def test_list_has_no_side_effects(self):
        self.args.list = True
        with patch.object(vm, 'execute') as execute, redirect_stdout(io.StringIO()):
            self.assertEqual(vm.run(self.args, write_junit), 0)
            execute.assert_not_called()
        self.assertFalse(vm.REPORTS.exists())

    def test_preflight(self):
        (vm.ROOT / 'packages.adb').write_bytes(b'new')
        with self.assertRaisesRegex(ValueError, 'index'):
            vm.command('apk', vm.ROOT, self.media, [])
        (vm.ROOT / 'disk.img.gz').write_bytes(b'wrong')
        self.assertEqual(self.run_vm('pass', 2)['status'], 'FAIL')
        self.assertIn('digest', self.xml.find('testcase/failure').text)


if __name__ == '__main__':
    unittest.main()
