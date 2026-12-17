#!/usr/bin/env python3
"""VM selection and CI output tests. Never boot a guest."""
import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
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
    def plan(self, *paths):
        return vm.select([], paths, set(vm.REQUIRES.values()), True)

    def test_auto(self):
        self.assertEqual(self.plan('package/base-files/Makefile', 'docs/desktop.md'), {'network-smoke': ''})
        for path, expected in [
            ('feeds/packages/utils/qemu/Makefile', 'virtualization'),
            ('package/custom/libvirt/Makefile', 'virtualization'),
            ('package/custom/virt-manager/Makefile', 'virtualization'),
            ('package/custom/gnome-shell/Makefile', 'gnome'),
            ('package/custom/apk-transaction-guard/Makefile', 'apk'),
            ('package/custom/openwrt-kernel-upgrade/files/kernelctl', 'kernel'),
            ('package/network/services/dnsmasq/Makefile', 'pppoe'),
        ]:
            with self.subTest(path=path):
                self.assertEqual(set(self.plan(path)), {'network-smoke', expected})

    def test_feed_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(vm, 'ROOT', Path(tmp)):
            snapshot = vm.ROOT / 'configs/feed-mirrors-snapshot.json'
            snapshot.parent.mkdir()
            snapshot.write_text('{"packages":{"commit":"abc"}}')
            with patch.object(vm, 'git', side_effect=['rev', 'configs/feed-mirrors-snapshot.json',
                                                     '{"packages":{"commit":"xyz"}}', 'utils/qemu/Makefile']):
                paths, warnings = vm.changed_paths(None)
            self.assertFalse(warnings)
            self.assertIn('virtualization', self.plan(*paths))

    def test_all_drivers_and_no_duplicate_gnome(self):
        plan = vm.select(['all'], [], set(vm.REQUIRES.values()), True)
        self.assertEqual(set(plan) | {'gnome'}, set(vm.DRIVERS) | {'services', 'virtualization'})
        self.assertNotIn('gnome', plan)
        self.assertNotIn('router-audit', plan)
        self.assertEqual(vm.guest_checks(plan, set()), ['systemd-guest-smoke.sh', 'libvirt-guest-smoke.sh'])
        with self.assertRaises(ValueError):
            vm.select(['typo'], [], set(), False)

    def test_router_skip(self):
        plan = vm.select(['desktop,virtualization'], [], set(), False)
        self.assertTrue(all(plan.values()))
        self.assertFalse(vm.guest_checks(plan, set()))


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
        self.args = argparse.Namespace(suite=['smoke'], junit=None, timeout=5, list=False, profile=None)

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
