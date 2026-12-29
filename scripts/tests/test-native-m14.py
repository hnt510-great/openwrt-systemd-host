"""M14 input policy, integrity, stage context and orchestration tests."""

import argparse
from contextlib import ExitStack, nullcontext
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'scripts'))

from native_build.bootstrap import gcc16, pipeline
from native_build.inputs import digest
from native_build.m2 import recipes, toolchain
from native_build.m2.decision import decide


def record(packages, bootstrap):
    body = dict(schema=2, packages=packages, bootstrap=bootstrap)
    return dict(body, sha256=digest(body))


class Inputs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.path = self.base / toolchain.M2_MANIFEST_NAME
        self.packages = {'gcc': dict(make='PKG_HASH=x\nBuild/Compile=one\n\ttwo\nBuild/Install=end',
                                     rules=[('b', '1'), ('a', '1')], patches=['one', 'two'])}
        self.inputs = record(self.packages, recipes.bootstrap_inputs())
        self.save(self.inputs)

    def save(self, inputs):
        schema = toolchain.M2_SCHEMA if inputs.get('bootstrap', {}).get('frozen_packages') == 'root' else 1
        self.path.write_text(json.dumps(dict(schema_version=schema, build_inputs=inputs)))

    def test_fedora_recipe_fingerprints(self):
        spec = recipes.m2_1_spec()
        feed = self.base / gcc16.FEED
        feed.mkdir(parents=True)
        recipe = self.base / spec.target
        recipe.parent.mkdir(parents=True)
        recipe.symlink_to(feed)
        lockfile = self.base / gcc16.LOCK
        lockfile.parent.mkdir(parents=True)
        lock = json.loads((REPO / gcc16.LOCK).read_text())
        lockfile.write_text(json.dumps(lock))
        seriesfile = feed / 'gcc16-series.json'
        series = [dict(file=f'{n}.patch', source='srpm', condition='isl', strip=0, sha256=str(n) * 64)
                  for n in (5, 6)]
        seriesfile.write_text(json.dumps(series))
        rules = feed / 'gcc16.mk'
        rules.write_text('prepare')
        (feed / 'Makefile').touch()
        fields = dict(PKG_NAME='gcc', PKG_VERSION=lock['version'], PKG_SOURCE_URL='',
                      PATCH_DIR='patches-16.x', NATIVE_INPUT_FILES=f'{lockfile} {seriesfile} {rules}')
        for name, item in lock['math'].items():
            fields[name.upper() + 'SRC'] = item['file'].removesuffix('.tar.gz')
            fields['Download/' + name] = (f"  FILE:=$({name.upper()}SRC).tar.gz\n"
                                          f"  HASH:={item['sha256']}")

        common = '--enable-bootstrap --with-build-config=no --with-gcc-major-version-only '
        baseline = '--enable-languages=c,c++ --disable-multilib'
        flags = baseline

        def query(command, **kwargs):
            output = next(arg.split('=', 1)[1] for arg in command if arg.startswith('NATIVE_GCC_CONFIG_OUTPUT='))
            Path(output).write_text(common + flags)
            self.assertEqual(command[-1], 'native-build-inputs')
            self.assertIn('NATIVE_BOOTSTRAP_STAGE=m1', command)
            path = Path(command[-2].split('=', 1)[1])
            source = json.loads(lockfile.read_text())['gcc']
            path.write_text(f"PKG_SOURCE={source['file']}\nPKG_HASH={source['sha256']}\n" +
                            '\n'.join(f'{k}={v}' for k, v in fields.items()))

        def inputs():
            with patch.object(subprocess, 'run', side_effect=query), \
                    patch.object(gcc16, 'verified_sources', side_effect=AssertionError('not read-only')):
                return recipes.effective_build_inputs(self.base, self.base / 'config', (spec,))

        def changed(path):
            result = decide(self.path, inputs())
            self.assertEqual(result['decision'], 'rebuild')
            self.assertIn((spec.target, *path), [c['path'] for c in result['changes']])

        self.assertNotIn('gcc_config', inputs()['packages'][spec.target])
        self.save(inputs())
        flags = '--enable-languages=c,c++,go --enable-multilib --with-multilib-list=m64,m32'
        changed(('gcc_config',))
        self.assertEqual(inputs()['packages'][spec.target]['gcc_config']['languages'], 'c,c++,go')
        for flags in (baseline + ' --enable-multilib', baseline + ' --with-build-config=bootstrap-lto',
                      baseline + ' --enable-languages=c', baseline + ' --with-abi=mx32',
                      '--enable-languages=c,c++ --enable-multilib --with-multilib-list=m64,m32,mx32'):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                inputs()
        flags = baseline
        for key in ('srpm', 'spec', 'gcc', 'isl'):
            edit = copy.deepcopy(lock)
            edit[key]['sha256'] = 'f' * 64
            lockfile.write_text(json.dumps(edit))
            changed(('sources', key, 'sha256'))
            if key == 'gcc':
                changed(('source_sha256',))
        lockfile.write_text(json.dumps(lock))
        seriesfile.write_text(json.dumps(series[::-1]))
        changed(('patches',))
        seriesfile.write_text(json.dumps(series))
        rules.write_text('new preparation')
        changed(('rules', gcc16.FEED + '/gcc16.mk'))
        rules.write_text('prepare')
        for name in ('cli-help.py', 'full.mk', 'full.py', 'linux-uapi-headers.mk'):
            (feed / name).write_text('unrelated change')
        self.assertEqual(decide(self.path, inputs(), lambda: [])['decision'], 'reuse')
        fields['GMPSRC'] = 'unlocked'
        with self.assertRaisesRegex(RuntimeError, 'Make selection'):
            inputs()

    def test_fedora_lexer_is_only_an_m1_tool(self):
        self.assertEqual(recipes.gcc_bootstrap_tools('15.3.0'), ())
        tool, = recipes.gcc_bootstrap_tools(gcc16.VERSION)
        self.assertEqual(tool.stage, 'm1-host-tools')
        self.assertEqual(tool.select_packages, ('flex',))
        self.assertNotIn('flex', toolchain.M2_REPO_APKS)

    def test_legacy_record_and_rule_change(self):
        old = {'packages': self.packages, 'sha256': digest(self.packages)}
        self.save(old)
        self.assertEqual(decide(self.path, old, lambda: [])['decision'], 'reuse')
        new = copy.deepcopy(old)
        new['packages']['gcc']['rules'][0] = ('b', '2')
        new['sha256'] = digest(new['packages'])
        self.assertEqual(decide(self.path, new)['changes'][0]['path'], ('gcc', 'rules', 'b'))
        self.assertEqual(decide(self.path, self.inputs)['reason'], 'input format changed')

    def test_preflight_missing_scan_is_read_only(self):
        from native_build.compat import load_script
        release = load_script('native-release')
        paths = release.layout(REPO, [f'NATIVE_WORK_DIR={self.base}/absent'])
        with patch.object(toolchain, 'effective_build_inputs') as query:
            result = release.explain_m2(REPO, paths)
        self.assertEqual(result['decision'], 'unknown')
        self.assertIn(str(paths.work / 'tmp/.packageinfo'), result['missing_inputs'])
        self.assertFalse(paths.work.exists())
        query.assert_not_called()

    def test_changes(self):
        packages = copy.deepcopy(self.packages)
        recipe = packages['gcc']
        recipe['patches'].reverse()
        recipe['rules'] = [('c', '1'), ('a', '2')]
        recipe['make'] = recipe['make'].replace('two', '2')
        changes = decide(self.path, record(packages, recipes.bootstrap_inputs()))['changes']
        self.assertEqual([item['path'][1:] for item in changes], [
            ('make', 'Build/Compile'), ('patches',), ('rules', 'a'), ('rules', 'b'), ('rules', 'c')])
        self.assertEqual(changes[0]['old'], 'one\n\ttwo')
        self.assertEqual([c['change'] for c in changes[-3:]], ['changed', 'removed', 'added'])

    def test_bootstrap(self):
        for key in ('crt', 'driver', 'handoff_command', 'sandbox_version', 'overlay_packages'):
            bootstrap = recipes.bootstrap_inputs()
            bootstrap[key] = 'changed'
            verify = Mock()
            result = decide(self.path, record(self.packages, bootstrap), verify)
            self.assertEqual(result['decision'], 'rebuild')
            self.assertEqual(result['changes'][0]['path'], ('bootstrap', key))
            verify.assert_not_called()

    def test_integrity(self):
        self.assertEqual(decide(self.path, self.inputs, lambda: ['corrupt APK'])['errors'], ['corrupt APK'])
        for change, reason in [({'schema': 1}, 'input format changed'),
                               ({'sha256': None}, 'missing input digest'),
                               ({'packages': {}}, 'invalid input digest')]:
            self.save(self.inputs | change)
            self.assertEqual(decide(self.path, self.inputs)['reason'], reason)
        self.path.write_text('{')
        self.assertEqual(decide(self.path, self.inputs)['reason'], 'invalid manifest')
        self.path.unlink()
        self.assertEqual(decide(self.path, self.inputs)['reason'], 'first build')
        (self.base / 'repo').mkdir()
        self.assertEqual(decide(self.path, self.inputs)['reason'], 'missing manifest')

    def test_stages(self):
        _, glibc, libs, tools = toolchain.m2_2_specs()
        for spec in [toolchain.m2_1_spec(), glibc, *libs, *tools]:
            stage = 'm2-base' if spec in libs + tools else 'm1'
            command = toolchain.build_make_cmd(REPO, self.base, self.base, 'final', spec, 3)
            self.assertIn('NATIVE_BOOTSTRAP_STAGE=' + stage, command)
            self.assertIn('NATIVE_SELECT_PACKAGES=' + ' '.join(spec.select_packages), command)

    def test_standalone_all_and_partial_assembly(self):
        seed = toolchain.native_seed
        (self.base / seed.HOST_GCC_M2_MANIFEST).write_text(json.dumps({'root_tree_sha256': 'seed'}))
        packages = {recipes.m2_1_spec().target: self.packages['gcc'] | {'version': '15'}}
        current = record(packages, recipes.bootstrap_inputs())
        saved = dict(schema_version=toolchain.M2_SCHEMA, build_inputs=current, seed_root_sha256='seed')
        self.path.write_text(json.dumps(saved))
        args = ['--repo', str(self.base), '--seed-dir', str(self.base), '--output-dir', str(self.base)]
        with ExitStack() as stack:
            stack.enter_context(patch('sys.stdout', new=io.StringIO()))
            stack.enter_context(patch('sys.stderr', new=io.StringIO()))
            stack.enter_context(patch.object(seed, 'verify_host_gcc_seed', return_value=[]))
            stack.enter_context(patch.object(seed, 'compute_tree_sha256', return_value='seed'))
            stack.enter_context(patch.object(toolchain, 'verify_m2_root', return_value=[]))
            stack.enter_context(patch.object(toolchain, '_load_or_audit_compare', return_value={}))
            stack.enter_context(patch.object(toolchain, 'run_m2_2'))
            stack.enter_context(patch.object(toolchain, 'validate_rebuild_env', return_value=False))
            query = stack.enter_context(patch.object(toolchain, 'effective_build_inputs', return_value=current))
            build = stack.enter_context(patch.object(toolchain, 'run_m2_1', return_value=(None, {})))
            assemble = stack.enter_context(patch.object(toolchain, 'assemble_m2_toolchain_root'))
            self.assertEqual(toolchain.main(args), 0)
            build.assert_not_called()
            query.return_value = record(packages, recipes.bootstrap_inputs() | {'sandbox_version': 9})
            self.assertEqual(toolchain.main(args), 0)
            build.assert_called_once()
            self.assertEqual(assemble.call_args.kwargs['build_inputs'], query.return_value)
            query.return_value = current
            with self.assertRaisesRegex(RuntimeError, 'inputs changed'):
                assemble.call_args.kwargs['before_publish']()
            self.assertEqual(toolchain.main(args + ['--phase', 'm2-assemble']), 0)
            self.assertIsNone(assemble.call_args.kwargs['build_inputs'])
            self.assertIsNone(assemble.call_args.kwargs['bootstrap_uapi_inputs'])

    def test_reuse_and_repair(self):
        args = argparse.Namespace(repo=REPO, config=self.base / 'config', work_dir=self.base,
                                  m2_dir=self.base, host_dir=self.base, repo_dir=self.base / 'repo',
                                  root_dir=self.base / 'root', root_manifest=self.base / 'root.json',
                                  seed_dir=None, packageinfo=self.base / 'info', jobs=3)
        args.root_manifest.write_text('{}')
        (self.base / 'keys').mkdir()
        for key in ('public', 'private'):
            (self.base / 'keys' / (key + '-key.pem')).touch()
        with ExitStack() as stack:
            def stub(module, name, value=None):
                return stack.enter_context(patch.object(module, name, return_value=value))
            stack.enter_context(patch.dict(os.environ))
            stack.enter_context(patch('sys.stdout', new=io.StringIO()))
            stub(toolchain, 'effective_build_inputs', self.inputs)
            stub(toolchain, 'verify_m2_root', [])
            stub(pipeline.host, 'verify_native_host', [])
            root = stub(pipeline, 'verify_native_root', [])
            m1 = stub(pipeline, 'build_m1')
            m2 = stub(toolchain, 'run_m2_1')
            restore = stub(pipeline, 'copy_core_tools', True)
            entry = {'sha256': 'old', 'filename': 'headers.apk'}
            args.root_manifest.write_text(json.dumps({'uapi': entry}))
            stub(pipeline, 'read_producers_ledger', {pipeline.UAPI_PACKAGE: entry})
            packages = stub(pipeline.toolchain_packages, 'ensure_packages')
            stub(pipeline, 'load_script', Mock(audit=Mock(return_value={})))
            assemble = stub(pipeline, 'assemble_native_root')
            for name in ('import_m2_to_repo', 'write_compiler_inputs', 'build_uapi',
                         'smoke_root', 'activate'):
                stub(pipeline, name)
            pipeline.ensure(args)
            assemble.assert_not_called()
            entry['sha256'] = 'new'
            pipeline.ensure(args)
            assemble.assert_called_once_with(args.repo, args.m2_dir, args.repo_dir, args.root_dir,
                                             args.root_manifest, uapi_only=True)
            restore.assert_not_called()
            root.return_value = ['damaged']
            pipeline.ensure(args)
            restore.assert_called_once()
            m1.assert_not_called()
            m2.assert_not_called()
            restore.return_value = False
            candidate = self.base / 'candidate'
            stub(pipeline, 'candidate_directory', nullcontext(candidate))
            receipt = pipeline.toolchain_packages.RECEIPTS
            live = args.work_dir / receipt
            live.parent.mkdir()
            live.write_text('{"gcc-go": {"generation_id": "live"}}')

            def stage(repo, m2_dir, repo_dir, config, work, names, *, reuse_from):
                self.assertEqual(work, candidate)
                self.assertEqual(reuse_from, args.repo_dir)
                self.assertEqual((work / receipt).read_bytes(), live.read_bytes())
                (work / receipt).write_text('{"ldd": {"generation_id": "candidate"}}')

            packages.side_effect = stage
            m1.side_effect = RuntimeError('stop before building')
            with self.assertRaisesRegex(RuntimeError, 'stop before building'):
                pipeline.ensure(args)
            self.assertEqual(json.loads(live.read_text()), {'gcc-go': {'generation_id': 'live'}})
            m1.assert_called_once()
            m2.assert_not_called()


if __name__ == '__main__':
    unittest.main()
