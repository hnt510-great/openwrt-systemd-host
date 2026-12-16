#!/usr/bin/env python3
"""Check source-version advancement across feed updates and migration releases."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

TREE = Path(__file__).resolve().parents[2]
APK = Path(os.environ.get('NATIVE_HOST_ROOT', TREE / 'build_dir/native-host')) / 'staging_dir/host/bin/apk'
if not APK.is_file() and 'NATIVE_HOST_ROOT' not in os.environ:
    APK = TREE / 'staging_dir/host/bin/apk'


class SourceVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='apk-source-versions-')
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)

    def make(self, text):
        (self.work / 'Makefile').write_text(text)
        return subprocess.check_output(['make', '-s'], cwd=self.work, text=True).strip()

    def test_legacy_recipe_releases_clear_allocated_identities(self):
        # Recipe versions before the native reset (3833b76d92^ and packages
        # 048e06fab^). The legacy ledger does not govern current recipes.
        self.check_releases('apk-elf-rebuilds.mk', (
                ('ppp', '2.5.5', '3', '2.5.4-r5'),
                ('ppp-mod-pppoe', '2.5.5', '3', '2.5.4-r4'),
                ('nginx-ssl', '1.30.7', '3', '1.30.5-r3'),
                ('nginx-ssl-util', '1.7', '7', '1.7-r4'),
                ('ffmpeg', '9.1', '1', '9.0.1-r7'),
                ('libffmpeg', '9.1', '1', '9.0.1-r6'),
                ('gst1-mod-gio', '1.28.7', '7', '1.28.7-r3'),
                ('glib2-build-tools', '1', '4', '1-r3'),
                ('intel-gpu-tools', '2.6', '4', '2.6-r3'),
                ('libvirt', '12.9.0', '6', '12.8.0-r7'),
                ('libvirt-daemon', '12.9.0', '6', '12.8.0-r7'),
                ('native-libs-dev', '1', '17', '1-r3'),
                ('wireplumber', '0.5.19', '1', '0.5.18-r3'),
                ('libinput', '1.31.3', '5', '1.31.3-r4'),
                ('libwacom', '2.19.1', '4', '2.19.1-r3'),
                ('qemu-x86_64-softmmu', '11.1.3', '6', '11.1.2-r4'),
                ('usbutils', '020', '4', '020-r3')))

    def test_native_recipe_releases_clear_allocated_identities(self):
        cases = []
        for recipe, packages, previous in (
                ('package/network/services/ppp', ('ppp', 'ppp-mod-pppoe'), '2.5.5-r1'),
                ('package/custom/libvirt', ('libvirt', 'libvirt-dev', 'virsh'), '12.9.0-r2'),
                ('package/custom/libvirt', ('libvirt-daemon',), '12.9.0-r3'),
                ('package/custom/libvirt-python', ('python3-libvirt',), '12.9.0-r1'),
                ('package/custom/corrosion', ('corrosion',), '0.5.2-r1'),
                ('package/custom/poppler', ('poppler', 'poppler-dev'), '26.11.0-r1'),
                ('package/custom/konsole', ('konsole',), '26.08.3-r1'),
                ('package/custom/dolphin', ('dolphin',), '26.08.3-r1'),
                ('feeds/packages/multimedia/ffmpeg', ('ffmpeg', 'libffmpeg', 'libffmpeg-dev'), '9.1-r2')):
            values = dict(line.split(':=', 1) for line in (TREE / recipe / 'Makefile').read_text().splitlines()
                          if line.startswith(('PKG_VERSION:=', 'PKG_RELEASE:=')))
            cases.extend((name, values['PKG_VERSION'], values['PKG_RELEASE'], previous) for name in packages)
        self.check_releases('native-apk-releases.mk', cases)

    def check_releases(self, filename, cases):
        source = (TREE / 'include/package.mk').read_text()
        helpers = source[source.index('elf_rebuild_upstream ='):
                         source.index('find_library_dependency_names =')]
        ledger = TREE / 'configs' / filename
        entries = ledger.read_text().splitlines()
        for name, version, release, previous in cases:
            with self.subTest(name=name):
                fields = f'PKG_VERSION:={version}\nPKG_RELEASE:={release}'
                (self.work / 'Makefile').write_text(
                    f'include {ledger}\n{fields}\n{helpers}\n'
                    'VERSION:=$(PKG_VERSION)-r$(PKG_RELEASE)\n'
                    f'$(call CheckElfRebuildVersion,{name},$(VERSION))\n'
                    f'VERSION:=$(or $(ELF_REBUILD_{name}_$(VERSION)),$(VERSION))\n'
                    'all:\n\t@echo "$(VERSION)"\n')

                def eval_release(*args):
                    return subprocess.run(['make', '-s', *args], cwd=self.work,
                                          capture_output=True, text=True)

                current_res = eval_release()
                self.assertEqual(current_res.returncode, 0, (name, current_res.stderr))
                current = current_res.stdout.strip()
                order = subprocess.check_output([str(APK), 'version', '-t', previous, current],
                                                text=True).strip()
                self.assertEqual(order, '<', (name, previous, current))

                upstream, release = current.rsplit('-r', 1)
                prefix = f'ELF_REBUILD_{name}_'
                mappings = dict(line.removeprefix(prefix).split(':=', 1) for line in entries
                                if line.startswith((prefix + upstream + '-r', prefix + upstream + ':=')))
                # A mapped source may also be an output. Only output-only
                # versions must be rejected as recipe inputs.
                reserved = set(mappings.values()) - mappings.keys()
                for version in sorted(reserved):
                    with self.subTest(reserved=version):
                        collision = eval_release('PKG_RELEASE=' + version.rsplit('-r', 1)[1])
                        self.assertNotEqual(collision.returncode, 0, (name, version))
                        self.assertIn(f'recipe version {version} is reserved', collision.stderr)

                highest = max([int(release)] + [int(v.rsplit('-r', 1)[1]) for v in mappings.values()])
                for candidate in sorted({int(release) + 1, highest + 1}):
                    if f'{upstream}-r{candidate}' in reserved:
                        continue  # Rejection was checked above.
                    with self.subTest(next_release=candidate):
                        next_res = eval_release(f'PKG_RELEASE={candidate}')
                        self.assertEqual(next_res.returncode, 0, next_res.stderr)
                        next_version = next_res.stdout.strip()
                        order = subprocess.check_output(
                            [str(APK), 'version', '-t', current, next_version], text=True).strip()
                        self.assertEqual(order, '<', (name, current, next_version))

    def commit(self, timestamp):
        subprocess.run(['git', 'add', 'code.lua', 'po'], cwd=self.work, check=True,
                       capture_output=True)
        env = dict(os.environ, GIT_AUTHOR_DATE=timestamp, GIT_COMMITTER_DATE=timestamp)
        subprocess.run(['git', '-c', 'user.name=Version Test',
                        '-c', 'user.email=version@example.invalid', 'commit', '-qm', 'update'],
                       cwd=self.work, env=env, check=True, capture_output=True)

    def base_files_version(self, dump=False, locked=None):
        recipe = (TREE / 'package/base-files/Makefile').read_text()
        metadata = recipe[recipe.index('BASE_FILES_BUILD_METADATA:='):
                          recipe.index('\nPKG_FILE_DEPENDS:=')]
        version = next(line.strip() for line in recipe.splitlines()
                       if line.strip().startswith('VERSION:='))
        declarations = (
            f'TOPDIR:={self.work}\n'
            f'PKG_RELEASE:={"0.20" if dump else "1769.20"}\n'
            'REVISION:=r38494+488-e7f788a9c1\n'
            'SOURCE_DATE_EPOCH:=1795218133\n'
            f'DUMP:={"1" if dump else ""}\n'
            + (f'BASE_FILES_VERSION:={locked}\n' if locked else '')
            + metadata + '\n' + version + '\n')
        return self.make(declarations + 'all:\n\t@echo "$(VERSION)"\n')

    def test_base_files_versions_follow_every_checkout_commit(self):
        # Archives without Git metadata retain a deterministic fallback.
        self.assertEqual(self.base_files_version(),
                         '1769.20.1795218133~e7f788a9c1')
        subprocess.run(['git', 'init', '-q'], cwd=self.work, check=True)
        (self.work / 'po').mkdir()
        (self.work / 'code.lua').write_text('initial\n')
        self.commit('2026-11-21T00:00:00Z')
        first = self.base_files_version()
        self.assertRegex(first, r'^1769\.20\.1~[0-9a-f]+$')
        self.assertEqual(first, self.base_files_version())
        (self.work / 'code.lua').write_text('updated\n')
        # A timestamp-only scheme would collide for commits in the same second.
        self.commit('2026-11-21T00:00:00Z')
        second = self.base_files_version()
        self.assertRegex(second, r'^1769\.20\.2~[0-9a-f]+$')
        for version in (first, second):
            subprocess.run([str(APK), 'version', '-c', version],
                           check=True, capture_output=True)
        for old, new in (('1769.20~e7f788a9c1-r1', first), (first, second)):
            self.assertEqual(subprocess.check_output(
                [str(APK), 'version', '-t', old, new], text=True).strip(), '<')

    def test_base_files_dump_and_sdk_versions_remain_locked(self):
        self.assertEqual(self.base_files_version(dump=True), '0.20.0~e7f788a9c1')
        locked = '1769.20~e7f788a9c1-r1'
        self.assertEqual(self.base_files_version(locked=locked), locked)

    def test_base_files_rootfs_lock_uses_effective_apk_version(self):
        recipe = (TREE / 'package/base-files/Makefile').read_text()
        self.assertIn('\n\techo $(VERSION) >$(STAGING_DIR)/base-files.version', recipe)
        self.assertNotIn('echo $(PKG_RELEASE)~', recipe)

    def passwall_versions(self):
        luci = (TREE / 'feeds/luci/luci.mk').read_text()
        recipe = (TREE / 'feeds/passwall_luci/luci-app-passwall/Makefile').read_text()
        # Evaluate the recipe's version declarations with the real LuCI
        # findrev, defaults, and package VERSION expression.
        declarations = '\n'.join(line for line in recipe.splitlines()
                                 if line.startswith(('PKG_VERSION', 'PKG_RELEASE', 'PKG_PO_VERSION')))
        findrev = luci[luci.index('define findrev\n'):luci.index('\nPKG_NAME?=')]
        defaults = luci[luci.index('ifeq ($(origin PKG_PO_VERSION),undefined)'):
                        luci.index('ifeq ($(origin PKG_GITBRANCH),undefined)')]
        expression = next(line.strip() for line in luci.splitlines()
                          if line.strip().startswith('VERSION:=$(if $(PKG_VERSION)'))
        return self.make(declarations + '\n' + findrev + '\n' + defaults + '\n'
                         + expression + '\nall:\n\t@echo "$(VERSION)|$(PKG_PO_VERSION)"\n').split('|')

    def test_passwall_code_and_translation_commits_advance_independently(self):
        subprocess.run(['git', 'init', '-q'], cwd=self.work, check=True)
        (self.work / 'po').mkdir()
        (self.work / 'code.lua').write_text('initial\n')
        (self.work / 'po/zh-cn.po').write_text('initial\n')
        self.commit('2026-10-24T00:00:00Z')
        first = self.passwall_versions()
        self.assertEqual(first, self.passwall_versions())
        for old, new in zip(('26.10.22-r2', '26.10.22'), first):
            self.assertEqual(subprocess.check_output([str(APK), 'version', '-t', old, new],
                                                    text=True).strip(), '<')
        (self.work / 'code.lua').write_text('updated\n')
        self.commit('2026-10-25T00:00:00Z')
        code = self.passwall_versions()
        self.assertNotEqual(code[0], first[0])
        self.assertEqual(code[1], first[1])
        (self.work / 'po/zh-cn.po').write_text('updated\n')
        self.commit('2026-10-26T00:00:00Z')
        translated = self.passwall_versions()
        self.assertEqual(translated[0], code[0])
        self.assertNotEqual(translated[1], code[1])
        self.assertEqual(translated, self.passwall_versions())


if __name__ == '__main__':
    unittest.main()
