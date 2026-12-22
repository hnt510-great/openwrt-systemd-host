#!/usr/bin/env python3
"""Check host-side VM helpers without starting a guest."""
import gzip
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, call

from vm_helpers import alternate_kernel, extract_base, serial_command, serial_control


class VmHelpers(unittest.TestCase):
    def test_serial_control_distinguishes_keys_and_reboots(self):
        console = Mock()
        self.assertIsNone(serial_control(console, {'command': 'true'}, console.connect))
        self.assertEqual(serial_control(console, {'keys': 'x'}, console.connect), {'keys_sent': True})
        self.assertEqual(console.mock_calls, [call.send('x')])
        reboot = [call.sendline('sync; systemctl reboot'),
                  call.expect(r'Rebooting|Restarting system|GNU GRUB', timeout=120)]
        for request, menu in (
            ({'reboot': True}, []),
            ({'reboot_keys': 'down'}, [
                call.expect('highlighted entry will be executed automatically', timeout=60),
                call.send('down')]),
        ):
            console.reset_mock()
            self.assertEqual(serial_control(console, request, console.connect), {'ready': True})
            self.assertEqual(console.mock_calls, [*reboot, *menu, call.connect()])

    def test_serial_command_without_a_following_prompt(self):
        console = Mock()

        def expect(pattern, timeout):
            self.assertEqual(timeout, 5)
            line = console.sendline.call_args.args[0]
            output = subprocess.check_output(['/bin/sh', '-c', line], text=True)
            data = 'KERNEL_TEST# old prompt\nboot noise\n' + output.replace('\n', '\r\r\n')
            self.assertIsNone(re.search(pattern, data.rstrip()[:-1], re.DOTALL))
            console.match = re.search(pattern, data, re.DOTALL)
            self.assertIsNotNone(console.match)

        console.expect.side_effect = expect
        output, status = serial_command(console, "printf 'one\\ntwo'; (exit 127)", 5)
        self.assertEqual((output.replace('\r', ''), status), ('one\ntwo', 127))
        console.sendline.assert_called_once()
        console.expect.assert_called_once()

    def test_serial_timeout_never_replays_a_command(self):
        console = Mock()
        console.expect.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            serial_command(console, 'echo once', 5)
        console.sendline.assert_called_once()

    def test_same_kernel_family(self):
        names = ('linux-image-amd64\nlinux-image-7.3.5-70-openwrt\n'
                 'linux-image-7.3.9-106-amd64\nlinux-image-7.3.9-107-amd64\n')
        self.assertEqual(alternate_kernel('7.3.9-106-amd64', names), '7.3.9-107-amd64')
        with self.assertRaisesRegex(ValueError, 'second kernel'):
            alternate_kernel('7.3.5-70-openwrt', names)

    def test_kernel_fixture_prefers_active_generation_then_newest(self):
        names = ('linux-image-7.3.8-99-amd64\nlinux-image-7.3.9-107-amd64\n'
                 'linux-image-7.3.8-105-amd64\nlinux-image-7.3.9-106-amd64\n')
        running = '7.3.9-107-amd64'
        self.assertEqual(alternate_kernel(running, names, '7.3.8-105-amd64'), '7.3.8-105-amd64')
        for preferred in (None, running, '7.3.9-108-openwrt'):
            self.assertEqual(alternate_kernel(running, names, preferred), '7.3.9-106-amd64')
        with self.assertRaisesRegex(ValueError, 'Active kernel'):
            alternate_kernel(running, names, '7.3.8-104-amd64')

    def test_apk_replay_uses_a_range_of_sizes(self):
        packages = runpy.run_path(str(Path(__file__).with_name('test-apk-transaction-vm.py')))['packages']
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            installed = [(f'tool{i}', '1') for i in range(1, 9)]
            for size, (name, version) in enumerate(installed, 1):
                (repo / f'{name}-{version}.apk').write_bytes(bytes(size))
            self.assertEqual(packages(installed, repo, 4), ['tool8', 'tool6', 'tool4', 'tool2', 'rpcd'])
            self.assertEqual(len(packages(installed, repo, 80)), 9)

    def test_apk_replay_requires_offline_evidence_from_this_boot(self):
        probe = runpy.run_path(str(Path(__file__).with_name('test-apk-transaction-vm.py')))['offline_resume']
        vm = Mock()
        offline = 'apk-resume: finishing the interrupted transaction offline from the journal\n'
        online = 'apk-resume: finishing the interrupted transaction from the configured repositories\n'
        progress = ''.join(f'({i}/81) Reinstalling tool{i}\n' for i in range(1, 82))
        vm.run.return_value = (0, offline + progress)
        self.assertTrue(probe(vm)[0])
        command = vm.run.call_args.args[0]
        self.assertIn('journalctl -b -u apk-resume.service', command)
        self.assertNotIn('tail', command)
        for result in [(0, online + progress), (0, offline + online), (0, progress), (1, offline)]:
            with self.subTest(result=result):
                vm.run.return_value = result
                self.assertFalse(probe(vm)[0])

    def test_apk_boot_libraries_follow_installed_owners(self):
        libraries = runpy.run_path(str(Path(__file__).with_name('test-apk-transaction-vm.py')))['boot_libraries']
        vm = Mock()
        owners = ['libbus99', 'libc', 'libubox20270101', 'libroute6']
        vm.run.return_value = json.dumps([{'name': name} for name in owners])
        self.assertEqual(libraries(vm, [(name, '1') for name in owners]), {'libbus99', 'libroute6'})
        self.assertIn('query --match owner', vm.run.call_args.args[0])
        with self.assertRaisesRegex(RuntimeError, 'boot libraries'):
            libraries(vm, [('libbus99', '1')])
        vm.run.return_value = '[]'
        with self.assertRaisesRegex(RuntimeError, 'boot libraries'):
            libraries(vm, [])

    def test_apk_management_boot_rejects_prior_loader_failures_without_exporting_logs(self):
        probe = runpy.run_path(str(Path(__file__).with_name('test-apk-transaction-vm.py')))['management_boot']
        for status, log, daemon, expected in (
                (0, 'Started broker', 0, True),
                (1, '', 0, False),
                (0, 'error while loading shared libraries: private-path', 0, False),
                (0, 'private-path: invalid ELF header', 0, False),
                (0, 'start-limit-hit', 0, False),
                (0, 'Started broker', 3, False)):
            with self.subTest(log=log, daemon=daemon):
                vm = Mock()
                vm.run.side_effect = [(status, log), (daemon, ''), (0, '')]
                ok, detail = probe(vm)
                self.assertEqual(ok, expected)
                self.assertNotIn('private-path', detail)
                self.assertIn('journalctl -b', vm.run.call_args_list[0].args[0])

    def test_sparse_image_preserves_trailing_zeros(self):
        content = bytes(1024 * 1024) + b'data' + bytes(1024 * 1024 + 33)
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in [('image.gz', gzip.compress(content)), ('image', content)]:
                image = Path(tmp) / name
                image.write_bytes(data)
                base = Path(tmp) / (name + '.raw')
                extract_base(image, base)
                self.assertEqual(base.read_bytes(), content)
                self.assertEqual(base.stat().st_mode & 0o222, 0)


if __name__ == '__main__':
    unittest.main()
