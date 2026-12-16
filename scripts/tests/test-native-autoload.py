#!/usr/bin/env python3
"""Exercise legacy autoload classification and boot-time consumers without root."""
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUDIO = ROOT / 'package/custom/openwrt-desktop-audio'
audit = runpy.run_path(str(ROOT / 'scripts/audit-native-autoload.py'))['audit']


class AutoloadTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, filename, text):
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_compat_hooks_follow_running_kernel_and_transaction(self):
        compat = ROOT / 'package/system/ubox/files/compat'
        self.write('loader', '#!/bin/sh\necho "load $*"\n')
        (self.root / 'loader').chmod(0o755)
        self.write('lib/apk/packages/kmod-nic.list', '/etc/modules.d/nic\n')
        self.write('run/openwrt-kernel-apk.txn', '- - kmod-nic 1 0\n- - kmod-nic 1 0\n')

        def run(script, release='7.3.8-92-openwrt', phase='post-commit'):
            code = (compat / script).read_text().replace('/sbin/kmodloader', './loader')
            code = code.replace('/run/', './run/').replace('/lib/apk/', './lib/apk/')
            if script == 'kmodloader.init':
                code += '\nboot\n'
            prefix = 'uname() { echo "$release"; }\nboot_hook_add() { "$2"; }\n'
            return subprocess.check_output(['sh', '-c', prefix + code, script, phase],
                                           cwd=self.root, text=True, env={'release': release})

        for script in ('01-kmodloader', 'kmodloader.init', 'modules.hook'):
            self.assertEqual(run(script, '7.3.9-106-amd64'), '')
        self.assertEqual(run('01-kmodloader'), 'load /etc/modules-boot.d/\n')
        self.assertEqual(run('kmodloader.init'), 'load \n')
        self.assertEqual(run('modules.hook'), 'load \n')
        self.assertEqual(run('modules.hook', phase='pre-commit'), '')
        self.write('run/openwrt-kernel-apk.txn', 'kmod-nic 1 - - 0\n- - other 1 0\n')
        self.assertEqual(run('modules.hook'), '')

    def test_inventory(self):
        self.write('old/modules.d/01-base', 'base\nlive\nabsent\nmanual\nhelper\n')
        self.write('old/modules-boot.d/net', 'net-card mode=1 # option\nother\n')
        self.write('new/modules.builtin', 'kernel/base.ko\n')
        self.write('new/modules.dep', 'net-card.ko.zst: mid.ko\nmid.ko: helper.ko\n'
                   'helper.ko:\nmanual.ko:\nother.ko:\n')
        self.write('new/modules.alias', 'alias pci:123* net_card\nalias usb:* other\n')
        self.write('sys/bus/pci/devices/a/modalias', 'pci:123abc\n')
        self.write('sys/module/live/initstate', 'live')
        result = audit(self.root / 'old', self.root / 'new', self.root / 'sys')['modules']
        self.assertTrue(result['net_card']['parameters'])
        self.assertEqual({k: v['status'] for k, v in result.items()}, {
            'base': 'builtin', 'live': 'loaded', 'absent': 'missing', 'manual': 'review',
            'helper': 'dependency', 'net_card': 'device-match-unloaded', 'other': 'alias',
        })

    def test_amd64_module_policy(self):
        prepare = (ROOT / 'package/system/systemd-openwrt/files/openwrt-systemd-prepare').read_text()
        # Run just the post-depmod rules against a disposable filesystem.
        rules = prepare[prepare.index('case "$(uname -r)" in'):]
        for path in ('/run/', '/usr/', '/etc/'):
            rules = rules.replace(path, '.' + path)
        rules = 'uname() { echo "$release"; }\n' + rules
        self.write('usr/lib/kernel/80-drivers.rules', '# drivers\n')
        self.write('etc/openwrt-kernel/network-defaults/tcp-bbr', '')
        (self.root / 'run').mkdir()
        modules = self.root / 'run/modules-load.d/10-native.conf'
        options = self.root / 'run/modprobe.d/10-native-ifb.conf'

        def prepare_for(release):
            subprocess.run(['sh'], cwd=self.root, input=f'release={release}\n' + rules,
                           text=True, check=True)

        prepare_for('7.3.8-99-openwrt')
        self.assertFalse(modules.exists())
        self.assertFalse(options.exists())
        for _ in range(2):
            prepare_for('7.3.8-105-amd64')
            self.assertEqual(modules.read_text().splitlines(),
                             ['button-hotplug', 'nf_conntrack', 'i2c_dev', 'tcp_bbr'])
            self.assertEqual(options.read_text().strip(), 'options ifb numifbs=0')

    def test_lm_sensors_optional_config(self):
        init = ROOT / 'feeds/packages/utils/lm-sensors/files/lm-sensors.init'
        script = init.read_text().replace('/etc/', './etc/')
        script += """
mock_sensors() { echo "$@"; return 7; }
PROG=mock_sensors
start
"""
        for config in (None, 'sensors.conf', 'sensors3.conf'):
            with self.subTest(config=config):
                if config:
                    self.write('etc/' + config, '')
                run = subprocess.run(['sh'], cwd=self.root, input=script, text=True,
                                     stdout=subprocess.PIPE)
                self.assertEqual(run.returncode, 7 if config else 0)
                self.assertEqual(run.stdout, '-s\n' if config else '')
                if config:
                    (self.root / 'etc' / config).unlink()

    def test_zram(self):
        script = (ROOT / 'package/system/zram-swap/files/zram.init').read_text()
        script = script.replace('/dev/zram', './zram').replace('/proc/swaps', './swaps')
        script = script.replace('/sys/', './sys/')
        (self.root / 'sys/block/zram0').mkdir(parents=True)
        script = 'extra_command() { :; }\n' + script + """
logger() { :; }
mount() { :; }
uci() { :; }
zram_reset() { :; }
zram_comp_algo() { :; }
zram_getsize() { echo 1; }
modprobe() { echo "load $1"; [ "$mode" = load ] && touch zram0; }
busybox() { echo "$1"; }
start
"""
        for mode, status, calls in [
            ('active', 1, []), ('failure', 1, ['load zram']),
            ('load', 0, ['load zram', 'mkswap', 'swapon']), ('existing', 0, ['mkswap', 'swapon']),
        ]:
            with self.subTest(mode=mode):
                self.write('swaps', 'zram0' if mode == 'active' else '')
                (self.root / 'zram0').unlink(missing_ok=True)
                if mode == 'existing':
                    self.write('zram0', '')
                run = subprocess.run(['sh'], cwd=self.root, input=f'mode={mode}\n' + script,
                                     text=True, stdout=subprocess.PIPE)
                self.assertEqual(run.returncode, status)
                self.assertEqual(run.stdout.splitlines(), calls)

    def test_audio_marker(self):
        unit = (AUDIO / 'files/openwrt-desktop-audio-acl.service').read_text()
        self.assertIn('StartLimitIntervalSec=10s', unit)
        self.assertIn('StartLimitBurst=60', unit)
        self.assertIn('reset-failed openwrt-desktop-audio-acl.service openwrt-desktop-audio-acl.path',
                      (AUDIO / 'Makefile').read_text())
        script = (AUDIO / 'files/desktop-audio-reconcile').read_text()
        script = script.replace('/run/openwrt-desktop-audio', './audio')
        script = script.replace('/usr/libexec/desktop-audio-permissions', 'scan')
        self.write('audio/pending', 'first')
        hooks = """
id() { echo 0; }
chown() { :; }
sleep() {
    [ "$1" = 0.2 ] && [ -f audio/pending ] || exit 2
    echo burst > audio/pending
}
scan() {
    [ ! -e audio/pending ] || exit 3
    echo followup > audio/pending
}
"""
        subprocess.run(['sh'], cwd=self.root, input=hooks + script, text=True, check=True)
        self.assertEqual((self.root / 'audio/pending').read_text(), 'followup\n')


if __name__ == '__main__':
    unittest.main()
