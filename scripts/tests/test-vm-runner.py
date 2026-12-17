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
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import vm_tests as vm

write_junit = runpy.run_path(str(vm.TESTS / 'run-host-tests.py'))['write_junit']


class Selection(unittest.TestCase):
    def test_default_runs_all_applicable_cases(self):
        packages = {'ppp-mod-pppoe', 'openwrt-kernel-upgrade'}
        plan = vm.select([], packages, False)
        self.assertEqual(plan, vm.select(['all'], packages, False))
        self.assertEqual({case for case, reason in plan.items() if not reason},
                         {'network-smoke', 'pppoe', 'services', 'kernel'})
        self.assertEqual(vm.select(['smoke'], packages, False), {'network-smoke': ''})

    def test_all_drivers_and_no_duplicate_gnome(self):
        plan = vm.select(['all'], set(vm.REQUIRES.values()), True)
        self.assertEqual(set(plan) | {'gnome'}, set(vm.DRIVERS) | {'services', 'virtualization'})
        self.assertNotIn('gnome', plan)
        self.assertNotIn('router-audit', plan)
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
        manifest = b'{"git_commit":"demo"}'
        (self.bundle / 'manifest.json').write_bytes(manifest)
        (self.bundle / 'image-manifest.json').write_text(json.dumps(dict(
            installed_packages=[dict(name='daed'), dict(name='ppp-mod-pppoe')])))
        self.request = dict(schema=1, mode='selected', manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                            baseline='releases/native-test', risk='medium', summary='Client policy',
                            cases=['daed-client'], reasons={'daed-client': 'Client policy changed'},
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
                                                      '[vm] daed-client'])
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
        for change in (dict(schema=True), dict(cases=[]), dict(cases=['daed-client'] * 2),
                       dict(cases=['network']), dict(cases=['--help']), dict(reasons={}),
                       dict(excluded={'network': 'Not needed'}),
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
        self.assertEqual(self.run_vm('pass', 0)['status'], 'PASS')
        self.assertFalse(list(vm.REPORTS.glob('*.log')))

    def test_probe_failure_separate_from_network(self):
        self.args.suite = ['systemd']
        summary = self.run_vm("""from pathlib import Path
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
        with patch.dict(vm.os.environ, {'VM_FEED_ROOT': str(root), 'VM_DESKTOP_FIXTURES': ''}):
            for name in vm.DRIVERS:
                with self.subTest(name=name):
                    cmd = vm.command(name, root / 'work', self.media, vm.GUEST_CHECKS)
                    self.assertTrue(Path(cmd[2]).is_file())
                    self.assertIn('--iso' if name in vm.ISO_CASES else '--image', cmd)
                    self.assertEqual('--desktop' in cmd, name == 'pppoe')
                    self.assertEqual('--combined' in cmd, name == 'components')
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
