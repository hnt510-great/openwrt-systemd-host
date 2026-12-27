#!/usr/bin/env python3
"""Exercise the compiled scanner with isolated host proc/APK/systemd fixtures."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from native_test import SERVICE_DEPS, in_native


TREE = Path(__file__).resolve().parents[2]
SOURCES = sorted((TREE / 'package/custom/openwrt-needrestart/src').glob('*.c'))

MANUAL = ('CanStart=yes\nCanStop=yes\nRefuseManualStart=no\nRefuseManualStop=no\n'
          'ActiveState=active\nMainPID=123\nKillMode=control-group\n')


class NeedrestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix='needrestart-tests-')
        cls.binary = Path(cls.build.name) / 'needrestart'
        args = ['cc', '-O2', '-g', '-Wall', '-Wextra', '-Werror', *map(str, SOURCES),
                '-lubus', '-lubox', '-lblobmsg_json', '-ljson-c', '-lsystemd']
        subprocess.run([*args, '-DNEEDRESTART_TEST', '-o', cls.binary], check=True)
        cls.runner = [str(cls.binary)]
        cls.production = Path(cls.build.name) / 'needrestart-production'
        subprocess.run([*args, '-o', cls.production], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='needrestart-root-')
        self.root = Path(self.directory.name)
        (self.root / 'run').mkdir()
        self.write('lib/apk/db/installed', 'P:example\nV:2-r1\nF:usr/bin\nR:example\n\n')
        self.write('proc/1/ns/pid', 'host pid namespace')
        self.write('proc/1/ns/mnt', 'host mount namespace')
        self.write('lib/apk/db/lock', '')
        self.write('proc/sys/kernel/random/boot_id', 'test-boot\n')
        self.write('release', 'test-release\n')
        self.json('ubus.json', {})
        self.json('ownership.json', {})
        self.kernel()

    def tearDown(self):
        self.directory.cleanup()

    def write(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        return p

    def json(self, name, value):
        return self.write(name, json.dumps(value))

    def kernel(self, pending=None, abi='abi-one', ready=True, failed=False, running='test-release'):
        state = {'schema': 1, 'pending': pending, 'generations': {
            'current': {'release': 'test-release', 'abi': 'abi-one', 'ready': True}}}
        if pending:
            state['generations'][pending] = {'release': pending, 'abi': abi,
                                              'ready': ready, 'failed': failed}
        self.json('etc/openwrt-kernel/state.json', state)
        self.write('release', running + '\n')
        self.write('grubenv', 'next_entry=owrt-' + (pending or '') + '\n')

    def process(self, pid=123, deleted=True, changed=True, cgroup='/system.slice/example.service',
                file='usr/bin/example', executable=True):
        current = self.write(file, b'\x7fELFnew-version')
        old = self.write('old-' + str(pid), b'\x7fELFold-version' if changed else b'\x7fELFnew-version')
        proc = self.root / 'proc' / str(pid)
        proc.mkdir(parents=True, exist_ok=True)
        (proc / 'root').symlink_to(self.root)
        if pid != 1:
            (proc / 'ns').mkdir()
            for ns in ('pid', 'mnt'):
                os.link(self.root / 'proc/1/ns' / ns, proc / 'ns' / ns)
        # The fixture retains access to old objects through an actual symlink.
        # readlink(exe) needs the kernel-style path and deleted marker, while
        # map_files supplies a readable old inode for content verification.
        fields = ['S'] + ['0'] * 18 + ['100'] + ['0'] * 5
        self.write(f'proc/{pid}/stat', f'{pid} (test (worker)) ' + ' '.join(fields))
        self.write(f'proc/{pid}/cgroup', '0::' + cgroup + '\n')
        (proc / 'exe').symlink_to('/' + file + (' (deleted)' if deleted and executable else ''))
        if not executable:
            self.write('usr/bin/interpreter', b'\x7fELFinterpreter')
            (proc / 'exe').unlink()
            (proc / 'exe').symlink_to('/usr/bin/interpreter')
        loaded = (old if deleted else current) if executable else self.root / 'usr/bin/interpreter'
        (proc / 'test-exe').symlink_to(loaded)
        mapping = f'1000-2000 r-xp 00000000 {os.major(current.stat().st_dev):x}:{os.minor(current.stat().st_dev):x} {current.stat().st_ino} /{file}'
        if deleted:
            mapping += ' (deleted)'
        self.write(f'proc/{pid}/maps', mapping + '\n')
        (proc / 'map_files').mkdir()
        (proc / 'map_files/1000-2000').symlink_to(old)
        self.json('ownership.json', {str(pid): {'unit': 'example.service', 'properties': MANUAL}})
        return current, old, proc

    def call(self, *args):
        return subprocess.run([*self.runner, '--test-root', str(self.root), *args],
                              capture_output=True, text=True, timeout=30)

    def scan(self, code=0, *args):
        p = self.call('--json', *args)
        self.assertEqual(p.returncode, code, p.stderr + p.stdout)
        return json.loads(p.stdout)

    def test_clean_and_cached_report(self):
        r = self.scan()
        self.assertTrue(r['complete'])
        self.assertEqual(r['services'], [])
        self.assertEqual(self.scan(0, '--cached'), r)
        self.assertEqual((self.root / 'run/openwrt-needrestart/report.json').stat().st_mode & 0o777, 0o600)

    def test_replaced_executable_and_package_ownership(self):
        self.process()
        r = self.scan()
        s = r['services'][0]
        self.assertEqual(s['kind'], 'systemd')
        self.assertEqual(s['recommended_action'], "systemctl restart 'example.service'")
        f = s['processes'][0]['files'][0]
        self.assertEqual(f['reason'], 'replaced')
        self.assertEqual(f['package'], {'name': 'example', 'installed_version': '2-r1'})

    def test_replaced_library(self):
        self.process(file='usr/lib/libexample.so', executable=False)
        r = self.scan()
        self.assertEqual(r['services'][0]['processes'][0]['files'][0]['type'], 'loaded-code')

    def test_identical_library_replacement_is_not_outdated(self):
        self.process(file='usr/lib/libexample.so', executable=False, changed=False)
        self.assertEqual(self.scan()['services'], [])

    def test_removed_library(self):
        current, _, _ = self.process(file='usr/lib/libexample.so', executable=False)
        current.unlink()
        self.assertEqual(self.scan()['services'][0]['processes'][0]['files'][0]['reason'], 'removed')

    def test_unchanged_maps(self):
        self.process(deleted=False)
        self.assertEqual(self.scan()['services'], [])

    def test_deleted_data_and_memfd_ignored(self):
        _, _, proc = self.process(deleted=False)
        self.write('proc/123/maps', '1000-2000 rw-p 00000000 00:01 9 /tmp/data (deleted)\n'
                   '3000-4000 r-xp 00000000 00:01 8 /memfd:jit (deleted)\n')
        self.assertEqual(self.scan()['services'], [])

    def test_procd_slice_legacy_and_escaped_names(self):
        self.process(cgroup='/openwrt.slice/openwrt-my\\x2dservice.slice/openwrt-abc.scope')
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'procd')
        self.assertEqual(s['name'], 'my-service')
        self.assertEqual(s['recommended_action'], '/etc/init.d/my-service restart')

    def test_procd_degraded_placement_from_ubus(self):
        self.process(cgroup='/system.slice/openwrt-procd.service')
        self.json('ubus.json', {'dnsmasq': {'instances': {'main': {'pid': 123, 'running': True}}}})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'procd')
        self.assertTrue(s['disruptive'])
        self.assertEqual(s['name'], 'dnsmasq')

    def test_multi_instance_service_grouping(self):
        self.process(pid=123, cgroup='/openwrt.slice/openwrt-example.slice/openwrt-1.scope')
        self.process(pid=124, cgroup='/openwrt.slice/openwrt-example.slice/openwrt-2.scope')
        s = self.scan()['services']
        self.assertEqual(len(s), 1)
        self.assertEqual(len(s[0]['processes']), 2)

    def test_supervisor_not_routine_restart(self):
        self.process()
        self.json('ownership.json', {'123': {'unit': 'openwrt-procd.service'}})
        s = self.scan()['services'][0]
        self.assertTrue(s['disruptive'])
        self.assertIn('Maintenance review', s['recommended_action'])
        self.assertNotIn('systemctl restart', s['recommended_action'])

    def test_user_service(self):
        self.process(cgroup='/user.slice/user-1000.slice/user@1000.service/app.slice/test.service')
        self.json('ownership.json', {'123': {'unit': 'test.service', 'user': True, 'properties': MANUAL}})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'user-service')
        self.assertIn('systemctl --user restart', s['recommended_action'])

    def test_unknown_ownership_does_not_become_scope_restart(self):
        self.process(cgroup='/unknown/test.scope')
        self.json('ownership.json', {'123': {'unit': 'test.scope'}})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'unmanaged')
        self.assertNotIn('systemctl restart', s['recommended_action'])

    def test_process_exit_skipped(self):
        self.process()
        (self.root / 'proc/123/stat').unlink()
        self.assertEqual(self.scan()['services'], [])

    def test_inaccessible_maps_partial(self):
        self.process()
        (self.root / 'proc/123/maps').unlink()
        r = self.scan(2)
        self.assertFalse(r['complete'])
        self.assertEqual(r['processes_unreadable'], 1)

    def test_differing_overlay_identity_requires_content_evidence(self):
        _, _, proc = self.process(deleted=False, changed=False, executable=False)
        self.write('proc/123/maps', '1000-2000 r-xp 00000000 00:01 999 /usr/bin/example\n')
        self.assertEqual(self.scan()['services'], [])
        (proc / 'map_files/1000-2000').unlink()
        self.assertEqual(self.scan(2)['services'], [])

    def test_large_identical_elf_mapping(self):
        current, old, _ = self.process(deleted=False, changed=False, executable=False)
        for p in (current, old):
            with p.open('r+b') as f:
                f.truncate(112 * 1024 * 1024)
        self.write('proc/123/maps', '1000-2000 r-xp 00000000 00:01 999 /usr/bin/example\n')
        self.assertEqual(self.scan()['services'], [])
        with current.open('r+b') as f:
            f.seek(100 * 1024 * 1024)
            f.write(b'changed-code')
        self.assertEqual(self.scan()['services'][0]['processes'][0]['files'][0]['reason'],
                         'replaced')

    def test_elf_over_256_mib_and_late_difference(self):
        current, old, _ = self.process(deleted=False, changed=False, executable=False)
        for p in (current, old):
            with p.open('r+b') as f:
                f.truncate(300 * 1024 * 1024)
        self.write('proc/123/maps', '1000-2000 r-xp 00000000 00:01 999 /usr/bin/example\n')
        self.assertEqual(self.scan()['services'], [])
        with current.open('r+b') as f:
            f.seek(290 * 1024 * 1024)
            f.write(b'changed-code-near-end')
        self.assertEqual(self.scan()['services'][0]['processes'][0]['files'][0]['reason'],
                         'replaced')

    def test_absolute_symlink_resolved_in_process_root(self):
        self.process(file='usr/lib/libexample.so', executable=False)
        (self.root / 'usr/lib/libexample.so').unlink()
        (self.root / 'usr/lib/libexample.so').symlink_to('/usr/lib/replacement.so')
        self.write('usr/lib/replacement.so', b'\x7fELFreplacement')
        self.assertEqual(self.scan()['services'][0]['processes'][0]['files'][0]['reason'], 'replaced')

    def private_namespace(self, proc, name):
        namespace = proc / 'ns' / name
        namespace.unlink(missing_ok=True)
        # Identical text, distinct kernel object. Comparing the link or UID is insufficient.
        namespace.write_text(f'host {name} namespace')

    def chroot(self, proc, private_mount=False):
        (proc / 'root').unlink()
        root = self.root / ('root-' + proc.name)
        root.mkdir()
        (proc / 'root').symlink_to(root)
        if private_mount:
            self.private_namespace(proc, 'mnt')
        return root

    def test_host_scope_has_no_runtime_inventory(self):
        r = self.scan()
        self.assertEqual(r['scope'], 'host')
        self.assertNotIn('containers', r)
        self.assertNotIn('applications', r)
        self.assertEqual(r['checks'], {'host': {'status': 'complete'},
                                       'kernel': {'status': 'complete'}})
        self.assertEqual(r['processes_excluded'], 0)

    def test_private_pid_namespace_excluded_before_any_file_probes(self):
        _, _, proc = self.process(cgroup='/machine.slice/independent.scope')
        self.private_namespace(proc, 'pid')
        (proc / 'root').unlink()
        (proc / 'maps').unlink()
        r = self.scan()
        self.assertEqual(r['services'], [])
        self.assertEqual(r['warnings'], [])
        self.assertEqual(r['processes_scanned'], 0)
        self.assertEqual(r['processes_unreadable'], 0)
        self.assertEqual(r['processes_excluded'], 1)

    def test_shared_pid_isolated_filesystem_does_not_impersonate_host(self):
        _, _, proc = self.process(deleted=False)
        root = self.chroot(proc, private_mount=True)
        # A private executable with the same spelling as a host package.
        (root / 'usr/bin').mkdir(parents=True)
        (root / 'usr/bin/example').write_bytes(b'\x7fELFunrelated')
        (proc / 'test-exe').unlink()
        (proc / 'test-exe').symlink_to(root / 'usr/bin/example')
        (proc / 'maps').unlink()
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 1)
        self.assertEqual(r['services'], [])
        self.assertEqual(r['warnings'], [])

    def test_foreign_process_cannot_hide_host_finding_in_same_service(self):
        _, _, proc = self.process(pid=124, cgroup='/system.slice/example.service/subtree')
        self.private_namespace(proc, 'pid')
        self.process(pid=123)
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 1)
        self.assertEqual(r['processes_scanned'], 1)
        self.assertEqual([p['pid'] for p in r['services'][0]['processes']], [123])

    def test_host_private_mount_and_user_namespaces_still_checked(self):
        _, _, proc = self.process()
        self.private_namespace(proc, 'mnt')
        self.private_namespace(proc, 'user')
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 0)
        self.assertEqual(r['services'][0]['kind'], 'systemd')

    def test_host_chroot_keeps_preloaded_replaced_library(self):
        _, _, proc = self.process(file='usr/lib/libexample.so', executable=False)
        self.chroot(proc)
        r = self.scan()
        finding = r['services'][0]['processes'][0]['files'][0]
        self.assertEqual((finding['type'], finding['reason']), ('loaded-code', 'replaced'))

    def test_chroot_and_private_mount_with_verified_host_executable(self):
        _, _, proc = self.process(file='usr/lib/libexample.so', executable=False)
        self.chroot(proc, private_mount=True)
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 0)
        self.assertEqual(r['services'][0]['processes'][0]['files'][0]['reason'], 'replaced')

    def test_chroot_and_private_mount_after_host_executable_replaced(self):
        _, old, proc = self.process()
        self.chroot(proc, private_mount=True)
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 0)
        self.assertEqual(r['services'][0]['processes'][0]['files'][0]['reason'], 'replaced')

    def test_missing_pid_namespace_is_not_proof_of_isolation(self):
        _, _, proc = self.process()
        (proc / 'ns/pid').unlink()
        r = self.scan(2)
        self.assertEqual(r['services'][0]['name'], 'example.service')
        self.assertEqual(r['processes_excluded'], 0)
        self.assertTrue(r['checks']['host']['inaccessible'])
        self.assertEqual(r['checks']['kernel']['status'], 'complete')

    def test_missing_namespace_baseline_preserves_evidence_and_warns(self):
        self.process()
        (self.root / 'proc/1/ns/pid').unlink()
        r = self.scan(2)
        self.assertEqual(r['processes_scanned'], 1)
        self.assertTrue(r['checks']['host']['namespace'])
        self.assertTrue(r['services'])

    def test_unreadable_process_root_preserves_host_evidence(self):
        _, _, proc = self.process()
        (proc / 'root').unlink()
        r = self.scan(2)
        self.assertEqual(r['processes_excluded'], 0)
        self.assertEqual(r['processes_unreadable'], 1)
        self.assertTrue(r['services'])

    def inaccessible_root(self):
        _, _, proc = self.process(deleted=False, cgroup='/user.slice/independent.scope')
        self.json('ownership.json', {})
        self.private_namespace(proc, 'mnt')
        (proc / 'root').unlink()
        (proc / 'test-exe').unlink()
        (proc / 'map_files/1000-2000').unlink()
        self.write('proc/1/mountinfo', '1 0 0:31 / / rw - fs root rw\n')
        self.write('proc/123/mountinfo', '2 1 0:180 / / rw - fs root rw\n')
        self.write('proc/123/maps', '1000-2000 r-xp 00001000 00:b4 91 /usr/bin/example\n'
                   '2000-3000 r-xp 00002000 00:b4 92 /usr/lib/libexample.so\n'
                   '3000-4000 r-xp 00000000 00:00 0 [vdso]\n')
        return proc

    def test_shared_pid_foreign_root_with_exclusive_code_mappings(self):
        self.inaccessible_root()
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 1)
        self.assertEqual(r['processes_unreadable'], 0)
        self.assertEqual(r['warnings'], [])
        self.assertEqual(r['services'], [])

    def test_foreign_root_mixed_mappings_keep_removed_host_code(self):
        proc = self.inaccessible_root()
        with (proc / 'maps').open('a') as f:
            f.write('4000-5000 r-xp 00000000 00:1f 33 /usr/lib/old.so (deleted)\n')
        (proc / 'map_files/4000-5000').symlink_to(self.root / 'old-123')
        r = self.scan(2)
        self.assertEqual(r['processes_excluded'], 0)
        files = r['services'][0]['processes'][0]['files']
        self.assertEqual([(f['path'], f['reason']) for f in files], [('/usr/lib/old.so', 'removed')])

    def test_ambiguous_root_or_maps_cannot_exclude_process(self):
        self.inaccessible_root()
        for file, data in (
            ('1/mountinfo', ''),
            ('1/mountinfo', '1 0 0:31 / / rw - fs root rw\n2 1 0:180 / /usr rw - fs usr rw\n'),
            ('123/mountinfo', '2 1 0:31 / / rw - fs root rw\n'),
            ('123/mountinfo', '2 1 0:180 / / rw - fs root rw\n3 1 0:180 / / rw - fs root rw\n'),
            ('123/maps', '1000-2000 r-xp 00000000 00:b4 92 /usr/lib/libexample.so\n'),
            ('123/maps', '1000-2000 r-xp 00000000 00:b4 91 /usr/bin/example\nbad\n'),
        ):
            with self.subTest(file=file, data=data):
                path = self.root / 'proc' / file
                original = path.read_text()
                path.write_text(data)
                r = self.scan(2)
                self.assertEqual(r['processes_excluded'], 0)
                self.assertEqual(r['processes_unreadable'], 1)
                path.write_text(original)

    def test_inaccessible_root_keeps_verified_host_executable(self):
        proc = self.inaccessible_root()
        (proc / 'test-exe').symlink_to(self.root / 'usr/bin/example')
        self.assertEqual(self.scan(2)['processes_excluded'], 0)

    def test_inaccessible_root_keeps_directly_managed_service(self):
        self.inaccessible_root()
        self.write('proc/123/cgroup', '0::/system.slice/example.service\n')
        self.json('ownership.json', {'123': {'unit': 'example.service'}})
        self.assertEqual(self.scan(2)['processes_excluded'], 0)

    def test_no_application_or_cgroup_name_blacklist(self):
        self.process(cgroup='/user.slice/user-1000.slice/app.slice/libpod-' + 'f' * 64 + '.scope',
                     file='opt/vendor/bin/sandbox-worker')
        self.json('ownership.json', {})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'session')
        self.assertNotIn('package', s['processes'][0]['files'][0])

    def test_kernel_error_does_not_invalidate_host_coverage(self):
        self.process()
        (self.root / 'etc/openwrt-kernel/state.json').unlink()
        r = self.scan(2)
        self.assertTrue(r['services'])
        self.assertEqual(r['checks']['host']['status'], 'complete')
        self.assertEqual(r['checks']['kernel']['status'], 'partial')

    def test_missing_apk_metadata_cannot_hide_host_process(self):
        self.process()
        (self.root / 'lib/apk/db/installed').unlink()
        r = self.scan(2)
        self.assertTrue(r['checks']['host']['apk-unavailable'])
        self.assertNotIn('package', r['services'][0]['processes'][0]['files'][0])

    def test_previous_scope_requires_new_scan(self):
        report = self.scan()
        del report['scope']
        self.json('run/openwrt-needrestart/report.json', report)
        self.assertEqual(self.call('--cached').returncode, 1)
        self.assertEqual(self.scan()['scope'], 'host')

    @contextmanager
    def live_child(self, *argv):
        # Use only a child of the test in the native build sandbox. procfs
        # supplies the real executable, mappings, start time and deleted marker.
        for name in ('pid', 'mnt'):
            target = self.root / 'proc/1/ns' / name
            target.unlink()
            target.symlink_to('/proc/self/ns/' + name)
        with subprocess.Popen(argv) as worker:
            try:
                proc = self.root / 'proc' / str(worker.pid)
                proc.symlink_to(Path('/proc') / str(worker.pid))
                self.json('ownership.json', {str(worker.pid): {
                    'unit': 'live.service', 'properties': MANUAL}})
                yield worker
            finally:
                worker.terminate()

    def test_live_process_before_and_after_atomic_replacement(self):
        # Mirror the installed path under the test root with a hard link.
        live = self.root / 'worker'
        current = self.root / live.relative_to('/')
        current.parent.mkdir(parents=True)
        shutil.copy2(shutil.which('sleep'), live)
        os.link(live, current)
        with self.live_child(live, '60') as worker:
            self.assertEqual(self.scan()['services'], [])
            replacement = self.root / 'next'
            shutil.copy2(shutil.which('true'), replacement)
            replacement.replace(live)
            current.unlink()
            os.link(live, current)
            r = self.scan()
            self.assertEqual(r['processes_scanned'], 1)
            service = r['services'][0]
            self.assertEqual(service['name'], 'live.service')
            finding = service['processes'][0]
            self.assertEqual(finding['pid'], worker.pid)
            self.assertEqual(finding['files'][0]['path'], str(live))
            self.assertEqual(finding['files'][0]['reason'], 'replaced')
            self.assertIsNone(worker.poll())

    def test_live_shared_library_replacement_without_executable_change(self):
        live = self.root / 'libtest.so'
        replacement = self.root / 'next.so'
        for version, out in enumerate((live, replacement)):
            subprocess.run(['cc', '-shared', '-fPIC', '-x', 'c', '-', '-o', out],
                           input=f'int value(void) {{ return {version}; }}', text=True, check=True)
        current = self.root / live.relative_to('/')
        current.parent.mkdir(parents=True)
        os.link(live, current)
        code = ('import ctypes, sys, time; lib = ctypes.CDLL(sys.argv[1]); time.sleep(60)')
        with self.live_child(sys.executable, '-c', code, live) as worker:
            maps = self.root / 'proc' / str(worker.pid) / 'maps'
            end = time.monotonic() + 5
            while str(live) not in maps.read_text():
                self.assertIsNone(worker.poll())
                self.assertLess(time.monotonic(), end, 'Library was not mapped')
                time.sleep(.01)
            self.assertEqual(self.scan()['services'], [])
            replacement.replace(live)
            current.unlink()
            os.link(live, current)
            finding = self.scan()['services'][0]['processes'][0]
            self.assertEqual(finding['pid'], worker.pid)
            self.assertEqual(finding['files'], [{'path': str(live), 'type': 'loaded-code',
                                                  'reason': 'replaced'}])
            self.assertIsNone(worker.poll())

    def test_systemd_properties_control_advice_for_arbitrary_units(self):
        self.process()
        for properties in (MANUAL.replace('RefuseManualStop=no', 'RefuseManualStop=yes'),
                           MANUAL.replace('RefuseManualStart=no', 'RefuseManualStart=yes'),
                           MANUAL.replace('CanStop=yes', 'CanStop=no'),
                           MANUAL.replace('CanStart=yes', 'CanStart=no'),
                           MANUAL + 'BoundBy=dependent.service\n',
                           MANUAL + 'RequiredBy=dependent.service\n',
                           MANUAL + 'ConsistsOf=dependent.service\n',
                           MANUAL + 'RemainAfterExit=yes\n',
                           MANUAL + 'Delegate=yes\n', '', 'CanStop=yes\n'):
            with self.subTest(properties=properties):
                self.json('ownership.json', {'123': {'unit': 'test.service',
                                                     'properties': properties}})
                subject = self.scan()['services'][0]
                self.assertTrue(subject['disruptive'])
                self.assertNotIn('systemctl restart', subject['recommended_action'])
                self.assertIn('Maintenance review', subject['recommended_action'])

    def test_no_service_name_heuristics_for_advice(self):
        self.process()
        self.json('ownership.json', {'123': {'unit': 'new-notification.service',
                                             'properties': MANUAL}})
        subject = self.scan()['services'][0]
        self.assertTrue(subject['disruptive'])
        self.assertEqual(subject['recommended_action'], "systemctl restart 'new-notification.service'")

    def test_residual_user_process_needs_review(self):
        self.process(cgroup='/user.slice/user-1000.slice/user@1000.service/app.slice/test.service')
        for properties in (MANUAL.replace('=active', '=inactive'),
                           MANUAL.replace('MainPID=123', 'MainPID=0'),
                           MANUAL.replace('MainPID=123\n', ''),
                           MANUAL.replace('control-group', 'none'),
                           MANUAL.replace('control-group', 'process').replace('123', '456'),
                           MANUAL.replace('control-group', 'mixed').replace('123', '456')):
            with self.subTest(properties=properties):
                self.json('ownership.json', {'123': {'unit': 'test.service', 'user': True,
                                                     'properties': properties}})
                s = self.scan()['services'][0]
                self.assertTrue(s['disruptive'])
                self.assertIn('Maintenance review', s['recommended_action'])
                self.assertEqual(s['processes'][0]['pid'], 123)

    def test_main_only_stop_must_cover_every_finding(self):
        self.process()
        unit = {'unit': 'example.service', 'properties': MANUAL.replace('control-group', 'process')}
        self.json('ownership.json', {'123': unit})
        self.assertIn('systemctl restart', self.scan()['services'][0]['recommended_action'])
        self.process(pid=124)
        self.json('ownership.json', {'123': unit, '124': unit})
        s = self.scan()['services'][0]
        self.assertEqual(len(s['processes']), 2)
        self.assertIn('Maintenance review', s['recommended_action'])

    def test_pid_1_never_gets_direct_restart_advice(self):
        self.process(pid=1)
        s = self.scan()['services'][0]
        self.assertTrue(s['disruptive'])
        self.assertNotIn('systemctl restart', s['recommended_action'])

    def test_user_manager_is_not_an_individual_user_service(self):
        self.process(cgroup='/user.slice/user-5000.slice/user@5000.service')
        self.json('ownership.json', {'123': {'unit': 'user@5000.service', 'properties': MANUAL}})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'session')
        self.assertNotIn('systemctl restart', s['recommended_action'])

    def test_no_shell_metacharacters_from_unit_or_procd(self):
        self.process(cgroup='/openwrt.slice/openwrt-test\\x3bunsafe.slice/instance.scope')
        self.json('ownership.json', {'123': {'unit': "rogue'unit.service", 'properties': MANUAL}})
        self.json('ubus.json', {'bad;name': {'instances': {'main': {'pid': 123, 'running': True}}}})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'unmanaged')
        self.assertNotIn('restart \'', s['recommended_action'])

    def test_procd_unavailable_keeps_slice_ownership(self):
        self.process(cgroup='/openwrt.slice/openwrt-worker.slice/openwrt-1.scope')
        (self.root / 'ubus.json').unlink()
        r = self.scan(2)
        self.assertTrue(r['checks']['host']['procd'])
        self.assertEqual(r['services'][0]['kind'], 'procd')
        self.assertEqual(r['services'][0]['name'], 'worker')

    def test_procd_private_pid_namespace_pinned_to_old_host_library(self):
        _, old, proc = self.process(executable=False, file='usr/lib/libexample.so',
                                    cgroup='/openwrt.slice/openwrt-test.slice/instance.scope')
        self.private_namespace(proc, 'pid')
        root = self.chroot(proc, private_mount=True)
        (root / 'usr/lib').mkdir(parents=True)
        os.link(old, root / 'usr/lib/libexample.so')
        r = self.scan()
        s = r['services'][0]
        self.assertEqual((s['kind'], s['name']), ('procd', 'test'))
        self.assertEqual(s['processes'][0]['files'][0]['reason'], 'replaced')
        self.assertEqual(r['processes_excluded'], 0)

    def test_private_pid_namespace_procd_ubus_owner_and_replaced_apk(self):
        _, old, proc = self.process(cgroup='/other.scope')
        self.json('ubus.json', {'service': {'instances': {'main': {'pid': 123, 'running': True}}}})
        self.private_namespace(proc, 'pid')
        self.chroot(proc, private_mount=True)
        s = self.scan()['services'][0]
        self.assertEqual((s['kind'], s['name']), ('procd', 'service'))
        self.assertEqual(s['processes'][0]['files'][0]['package']['name'], 'example')

    def test_systemd_private_pid_namespace_still_checks_host_service(self):
        _, old, proc = self.process()
        self.private_namespace(proc, 'pid')
        r = self.scan()
        self.assertEqual(r['processes_scanned'], 1)
        self.assertEqual(r['services'][0]['name'], 'example.service')

    def test_private_pid_namespace_with_independent_image_is_excluded(self):
        _, _, proc = self.process(deleted=False)
        self.private_namespace(proc, 'pid')
        root = self.chroot(proc, private_mount=True)
        (root / 'usr/bin').mkdir(parents=True)
        private = root / 'usr/bin/example'
        private.write_bytes(b'\x7fELFprivate')
        (proc / 'test-exe').unlink()
        (proc / 'test-exe').symlink_to(private)
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 1)
        self.assertEqual(r['services'], [])

    def test_private_delegated_descendant_cannot_claim_parent_unit(self):
        _, old, proc = self.process(cgroup='/system.slice/example.service/payload.scope')
        self.private_namespace(proc, 'pid')
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 1)
        self.assertEqual(r['services'], [])

    def test_delegated_process_cannot_forge_an_openwrt_slice(self):
        self.process(cgroup='/user.slice/user-5000.slice/user@5000.service/'
                            'openwrt.slice/openwrt-demo.slice/worker.scope')
        self.json('ownership.json', {})
        s = self.scan()['services'][0]
        self.assertEqual(s['kind'], 'session')

    def test_missing_exe_does_not_hide_a_changed_host_library(self):
        _, _, proc = self.process(file='usr/lib/libexample.so', executable=False)
        (proc / 'exe').unlink()
        r = self.scan(2)
        self.assertEqual(r['processes_unreadable'], 1)
        self.assertEqual(r['services'][0]['processes'][0]['files'][0]['type'], 'loaded-code')

    def test_kernel_thread_without_userspace_mappings(self):
        _, _, proc = self.process()
        (proc / 'exe').unlink()
        (proc / 'maps').write_text('')
        self.assertEqual(self.scan()['processes_scanned'], 0)

    def test_deleted_host_executable_replaced_by_script(self):
        current, _, _ = self.process()
        current.write_bytes(b'#!/bin/sh\nexit 0\n')
        files = self.scan()['services'][0]['processes'][0]['files']
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]['reason'], 'replaced')

    def test_deleted_host_library_replaced_by_non_elf(self):
        current, _, _ = self.process(file='usr/lib/probe.so', executable=False)
        current.write_bytes(b'linker script')
        f = self.scan()['services'][0]['processes'][0]['files'][0]
        self.assertEqual((f['type'], f['reason']), ('loaded-code', 'replaced'))

    def test_mapped_newline_escape_is_decoded_once(self):
        current, _, proc = self.process(file='usr/lib/a\nb.so', executable=False)
        (proc / 'maps').write_text(r'1000-2000 r-xp 00000000 00:01 999 /usr/lib/a\012b.so (deleted)' + '\n')
        f = self.scan()['services'][0]['processes'][0]['files'][0]
        self.assertEqual(f['path'], '/' + str(current.relative_to(self.root)))

    def test_readlink_path_retains_literal_backslash(self):
        current, _, proc = self.process(file=r'usr/bin/a\012b')
        (proc / 'maps').write_text('')
        f = self.scan()['services'][0]['processes'][0]['files'][0]
        self.assertEqual(f['path'], '/' + str(current.relative_to(self.root)))
        self.assertEqual(f['reason'], 'replaced')

    def test_unreadable_stat_does_not_count_as_a_clean_scan(self):
        _, _, proc = self.process()
        (proc / 'stat').write_text('malformed')
        self.assertEqual(self.scan(2)['processes_unreadable'], 1)

    def test_private_pid_namespace_with_shared_host_root_detects_removed_executable(self):
        current, _, proc = self.process(file='opt/test/bin/worker')
        self.private_namespace(proc, 'pid')
        self.private_namespace(proc, 'mnt')
        current.unlink()
        r = self.scan()
        self.assertEqual(r['processes_excluded'], 0)
        self.assertEqual(r['services'][0]['processes'][0]['files'][0]['reason'], 'removed')

    def test_stale_text_does_not_recommend_actions_for_obsolete_pids(self):
        self.process()
        self.scan()
        self.write('proc/sys/kernel/random/boot_id', 'new-boot\n')
        p = self.call('--cached')
        self.assertEqual(p.returncode, 2)
        self.assertIn('previous boot', p.stdout)
        self.assertNotIn('systemctl restart', p.stdout)

    def test_kernel_pending_different_abi(self):
        self.kernel(pending='candidate', abi='abi-two')
        self.assertEqual(self.scan()['kernel']['status'], 'reboot-pending')

    def test_kernel_same_abi_no_required_reboot(self):
        self.kernel(pending='candidate-g99')
        k = self.scan()['kernel']
        self.assertEqual(k['status'], 'optional-same-abi-trial')
        self.assertIn('no required kernel reboot', k['recommended_action'])

    def test_kernel_trial_already_running(self):
        self.kernel(pending='candidate', abi='abi-two', running='candidate')
        self.assertEqual(self.scan()['kernel']['status'], 'trial-running')

    def test_kernel_not_armed_or_failed_is_incomplete(self):
        self.kernel(pending='candidate', abi='abi-two')
        self.write('grubenv', '')
        self.assertEqual(self.scan(2)['kernel']['status'], 'activation-incomplete')
        self.kernel(pending='candidate', abi='abi-two', failed=True)
        self.assertEqual(self.scan(2)['kernel']['status'], 'activation-incomplete')

    def packaged_kernel(self, default, running, counting=None):
        kernels = {name: {'kind': 'package', 'release': name} for name in ('7.3.1-46-openwrt', '7.3.1-47-openwrt')}
        self.json('etc/openwrt-kernel/state.json', {'schema': 2, 'phase': 'ready', 'default': default,
                  'counting': counting, 'known_good': '7.3.1-46-openwrt', 'kernels': kernels})
        self.write('release', running + '\n')

    def test_packaged_kernel_current(self):
        self.packaged_kernel('7.3.1-46-openwrt', '7.3.1-46-openwrt')
        self.assertEqual(self.scan()['kernel']['status'], 'current')

    def test_packaged_newer_default_needs_a_reboot(self):
        self.packaged_kernel('7.3.1-47-openwrt', '7.3.1-46-openwrt', counting='7.3.1-47-openwrt')
        k = self.scan()['kernel']
        self.assertEqual((k['status'], k['pending_release']), ('reboot-pending', '7.3.1-47-openwrt'))
        self.assertIn('reboot to run it', k['recommended_action'])

    def test_packaged_counted_boot_is_being_assessed(self):
        self.packaged_kernel('7.3.1-47-openwrt', '7.3.1-47-openwrt', counting='7.3.1-47-openwrt')
        self.assertEqual(self.scan()['kernel']['status'], 'trial-running')

    def test_packaged_unknown_default_is_incomplete(self):
        self.packaged_kernel('7.3.1-99-openwrt', '7.3.1-46-openwrt')
        self.assertEqual(self.scan(2)['kernel']['status'], 'activation-incomplete')

    def test_kernel_default_rejected_or_malformed_is_not_current(self):
        for entry in (True, {}, {'release': 'test-release', 'bad': True}):
            with self.subTest(entry=entry):
                self.json('etc/openwrt-kernel/state.json', {'schema': 2, 'phase': 'ready',
                          'default': 'test-release', 'kernels': {'test-release': entry}})
                r = self.scan(2)
                self.assertEqual(r['kernel']['status'], 'activation-incomplete')
                self.assertEqual(r['checks']['host']['status'], 'complete')

    def test_corrupt_kernel_state_cannot_be_reported_current(self):
        state = self.root / 'etc/openwrt-kernel/state.json'
        valid = state.read_bytes()
        for suffix in (b' broken', b'\x00trailing', b'{}'):
            with self.subTest(suffix=suffix):
                state.write_bytes(valid + suffix)
                self.assertEqual(self.scan(2)['kernel']['status'], 'unknown')

    def test_missing_kernel_state_unknown(self):
        (self.root / 'etc/openwrt-kernel/state.json').unlink()
        self.assertEqual(self.scan(2)['kernel']['status'], 'unknown')

    def test_large_kernel_inventory(self):
        p = self.root / 'etc/openwrt-kernel/state.json'
        state = json.loads(p.read_text())
        state['inventory'] = 'x' * (5 * 1024 * 1024)
        self.json('etc/openwrt-kernel/state.json', state)
        self.assertEqual(self.scan()['kernel']['status'], 'current')

    def test_kernel_inventory_input_remains_bounded(self):
        self.write('etc/openwrt-kernel/state.json', b' ' * (16 * 1024 * 1024 + 1))
        self.assertEqual(self.scan(2)['kernel']['status'], 'unknown')

    def test_adoption_incomplete_is_not_current(self):
        p = self.root / 'etc/openwrt-kernel/state.json'
        state = json.loads(p.read_text())
        state['phase'] = 'adopting'
        self.json('etc/openwrt-kernel/state.json', state)
        self.assertEqual(self.scan(2)['kernel']['status'], 'activation-incomplete')

    def test_selected_but_unarmed_kernel_is_not_current(self):
        self.json('usr/share/openwrt-kernel/selected.json', {'generation': 'other-kernel'})
        self.assertEqual(self.scan(2)['kernel']['status'], 'activation-incomplete')

    def test_old_boot_cache_cannot_be_clean(self):
        self.scan()
        self.write('proc/sys/kernel/random/boot_id', 'another-boot\n')
        self.assertEqual(self.scan(2, '--cached')['scan_status'], 'stale')

    def test_worker_acknowledges_request_and_partial_reports(self):
        self.write('run/openwrt-needrestart/pending', 'request')
        os.chmod(self.root / 'run/openwrt-needrestart', 0o700)
        (self.root / 'etc/openwrt-kernel/state.json').unlink()
        r = self.scan(0, '--worker')
        self.assertEqual(r['scan_status'], 'partial')
        self.assertFalse((self.root / 'run/openwrt-needrestart/pending').exists())

    def test_apk_lock_wait_without_recursive_apk(self):
        with (self.root / 'lib/apk/db/lock').open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            p = self.call('--json')
        self.assertEqual(p.returncode, 1)
        self.assertIn('APK transaction is busy', p.stderr)
        self.assertFalse((self.root / 'run/openwrt-needrestart/report.json').exists())

    def test_first_boot_creates_only_apk_lock(self):
        database = (self.root / 'lib/apk/db/installed').read_bytes()
        (self.root / 'lib/apk/db/lock').unlink()
        self.scan()
        self.assertTrue((self.root / 'lib/apk/db/lock').is_file())
        self.assertEqual((self.root / 'lib/apk/db/installed').read_bytes(), database)

    def test_runtime_symlink_and_open_permissions_rejected(self):
        self.write('run/openwrt-needrestart/unrelated', '')
        p = self.call('--json')
        self.assertEqual(p.returncode, 1)
        self.assertIn('runtime', p.stderr)

    def test_no_restart_command_interface(self):
        p = self.call('--restart', 'example.service')
        self.assertEqual(p.returncode, 1)
        self.assertIn('Usage:', p.stderr)

    def test_production_has_no_fixture_interface(self):
        p = subprocess.run([*self.runner[:-1], str(self.production), '--test-root', str(self.root)],
                           capture_output=True, text=True, timeout=5)
        self.assertEqual(p.returncode, 1)
        self.assertIn('Usage:', p.stderr)

    def paused_scan(self, mutate, worker=False):
        self.process()
        self.write('proc/123/test-pause', '')
        argv = [*self.runner, '--test-root', str(self.root), '--json']
        if worker:
            argv.append('--worker')
        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            end = time.monotonic() + 5
            while not (self.root / 'proc/123/test-paused').exists():
                self.assertIsNone(process.poll())
                if time.monotonic() > end:
                    process.kill()
                    self.fail('Scanner did not reach synchronization point')
                time.sleep(.01)
            mutate()
            (self.root / 'proc/123/test-pause').unlink()
            stdout, stderr = process.communicate(timeout=10)
            return process.returncode, json.loads(stdout), stderr

    def test_pid_reuse_discards_old_evidence(self):
        def reuse():
            p = self.root / 'proc/123/stat'
            p.write_text(p.read_text().replace('100', '200'))
        code, report, _ = self.paused_scan(reuse)
        self.assertEqual(code, 0)
        self.assertEqual(report['services'], [])
        self.assertEqual(report['processes_exited'], 1)

    def test_comparison_cache_invalidates_changed_object(self):
        current, old, first = self.process(deleted=False, changed=False, executable=False)
        _, _, second = self.process(pid=124, deleted=False, changed=False, executable=False)
        (second / 'map_files/1000-2000').unlink()
        (second / 'map_files/1000-2000').symlink_to(old)
        for pid in (123, 124):
            self.write(f'proc/{pid}/maps',
                       '1000-2000 r-xp 00000000 00:01 999 /usr/bin/example\n')
        for pid in (123, 124):
            self.write(f'proc/{pid}/test-pause', '')
        argv = [*self.runner, '--test-root', str(self.root), '--json']
        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
            end = time.monotonic() + 5
            paused = []
            while not paused:
                paused = [pid for pid in (123, 124)
                          if (self.root / f'proc/{pid}/test-paused').exists()]
                if paused:
                    break
                self.assertIsNone(p.poll())
                if time.monotonic() > end:
                    p.kill()
                    self.fail('Scanner did not reach cache synchronization point')
                time.sleep(.01)
            current.write_bytes(b'\x7fELFbad-version')
            for pid in (123, 124):
                (self.root / f'proc/{pid}/test-pause').unlink()
            stdout, stderr = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 0, stderr)
        r = json.loads(stdout)
        self.assertEqual([proc['pid'] for s in r['services'] for proc in s['processes']],
                         [124 if paused[0] == 123 else 123])

    def test_state_change_keeps_worker_request_for_rescan(self):
        self.write('run/openwrt-needrestart/pending', 'one')
        os.chmod(self.root / 'run/openwrt-needrestart', 0o700)
        def mutate():
            self.kernel(pending='candidate', abi='abi-two')
        code, report, _ = self.paused_scan(mutate, worker=True)
        self.assertEqual(code, 0)
        self.assertFalse(report['complete'])
        self.assertTrue(report['changed_during_scan'])
        self.assertTrue((self.root / 'run/openwrt-needrestart/pending').exists())

    def test_new_request_survives_worker_acknowledgement(self):
        self.write('run/openwrt-needrestart/pending', 'one')
        os.chmod(self.root / 'run/openwrt-needrestart', 0o700)
        def mutate():
            self.write('run/openwrt-needrestart/request.new', 'two').replace(self.root / 'run/openwrt-needrestart/pending')
        code, report, _ = self.paused_scan(mutate, worker=True)
        self.assertEqual(code, 0)
        self.assertTrue(report['changed_during_scan'])
        self.assertEqual((self.root / 'run/openwrt-needrestart/pending').read_text(), 'two')


if __name__ == '__main__':
    in_native(*SERVICE_DEPS, inputs=('package/custom/openwrt-needrestart',))
    unittest.main()
