#!/usr/bin/env python3
"""Compatibility checks for the native-root Make entry point."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from native_build.compat import load_script
from native_build.root import assembly, cli, overlay, workspace
from native_build.root.repository import producers, publish, transaction


COMMANDS = """
assemble-bootstrap verify-bootstrap seed-m2-baseline assemble-wave1 verify-wave1
assemble-m3 verify-m3 refresh-m3 prepare-stage write-dev-hash refresh-repo-index
publish-apks remove-apks sync-repo-metadata overlay-tool-inputs overlay-install
import-m2 migrate-m3-closure assemble-root refresh-root verify-root prepare-workspace
""".split()


class RootCLI(unittest.TestCase):
    def invoke(self, *args):
        with tempfile.TemporaryDirectory() as cwd:
            return subprocess.run([sys.executable, '-B', SCRIPTS / 'native-root.py', *args],
                                  cwd=cwd, capture_output=True, text=True)

    def test_commands_from_outside_checkout(self):
        result = self.invoke('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('{' + ','.join(COMMANDS) + '}', result.stdout)

    def test_usage_and_runtime_errors(self):
        self.assertEqual(self.invoke('write-dev-hash').returncode, 2)
        with tempfile.TemporaryDirectory() as tmp:
            result = self.invoke('verify-root', '--repo', tmp, '--fast')
            self.assertEqual(result.returncode, 1)
            self.assertIn('native-root ERROR:', result.stderr)
            self.assertNotIn('Traceback', result.stderr)

    def test_write_hash_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            idir = folder / 'payload'
            idir.mkdir()
            (idir / 'header.h').write_text('header')
            stamp = folder / 'stamp'
            for i in range(2):
                result = self.invoke('write-dev-hash', '--idir', idir, '--output', stamp)
                self.assertEqual(result.returncode, 0, result.stderr)
                if i == 0:
                    first = stamp.stat().st_mtime_ns
                self.assertEqual(stamp.stat().st_mtime_ns, first)
            self.assertRegex(stamp.read_text().strip(), '^[a-f0-9]{64}$')

    def test_command_dispatch_and_defaults(self):
        parser = cli.build_parser()
        for name in ('assemble-root', 'refresh-root'):
            args = parser.parse_args([name])
            self.assertEqual(args.repo, SCRIPTS.parent)
            self.assertEqual(args.add_pkg, [])
            self.assertFalse(args.force)
            with patch.object(cli, 'assemble_native_root', side_effect=RuntimeError('stop')), \
                    patch.object(cli.checkout_lock, 'acquire_checkout_lock'):
                with self.assertRaisesRegex(RuntimeError, 'stop'):
                    args.handler(args)
        self.assertEqual(parser.parse_args(['remove-apks', '--package-dir', 'repo',
                                            '--lock-file', 'lock']).track, 'userspace')

    def test_gcc_bootstrap_imports(self):
        from native_build.bootstrap import gcc, seed
        from native_build.m2 import toolchain
        self.assertIs(gcc.m2, toolchain)
        self.assertIs(gcc.seed, seed)
        self.assertIn('-B/usr/bin/', gcc.driver_command('gcc'))

    def test_base_modules_do_not_load_bootstrap_or_cli(self):
        subprocess.run([sys.executable, '-B', '-c', """
import sys
from native_build import filesystem, paths
assert 'native_build.bootstrap.seed' not in sys.modules
assert 'native_build.compat' not in sys.modules
assert 'checkout_lock' not in sys.modules
from native_build.bootstrap import seed
assert seed.make_tree_writable is filesystem.make_tree_writable
assert seed.DEFAULT_OUTPUT_REL == paths.DEFAULT_SEED_OUTPUT_REL
assert seed.TOPDIR_NAME == paths.SEED_TOPDIR_NAME
"""], cwd=SCRIPTS, check=True)


class ActivationTests(unittest.TestCase):
    def test_root_manifest_failure_restores_previous_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, manifest = base / 'root', base / 'root.json'
            root.mkdir()
            (root / 'old').touch()
            manifest.write_text('{"generation_id":"old"}')
            real_replace = os.replace

            def fail_promotion(src, dst):
                if dst == manifest and src.name == manifest.name:
                    raise OSError('manifest promotion failed')
                return real_replace(src, dst)

            staging = base / 'staged'
            staging.mkdir()
            (staging / 'new').touch()
            with patch.object(os, 'replace', side_effect=fail_promotion):
                with self.assertRaisesRegex(OSError, 'manifest promotion'):
                    assembly._activate_root(staging, root, manifest, {'generation_id': 'new'})
            self.assertTrue((root / 'old').exists())
            self.assertFalse((root / 'new').exists())
            self.assertEqual(json.loads(manifest.read_text())['generation_id'], 'old')
            self.assertFalse(list(base.glob('.native-root-backup.*')))

    def test_overlay_receipt_failure_restores_previous_upper(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upper, staged = base / 'upper', base / 'staged'
            receipt = base / 'tool-sources.json'
            receipt.write_text('{}')
            upper.mkdir()
            staged.mkdir()
            (upper / 'old').touch()
            (staged / 'new').touch()
            with patch.object(overlay, 'write_text_atomic', side_effect=OSError('write failed')):
                with self.assertRaisesRegex(OSError, 'write failed'):
                    overlay._activate_overlay(staged, upper, receipt, 'v2', {}, {})
            self.assertTrue((upper / 'old').exists())
            self.assertTrue((staged / 'new').exists())
            self.assertEqual(receipt.read_text(), '{}')
            overlay._activate_overlay(staged, upper, receipt, 'v2', {}, {})
            self.assertTrue((upper / 'new').exists())
            self.assertEqual(json.loads(receipt.read_text())['root_generation_id'], 'v2')

    def test_build_root_pins_only_frozen_toolchain(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            key = base / 'public.pem'
            key.write_text('fixture')
            root = base / 'root'
            world = root / 'etc/apk/world'
            versions = {'gcc': '1-r1', 'linux-uapi-headers': '2-r2', 'make': '3-r3'}

            def install(cmd, **kwargs):
                pins = [f'{name}={version}' for name, version in versions.items()]
                self.assertEqual(cmd[-len(pins):], pins)
                world.write_text('\n'.join(pins) + '\n')
                return subprocess.CompletedProcess(cmd, 0)

            with patch.object(subprocess, 'run', side_effect=install), \
                    patch.object(assembly, 'apply_bootstrap_base_files', return_value=[]):
                assembly._install_packages(root, 'apk', key, base / 'packages.adb', versions, {'gcc'})
            self.assertEqual(world.read_text(), 'gcc=1-r1\nlinux-uapi-headers\nmake\n')


class RepositoryTests(unittest.TestCase):
    def test_implicit_libraries_match_current_m2_producers(self):
        index = {
            'tool.apk': dict(name='tool', provides=['tool-any', 'so:libcxx.so.1=0']),
            'user.apk': dict(name='user', provides=['so:libuser.so.1=0']),
            'old.apk': dict(name='tool', provides=['so:libcxx.so.0=0']),
            'untracked.apk': dict(name='extra', provides=['so:libextra.so.1=0']),
        }
        owners = {'tool': dict(track='m2', filename='tool.apk'),
                  'user': dict(track='userspace', filename='user.apk')}
        self.assertEqual(workspace.toolchain_sonames(index, owners), 'so:libcxx.so.1=0\n')
        self.assertEqual(workspace.toolchain_sonames(index, {}), '')

    def test_last_removal_rolls_back_then_drops_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            package = repo / 'demo-1-r1.apk'
            package.write_bytes(b'original')
            index = repo / 'packages.adb'
            index.write_bytes(b'index')
            manifest = repo / '.repo-index.manifest'
            manifest.write_bytes(b'old')
            producers.write_producers_ledger(repo, {
                'demo': dict(track='userspace', source='recipe', filename=package.name),
            })
            pub = repo / 'public.pem'
            pub.write_text('fixture')
            paths = [package, index, manifest, repo / producers.PRODUCERS_LEDGER_NAME]
            before = [f.read_bytes() for f in paths]

            def remove():
                return publish.remove_apks(repo, repo, repo / 'lock', ['demo'], source='recipe',
                                           sign_key=repo / 'sign', pub_key=pub)

            with patch.object(publish, 'find_host_apk', return_value=Path('apk')):
                with patch.object(transaction, 'write_text_atomic', side_effect=OSError('interrupted')):
                    with self.assertRaisesRegex(OSError, 'interrupted'):
                        remove()
                self.assertEqual([f.read_bytes() for f in paths], before)
                self.assertTrue(remove())
                self.assertFalse(remove())
            self.assertFalse(index.exists())
            self.assertFalse(package.exists())
            self.assertTrue(manifest.read_text().startswith('@sign'))
            self.assertEqual(producers.read_producers_ledger(repo), {})

    def test_producer_conflicts(self):
        ledger = {'demo': dict(track='userspace', source='package/demo')}
        for track, source in [('m2', 'package/demo'), ('userspace', 'package/another')]:
            with self.assertRaisesRegex(RuntimeError, 'conflict'):
                producers.validate_producer_ownership(ledger, 'demo', track, source)


class ReceiptTests(unittest.TestCase):
    def test_make_hashes_all_root_modules_in_order(self):
        cache = load_script('native-compile-cache')
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            recipe = work / 'recipe'
            recipe.mkdir()
            scripts = work / 'scripts'
            package = scripts / 'native_build'
            shutil.copytree(SCRIPTS / 'native_build', package, ignore=shutil.ignore_patterns('__pycache__'))
            output = work / 'inputs'
            subprocess.run([
                'make', '-rs', '-f', SCRIPTS.parent / 'include/native-package.mk',
                'NATIVE_BUILD=1', '__native_package_pre=1', 'NATIVE_APK_REUSE_INPUTS=1',
                f'SCRIPT_DIR={scripts}', f'NATIVE_INPUT_OUTPUT={output}', 'native-build-inputs',
            ], cwd=recipe, check=True)
            data = output.read_bytes()
            fields = dict(line.split('=', 1) for line in data.decode().splitlines()
                          if line.startswith('REUSE_'))
            files = list(map(Path, fields['REUSE_MAKEFILES'].split()))
            self.assertIn(scripts / 'native_flags.py', files)
            self.assertNotIn(scripts / 'native-run.py', files)
            inputs = [p for p in package.glob('*.py') if p.name not in ('inputs.py', 'vm_plan.py')]
            inputs.extend((package / 'root').rglob('*.py'))
            inputs.extend((package / 'runner').glob('*.py'))
            self.assertEqual([p for p in files if package in p.parents], sorted(inputs, key=str))
            for path in files:
                if path.parent == scripts:
                    path.touch()
            fields.update(REUSE_ROOT_MANIFEST=str(output), REUSE_HOST_MANIFEST=str(output))
            before = cache.source_digest(recipe, data, fields)
            for name in ('release/retention.py', 'bootstrap/pipeline.py', 'inputs.py', 'vm_plan.py', 'm2/decision.py',
                         'kernel/inputs.py', 'image/media.py', 'image/disk.py', 'release/kernel.py'):
                (package / name).write_text('# unrelated change')
            self.assertEqual(cache.source_digest(recipe, data, fields), before)
            runner = package / 'runner/sandbox.py'
            original = runner.read_bytes()
            runner.write_text('# changed')
            self.assertNotEqual(cache.source_digest(recipe, data, fields), before)
            runner.write_bytes(original)
            (package / 'root/repository/index.py').write_text('# changed')
            self.assertNotEqual(cache.source_digest(recipe, data, fields), before)


if __name__ == '__main__':
    unittest.main()
