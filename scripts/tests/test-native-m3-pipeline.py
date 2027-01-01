#!/usr/bin/env python3
"""Host unit tests for M3.0 native Make-to-APK pipeline helpers."""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from native_test import test_keys


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))

import native_flags  # noqa: E402
from native_build import hashing
from native_build.apk import adbdump_json, verify_signed_apk_repo
from native_build.compat import load_script, native_seed
from native_build.paths import M3_MANIFEST_NAME, M3_REPO_NAME, M3_ROOT_NAME, find_host_apk
from native_build.root.bootstrap.m3 import assemble_m3_root, verify_m3_root
from native_build.root.metadata import compute_idir_dev_hash, write_abi_stamps, write_dev_hash
from native_build.root.overlay import write_overlay_tool_inputs
from native_build.root.policy import WAVE1_ROOT_PACKAGES, WAVE2_ROOT_PACKAGES, is_m3_forbidden
from native_build.root.repository.imports import import_track_apks
from native_build.root.repository.index import refresh_repo_index
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME
from native_build.root.repository.publish import find_stale_apks, publish_apks
from native_build.root.verification import audit_bootstrap_root_files
from native_build.root.repository import publish as repo_publish
from native_build.runner.environment import build_sandbox_env
from native_build.runner.sandbox import build_bwrap_ro_cmd

native_pkg = load_script('native-pkg')
from native_build.bootstrap import pipeline as native_bootstrap


class TestNativeM3Helpers(unittest.TestCase):
    def test_overlay_tool_inputs_track_signed_same_version_changes(self):
        keys = test_keys(self)
        sign_key = keys / 'private-key.pem'
        pub_key = keys / 'public-key.pem'
        apk = find_host_apk(REPO_ROOT)
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            root = work / 'root'
            root_keys = root / 'etc/apk/keys'
            root_keys.mkdir(parents=True)
            shutil.copyfile(pub_key, root_keys / pub_key.name)
            db = root / 'usr/lib/apk/db/installed'
            db.parent.mkdir(parents=True)
            db.write_text('P:root-tool\nV:1-r1\nC:Q1root\n\n')
            repo = work / 'repo'
            lock = repo / '.repo-index.flock'
            stamp = work / 'tools.json'

            def publish(content):
                payload = work / 'payload'
                payload.mkdir(exist_ok=True)
                (payload / 'tool').write_text(content)
                staged = work / 'test-tool-1-r1.apk'
                subprocess.run([str(apk), 'mkpkg', '--files', str(payload), '--output', str(staged),
                                '--info', 'name:test-tool', '--info', 'version:1-r1',
                                '--info', 'arch:x86_64', '--sign-key', str(sign_key)],
                               check=True, capture_output=True)
                publish_apks(REPO_ROOT, repo, lock, [('test-tool', staged, repo / staged.name)],
                             auto_index=True, sign_key=sign_key, pub_key=pub_key)

            def measure():
                write_overlay_tool_inputs(REPO_ROOT, root, repo, lock, stamp,
                                          ['test-tool', 'root-tool'])
                return json.loads(stamp.read_text())

            publish('first')
            before = measure()
            old_mtime = stamp.stat().st_mtime_ns
            self.assertEqual(before['root-tool']['identity'], 'Q1root')
            refresh_repo_index(REPO_ROOT, repo, lock, sign_key, pub_key, force=True)
            self.assertEqual(measure(), before)
            self.assertEqual(stamp.stat().st_mtime_ns, old_mtime)

            publish('second')
            after = measure()
            self.assertEqual(after['test-tool']['version'], before['test-tool']['version'])
            self.assertNotEqual(after['test-tool']['identity'], before['test-tool']['identity'])
            (repo / 'test-tool-1-r1.apk').write_bytes(b'corrupt')
            with self.assertRaisesRegex(RuntimeError, 'does not match the producer ledger'):
                measure()
            self.assertEqual(json.loads(stamp.read_text()), after)

    def test_abi_stamps_preserve_mtime_and_record_withdrawal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            info = {'name': 'libdemo1', 'version': '1-r1',
                    'provides': ['libdemo', 'old-alias', 'old-alias1=1-r1',
                                 'so:libdemo.so.1=0'],
                    'tags': ['openwrt:abiversion=1']}
            write_abi_stamps(root, 'libdemo', info, '')
            stamps = [root / name for name in ('libdemo.version', 'old-alias.version',
                                                'libdemo.sonames', 'libdemo.private')]
            old_times = [stamp.stat().st_mtime_ns for stamp in stamps]
            write_abi_stamps(root, 'libdemo', {**info, 'version': '1-r2'}, '')
            self.assertEqual([stamp.stat().st_mtime_ns for stamp in stamps], old_times)
            write_abi_stamps(root, 'libdemo', {'name': 'libdemo'}, '')
            self.assertEqual([stamp.read_text().strip() for stamp in stamps], ['', '', '', ''])

    def test_signed_candidate_solver_blocks_missing_abi_and_conflicts(self):
        host_apk = find_host_apk(REPO_ROOT)
        keys = test_keys(self)
        sign_key = keys / 'private-key.pem'
        publisher = load_script('publish-lan-apk-feeds')
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            payload = repo / 'payload'
            payload.mkdir()
            files = []
            for name, metadata in (
                ('provider', ['provides:so:libdemo.so.1=0']),
                ('conflict', ['depends:!provider']),
                ('consumer', ['depends:so:libdemo.so.2']),
                ('conflicted', ['depends:provider conflict']),
                ('good', ['depends:so:libdemo.so.1']),
            ):
                package = repo / f'{name}-1-r1.apk'
                cmd = [str(host_apk), 'mkpkg', '--files', str(payload),
                       '--output', str(package), '--sign-key', str(sign_key)]
                for field in [f'name:{name}', 'version:1-r1', 'arch:x86_64', *metadata]:
                    cmd += ['--info', field]
                subprocess.run(cmd, check=True, capture_output=True)
                files.append(package)
            index = repo / 'packages.adb'
            subprocess.run([str(host_apk), 'mkndx', '--keys-dir', str(keys), '--sign', str(sign_key),
                            '--output', str(index), *map(str, files)],
                           check=True, capture_output=True)
            requests = {entry['name']: (entry['name'], entry['version'], entry['hashes'], 'test')
                        for entry in adbdump_json(host_apk, index)['packages']}
            publisher.validate_installability(host_apk, keys, [index], [requests['good']])
            with self.assertRaisesRegex(ValueError, r'consumer=1-r1'):
                publisher.validate_installability(host_apk, keys, [index], [requests['consumer']])
            with self.assertRaisesRegex(ValueError, r'conflicted=1-r1'):
                publisher.validate_installability(host_apk, keys, [index], [requests['conflicted']])

    def test_dev_hash_deterministic_and_ignores_apk_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            idir = Path(td) / 'idir'
            (idir / 'usr/include').mkdir(parents=True)
            (idir / 'usr/lib/apk/packages').mkdir(parents=True)
            hdr = idir / 'usr/include/demo.h'
            hdr.write_text('#define DEMO 1\n')
            os.symlink('libdemo.so.1', idir / 'usr/lib/libdemo.so')
            (idir / 'usr/lib/apk/packages/libdemo-dev.list').write_text('v1\n')

            h1 = compute_idir_dev_hash(idir)
            # Changing APK metadata or mtime must not alter dev-hash.
            (idir / 'usr/lib/apk/packages/libdemo-dev.list').write_text('v2\n')
            os.utime(hdr, (1700000000, 1700000000))
            h2 = compute_idir_dev_hash(idir)
            self.assertEqual(h1, h2)

            # Changing header content must alter dev-hash.
            hdr.write_text('#define DEMO 2\n')
            h3 = compute_idir_dev_hash(idir)
            self.assertNotEqual(h1, h3)

            out = Path(td) / 'libdemo-dev.dev-hash'
            self.assertTrue(write_dev_hash(idir, out))
            self.assertFalse(write_dev_hash(idir, out))

    def test_audit_bootstrap_root_files_rejects_extra_dev_assets(self):
        with tempfile.TemporaryDirectory() as td:
            m2 = Path(td) / 'm2'
            boot = Path(td) / 'boot'
            for root in (m2, boot):
                (root / 'usr/include').mkdir(parents=True)
                (root / 'usr/lib').mkdir(parents=True)
                (root / 'usr/include/stdio.h').write_text('ok\n')
                (root / 'usr/lib/libc.so').write_text('GROUP\n')

            self.assertEqual(audit_bootstrap_root_files(boot, m2), [])

            (boot / 'usr/include/pcre2.h').write_text('leak\n')
            os.symlink('libacl.so.1', boot / 'usr/lib/libacl.so')
            errs = audit_bootstrap_root_files(boot, m2)
            self.assertTrue(any('usr_include' in e for e in errs), errs)
            self.assertTrue(any('usr_lib_unversioned_so' in e for e in errs), errs)

    def test_jobserver_fifo_detection_and_bwrap_cmd(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fifo = td_p / 'GMfifo123'
            os.mkfifo(fifo)
            regular = td_p / 'not_a_fifo'
            regular.write_text('x')

            self.assertEqual(
                native_pkg.parse_jobserver_fifo(f'--jobserver-auth=fifo:{fifo}', env={}),
                fifo.resolve(),
            )
            self.assertEqual(
                native_pkg.parse_jobserver_fifo(
                    None, env={'MAKE_JOBSERVER': f'--jobserver-auth=fifo:{fifo}'}
                ),
                fifo.resolve(),
            )
            self.assertIsNone(
                native_pkg.parse_jobserver_fifo(f'--jobserver-auth=fifo:{regular}', env={})
            )

            seed = td_p / 'seed'
            work = td_p / 'work'
            seed.mkdir()
            work.mkdir()
            env = build_sandbox_env(REPO_ROOT / 'configs/native-seed.config')
            self.assertEqual(env['TERM'], 'dumb')
            cmd = build_bwrap_ro_cmd(
                seed, work, env, ['/usr/bin/make'], uid=1000, gid=1000, jobserver_fifo=fifo
            )
            self.assertIn('--uid', cmd)
            self.assertIn('1000', cmd)
            self.assertIn('--gid', cmd)
            self.assertIn('/work/.jobserver-fifo', cmd)
            self.assertIn('-j --jobserver-auth=fifo:/work/.jobserver-fifo', cmd)

    def test_scan_mk_rejects_shared_tmp_and_allows_isolated_tmp(self):
        res_shared = subprocess.run(
            ['make', '-C', str(REPO_ROOT), '-f', 'include/scan.mk',
             f'TOPDIR={REPO_ROOT}', 'NATIVE_BUILD=1'],
            capture_output=True, text=True, timeout=15, check=False,
        )
        self.assertNotEqual(res_shared.returncode, 0)
        self.assertIn('NATIVE_BUILD=1 must not run include/scan.mk', res_shared.stderr)

    def test_native_scan_refreshes_gnome_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            tree = Path(td)
            inc = tree / 'include'
            inc.mkdir()
            (inc / 'verbose.mk').touch()
            (tree / 'rules.mk').write_text('NO_TRACE_MAKE=$(MAKE)\n')
            (tree / 'work/info').mkdir(parents=True)
            pkg = tree / 'package/demo'
            pkg.mkdir(parents=True)
            helpers = ['gnome-package.mk', 'gnome-rust.mk', 'gobject-introspection.mk']
            for name in helpers:
                (inc / name).touch()
            # Native scans reuse a fragment only when dumpinfo has recorded
            # the Makefiles actually read by this package.
            shutil.copy(REPO_ROOT / 'include/package-dumpinfo.mk', inc)
            (pkg / 'Makefile').write_text(
                '# call BuildPackage\nall: dumpinfo\n\t@echo scan >> calls\n'
                'FORCE:\ninclude $(TOPDIR)/include/package-dumpinfo.mk\n'
                + ''.join(f'include $(TOPDIR)/include/{name}\n' for name in helpers)
            )
            shutil.copy(REPO_ROOT / 'include/scan.awk', inc)
            cmd = ['make', '-rs', '-f', str(REPO_ROOT / 'include/scan.mk'),
                   f'TOPDIR={tree}', f'TMP_DIR={tree}/work', 'NATIVE_BUILD=1',
                   str(tree / 'work/info/.packageinfo-demo')]
            for _ in range(2):
                subprocess.run(cmd, cwd=tree, check=True)
            self.assertEqual((pkg / 'calls').read_text(), 'scan\n')
            for count, name in enumerate(helpers, 2):
                subprocess.run([*cmd, '-W', str(inc / name)], cwd=tree, check=True)
                self.assertEqual((pkg / 'calls').read_text(), 'scan\n' * count)
            (tree / 'work/info/.scan-inputs-demo').unlink()
            subprocess.run(cmd, cwd=tree, check=True)
            self.assertEqual((pkg / 'calls').read_text(), 'scan\n' * (len(helpers) + 2))

    def test_native_abi_replacement_keeps_indexed_consumers_installable(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            old = {'name': 'libdemo1', 'version': '1-r1',
                   'tags': ['openwrt:abiversion=1'], 'provides': ['so:libdemo.so.1=0']}
            new = {'name': 'libdemo2', 'version': '2-r1',
                   'tags': ['openwrt:abiversion=2'], 'provides': ['so:libdemo.so.2=0']}
            consumer = {'name': 'consumer', 'version': '1-r1',
                        'depends': ['so:libdemo.so.1']}
            old_file = 'libdemo1-1-r1.apk'
            new_file = 'libdemo2-2-r1.apk'
            consumer_file = 'consumer-1-r1.apk'
            for name in (old_file, consumer_file, 'packages.adb'):
                (repo / name).touch()
            stats = {name: (repo / name).stat() for name in (old_file, consumer_file)}
            cached = {name: (st.st_size, st.st_mtime_ns, '') for name, st in stats.items()}
            specs = [('libdemo', repo / 'staged.apk', repo / new_file)]
            records = {old_file: {'info': old}, 'packages.adb': {'packages': [old, consumer]}}
            with mock.patch.object(repo_publish, 'adbdump_json',
                                   side_effect=lambda apk, path: records[path.name]):
                self.assertEqual(
                    find_stale_apks(Path('apk'), repo, specs, {new_file: new},
                                    stats, cached),
                    set(),
                )
                # A same-version consumer rebuilt in this batch no longer needs the old ABI.
                rebuilt = {**consumer, 'depends': ['libdemo2', 'so:libdemo.so.2']}
                specs.append(('consumer', repo / 'consumer.staged', repo / consumer_file))
                self.assertEqual(
                    find_stale_apks(Path('apk'), repo, specs,
                                    {new_file: new, consumer_file: rebuilt},
                                    stats, cached),
                    {old_file},
                )

    def test_publish_apks_atomic_batch_incremental_sha_and_mkndx_x(self):
        host_apk = find_host_apk(REPO_ROOT)
        keys = test_keys(self)
        sign_key = keys / 'private-key.pem'
        pub_key = keys / 'public-key.pem'

        def make_dummy_apk(root_dir: Path, out_apk: Path, name: str, ver: str, payload: str):
            (root_dir / 'usr/share').mkdir(parents=True, exist_ok=True)
            (root_dir / 'usr/share/data.txt').write_text(payload)
            subprocess.run(
                [
                    'unshare', '--user', '--map-root-user', '--',
                    str(host_apk), 'mkpkg',
                    '--info', f'name:{name}',
                    '--info', f'version:{ver}',
                    '--info', 'arch:x86_64',
                    '--info', 'description:dummy',
                    '--files', str(root_dir),
                    '--sign', str(sign_key),
                    '--output', str(out_apk),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )

        def consumer_install(pkg_dir: Path, pkg_name: str, expected_payload: str):
            with tempfile.TemporaryDirectory() as ctd:
                consumer = Path(ctd)
                (consumer / 'etc/apk/keys').mkdir(parents=True)
                shutil.copyfile(pub_key, consumer / 'etc/apk/keys/public-key.pem')
                res = subprocess.run(
                    [
                        'unshare', '--user', '--map-root-user', '--net', '--',
                        str(host_apk), '--root', str(consumer), '--initdb',
                        '--arch', 'x86_64',
                        '--keys-dir', str(consumer / 'etc/apk/keys'),
                        '--no-network', '--no-cache', '--no-logfile',
                        '--repositories-file', '/dev/null',
                        '--repository', f"file://{pkg_dir / 'packages.adb'}",
                        'add', '--no-scripts', pkg_name,
                    ],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual((consumer / 'usr/share/data.txt').read_text(), expected_payload)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            pkg_dir = td_p / 'packages'
            lock_file = td_p / '.repo-index.flock'
            dev_hash_out = td_p / 'demo-dev.dev-hash'

            # Build initial batch: demo, demo-16 (prefix-sharing sibling), demo-dev, plus 8 background pkgs.
            staged_bg = []
            for i in range(8):
                r_bg = td_p / f'idir-bg{i}'
                s_bg = td_p / f'staged-bg{i}.apk'
                make_dummy_apk(r_bg, s_bg, f'bgpkg{i}', '1.0-r1', f'bg-{i}\n')
                staged_bg.append((f'bgpkg{i}', s_bg, pkg_dir / f'bgpkg{i}-1.0-r1.apk'))

            idir_demo_v1 = td_p / 'idir-demo-v1'
            idir_demo16 = td_p / 'idir-demo16'
            idir_dev_v1 = td_p / 'idir-dev-v1'
            staged_demo_v1 = td_p / 'staged-demo-v1.apk'
            staged_demo16 = td_p / 'staged-demo16.apk'
            staged_dev_v1 = td_p / 'staged-dev-v1.apk'
            make_dummy_apk(idir_demo_v1, staged_demo_v1, 'demo', '1.0-r1', 'payload-1111\n')
            make_dummy_apk(idir_demo16, staged_demo16, 'demo-16', '1.0-r1', 'payload-16\n')
            make_dummy_apk(idir_dev_v1, staged_dev_v1, 'demo-dev', '1.0-r1', 'dev-v1\n')

            dest_demo = pkg_dir / 'demo-1.0-r1.apk'
            dest_demo16 = pkg_dir / 'demo-16-1.0-r1.apk'
            dest_dev = pkg_dir / 'demo-dev-1.0-r1.apk'

            # 1. Cold publish failure (missing pub_key) leaves zero APKs, no index, no dev-hash.
            with self.assertRaises(FileNotFoundError):
                publish_apks(
                    repo=REPO_ROOT,
                    package_dir=pkg_dir,
                    lock_file=lock_file,
                    apk_specs=[
                        ('demo', staged_demo_v1, dest_demo),
                        ('demo-16', staged_demo16, dest_demo16),
                        ('demo-dev', staged_dev_v1, dest_dev),
                    ],
                    dev_hash_specs=[(idir_dev_v1, dev_hash_out)],
                    auto_index=True,
                    sign_key=sign_key,
                    pub_key=td_p / 'missing-pub.pem',
                )
            self.assertFalse(dest_demo.exists())
            self.assertFalse(dest_demo16.exists())
            self.assertFalse(dest_dev.exists())
            self.assertFalse((pkg_dir / 'packages.adb').exists())
            self.assertFalse(dev_hash_out.exists())
            with self.assertRaisesRegex(ValueError, 'does not match destination'):
                publish_apks(
                    REPO_ROOT, pkg_dir, lock_file,
                    [('demo', staged_demo_v1, pkg_dir / 'demo-1.0-r2.apk')],
                    auto_index=True, sign_key=sign_key, pub_key=pub_key,
                )

            # 2. Seed background APKs, then batch-publish demo + demo-16 + demo-dev.
            publish_apks(
                repo=REPO_ROOT,
                package_dir=pkg_dir,
                lock_file=lock_file,
                apk_specs=staged_bg,
                auto_index=True,
                sign_key=sign_key,
                pub_key=pub_key,
            )
            publish_apks(
                repo=REPO_ROOT,
                package_dir=pkg_dir,
                lock_file=lock_file,
                apk_specs=[
                    ('demo', staged_demo_v1, dest_demo),
                    ('demo-16', staged_demo16, dest_demo16),
                    ('demo-dev', staged_dev_v1, dest_dev),
                ],
                dev_hash_specs=[(idir_dev_v1, dev_hash_out)],
                auto_index=True,
                sign_key=sign_key,
                pub_key=pub_key,
            )
            v1_demo_bytes = dest_demo.read_bytes()
            v1_adb_bytes = (pkg_dir / 'packages.adb').read_bytes()
            v1_dev_hash = dev_hash_out.read_text()

            # Add an older-version stale APK for demo (1.0-r0) to verify stale cleanup never touches demo-16.
            stale_demo = pkg_dir / 'demo-1.0-r0.apk'
            make_dummy_apk(td_p / 'idir-demo-r0', stale_demo, 'demo', '1.0-r0', 'old-r0\n')

            # Build same-version v2 of demo with SAME length payload and SAME mtime as packages.adb!
            idir_demo_v2 = td_p / 'idir-demo-v2'
            idir_dev_v2 = td_p / 'idir-dev-v2'
            staged_demo_v2 = td_p / 'staged-demo-v2.apk'
            staged_dev_v2 = td_p / 'staged-dev-v2.apk'
            make_dummy_apk(idir_demo_v2, staged_demo_v2, 'demo', '1.0-r1', 'payload-2222\n')
            make_dummy_apk(idir_dev_v2, staged_dev_v2, 'demo-dev', '1.0-r1', 'dev-v2\n')
            adb_st = (pkg_dir / 'packages.adb').stat()
            os.utime(staged_demo_v2, ns=(adb_st.st_atime_ns, adb_st.st_mtime_ns))

            # 3. Rebuild failure leaves old demo APK, old packages.adb, stale_demo, and old dev-hash intact.
            with self.assertRaises(FileNotFoundError):
                publish_apks(
                    repo=REPO_ROOT,
                    package_dir=pkg_dir,
                    lock_file=lock_file,
                    apk_specs=[
                        ('demo', staged_demo_v2, dest_demo),
                        ('demo-dev', staged_dev_v2, dest_dev),
                    ],
                    dev_hash_specs=[(idir_dev_v2, dev_hash_out)],
                    auto_index=True,
                    sign_key=sign_key,
                    pub_key=td_p / 'missing-pub.pem',
                )
            self.assertEqual(dest_demo.read_bytes(), v1_demo_bytes)
            self.assertEqual((pkg_dir / 'packages.adb').read_bytes(), v1_adb_bytes)
            self.assertTrue(stale_demo.is_file())
            self.assertEqual(dev_hash_out.read_text(), v1_dev_hash)

            # Exercise a failure after the staged APKs and new metadata have
            # been moved, then install using the recovered index and old APK.
            import_demo = td_p / dest_demo.name
            shutil.copy2(staged_demo_v2, import_demo)
            before = {path: path.read_bytes() for path in (
                dest_demo, dest_dev, stale_demo, pkg_dir / 'packages.adb',
                pkg_dir / '.repo-index.manifest', pkg_dir / PRODUCERS_LEDGER_NAME,
                dev_hash_out,
            )}
            replace = os.replace

            def fail_index_replace(src, dst):
                if dst == pkg_dir / 'packages.adb':
                    raise OSError(errno.EIO, 'index replace failed')
                return replace(src, dst)

            with mock.patch.object(os, 'replace', side_effect=fail_index_replace):
                with self.assertRaisesRegex(OSError, 'index replace failed'):
                    publish_apks(
                        REPO_ROOT, pkg_dir, lock_file,
                        [('demo', staged_demo_v2, dest_demo), ('demo-dev', staged_dev_v2, dest_dev)],
                        [(idir_dev_v2, dev_hash_out)], auto_index=True, sign_key=sign_key, pub_key=pub_key,
                    )
                self.assertEqual({path: path.read_bytes() for path in before}, before)
                with self.assertRaisesRegex(OSError, 'index replace failed'):
                    import_track_apks(
                        REPO_ROOT, pkg_dir, lock_file, 'userspace',
                        [('demo', import_demo, '')], sign_key, pub_key,
                    )
                self.assertEqual({path: path.read_bytes() for path in before}, before)
            consumer_install(pkg_dir, 'demo', 'payload-1111\n')

            # 4. Retry with valid pub_key: verify incremental SHA-256 (ZERO hashes on 8 bg APKs + demo-16)
            # AND verify apk mkndx -x is used without reusing the stale same-version demo-1.0-r1 record!
            hashed_paths: list[Path] = []
            orig_sha = hashing.sha256_file
            mkndx_cmds: list[list[str]] = []
            orig_run = subprocess.run

            def spy_sha(path: Path) -> str:
                hashed_paths.append(Path(path).resolve())
                return orig_sha(path)

            def spy_run(cmd, *args, **kwargs):
                if isinstance(cmd, list) and len(cmd) > 1 and cmd[1] == 'mkndx':
                    mkndx_cmds.append(list(cmd))
                return orig_run(cmd, *args, **kwargs)

            with mock.patch.object(hashing, 'sha256_file', spy_sha), \
                    mock.patch.object(subprocess, 'run', spy_run):
                publish_apks(
                    repo=REPO_ROOT,
                    package_dir=pkg_dir,
                    lock_file=lock_file,
                    apk_specs=[
                        ('demo', staged_demo_v2, dest_demo),
                        ('demo-dev', staged_dev_v2, dest_dev),
                    ],
                    dev_hash_specs=[(idir_dev_v2, dev_hash_out)],
                    auto_index=True,
                    sign_key=sign_key,
                    pub_key=pub_key,
                )

            # Unchanged APKs (bgpkg0..7, demo-16) must NOT have been re-hashed!
            for i in range(8):
                self.assertNotIn((pkg_dir / f'bgpkg{i}-1.0-r1.apk').resolve(), hashed_paths)
            self.assertNotIn(dest_demo16.resolve(), hashed_paths)

            # Exactly 1 batched mkndx call using -x packages.adb!
            self.assertEqual(len(mkndx_cmds), 1)
            self.assertIn('-x', mkndx_cmds[0])
            self.assertIn('demo-1.0-r1.apk.staged', mkndx_cmds[0])
            self.assertIn('bgpkg0-1.0-r1.apk', mkndx_cmds[0])

            # Stale demo-1.0-r0 removed, sibling demo-16 preserved, new bytes & dev-hash committed!
            self.assertFalse(stale_demo.exists())
            self.assertTrue(dest_demo16.is_file())
            self.assertEqual(dest_demo.read_bytes(), staged_demo_v2.read_bytes())
            self.assertNotEqual(dev_hash_out.read_text(), v1_dev_hash)

            # Clean consumer root must install NEW v2 demo (proving mkndx -x did NOT reuse stale record)
            # as well as reused bgpkg3 and sibling demo-16!
            consumer_install(pkg_dir, 'demo', 'payload-2222\n')
            consumer_install(pkg_dir, 'demo-16', 'payload-16\n')
            consumer_install(pkg_dir, 'bgpkg3', 'bg-3\n')

            with tempfile.TemporaryDirectory() as keydir:
                keys = Path(keydir)
                shutil.copyfile(pub_key, keys / 'public-key.pem')
                verify_signed_apk_repo(host_apk, pkg_dir, keys)
                (pkg_dir / 'packages.adb').write_bytes(v1_adb_bytes)
                with self.assertRaisesRegex(RuntimeError, 'signed index does not match APK contents'):
                    verify_signed_apk_repo(host_apk, pkg_dir, keys)

    def test_config_flag_forwarding_and_native_flags_key_sync(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src = td_p / 'src'
            src.mkdir()
            custom_cfg = td_p / 'custom.config'
            base_cfg = (REPO_ROOT / 'configs/native-seed.config').read_text()
            custom_cfg.write_text(
                re.sub(
                    r'^CONFIG_TARGET_OPTIMIZATION=.*$',
                    'CONFIG_TARGET_OPTIMIZATION="-O0 -pipe"',
                    base_cfg,
                    flags=re.MULTILINE,
                )
            )

            # native-pkg --config must pass --config down to native-run and derive -O0 from custom.config.
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--repo', str(REPO_ROOT),
                    '--stage', 'm3-wave1-bootstrap',
                    '--config', str(custom_cfg),
                    '--src-dir', str(src),
                    '--extra-cflags=-DP6_TEST=1',
                    '--dry-run',
                    '--', '/usr/bin/true',
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(f'--config {custom_cfg.resolve()}', res.stdout)
            self.assertIn('-O0', res.stdout)
            self.assertNotIn('-Os', res.stdout)

            # Missing --config must fail closed in both native-pkg and native-run.
            missing = td_p / 'does-not-exist.config'
            res_pkg = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--repo', str(REPO_ROOT),
                    '--config', str(missing),
                    '--src-dir', str(src),
                    '--dry-run',
                    '--', '/usr/bin/true',
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_pkg.returncode, 2)
            self.assertIn('--config file does not exist', res_pkg.stderr)

            res_run = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-run.py'),
                    '--repo', str(REPO_ROOT),
                    '--config', str(missing),
                    '--dry-run',
                    '--', '/usr/bin/true',
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_run.returncode, 2)
            self.assertIn('--config file does not exist', res_run.stderr)

            # All CONFIG_* keys consumed by native_flags.py must match CONFIG_FLAG_KEYS and
            # NATIVE_GLOBAL_FLAG_CONFIG_VARS in include/native-package.mk.
            flags_src = (SCRIPTS_DIR / 'native_flags.py').read_text()
            used_keys = set(re.findall(r"'(CONFIG_[A-Z0-9_]+)'", flags_src)) - set(
                native_flags.FORBIDDEN_ENV_KEYS
            )
            self.assertEqual(used_keys, set(native_flags.CONFIG_FLAG_KEYS))
            mk_src = (REPO_ROOT / 'include/native-package.mk').read_text()
            for key in native_flags.CONFIG_FLAG_KEYS:
                self.assertIn(key, mk_src, f'{key} missing from include/native-package.mk')

    def test_core_tool_batches_use_distinct_runtime_closures(self) -> None:
        wave1 = set(WAVE1_ROOT_PACKAGES)
        wave2 = set(WAVE2_ROOT_PACKAGES)
        self.assertTrue({'bash', 'coreutils', 'zstd'} <= wave1)
        self.assertTrue({'perl', 'python3', 'ninja', 'cmake', 'meson'} <= wave2)
        self.assertFalse(wave1 & wave2)
        self.assertFalse((REPO_ROOT / 'native.mk').exists())

    def test_tool_batch_preserves_feature_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            metadata = work / '.packageinfo'
            metadata.write_text(
                'Source-Makefile: package/tar/Makefile\nPackage: tar\n'
                'Source-Native-Dev-Depends: PACKAGE_TAR_POSIX_ACL:libacl-dev '
                'PACKAGE_TAR_XATTR:libattr-dev\n'
                'Source-Makefile: package/acl/Makefile\nPackage: libacl-dev\n'
                'Source-Makefile: package/attr/Makefile\nPackage: libattr-dev\n'
                'Source-Makefile: package/tool/Makefile\nPackage: tool\n'
                'Package: engine\nNative-Dev-Depends: engine-headers\n'
                'Source-Makefile: package/other/Makefile\nPackage: other\n'
                'Source-Makefile: package/headers/Makefile\nPackage: engine-headers\n')
            sources = native_bootstrap.lookup_packageinfo_sources(metadata)
            profile = work / 'profile'
            projected = work / 'batch'
            for option, producer, disabled in (('POSIX_ACL', 'acl', 'XATTR'),
                                               ('XATTR', 'attr', 'POSIX_ACL')):
                with self.subTest(option=option):
                    profile.write_text(
                        'CONFIG_NATIVE_AMD64_KERNEL=y\nCONFIG_PACKAGE_other=m\n'
                        'CONFIG_PACKAGE_engine=y\n'
                        '# CONFIG_PACKAGE_tar is not set\n'
                        f'CONFIG_PACKAGE_TAR_{option}=y\n'
                        f'# CONFIG_PACKAGE_TAR_{disabled} is not set\n')
                    config = native_bootstrap.tool_batch_config(profile, sources)
                    self.assertNotIn('CONFIG_PACKAGE_other', config)
                    self.assertNotIn('# CONFIG_PACKAGE_tar ', config)
                    self.assertNotIn('CONFIG_PACKAGE_engine', config)
                    self.assertIn(f'# CONFIG_PACKAGE_TAR_{disabled} is not set', config)
                    projected.write_text(config)
                    graph = subprocess.check_output(
                        ['perl', SCRIPTS_DIR / 'package-metadata.pl', '--selective',
                         '--config', projected, '--extra-packages', 'tar tool', 'mk', metadata],
                        text=True)
                    self.assertIn(f'NATIVE_GRAPH_PACKAGES := lib{producer}-dev tar tool\n', graph)
                    self.assertIn(f'$(curdir)/tar/compile += $(curdir)/{producer}/compile\n', graph)

    def test_partial_m3_restore_keeps_wave1_tools_out_of_m1_scaffold(self) -> None:
        m2 = native_bootstrap.m2
        support = native_bootstrap.toolchain_packages.SUPPORT
        with tempfile.TemporaryDirectory() as td:
            scratch = Path(td)
            source, frozen, seed = scratch / 'repo', scratch / 'm2', scratch / 'seed'
            source.mkdir()
            (frozen / 'repo').mkdir(parents=True)
            core = [frozen / 'repo' / f'{name}-1-r1.apk' for name in m2.M2_ROOT_APKS]
            extra = [source / f'{name}-1-r1.apk' for name in support]
            for path in core + extra:
                path.touch()
            ledger = dict.fromkeys((*m2.M2_ROOT_APKS, *support))
            with mock.patch.object(native_bootstrap, 'read_producers_ledger', return_value=ledger), \
                    mock.patch.object(m2, 'assemble_and_index_repo') as assemble:
                args = REPO_ROOT, scratch, seed, frozen
                self.assertEqual(native_bootstrap.bootstrap_tool_repo(*args), source)
                assemble.assert_not_called()
                ledger['bash'] = {}
                (source / 'bash-1-r1.apk').touch()
                target = scratch / 'bootstrap-repo'
                self.assertEqual(native_bootstrap.bootstrap_tool_repo(*args), target)
                assemble.assert_called_once_with(REPO_ROOT, seed, target, core + extra,
                                                 scratch / 'logs/m3-bootstrap-repo.log')

    def test_empty_single_package_clean_skips_bootstrap(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / 'native'
            result = subprocess.run(
                ['make', '-C', str(REPO_ROOT), 'package/utils/jsonfilter/clean',
                 f'NATIVE_WORK_DIR={workspace}'], capture_output=True, text=True,
                timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(workspace.exists())

    def test_feed_scan_prepare_does_not_dispatch_to_native_build(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / 'native'
            result = subprocess.run(
                ['make', '-C', str(REPO_ROOT), 'prepare-mk', 'OPENWRT_BUILD=',
                 f'NATIVE_WORK_DIR={workspace}'], capture_output=True, text=True,
                timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(workspace.exists())

    def test_m2_activation_restores_only_changed_assets_and_retries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo, root, manifest, m2 = (base / name for name in ('repo', 'root', 'root.json', 'm2'))
            candidate = base / 'candidate'
            for directory in (repo, root, m2, candidate / 'repo', candidate / 'root', candidate / 'm2'):
                directory.mkdir(parents=True)
            apk_name = 'gcc-15.3.0-r19.apk'
            for path in (root / 'data', m2 / 'data', manifest, repo / 'packages.adb', repo / apk_name):
                path.write_text('old')
            (repo / 'unrelated.apk').write_text('keep')
            (candidate / 'root' / 'data').write_text('new')
            (candidate / 'm2' / 'data').write_text('new')
            (candidate / 'root.json').write_text('{}')
            (candidate / 'repo' / apk_name).write_text('new')
            work = base / 'work'
            receipts = native_bootstrap.toolchain_packages.RECEIPTS
            for directory, value in ((work, 'old'), (candidate, 'new')):
                (directory / receipts).parent.mkdir(parents=True)
                (directory / receipts).write_text(value)

            def entries(_, track):
                return [('gcc', candidate / 'repo' / apk_name, 'package/gcc')] if track == 'm2' else []

            def publish(_, destination, track, entries, keys, **kwargs):
                for _, apk, _ in entries:
                    (destination / apk.name).unlink()
                    shutil.copyfile(apk, destination / apk.name)
                (destination / 'packages.adb').unlink()
                (destination / 'packages.adb').write_text('new')

            original_replace = os.replace

            def fail_m2_switch(source, dest):
                if source == candidate / 'm2' and dest == m2:
                    raise OSError('injected M2 switch failure')
                original_replace(source, dest)

            arguments = (REPO_ROOT, repo, root, manifest, m2, candidate, base, candidate / 'm2', work)
            assets = (root / 'data', m2 / 'data', repo / 'packages.adb', repo / apk_name, work / receipts)
            with mock.patch.object(native_bootstrap, 'package_entries', entries), \
                 mock.patch.object(native_bootstrap, 'import_packages', publish):
                for fault, message in (
                    (mock.patch.object(native_bootstrap.os, 'replace', fail_m2_switch), 'injected M2 switch failure'),
                    (mock.patch.object(native_bootstrap, 'write_text_atomic', side_effect=OSError('receipt failure')),
                     'receipt failure'),
                ):
                    with fault, self.assertRaisesRegex(OSError, message):
                        native_bootstrap.activate(*arguments)
                    for path in (*assets, manifest):
                        self.assertEqual(path.read_text(), 'old')
                    for name in ('root', 'm2'):
                        (candidate / name).mkdir(exist_ok=True)
                        (candidate / name / 'data').write_text('new')
                    (candidate / 'root.json').write_text('{}')
                native_bootstrap.activate(*arguments)
            for path in assets:
                self.assertEqual(path.read_text(), 'new')
            self.assertEqual((repo / 'unrelated.apk').read_text(), 'keep')

    def test_m3_refresh_rollback_preserves_previous_root_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_dir = td_path / 'native-m3'
            m2_dir = td_path / 'native-m2'
            out_dir.mkdir()
            m2_dir.mkdir()

            # Create a sentinel existing seed-root-m3, repo, and m3-manifest.json.
            root_dir = out_dir / M3_ROOT_NAME
            repo_dir = out_dir / M3_REPO_NAME
            manifest_path = out_dir / M3_MANIFEST_NAME
            root_dir.mkdir()
            repo_dir.mkdir()
            (root_dir / 'sentinel.txt').write_text('old-gen\n')
            (repo_dir / 'sentinel.apk').write_text('old-apk\n')
            orig_manifest = {'stage': 'm3', 'generation_id': 'm3-0000000000000000'}
            manifest_path.write_text(json.dumps(orig_manifest) + '\n')

            # Attempting assemble_m3_root with missing M2 prerequisites must fail
            # without clobbering the existing seed-root-m3, repo, or m3-manifest.json.
            with self.assertRaises(RuntimeError):
                assemble_m3_root(
                    repo=REPO_ROOT,
                    m2_dir=m2_dir,
                    source_repo_dirs=[repo_dir],
                    output_dir=out_dir,
                    force=True,
                )

            self.assertEqual((root_dir / 'sentinel.txt').read_text(), 'old-gen\n')
            self.assertEqual((repo_dir / 'sentinel.apk').read_text(), 'old-apk\n')
            self.assertEqual(json.loads(manifest_path.read_text()), orig_manifest)

            # Verify is_m3_forbidden enforces Scheme A (no non-libc -dev, no M1/split legacy pkgs).
            self.assertTrue(is_m3_forbidden('libxml2-dev'))
            self.assertTrue(is_m3_forbidden('python3-dev'))
            self.assertTrue(is_m3_forbidden('libintl-full'))
            self.assertTrue(is_m3_forbidden('perlbase-file'))
            self.assertTrue(is_m3_forbidden('python3-light'))
            self.assertFalse(is_m3_forbidden('libc-dev'))
            self.assertFalse(is_m3_forbidden('python3'))
            self.assertFalse(is_m3_forbidden('cmake'))

    def test_m3_refresh_rolls_back_snapshot_and_retries(self) -> None:
        m2_dir = Path(os.environ.get('NATIVE_M2_DIR', REPO_ROOT / 'build_dir/native-m2'))
        source = Path(os.environ.get('NATIVE_REPO_DIR', REPO_ROOT / 'bin/systemd/packages/x86_64'))
        if not (source / 'packages.adb').is_file() or not (m2_dir / 'm2-manifest.json').is_file():
            if os.environ.get('NATIVE_REPO_DIR') or os.environ.get('NATIVE_M2_DIR'):
                self.fail(f'Missing selected signed M2/M3 repositories: {m2_dir}, {source}')
            self.skipTest('Need signed M2 and M3 repositories for refresh transaction test')
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            root = out_dir / M3_ROOT_NAME
            repo = out_dir / M3_REPO_NAME
            manifest = out_dir / M3_MANIFEST_NAME
            root.mkdir()
            repo.mkdir()
            (root / 'old-root').touch()
            (repo / 'old-repo').touch()
            manifest.write_text('{}\n')

            tools = out_dir / 'signed-tool-inputs'
            tools.mkdir()
            m2_names = {native_seed.apk_package_name(filename)
                        for filename in json.loads((m2_dir / 'm2-manifest.json').read_text())['apks']}
            for package in source.glob('*.apk'):
                if native_seed.apk_package_name(package.name) not in m2_names:
                    (tools / package.name).symlink_to(package.resolve())
            source = tools
            real_replace = os.replace
            for failed_step in ('backup-root', 'promote-manifest'):
                with self.subTest(failed_step=failed_step):
                    def fail_swap(src, dest):
                        if failed_step == 'backup-root' and src == root:
                            raise OSError('simulated backup failure')
                        if failed_step == 'promote-manifest' and dest == manifest:
                            raise OSError('simulated manifest promotion failure')
                        return real_replace(src, dest)

                    with mock.patch.object(os, 'replace', side_effect=fail_swap):
                        with self.assertRaisesRegex(OSError, 'simulated'):
                            assemble_m3_root(REPO_ROOT, m2_dir, [source], out_dir, force=True)
                    self.assertTrue((root / 'old-root').is_file())
                    self.assertTrue((repo / 'old-repo').is_file())
                    self.assertEqual(manifest.read_text(), '{}\n')
                    self.assertFalse(list(out_dir.glob('.m3-backup.*')))

            assemble_m3_root(REPO_ROOT, m2_dir, [source], out_dir, force=True)
            self.assertEqual(verify_m3_root(out_dir, m2_dir, REPO_ROOT), [])


if __name__ == '__main__':
    unittest.main()
