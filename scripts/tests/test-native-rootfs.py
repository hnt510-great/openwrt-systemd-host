#!/usr/bin/env python3
"""Check adapter coverage against an explicitly extracted image."""
import os
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'package/system/systemd-openwrt-services'


class InstalledAdapters(unittest.TestCase):
    def test_installed_image_has_adapter_coverage(self):
        root = Path(os.environ['INSTALLER_TEST_ROOT'])
        identity = root / 'usr/lib/os-release'
        if (not identity.is_file()
                or 'VARIANT_ID="native-systemd"' not in identity.read_text()
                or (root / 'etc/init.d/umount').exists()):
            self.fail('Expected a native systemd rootfs')
        kinds = dict(line.split() for line in (SOURCE / 'files/service-kinds').read_text().splitlines()
                     if line.strip() and not line.startswith('#'))
        missing = [p.name for p in (root / 'etc/init.d').iterdir()
                   if p.is_file() and p.name not in (
                       'dbus', 'sshd', 'samba4', 'wsdd2', 'avahi-daemon',
                       'cron', 'nlbwmon', 'ddns-go', 'umount', 'apk-resume', 'podman')
                   and 'USE_PROCD=' not in p.read_text()
                   and p.name not in kinds]
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main()
