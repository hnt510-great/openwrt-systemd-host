#!/usr/bin/env python3
"""Host acceptance for installer planning, actual GPT and TUI."""
import json
import os
import pty
import fcntl
import select
import struct
import sys
import termios
import time
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from installer_fixture import HASH, ROOT, answers, core


class Installer(unittest.TestCase):
    def test_layout(self):
        for fs in core.FILESYSTEMS:
            parts = core.guided(730 * core.MIB, fs)
            parts.append({'role': 'data', 'fs': 'unformatted', 'size_mib': 512})
            plan = core.layout(parts, 8 * 1024 * core.MIB, 730 * core.MIB)
            self.assertEqual(plan['disk_guid'][-2:], '00')
            self.assertEqual(plan['bios_uuid'][-2:], '80')
            self.assertEqual(plan['partitions'][1]['uuid'][-2:], '02')
            for p in plan['partitions']:
                self.assertEqual(p['start'] % 2048, 0)
            self.assertIn('128 : start=34, size=2014', core.sfdisk_script('/dev/nvme0n1', plan))
        self.assertEqual(core.partition('/dev/nvme0n1', 128), '/dev/nvme0n1p128')
        self.assertEqual(core.partition('/dev/sda', 3), '/dev/sda3')

    def test_invalid_layout(self):
        for index, size in ((0, 63), (1, 729), (2, 2047)):
            p = core.guided(730 * core.MIB); p[index]['size_mib'] = size
            with self.assertRaises(ValueError):
                core.layout(p, 8 * 1024 * core.MIB, 730 * core.MIB)
        with self.assertRaises(ValueError):
            core.layout(core.guided(730 * core.MIB), 2048 * core.MIB, 730 * core.MIB)
        p = core.guided(730 * core.MIB); p.append({'role': 'data', 'size_mib': None, 'fs': 'xfs'})
        with self.assertRaises(ValueError):
            core.layout(p, 8 * 1024 * core.MIB, 730 * core.MIB)

    @unittest.skipUnless(shutil.which('sfdisk'), 'host sfdisk absent')
    def test_real_gpt_128(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk = Path(tmp) / 'disk.img'
            with disk.open('wb') as f:
                f.truncate(5 * 1024**3)
            plan = core.layout(core.guided(1), disk.stat().st_size, 1)
            subprocess.run(['sfdisk', str(disk)], input=core.sfdisk_script(str(disk), plan), text=True, check=True, capture_output=True)
            data = json.loads(subprocess.check_output(['sfdisk', '--json', str(disk)]))['partitiontable']
            self.assertEqual([p['node'].removeprefix(str(disk)) for p in data['partitions']], ['1', '2', '3', '128'])
            self.assertEqual(data['partitions'][-1]['start'], 34)

    def test_validation_and_redaction(self):
        a = answers(); self.assertEqual(core.validate_answers(a), a)
        for mutate in (lambda a: a['network']['lan'].update(start=200),
                       lambda a: a['network'].update(lan_ports=['eth1']),
                       lambda a: a['accounts']['user'].update(name='root'),
                       lambda a: a['accounts'].update(root_password_hash='plaintext')):
            a = answers(); mutate(a)
            with self.assertRaises(ValueError): core.validate_answers(a)
        a = answers(); a['network']['wan'] = {'proto': 'pppoe', 'username': 'name', 'password': 'secret'}
        self.assertNotIn('secret', core.summary(a)); self.assertNotIn(HASH, core.summary(a))
        plan = core.layout(a['partitions'], 8 * 1024 * core.MIB, 730 * core.MIB)
        display = core.display_summary(a, plan)
        self.assertNotIn('secret', display); self.assertNotIn(HASH, display)
        self.assertIn('192.168.1.1', display); self.assertIn('User: alice', display)
        self.assertIn(str(plan['partitions'][2]['size_mib']) + ' MiB ext4', display)
        with self.assertRaises(ValueError): core.validate_answers(a, ['alice'])

    def test_static_wan_boundaries(self):
        for address, mask in [('192.168.1.2', '255.255.255.0'),
                              ('192.168.0.2', '255.255.0.0'),
                              ('10.0.2.0', '255.255.255.0'),
                              ('10.0.2.255', '255.255.255.0')]:
            with self.subTest(address=address, mask=mask):
                a = answers()
                a['network']['wan'] = dict(proto='static', ipaddr=address,
                                           netmask=mask, gateway='10.0.2.1', dns=[])
                with self.assertRaises(ValueError):
                    core.validate_answers(a)
        a['network']['wan']['ipaddr'] = '10.0.2.20'
        core.validate_answers(a)

    def test_cleanup_keeps_install_error(self):
        from unittest.mock import patch
        sys.path.insert(0, str(ROOT / 'package/custom/openwrt-installer/files'))
        import apply
        a = answers()
        plan = core.layout(a['partitions'], 8 * 1024**3, 1)
        def run(*args, **kwargs):
            if args[0] == 'lsblk':
                return '{"blockdevices": []}'
            if args[0] == 'umount':
                raise RuntimeError('busy ESP')
            return ''
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(apply, 'BASE', Path(tmp)), \
                patch.object(apply, 'prepare', return_value=(a, plan, '/dev/source', '/dev/media')), \
                patch.object(apply, 'digest', return_value='hash'), \
                patch.object(apply, 'run', side_effect=run), \
                patch.object(apply.Path, 'exists', return_value=True), \
                patch.object(apply.shutil, 'copytree', side_effect=RuntimeError('boot copy failed')), \
                patch.object(apply.os, 'sync'):
            with self.assertRaisesRegex(RuntimeError, 'boot copy failed.*') as caught:
                apply.install(a, dict(squashfs_size=1, squashfs_sha256='hash'), Path(tmp))
            self.assertIn('busy ESP', str(caught.exception))
            self.assertEqual(str(caught.exception.__cause__), 'boot copy failed')

    def test_page_state(self):
        from unittest.mock import patch
        sys.path.insert(0, str(ROOT / 'package/custom/openwrt-installer/files'))
        import tui
        a = answers()
        a['firewall'] = dict(masq=False, fullcone=True, lan_to_wan=False)
        with patch.object(tui, 'dialog', return_value='"fullcone"') as dialog:
            tui.firewall(a)
            options = dialog.call_args.args[2]
            self.assertEqual(options[2::3], ['OFF', 'ON', 'OFF'])
        a['network']['lan']['start'] = 100
        with patch.object(tui, 'menu', side_effect=['start', 'continue']), \
                patch.object(tui, 'dialog', side_effect=['invalid', '']) as dialog:
            tui.lan(a)
        self.assertEqual(a['network']['lan']['start'], 100)
        a['network']['wan'] = dict(proto='pppoe', username='existing', password='retained')
        with patch.object(tui, 'menu', return_value='pppoe'), \
                patch.object(tui, 'dialog', return_value='existing') as dialog, \
                patch.object(tui, 'yes', return_value=True):
            tui.wan(a)
        self.assertEqual(a['network']['wan']['password'], 'retained')
        self.assertTrue(all(call.args[0] != 'passwordbox' for call in dialog.call_args_list))

    @unittest.skipUnless(shutil.which('whiptail'), 'host whiptail absent')
    def test_escape_and_cursor_keys(self):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 25, 80, 0, 0))
        code = """import sys
sys.path.insert(0, sys.argv[1])
import tui
print('SELECTED=' + tui.menu('Navigation probe', [('one', 'First'), ('two', 'Second')]), flush=True)
try:
    tui.menu('Escape probe', [('one', 'First')])
except tui.Back:
    print('ESCAPE_BACK_OK', flush=True)
assert tui.dialog('passwordbox', 'Whitespace probe') == ' spaced secret '
print('PASSWORD_SPACE_OK', flush=True)
"""
        process = subprocess.Popen([sys.executable, '-c', code, str(ROOT / 'package/custom/openwrt-installer/files')],
                                   stdin=slave, stdout=slave, stderr=slave,
                                   env=dict(os.environ, TERM='linux'))
        os.close(slave)
        data = b''; selected = escaped = password_sent = False
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:
                if not select.select([master], [], [], .1)[0]: continue
                try: chunk = os.read(master, 65536)
                except OSError: break
                data += chunk
                if not selected and b'Navigation probe' in data:
                    os.write(master, b'\x1b[B\r'); selected = True
                if not escaped and b'Escape probe' in data:
                    os.write(master, b'\x1b'); escaped = True
                if not password_sent and b'Whitespace probe' in data:
                    os.write(master, b' spaced secret \r'); password_sent = True
                if b'PASSWORD_SPACE_OK' in data: break
            self.assertIn(b'SELECTED=two', data)
            self.assertIn(b'ESCAPE_BACK_OK', data)
            self.assertIn(b'PASSWORD_SPACE_OK', data)
            self.assertEqual(process.wait(timeout=2), 0)
        finally:
            if process.poll() is None: process.kill(); process.wait()
            os.close(master)

    def test_grub(self):
        text = 'search -l kernel -s root\n' + '\n'.join('linux root=PARTUUID=old ' + x for x in ('normal', 'failsafe', 'procd'))
        result = core.rewrite_grub(text, 'PARTUUID=old', 'new', 'ABCD-1234')
        self.assertEqual(result.count('PARTUUID=new'), 3)
        self.assertIn('search --fs-uuid --set=root ABCD-1234', result)

    def test_grub_inherits_boot_device(self):
        text = 'linux /boot/vmlinuz root=PARTUUID=old noinitrd'
        result = core.rewrite_grub(text, 'PARTUUID=old', 'new', 'ABCD-1234')
        self.assertEqual(result, 'linux /boot/vmlinuz root=PARTUUID=new noinitrd')
        with self.assertRaises(ValueError):
            core.rewrite_grub('# root=PARTUUID=old', 'PARTUUID=old', 'new', 'ABCD-1234')

    def test_discovery(self):
        data = {'blockdevices': [dict(name=n, path='/dev/'+n, type=t, ro=ro, size=8*1024**3) for n, t, ro in [('sda', 'disk', False), ('sdb', 'disk', False), ('sdc', 'disk', True), ('loop0', 'disk', False), ('sr0', 'rom', False)]]}
        data['blockdevices'].append(dict(name='nbd0', path='/dev/nbd0', type='disk', ro=False, size=0))
        self.assertEqual([d['name'] for d in core.disks(data, ['/dev/sda'])], ['sdb'])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            for name in ('eth0', 'wlan0', 'lo'):
                d = p/name; d.mkdir(); (d/'address').write_text('aa:bb'); (d/'carrier').write_text('1')
                if name != 'lo': (d/'device').mkdir()
                if name == 'wlan0': (d/'wireless').mkdir()
            driver = p / 'e1000'; driver.mkdir()
            (p / 'eth0/device/driver').symlink_to(driver)
            interfaces = core.nics(tmp)
            self.assertEqual([n['name'] for n in interfaces], ['eth0'])
            self.assertEqual((interfaces[0]['mac'], interfaces[0]['carrier'], interfaces[0]['driver']), ('aa:bb', '1', 'e1000'))


if __name__ == '__main__':
    unittest.main()
