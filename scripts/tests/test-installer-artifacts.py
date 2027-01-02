#!/usr/bin/env python3
"""Exercise the built desktop ISO and its native Kconfig selection."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from installer_fixture import ROOT, core
from installer_media import check_components
import apply
from native_profiles import profiles_with
from native_test import APK, IMAGES, WORK, test_keys, unsquashfs_tool

CATALOG_CFG = json.loads((ROOT / 'configs/installer-components.json').read_text())


class InstallerArtifacts(unittest.TestCase):
    def test_real_apk_iso_preflight_size_and_trusted_keys(self):
        apk = APK
        unsquash = Path(unsquashfs_tool())
        iso = IMAGES / 'openwrt-x86-64-generic-installer.iso'
        if not (apk.is_file() and unsquash.is_file() and iso.is_file() and shutil.which('xorriso') and shutil.which('openssl')):
            self.skipTest('Built installer ISO or host apk/unsquashfs4/xorriso/openssl not available')
        with tempfile.TemporaryDirectory(prefix='test-real-apk-iso-') as tmp:
            t = Path(tmp)
            checks, manifest, catalog = check_components(iso, t)
            if manifest['kernel_release'].endswith('-amd64'):
                image = json.loads((IMAGES / 'openwrt-x86-64-generic-squashfs-combined-efi.manifest.json').read_text())
                requested = {s.split('=', 1)[0] for s in image['requested_packages']}
                firmware = {p['name'] for p in image['installed_packages']
                            if p['name'] in requested
                            and p['source'].startswith(('kernel:firmware/', 'package/firmware/'))}
                self.assertEqual(sorted(firmware), catalog['base_firmware'])
                for component in catalog['components']:
                    if component['id'] == 'full-profile':
                        self.assertFalse(firmware.intersection(component['packages']))
            subprocess.run(
                [unsquash, '-o', str(checks['payload_offset']), '-d', t / 'rom', iso,
                 'usr/lib/apk/db/installed', 'etc/apk'],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

            # Real APK preflight for all components must use exact installed-size (not compressed*3).
            plan = apply.preflight_components(None, catalog, t / 'install', base_root=t / 'rom', apk_bin=apk)
            compressed_total = sum(int(v['size']) for v in catalog['repo_files'].values())
            self.assertGreater(plan['install_count'], 0)
            self.assertLess(plan['installed_bytes'], compressed_total * 3)
            # 4.5 GiB disk (3070 MiB overlay) must pass with actual unpacked delta.
            parts = core.guided(manifest['squashfs_size'])
            disk_plan = core.layout(
                parts, int(4.5 * 1024 * core.MIB), manifest['squashfs_size'],
                min_overlay=plan['min_overlay_mib'],
            )
            self.assertEqual(disk_plan['partitions'][2]['size_mib'], 3070)

            # Self-signed tampered offline repo (re-signed with rogue key placed in /install/components/keys)
            # MUST be rejected because verification trusts /rom/etc/apk/keys, not /install/components/keys.
            keys = test_keys(self)
            rogue_sec = keys / 'private-key.pem'
            rogue_pub = keys / 'public-key.pem'
            comp_keys = t / 'install/components/keys'
            for p in comp_keys.glob('*.pem'):
                p.unlink()
            shutil.copyfile(rogue_pub, comp_keys / 'public-key.pem')
            repo_dir = t / 'install/components/repo'
            apks = sorted(p.name for p in repo_dir.glob('*.apk'))
            subprocess.run(
                [str(apk), 'mkndx', '--root', str(comp_keys), '--keys-dir', str(comp_keys),
                 '--allow-untrusted', '--sign', str(rogue_sec), '--output', str(repo_dir / 'packages.adb'), *apks],
                cwd=repo_dir, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            with self.assertRaises(RuntimeError):
                apply.preflight_components(['rdp', 'gnome'], catalog, t / 'install', base_root=t / 'rom', apk_bin=apk)
            with self.assertRaises(RuntimeError):
                apply.install_components(t / 'target', plan, t / 'install', base_root=t / 'rom', apk_bin=apk)

    def test_native_iso_profiles_select_installer_and_all_components(self):
        conf = ROOT / 'scripts/config/conf'
        metadata = Path(os.environ.get('OPENWRT_KCONFIG_TMP_DIR', WORK / 'tmp'))
        if not conf.is_file() or not (metadata / '.config-package.in').is_file():
            self.skipTest('native Kconfig metadata and conf binary have not been generated')
        profiles = profiles_with('CONFIG_INSTALLER_ISO_IMAGES=y')
        self.assertTrue(profiles)
        for base in profiles:
            with self.subTest(config=base.name):
                self.check_installer_config(conf, metadata, base)

    def check_installer_config(self, conf, metadata, base):
        with tempfile.TemporaryDirectory(prefix='test-kconfig-iso-') as td:
            config = Path(td) / base.name
            env = dict(os.environ, KCONFIG_CONFIG=str(config), TOPDIR=str(ROOT),
                       OPENWRT_KCONFIG_TMP_DIR=str(metadata))
            result = subprocess.run(
                [str(conf), '--fatalrecursive', f'--defconfig={base}', 'Config.in'],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            resolved = set(config.read_text().splitlines())
            for sym in (
                'CONFIG_INSTALLER_ISO_IMAGES=y',
                'CONFIG_SIGNED_PACKAGES=y',
                'CONFIG_PACKAGE_openwrt-installer=y',
                'CONFIG_BUILD_qt6base-gui_OPENGL_OPENGLES2=y',
                'CONFIG_BUILD_qt6base_SQL=y',
                'CONFIG_PACKAGE_kwin=y',
                'CONFIG_PACKAGE_krdp=y',
            ):
                self.assertIn(sym, resolved)
            missing = []
            for comp in CATALOG_CFG['components']:
                pkgs = list(comp.get('packages', []))
                for cond in comp.get('conditional_packages', []):
                    pkgs.extend(cond.get('packages', []))
                for pkg in pkgs:
                    if not {f'CONFIG_PACKAGE_{pkg}=y', f'CONFIG_PACKAGE_{pkg}=m'} & resolved:
                        missing.append((comp['id'], pkg))
            self.assertEqual(missing, [], f'Missing installer component packages after Kconfig: {missing}')


if __name__ == '__main__':
    unittest.main()
