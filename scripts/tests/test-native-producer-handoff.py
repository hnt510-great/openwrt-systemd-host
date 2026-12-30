#!/usr/bin/env python3
"""Check signed userspace variant changes in a disposable repository."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from native_test import APK, ROOT, test_keys

sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.apk import verify_signed_apk_repo
from native_build.hashing import sha256_file
from native_build.root.repository import producers, publish


RECIPE = 'package/feeds/example/demo'
ORIGIN = 'feeds/example/libs/demo'
METADATA = f"""Source-Makefile: {RECIPE}/Makefile
Package: libdemo2
Build-Variant: full
ABI-Version: 6
Package: libdemo2-dev
Build-Variant: full
Package: demo-tiny
Build-Variant: tiny
Source-Makefile: package/client/Makefile
Package: client
Source-Native-Dev-Depends: libdemo2-dev
"""


@unittest.skipUnless(APK.is_file(), 'native host apk missing')
class VariantHandoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Path(tmp.name)
        self.repo = self.tree / 'packages'
        self.work = self.tree / 'work'
        self.info = self.work / 'staging_dir/pkginfo'
        self.info.mkdir(parents=True)
        (self.tree / ORIGIN).mkdir(parents=True)
        (self.tree / ORIGIN / 'Makefile').touch()
        (self.tree / RECIPE).parent.mkdir(parents=True)
        (self.tree / RECIPE).symlink_to(self.tree / ORIGIN)
        self.keys = test_keys(self)
        self.options = dict(sign_key=self.keys / 'private-key.pem', pub_key=self.keys / 'public-key.pem',
                            auto_index=True)
        tools = patch.object(publish, 'find_host_apk', return_value=APK)
        tools.start()
        self.addCleanup(tools.stop)
        self.tmp = self.work / 'tmp'
        self.tmp.mkdir()
        self.graph = self.tmp / '.packagedeps'
        self.select()

    def select(self, metadata=METADATA, config='CONFIG_PACKAGE_libdemo2=y\nCONFIG_PACKAGE_client=y\n'):
        config_path = self.tmp / '.effective.config'
        config_path.write_text(config)
        packageinfo = self.tmp / '.packageinfo'
        packageinfo.write_text(metadata)
        self.graph.write_bytes(subprocess.check_output(
            ['perl', ROOT / 'scripts/package-metadata.pl', '--selective', '--config', config_path,
             'mk', packageinfo]))

    def batch(self, variant='full', origin=ORIGIN):
        build = self.work / 'build_dir' / f'demo-{variant}' / 'demo-1'
        specs, payloads = [], {}
        for base, abi in [('libdemo2', '-6'), ('libdemo2-dev', '')]:
            name = base + abi
            version = '1-r2' if variant == 'full' and abi else '1-r1'
            payload = build / 'ipkg-x86_64' / base
            payload.mkdir(parents=True, exist_ok=True)
            (payload / base).write_text(variant)
            payloads[base] = payload
            stage = build / 'apk-x86_64' / base / f'{name}-{version}.apk'
            stage.parent.mkdir(parents=True, exist_ok=True)
            tags = ['--info', 'tags:openwrt:abiversion=' + abi] if abi else []
            subprocess.run([APK, 'mkpkg', '--info', f'name:{name}', '--info', f'version:{version}',
                            '--info', 'arch:x86_64', '--info', 'description:fixture',
                            '--info', 'origin:' + origin, *tags, '--files', payload,
                            '--sign-key', self.options['sign_key'], '--output', stage], check=True,
                           stdout=subprocess.DEVNULL)
            specs.append((base, stage, self.repo / stage.name))
        return dict(apk_specs=specs, abi_pkg_info_dir=self.info, abi_payloads=payloads)

    def put(self, source, batch, **options):
        publish.publish_apks(self.tree, self.repo, self.repo / '.repo-index.flock', source=source,
                             **batch, **self.options, **options)

    def snapshot(self):
        return {p.name: sha256_file(p) for p in self.repo.iterdir() if p.is_file()}

    def test_atomic_handoff_from_bare_and_retired_sources(self):
        for suffix in ('', ':tiny'):
            with self.subTest(previous=suffix):
                self.repo = self.tree / ('repo' + suffix)
                self.put(RECIPE + suffix, self.batch('tiny'))
                old = self.snapshot()
                prior = producers.read_producers_ledger(self.repo)
                incoming = self.batch()
                with patch.object(publish, 'stage_index', side_effect=OSError('index failed')):
                    with self.assertRaisesRegex(OSError, 'index failed'):
                        self.put(RECIPE + ':full', incoming)
                self.assertEqual(self.snapshot(), old)
                with patch.object(publish, 'selected_variant_outputs', wraps=producers.selected_variant_outputs) as scan:
                    self.put(RECIPE + ':full', incoming)
                    self.put(RECIPE + ':full', incoming)
                    scan.assert_called_once()
                ledger = producers.read_producers_ledger(self.repo)
                self.assertEqual(set(ledger), {'libdemo2-6', 'libdemo2-dev'})
                self.assertFalse((self.repo / prior['libdemo2-6']['filename']).exists())
                for name, entry in ledger.items():
                    self.assertEqual(entry['source'], RECIPE + ':full')
                    self.assertEqual(entry['sha256'], self.snapshot()[entry['filename']])
                    self.assertNotEqual(entry['sha256'], prior[name]['sha256'])
                verify_signed_apk_repo(APK, self.repo, self.keys)

    def test_bare_handoff_with_disjoint_active_variants(self):
        self.put(RECIPE, self.batch('tiny'))
        self.select(config='CONFIG_PACKAGE_libdemo2=y\nCONFIG_PACKAGE_client=y\nCONFIG_PACKAGE_demo-tiny=m\n')
        self.assertEqual(producers.selected_variant_outputs(self.work, RECIPE + ':tiny'), {'demo-tiny': ''})
        self.put(RECIPE + ':full', self.batch())
        ledger = producers.read_producers_ledger(self.repo)
        self.assertEqual({name: entry['source'] for name, entry in ledger.items()},
                         {'libdemo2-6': RECIPE + ':full', 'libdemo2-dev': RECIPE + ':full'})

    def test_competition_or_unproven_ownership_preserves_the_batch(self):
        self.put(RECIPE + ':tiny', self.batch('tiny'))
        old = self.snapshot()
        incoming = self.batch()

        def reject(batch=None, source=RECIPE + ':full', **options):
            with self.assertRaisesRegex(RuntimeError, 'producer conflict|source conflict'):
                self.put(source, batch or incoming, **options)
            self.assertEqual(self.snapshot(), old)

        reject(source='package/other:full')
        reject(track='kernel')
        reject(verify_signatures=False)
        reject(self.batch('tiny'))
        reject(self.batch(origin='package/client'))
        incoming = self.batch()
        base, stage, dest = incoming['apk_specs'][0]
        flat = stage.parent.parent / stage.name
        flat.hardlink_to(stage)
        reject(dict(incoming, apk_specs=[(base, flat, dest)]))
        for change in (
            # The tiny variant's literal name clashes with the full variant's ABI-expanded name.
            dict(metadata=METADATA.replace('Package: demo-tiny', 'Package: libdemo2-6'),
                 config='CONFIG_PACKAGE_libdemo2=y\nCONFIG_PACKAGE_client=y\nCONFIG_PACKAGE_libdemo2-6=m\n'),
            dict(config='CONFIG_PACKAGE_libdemo2=y\n'),
            dict(metadata=METADATA.replace('ABI-Version: 6', 'ABI-Version: 7')),
            dict(metadata=METADATA.replace('Package: libdemo2-dev', 'Package: libdemo2-dev\nBuild-Only: 1')),
            dict(metadata=METADATA + 'Package: libdemo2-dev\nBuild-Variant: full\n'),
            dict(metadata=METADATA + 'Package: libdemo2-6\n'),
        ):
            with self.subTest(change=change):
                self.select(**change)
                reject(incoming)
        self.select()
        os.utime(self.graph, (1, 1))
        reject(incoming)
        self.graph.unlink()
        reject(incoming)
        self.select()
        (self.repo / 'libdemo2-dev-1-r1.apk').write_bytes(b'corrupt')
        old = self.snapshot()
        reject()


if __name__ == '__main__':
    unittest.main()
