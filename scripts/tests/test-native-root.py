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

from native_test import APK, test_keys

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from native_build.compat import load_script
from native_build.hashing import compute_tree_sha256, sha256_file
from native_build.root import assembly, cli, overlay, toolchain_packages as extra, verification, workspace
from native_build.root.repository import producers, publish, transaction


COMMANDS = """
assemble-bootstrap verify-bootstrap seed-m2-baseline assemble-wave1 verify-wave1
assemble-m3 verify-m3 refresh-m3 prepare-stage write-dev-hash refresh-repo-index
publish-apks remove-apks sync-repo-metadata overlay-tool-inputs overlay-install
import-m2 migrate-m3-closure assemble-root refresh-root verify-root prepare-toolchain-packages prepare-workspace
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
    def test_shared_root_layout_preserves_shell_and_key_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'usr/bin').mkdir(parents=True)
            (root / 'usr/bin/bash').touch()
            assembly.apply_bootstrap_base_files(root)
            for name in ('bin', 'sbin', 'lib'):
                (root / name).symlink_to('usr/' + name)
            (root / 'lib64').symlink_to('usr/lib')
            (root / 'usr/lib64').symlink_to('lib')
            (root / 'etc/nsswitch.conf').touch()
            key = root / 'etc/apk/keys/public-key.pem'
            key.parent.mkdir(parents=True)
            key.write_text('fixture')
            for name in ('arch', 'world'):
                (root / 'etc/apk' / name).touch()
            manifest = {'public_key_sha256': sha256_file(key)}
            labels = dict(root_name='bootstrap root', manifest_name='bootstrap')
            self.assertEqual(verification.verify_root_layout(root, manifest, **labels), [])
            (root / 'bin').unlink()
            key.write_text('changed')
            errors = verification.verify_root_layout(root, manifest, **labels)
            self.assertEqual(errors, ['Expected symlink bin -> usr/bin',
                                      'public-key.pem SHA-256 mismatch against bootstrap manifest'])
            errors = verification.verify_root_layout(root, manifest, shell='bin/sh', **labels)
            self.assertIn('/bin/sh does not resolve to /usr/bin/bash', errors)

    def test_signed_uapi_refresh_keeps_the_installed_tools(self):
        keys = test_keys(self)
        key = keys / 'private-key.pem'
        uapi = assembly.UAPI_PACKAGE
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(assembly, 'native_host_root', return_value=Path(tmp)), \
                patch.object(assembly, 'find_host_apk', return_value=APK), \
                patch.object(assembly, 'builder_m2_packages', return_value=['runtime', uapi]), \
                patch.object(assembly, 'CORE_ROOT_PACKAGES', ('generator',)), \
                patch.object(verification, 'CORE_ROOT_PACKAGES', ('generator',)):
            base = Path(tmp)
            (base / 'keys').symlink_to(keys)
            root, record = base / 'root', base / 'root.json'
            repo, m2 = base / 'repo', base / 'm2'
            repo.mkdir()
            (m2 / 'm2-toolchain-root').mkdir(parents=True)

            def package(name, path, text, *fields):
                payload = base / name / path
                payload.parent.mkdir(parents=True, exist_ok=True)
                payload.write_text(text)
                output = repo / f'{name}-1-r1.apk'
                subprocess.run(['unshare', '--user', '--map-root-user', '--', APK, 'mkpkg',
                                '--files', base / name, '--output', output,
                                '--info', f'name:{name}', '--info', 'version:1-r1',
                                '--info', 'arch:x86_64', *fields, '--sign-key', key], check=True, capture_output=True)
                return output

            def index():
                subprocess.run([APK, 'mkndx', '--keys-dir', keys, '--sign', key,
                                '--output', repo / 'packages.adb', *sorted(repo.glob('*.apk'))],
                               check=True, capture_output=True)
                producers.write_producers_ledger(repo, {
                    uapi: dict(track='userspace', version='1-r1', filename=headers.name, sha256=sha256_file(headers)),
                })

            def assemble(**options):
                return assembly.assemble_native_root(base, m2, repo, root, record, **options)

            headers = package(uapi, 'usr/include/linux/probe.h', 'old')
            for directory in ('usr/lib/apk', 'usr/sbin'):
                (base / 'runtime' / directory).mkdir(parents=True)
            runtime = package('runtime', 'etc/nsswitch.conf', 'fixture')
            package('generator', 'usr/bin/bash', 'installed')
            index()
            shutil.copytree(repo, m2 / 'repo')
            (m2 / 'm2-manifest.json').write_text(json.dumps(dict(
                public_key_sha256=sha256_file(keys / 'public-key.pem'),
                apks={runtime.name: sha256_file(runtime)})))
            old = assemble()
            world = (root / 'etc/apk/world').read_bytes()
            package('generator', 'usr/bin/bash', 'replacement')
            package('extra', 'usr/bin/extra', 'unexpected')
            package(uapi, 'usr/include/linux/probe.h', 'new', '--info', 'depends:extra')
            index()
            with self.assertRaisesRegex(RuntimeError, 'unexpected APK identities'):
                assemble(uapi_only=True)
            package(uapi, 'usr/include/linux/probe.h', 'new')
            index()
            # Both replacements have the same version as the installed package.
            # Even after apk add, a failed audit must leave the old tree intact.
            with patch.object(assembly, 'audit_apk_root', return_value=(['failed audit'], {})):
                with self.assertRaisesRegex(RuntimeError, 'failed audit'):
                    assemble(uapi_only=True)
            self.assertEqual(json.loads(record.read_text()), old)
            self.assertEqual((root / 'usr/include/linux/probe.h').read_text(), 'old')
            new = assemble(uapi_only=True)
            self.assertNotEqual(new['generation_id'], old['generation_id'])
            self.assertEqual(new['tool_generation_id'], old['generation_id'])
            self.assertEqual(new['repo_index_sha256'], old['repo_index_sha256'])
            self.assertEqual(new['uapi']['repo_index_sha256'], sha256_file(repo / 'packages.adb'))
            self.assertEqual(new['installed_apks']['generator'], old['installed_apks']['generator'])
            self.assertEqual(new['uapi']['sha256'], sha256_file(headers))
            self.assertEqual((root / 'usr/include/linux/probe.h').read_text(), 'new')
            self.assertEqual((root / 'usr/bin/bash').read_text(), 'installed')
            self.assertEqual((root / 'etc/apk/world').read_bytes(), world)
            self.assertEqual(assemble(uapi_only=True), new)
            refreshed = assemble(force=True)
            self.assertNotIn('tool_generation_id', refreshed)
            self.assertEqual((root / 'usr/bin/bash').read_text(), 'replacement')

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

    def test_overlay_rejects_a_different_provider_of_the_requested_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            upper = Path(tmp)
            db = upper / 'usr/lib/apk/db/installed'
            db.parent.mkdir(parents=True)
            db.write_text('P:other\nV:1\np:client\n\n')
            with self.assertRaisesRegex(RuntimeError, 'selected build providers.*client-gssapi'):
                overlay.verify_overlay_packages(upper, upper, {}, {}, {}, {}, {}, {},
                                                requested={'client-gssapi'})

    def test_overlay_uses_only_declared_tool_commands_and_honors_root_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, upper = (Path(tmp) / name for name in ('root', 'upper'))
            meta = Path('usr/lib/apk/packages')
            for layer in (root, upper):
                (layer / meta).mkdir(parents=True)
            (root / meta / 'base.alternatives').write_text('700:/usr/bin/fmt:/usr/bin/base-fmt')
            (upper / meta / 'compiler1.27.alternatives').write_text(
                '500:/usr/bin/go:/usr/lib/go-1.27/bin/go 500:/usr/bin/fmt:/usr/lib/go-1.27/bin/fmt')
            (upper / meta / 'other.alternatives').write_text('900:/usr/bin/go:/usr/bin/other')
            binary = upper / 'usr/lib/go-1.27/bin/go'
            binary.parent.mkdir(parents=True)
            binary.touch(mode=0o755)
            db = upper / 'usr/lib/apk/db/installed'
            db.parent.mkdir()
            db.write_text('P:compiler1.27\nF:usr/lib/apk/packages\nR:compiler1.27.alternatives\n'
                          'F:usr/lib/go-1.27/bin\nR:go\n')
            overlay._install_tool_alternatives(root, upper, {'compiler1.27'})
            self.assertEqual(os.readlink(upper / 'usr/bin/go'), '/usr/lib/go-1.27/bin/go')
            self.assertFalse(os.path.lexists(upper / 'usr/bin/fmt'))
            self.assertFalse(os.path.lexists(root / 'usr/bin/go'))

    def test_overlay_rejects_unsafe_or_missing_tool_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, upper = (Path(tmp) / name for name in ('root', 'upper'))
            meta = upper / 'usr/lib/apk/packages/tool.alternatives'
            meta.parent.mkdir(parents=True)
            db = upper / 'usr/lib/apk/db/installed'
            db.parent.mkdir()
            db.write_text('P:tool\nF:usr/lib/apk/packages\nR:tool.alternatives\nF:usr/bin\nR:missing\n'
                          '\nP:unrelated\nF:usr/bin\nR:other\n')
            for target in ('/usr/bin/missing', '/usr/../../bin/sh', '/tmp/go'):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    meta.write_text(f'1:/usr/bin/tool:{target}')
                    overlay._install_tool_alternatives(root, upper, {'tool'})
            self.assertFalse(os.path.lexists(upper / 'usr/bin/tool'))
            (upper / 'usr/bin').mkdir()
            (upper / 'usr/bin/other').touch(mode=0o755)
            meta.write_text('1:/usr/bin/tool:/usr/bin/other')
            with self.assertRaisesRegex(ValueError, 'not owned by tool'):
                overlay._install_tool_alternatives(root, upper, {'tool'})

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

    def test_late_recipe_cannot_replace_m2_driver(self):
        ledger = {'gcc': dict(track='m2', source='m2')}
        for name in ('gcc-stage3-i686', 'libc32', 'gcc-multilib', 'zlib-dev', 'ldd', 'glibc-getent', 'gcc-full'):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, 'outside the frozen root'):
                producers.validate_producer_ownership(ledger, name, 'm2', 'm2')
        producers.validate_producer_ownership(ledger, 'gcc-full', 'userspace', 'package/gcc-full')
        with self.assertRaisesRegex(RuntimeError, 'Cross-track producer conflict'):
            producers.validate_producer_ownership(ledger, 'gcc', 'userspace', 'package/gcc-full')

    def test_producer_conflicts(self):
        ledger = {'demo': dict(track='userspace', source='package/demo')}
        for track, source in [('m2', 'package/demo'), ('userspace', 'package/another')]:
            with self.assertRaisesRegex(RuntimeError, 'conflict'):
                producers.validate_producer_ownership(ledger, 'demo', track, source)


class ToolchainPackageTests(unittest.TestCase):
    def test_repack_rules_track_provider_and_output_release_mappings(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(extra.hashing, 'sha256_file', return_value='fixed'):
            repo = Path(tmp)
            ledger = repo / 'configs/native-apk-releases.mk'
            ledger.parent.mkdir()
            ledger.touch()
            baseline = {source: extra._rules(repo, source) for source in extra.OUTPUTS}
            for source, names in ((extra.GCC, ('gcc', 'libgomp', 'libgomp1', 'gcc-go')),
                                  (extra.GLIBC, ('libc', 'libc32', 'libc32-dev')),
                                  (extra.ZLIB, ('zlib',)), (extra.ZSTD, ('libzstd',))):
                for name in names:
                    for rule, value in (('ELF_REBUILD', '1-r2'), ('ELF_DEP', f'{name}=1-r2')):
                        with self.subTest(rule=rule, name=name):
                            ledger.write_text(f'{rule}_{name}_1-r1:={value}\n')
                            self.assertNotEqual(extra._rules(repo, source), baseline[source])
            ledger.write_text('ELF_DEP_libcap_1-r1:=libcap=1-r2\nELF_REBUILD_gcc-full_1-r1:=1-r2\n')
            self.assertEqual({source: extra._rules(repo, source) for source in extra.OUTPUTS}, baseline)

    def test_bootstrap_repo_requires_the_exact_frozen_core_and_support(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'repo'
            source.mkdir()
            frozen = {}
            version = extra.gcc16.VERSION
            for name in (*extra.m2.M2_ROOT_APKS, *extra.SUPPORT):
                apk = source / f'{name}-{version}-r1.apk'
                apk.write_text(name)
                if name in extra.m2.M2_ROOT_APKS:
                    frozen[apk.name] = sha256_file(apk)
            manifest = dict(schema_version=extra.m2.M2_SCHEMA, apks=frozen,
                            installed_packages=sorted(extra.m2.M2_ROOT_APKS), repo_only_packages=[])
            (root / extra.m2.M2_MANIFEST_NAME).write_text(json.dumps(manifest))
            with patch.object(extra, 'find_host_apk', return_value=APK), \
                    patch.object(extra, 'verify_signed_apk_repo') as verify:
                extra.verify_bootstrap_repo(root, root, source)
                verify.assert_called_once_with(APK, source, root / extra.m2.M2_ROOT_NAME / 'etc/apk/keys')
                unexpected = source / 'gcc-go-1-r1.apk'
                unexpected.touch()
                with self.assertRaisesRegex(RuntimeError, 'Unexpected APKs'):
                    extra.verify_bootstrap_repo(root, root, source)
                unexpected.unlink()
                (source / f'gcc-{version}-r1.apk').write_text('different')
                with self.assertRaisesRegex(RuntimeError, 'does not match the frozen M2'):
                    extra.verify_bootstrap_repo(root, root, source)
                verify.assert_called_once()

    def test_requests_never_include_the_core_or_implicit_siblings(self):
        outputs = [name for group in extra.OUTPUTS.values() for name in group]
        self.assertEqual(len(outputs), len(set(outputs)))
        self.assertFalse(set(outputs).intersection(extra.m2.M2_ROOT_APKS))
        late = set(extra.recipes.GCC_LATE_PLUGINS)
        self.assertFalse(late.intersection(outputs))
        self.assertEqual(set(extra.OUTPUTS[extra.GCC]) | late, set(extra.m2.GCC_OPTIONAL_APKS))
        self.assertEqual(set(outputs).intersection(extra.SUPPORT),
                         {'ldd', 'glibc-locale-utf8', 'zlib-dev', 'libzstd-dev'})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            graph = root / 'graph'
            graph.write_text('NATIVE_TOOLCHAIN_PACKAGES := gcc-go libc-static ldd libzstd-dev\n')
            self.assertEqual(extra.selected(graph), {'gcc-go', 'libc-static'})
            graph.write_text('NATIVE_M2_SATISFIED_BUILDDIRS := feeds/packages/gcc\n')
            self.assertFalse(extra.ensure_packages(root, root, root, graph, root, extra.selected(graph)))
            for name in ('gcc', 'gcc-stage3-i686', 'gcc-full', 'gcc-plugin-amdgcn'):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Invalid userspace'):
                    extra.ensure_packages(root, root, root, graph, root, [name])

    def test_packaging_cache_must_match_its_generation_and_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / 'stages' / extra.m2.M2_FINAL_STAGE
            tree = extra.recipes.install_tree(cache, extra.GCC, '16')
            tree.mkdir(parents=True)
            (tree / 'gccgo').write_text('original')
            manifest = {'generation_id': 'new', 'build_inputs': {'packages': {extra.GCC: {'version': '16'}}}}
            receipt = {'generation_id': 'old', 'sha256': {extra.GCC: compute_tree_sha256(tree)}}
            record = cache / 'install-trees.json'

            def copy(name):
                return extra._copy_trees(root, root / name, manifest, {extra.GCC})[extra.GCC]

            with self.assertRaisesRegex(RuntimeError, 'Missing toolchain installation cache'):
                copy('missing')
            record.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(RuntimeError, 'different M2 generation'):
                copy('wrong')
            receipt['generation_id'] = 'new'
            record.write_text(json.dumps(receipt))
            self.assertEqual((copy('valid') / 'gccgo').read_text(), 'original')
            (tree / 'gccgo').write_text('changed')
            with self.assertRaisesRegex(RuntimeError, 'digest mismatch'):
                copy('tampered')
            self.assertFalse((root / 'tampered/install-verified').exists())

    def test_single_frontend_checks_the_actual_split_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            split = stage / 'gcc-packages'
            runtime = split / 'libgo25/usr/lib'
            runtime.mkdir(parents=True)
            (runtime / 'libgo.so.25.0.0').write_bytes(b'runtime')
            (runtime / 'libgo.so.25').symlink_to('libgo.so.25.0.0')
            info = stage / 'staging_dir/pkginfo'
            info.mkdir(parents=True)
            extra._stage_gcc_runtimes(stage, split, {'gcc-go'})
            self.assertEqual((info / 'libgo25.provides').read_text().splitlines(),
                             ['libgo.so.25', 'libgo.so.25.0.0'])
            self.assertEqual((stage / 'staging_root/usr/lib/libgo.so.25').read_bytes(), b'runtime')
            self.assertFalse((info / 'libgnat16.provides').exists())
            self.assertFalse((stage / 'packages').exists())

    def test_cached_runtime_is_reverified_and_only_a_missing_package_is_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / extra.m2.M2_MANIFEST_NAME).write_text(json.dumps({
                'schema_version': extra.m2.M2_SCHEMA, 'generation_id': 'same'}))
            work = root / 'toolchain-packages'
            work.mkdir()
            path = root / 'libgo25-16.2.1-r1.apk'
            path.write_bytes(b'libgo')
            entry = dict(filename=path.name, track='userspace', source=extra.GCC, sha256=sha256_file(path))
            (work / 'receipts.json').write_text(json.dumps({
                'libgo25': dict(generation_id='same', rules='same', sha256=entry['sha256'])}))
            frontend = root / 'gcc-go-16.2.1-r1.apk'
            frontend.write_bytes(b'go')
            with (patch.object(extra, 'read_producers_ledger', return_value={'libgo25': entry}),
                  patch.object(extra, 'find_host_apk', return_value=Path('apk')),
                  patch.object(extra, '_rules', return_value='same'),
                  patch.object(extra, 'verify_apk_files_signed') as verify,
                  patch.object(extra, 'import_track_apks', return_value=True) as install,
                  patch.object(extra, '_package', return_value=[('gcc-go', frontend, extra.GCC)]) as package):
                self.assertFalse(extra.ensure_packages(root, root, root, root, root, {'libgo25'}))
                self.assertEqual(verify.call_args.args[-1], [path])
                package.assert_not_called()
                install.assert_not_called()
                self.assertTrue(extra.ensure_packages(root, root, root, root, root, {'libgo25', 'gcc-go'}))
                self.assertEqual(package.call_args.args[-1], {'gcc-go': extra.GCC})
                self.assertEqual(install.call_args.args[3:5], ('userspace', [('gcc-go', frontend, extra.GCC)]))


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
