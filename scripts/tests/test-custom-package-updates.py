#!/usr/bin/env python3
"""Offline release, preservation and feeds integration tests."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from native_test import APK


TREE = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('custom_updates', TREE / 'scripts/update-custom-packages.py')
U = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(U)
PAYLOAD = b'\x1f\x8bfixture source archive'
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


class FixtureFetcher:
    def __init__(self):
        self.data = {}
        self.requests = []
        self.downloads = []

    def get(self, url):
        self.requests.append(url)
        value = self.data[url]
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, bytes) else json.dumps(value).encode()

    def json(self, url):
        return json.loads(self.get(url))

    def download(self, url, output):
        self.downloads.append(url)
        output.write_bytes(self.get(url))

    def git_tags(self, project):
        return self.json('git-tags:' + project)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='custom-update-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'source space'
        self.root.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'Custom update test')
        self.git('config', 'user.email', 'custom-update@localhost')
        (self.root / '.config').write_text('CONFIG_PACKAGE_fixture=y\n')
        (self.root / 'unrelated').write_text('original\n')
        self.entries = {}
        self.fetcher = FixtureFetcher()

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args])

    def recipe(self, name, version='1.2.3', literal=False):
        path = self.root / 'package/custom' / name / 'Makefile'
        path.parent.mkdir(parents=True)
        path.write_text(f'PKG_NAME:={name}\nPKG_VERSION:={version}\nPKG_RELEASE:=7\n'
                        f'PKG_SOURCE:={name}-' + (version if literal else '$(PKG_VERSION)') + '.tar.gz\n'
                        'PKG_SOURCE_URL:=https://upstream.test/releases/\nPKG_HASH:=' + 'a' * 64 + '\n'
                        '# retain packaging intent\nMESON_ARGS += -Dfeature=enabled\n')
        patches = path.parent / 'patches'
        patches.mkdir()
        (patches / '001-local-feature.patch').write_text('local patch bytes\n')
        self.entries[name] = {'provider': 'directory', 'policy': 'series',
            'index': 'https://upstream.test/releases/',
            'filename_pattern': name + r'-(?P<version>[0-9]+(?:\.[0-9]+)+)\.tar\.gz'}
        return path

    def releases(self, *names, version='1.2.4', digest=DIGEST):
        links = []
        for name in names:
            filename = f'{name}-{version}.tar.gz'
            links += [f'<a href="{filename}">{filename}</a>',
                      f'<a href="{filename}.sha256">sha256</a>']
            self.fetcher.data['https://upstream.test/releases/' + filename] = PAYLOAD
            self.fetcher.data['https://upstream.test/releases/' + filename + '.sha256'] = (
                digest + '  ' + filename + '\n').encode()
        previous = self.fetcher.data.get('https://upstream.test/releases/', b'')
        self.fetcher.data['https://upstream.test/releases/'] = previous + '\n'.join(links).encode()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture source')

    def updater(self, update=True, feed_groups=None):
        return U.Updater(self.root, self.entries, self.fetcher, update=update,
                         record=self.root / 'record' if update else None,
                         feed_groups=feed_groups)

    def execute(self, updater, selected=()):
        with redirect_stdout(io.StringIO()):
            return updater.execute(selected)

    def checkout_fixture(self):
        path = self.recipe('theme')
        # A real source checkout can contain conditional translation versions.
        path.write_text('PKG_VERSION:=3.1.0\nPKG_RELEASE:=7\n'
                        'ifneq ($(CONFIG_USE_APK),)\nPKG_PO_VERSION:=apk\n'
                        'else\nPKG_PO_VERSION:=ipk\nendif\n')
        upstream = self.root.parent / 'upstream'
        upstream.mkdir()
        def source(*args):
            return subprocess.check_output(['git', '-C', str(upstream), *args], stderr=subprocess.PIPE)
        source('init', '-q', '-b', 'master')
        source('config', 'user.name', 'Fixture')
        source('config', 'user.email', 'fixture@localhost')
        (upstream / 'Makefile').write_text(path.read_text())
        (upstream / 'theme.css').write_text('original\n')
        source('add', '.')
        source('commit', '-qm', 'upstream base')
        shutil.rmtree(path.parent)
        subprocess.run(['git', 'clone', '-q', upstream.as_uri(), str(path.parent)], check=True)
        subprocess.run(['git', '-C', str(path.parent), 'config', 'user.name', 'Fixture'], check=True)
        subprocess.run(['git', '-C', str(path.parent), 'config', 'user.email', 'fixture@localhost'], check=True)
        self.entries['theme'] = {'provider': 'git-checkout', 'url': upstream.as_uri(), 'branch': 'master'}
        return path, upstream, source

    def test_checkout_check_is_read_only_and_merge_preserves_local_history(self):
        path, upstream, source = self.checkout_fixture()
        nested = lambda *a: subprocess.check_output(['git', '-C', str(path.parent), *a])
        (path.parent / 'local').write_text('local feature\n')
        nested('add', 'local')
        nested('commit', '-qm', 'local feature')
        local_head = nested('rev-parse', 'HEAD')
        (path.parent / 'private').write_text('untracked private content\n')
        (upstream / 'theme.css').write_text('updated upstream\n')
        source('commit', '-qam', 'upstream update')
        readonly = self.updater(False)
        self.assertEqual(self.execute(readonly), 1)
        self.assertEqual(nested('rev-parse', 'HEAD'), local_head)
        updater = self.updater()
        self.assertEqual(self.execute(updater), 0)
        row = updater.report['packages']['theme']
        self.assertEqual(row['status'], 'updated')
        self.assertEqual(nested('rev-parse', row['backup_ref']), local_head)
        nested('merge-base', '--is-ancestor', local_head.decode().strip(), 'HEAD')
        self.assertEqual((path.parent / 'theme.css').read_text(), 'updated upstream\n')
        self.assertEqual((path.parent / 'local').read_text(), 'local feature\n')
        self.assertEqual((path.parent / 'private').read_text(), 'untracked private content\n')
        self.assertGreater(int(U.fields(path.read_text(), {'PKG_RELEASE'})['PKG_RELEASE']), 7)
        self.assertEqual(self.execute(self.updater(False)), 0)
        # A maintainer's uncommitted release bump blocks the next payload update.
        (upstream / 'theme.css').write_text('another update\n')
        source('commit', '-qam', 'next upstream update')
        with self.assertRaisesRegex(U.UpdateError, 'Local checkout changes'):
            self.execute(self.updater())

    def test_checkout_conflict_does_not_touch_worktree_or_index(self):
        path, upstream, source = self.checkout_fixture()
        nested = lambda *a: subprocess.check_output(['git', '-C', str(path.parent), *a])
        (path.parent / 'theme.css').write_text('local incompatible change\n')
        nested('commit', '-qam', 'local change')
        before = nested('rev-parse', 'HEAD')
        index = (path.parent / '.git/index').read_bytes()
        (upstream / 'theme.css').write_text('upstream incompatible change\n')
        source('commit', '-qam', 'upstream conflict')
        with self.assertRaisesRegex(U.UpdateError, 'manual conflict resolution'):
            self.execute(self.updater())
        self.assertEqual(nested('rev-parse', 'HEAD'), before)
        self.assertEqual((path.parent / '.git/index').read_bytes(), index)
        self.assertFalse((path.parent / '.git/MERGE_HEAD').exists())
        self.assertEqual((path.parent / 'theme.css').read_text(), 'local incompatible change\n')

    def test_checkout_untracked_collision_is_preserved(self):
        path, upstream, source = self.checkout_fixture()
        (path.parent / 'private').write_text('private content\n')
        (upstream / 'private').write_text('upstream content\n')
        source('add', 'private')
        source('commit', '-qm', 'new upstream file')
        with self.assertRaises(U.UpdateError):
            self.execute(self.updater())
        self.assertEqual((path.parent / 'private').read_text(), 'private content\n')
        self.assertFalse((path.parent / '.git/MERGE_HEAD').exists())

    def test_check_is_read_only_and_reports_numeric_version_order(self):
        path = self.recipe('fixture')
        self.releases('fixture', version='1.2.9')
        self.releases('fixture', version='1.2.10')
        self.releases('fixture', version='2.0.0')
        before = path.read_bytes()
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 1)
        row = updater.report['packages']['fixture']
        self.assertEqual(row['new_version'], '1.2.10')
        self.assertEqual(row['review_version'], '2.0.0')
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.fetcher.downloads)
        self.assertFalse((self.root / 'record').exists())

    def test_sourceforge_tracks_project_archives_across_release_layouts(self):
        for name, directory in [('trousers', '1.2.4'), ('traceroute', 'traceroute-1.2.4')]:
            with self.subTest(project=name):
                path = self.recipe(name)
                folder = directory.replace('1.2.4', '$(PKG_VERSION)')
                path.write_text(path.read_text().replace('https://upstream.test/releases/',
                                                         f'@SF/{name}/{name}/{folder}'))
                self.entries[name] = {'provider': 'sourceforge', 'project': name}
                rss = f'https://sourceforge.net/projects/{name}/rss?path=/{name}&limit=100'
                base = f'https://sourceforge.net/projects/{name}/files/{name}'
                self.fetcher.data[rss] = (
                    f'<rss><channel><item><link>{base}/{directory}/{name}-1.2.4.tar.gz/download</link></item>'
                    f'<item><link>{base}/{name}-1.2.5/README-1.2.5.txt/download</link></item>'
                    f'<item><link>{base}/1.2.6/{name}-1.2.6-rc1.tar.gz/download</link></item></channel></rss>'
                ).encode()
                check = self.updater(False)
                self.assertEqual(self.execute(check, [name]), 1)
                result = check.report['packages'][name]
                self.assertEqual(result['new_version'], '1.2.4')
                self.assertEqual(result['source'],
                                 f'https://downloads.sourceforge.net/project/{name}/{name}/{directory}/{name}-1.2.4.tar.gz')

    def test_fastfetch_stable_updates_upgrade_legacy_snapshot_versions(self):
        apk = APK
        if not apk.exists():
            self.skipTest('Build host apk first')
        source = (TREE / 'package/custom/fastfetch/Makefile').read_text()

        def package_version(recipe):
            metadata = '\n'.join(line for line in recipe.splitlines()
                                 if line.startswith(('PKG_VERSION:=', 'PKG_RELEASE:=')))
            package = recipe.split('define Package/fastfetch\n', 1)[1].split('\nendef', 1)[0]
            return subprocess.check_output(
                ['make', '-s', '-f', '-'], cwd=self.root,
                input=metadata + '\n' + package + '\nall:\n\t@echo "$(VERSION)"\n',
                text=True).strip()

        current = package_version(source)
        metadata = U.fields(source)
        self.assertEqual(current, '2026.06.28.' + metadata['PKG_VERSION'] + '-r' + metadata['PKG_RELEASE'])
        for previous in ('2.70.0-r1', *(f'2026.06.28~0e90f3a7-r{r}' for r in (1, 2, 3))):
            self.assertEqual(subprocess.check_output(
                [str(apk), 'version', '-t', previous, current], text=True).strip(), '<')
        # Use the actual feed updater and recipe to check future tag transitions.
        source = U.rewrite_recipe(source, '2.70.0', DIGEST)
        current = package_version(source)
        for version in ('2.70.1', '2.71.0', '2.100.0', '3.0.0'):
            source = U.rewrite_recipe(source, version, DIGEST)
            metadata = U.fields(source)
            self.assertEqual(metadata['PKG_VERSION'], version)
            self.assertEqual(metadata['PKG_SOURCE_URL_FILE'], '$(PKG_VERSION)')
            self.assertEqual(U.source_location(source)[0], f'fastfetch-{version}.tar.gz')
            following = package_version(source)
            subprocess.run([str(apk), 'version', '-c', following], check=True)
            self.assertEqual(subprocess.check_output(
                [str(apk), 'version', '-t', current, following], text=True).strip(), '<')
            current = following

    def test_update_preserves_patches_config_and_unrelated_staged_work(self):
        path = self.recipe('fixture', literal=True)
        self.commit()
        (self.root / 'unrelated').write_text('staged\n')
        self.git('add', 'unrelated')
        (self.root / 'unrelated').write_text('unstaged\n')
        (self.root / 'private').write_text('private\n')
        index = (self.root / '.git/index').read_bytes()
        old = path.read_text()
        self.releases('fixture', version='1.2.30')
        updater = self.updater()
        self.assertEqual(self.execute(updater), 0)
        text = path.read_text()
        self.assertIn('PKG_VERSION:=1.2.30\n', text)
        self.assertIn('PKG_SOURCE:=fixture-1.2.30.tar.gz\n', text)
        self.assertIn('PKG_HASH:=' + DIGEST, text)
        self.assertIn('PKG_RELEASE:=1\n', text)
        self.assertIn('MESON_ARGS += -Dfeature=enabled', text)
        self.assertEqual((path.parent / 'patches/001-local-feature.patch').read_text(), 'local patch bytes\n')
        self.assertEqual((self.root / '.config').read_text(), 'CONFIG_PACKAGE_fixture=y\n')
        self.assertEqual((self.root / '.git/index').read_bytes(), index)
        self.assertEqual((self.root / 'unrelated').read_text(), 'unstaged\n')
        self.assertEqual((self.root / 'private').read_text(), 'private\n')
        self.assertEqual((self.root / 'record/before/package/custom/fixture/Makefile').read_text(), old)

    def test_bad_digest_preserves_recipe(self):
        path = self.recipe('fixture')
        self.commit()
        self.releases('fixture', digest='b' * 64)
        before = path.read_bytes()
        with self.assertRaisesRegex(U.UpdateError, 'SHA256 mismatch'):
            self.execute(self.updater())
        self.assertEqual(path.read_bytes(), before)

    def test_assume_unchanged_does_not_hide_local_recipe_edits(self):
        path = self.recipe('fixture')
        self.commit()
        self.git('update-index', '--assume-unchanged', str(path.relative_to(self.root)))
        path.write_text(path.read_text() + '# hidden local edit\n')
        self.releases('fixture')
        before = path.read_bytes()
        with self.assertRaisesRegex(U.UpdateError, 'locally modified recipe'):
            self.execute(self.updater())
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.fetcher.downloads)

    def test_dirty_recipe_is_rejected_before_download(self):
        path = self.recipe('fixture')
        self.commit()
        path.write_text(path.read_text() + '# local work\n')
        self.releases('fixture')
        before = path.read_bytes()
        with self.assertRaisesRegex(U.UpdateError, 'Local recipe changes'):
            self.execute(self.updater())
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.fetcher.downloads)

    def test_no_downgrade_and_same_version_hash_change_requires_review(self):
        path = self.recipe('fixture')
        self.releases('fixture', version='1.2.2')
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 0)
        self.assertEqual(updater.report['packages']['fixture']['status'], 'ahead')
        self.releases('fixture', version='1.2.3')
        before = path.read_bytes()
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 2)
        self.assertIn('Same-version source digest', updater.report['packages']['fixture']['error'])
        self.assertEqual(path.read_bytes(), before)

    def test_unregistered_package_fails_without_network(self):
        self.recipe('fixture')
        self.entries.clear()
        with self.assertRaisesRegex(U.UpdateError, 'unregistered=fixture'):
            self.execute(self.updater(False))
        self.assertFalse(self.fetcher.requests)

    def test_followed_base_version_and_hash(self):
        path = self.recipe('binding')
        base = self.root / 'package/libs/base/Makefile'
        base.parent.mkdir(parents=True)
        base.write_text('PKG_VERSION:=1.3.1\nPKG_HASH:=' + DIGEST + '\n')
        self.entries['binding'] = {'provider': 'follow', 'recipe': 'package/libs/base/Makefile', 'same_source': True}
        self.commit()
        self.fetcher.data['https://upstream.test/releases/binding-1.3.1.tar.gz'] = PAYLOAD
        self.execute(self.updater())
        self.assertIn('PKG_VERSION:=1.3.1', path.read_text())
        self.assertEqual(base.read_text(), 'PKG_VERSION:=1.3.1\nPKG_HASH:=' + DIGEST + '\n')

    def linked_recipes(self):
        base, binding = self.recipe('base'), self.recipe('binding')
        self.entries['binding'] = {'provider': 'follow', 'recipe': 'package/custom/base/Makefile'}
        self.releases('base')
        self.fetcher.data['https://upstream.test/releases/binding-1.2.4.tar.gz'] = PAYLOAD
        self.commit()
        return base, binding

    def test_linked_group_selected_through_binding_updates_both(self):
        base, binding = self.linked_recipes()
        self.execute(self.updater(), ['binding'])
        self.assertIn('PKG_VERSION:=1.2.4', base.read_text())
        self.assertIn('PKG_VERSION:=1.2.4', binding.read_text())

    def test_linked_group_download_failure_writes_neither_recipe(self):
        base, binding = self.linked_recipes()
        old = [p.read_bytes() for p in (base, binding)]
        self.fetcher.data['https://upstream.test/releases/binding-1.2.4.tar.gz'] = U.UpdateError('offline')
        with self.assertRaisesRegex(U.UpdateError, 'offline'):
            self.execute(self.updater())
        self.assertEqual([p.read_bytes() for p in (base, binding)], old)

    def test_linked_group_rename_failure_restores_only_this_group(self):
        base, binding = self.linked_recipes()
        old = [p.read_bytes() for p in (base, binding)]
        replace = Path.replace
        def fail_second(path, target):
            if Path(target) == binding and path.name.startswith('Makefile.update.'):
                raise OSError('fixture rename failed')
            return replace(path, target)
        with patch.object(Path, 'replace', fail_second):
            with self.assertRaisesRegex(OSError, 'fixture rename failed'):
                self.execute(self.updater())
        self.assertEqual([p.read_bytes() for p in (base, binding)], old)
        self.assertFalse(list(self.root.rglob('Makefile.update.*')))

    def test_first_failure_keeps_completed_group_and_skips_later_group(self):
        paths = [self.recipe(n) for n in ('a', 'b', 'c')]
        self.commit()
        self.releases('a', 'c')
        self.releases('b', digest='b' * 64)
        updater = self.updater()
        with self.assertRaisesRegex(U.UpdateError, 'SHA256 mismatch'):
            self.execute(updater)
        self.assertIn('PKG_VERSION:=1.2.4', paths[0].read_text())
        self.assertIn('PKG_VERSION:=1.2.3', paths[1].read_text())
        self.assertIn('PKG_VERSION:=1.2.3', paths[2].read_text())
        self.assertEqual(updater.report['status'], 'failed')
        self.assertNotIn('c', updater.report['packages'])

    def test_special_archive_version_and_filename_override(self):
        text = ('PKG_NAME:=xorriso\nPKG_VERSION:=1.5.8_p2\nPKG_RELEASE:=3\nPKG_HASH:=' + 'a' * 64 + '\n'
                'PKG_SOURCE:=xorriso-1.5.8.pl02.tar.gz\nPKG_SOURCE_URL:=https://upstream.test/\n'
                'PKG_BUILD_DIR:=$(BUILD_DIR)/xorriso-1.5.8\n')
        updated = U.rewrite_recipe(text, '1.5.10_p3', DIGEST)
        self.assertIn('xorriso-1.5.10.pl03.tar.gz', updated)
        self.assertIn('$(BUILD_DIR)/xorriso-1.5.10\n', updated)
        self.assertEqual(U.package_version('1.5.10.pl03'), '1.5.10_p3')
        self.assertEqual(U.source_location(updated)[1], 'https://upstream.test/xorriso-1.5.10.pl03.tar.gz')
        text = ('PKG_NAME:=fixture\nPKG_VERSION:=1.2.3\nPKG_SOURCE:=fixture-$(PKG_VERSION).tar.gz\n'
                'PKG_SOURCE_URL:=https://codeload.github.com/owner/repo/tar.gz/v$(PKG_VERSION)?\n')
        self.assertEqual(U.source_location(text)[1], 'https://codeload.github.com/owner/repo/tar.gz/v1.2.3')

    def test_directory_and_unsupported_metadata_fail_closed(self):
        self.fetcher.data['https://upstream.test/'] = b'<html>login required</html>'
        with self.assertRaisesRegex(U.UpdateError, 'No recognizable'):
            U.catalog({'provider': 'directory', 'index': 'https://upstream.test/',
                       'filename_pattern': 'fixture-(?P<version>[0-9.]+).tar.gz'}, self.fetcher)
        with self.assertRaisesRegex(U.UpdateError, 'Duplicate metadata'):
            U.fields('PKG_VERSION:=1\nPKG_VERSION:=2\n')

    def test_pypi_excludes_yanked_and_prerelease_files(self):
        url = 'https://pypi.org/simple/pycairo/?format=application/vnd.pypi.simple.v1+json'
        self.fetcher.data[url] = {'files': [
            {'filename': 'pycairo-1.2.4.tar.gz', 'hashes': {'sha256': DIGEST}},
            {'filename': 'pycairo-1.2.5.tar.gz', 'yanked': True},
            {'filename': 'pycairo-1.2.8.tar.gz', 'yanked': ''},
            {'filename': 'pycairo-1.2.6rc1.tar.gz'}, {'filename': 'pycairo-1.2.7.whl'}]}
        releases = U.catalog({'provider': 'pypi', 'project': 'pycairo'}, self.fetcher)
        self.assertEqual(set(releases), {'1.2.4'})

    def test_pypi_inherited_source_fields_need_no_literal_url(self):
        path = self.recipe('pycairo')
        text = path.read_text()
        text = '\n'.join(line for line in text.splitlines() if not line.startswith(('PKG_SOURCE:=', 'PKG_SOURCE_URL:='))) + '\n'
        path.write_text(text + 'PYPI_NAME:=pycairo\n')
        self.entries['pycairo'] = {'provider': 'pypi', 'project': 'pycairo'}
        self.fetcher.data['https://pypi.org/simple/pycairo/?format=application/vnd.pypi.simple.v1+json'] = {
            'files': [{'filename': 'pycairo-1.2.3.tar.gz', 'hashes': {'sha256': 'a' * 64}}]}
        self.assertEqual(self.execute(self.updater(False)), 0)

    def test_followed_base_change_during_download_blocks_group_write(self):
        path = self.recipe('binding')
        base = self.root / 'package/libs/base/Makefile'
        base.parent.mkdir(parents=True)
        base.write_text('PKG_VERSION:=1.2.4\nPKG_HASH:=' + DIGEST + '\n')
        self.entries['binding'] = {'provider': 'follow', 'recipe': 'package/libs/base/Makefile', 'same_source': True}
        self.commit()
        self.fetcher.data['https://upstream.test/releases/binding-1.2.4.tar.gz'] = PAYLOAD
        original = path.read_bytes()
        download = self.fetcher.download
        def changed_source(url, output):
            download(url, output)
            base.write_text('PKG_VERSION:=1.2.5\nPKG_HASH:=' + DIGEST + '\n')
        with patch.object(self.fetcher, 'download', changed_source):
            with self.assertRaisesRegex(U.UpdateError, 'Followed recipe changed'):
                self.execute(self.updater())
        self.assertEqual(path.read_bytes(), original)

    def github_tags(self, *tags):
        self.fetcher.data['git-tags:owner/repo'] = [{'name': tag, 'object': '1' * 40} for tag in tags]

    def test_github_tags_use_no_rest_api_requests(self):
        self.github_tags('v1.2.4', 'v1.2.5', 'v1.2.6rc1')
        self.assertEqual(set(U.catalog({'provider': 'github', 'project': 'owner/repo'}, self.fetcher)),
                         {'1.2.4', '1.2.5'})
        self.assertEqual(self.fetcher.requests, ['git-tags:owner/repo'])

    def github_recipe(self):
        self.recipe('fixture')
        self.entries['fixture'] = {'provider': 'github', 'catalog': 'releases',
                                   'project': 'owner/repo', 'policy': 'series'}

    def test_existing_github_release_uses_no_api_quota(self):
        self.github_recipe()
        self.github_tags('v1.2.3', 'v1.2.2', 'v1.1.9')
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 0)
        self.assertEqual(updater.report['packages']['fixture']['new_version'], '1.2.3')
        self.assertEqual(self.fetcher.requests, ['git-tags:owner/repo'])

    def test_github_reviews_only_published_stable_branches(self):
        self.github_recipe()
        self.github_tags('v1.2.3', 'v1.3.0', 'v1.4.0', 'v1.4.1', 'v2.0.0')
        url = 'https://api.github.com/repos/owner/repo/releases/tags/'
        self.fetcher.data[url + 'v2.0.0'] = {'tag_name': 'v2.0.0', 'draft': False, 'prerelease': True}
        self.fetcher.data[url + 'v1.4.1'] = {'tag_name': 'v1.4.1', 'draft': True, 'prerelease': False}
        self.fetcher.data[url + 'v1.4.0'] = U.FetchError('Not found', 404)
        self.fetcher.data[url + 'v1.3.0'] = {'tag_name': 'v1.3.0', 'draft': False, 'prerelease': False}
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 1)
        row = updater.report['packages']['fixture']
        self.assertEqual((row['new_version'], row['review_version']), ('1.2.3', '1.3.0'))
        self.assertFalse(self.fetcher.downloads)

    def test_github_unpublished_branch_alone_needs_no_review(self):
        self.github_recipe()
        self.github_tags('v1.2.3', 'v1.3.0')
        url = 'https://api.github.com/repos/owner/repo/releases/tags/v1.3.0'
        self.fetcher.data[url] = U.FetchError('Not found', 404)
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 0)
        self.assertNotIn('review_version', updater.report['packages']['fixture'])

    def test_live_registry_rejects_historical_and_development_tags(self):
        packages = json.loads((TREE / 'configs/custom-package-updates.json').read_text())['packages']
        for name, stable, excluded in (
                ('intel-media-driver', 'intel-media-26.3.5', 'intel-media-600.0132'),
                ('libibus', '1.5.35', '20080901'),
                ('flatpak', '1.18.6', '1.19.4')):
            with self.subTest(name=name):
                entry = packages[name]
                self.assertEqual(entry['catalog'], 'releases')
                self.assertIsNotNone(U.stable_tag(stable, entry['tag_pattern']))
                self.assertIsNone(U.stable_tag(excluded, entry['tag_pattern']))

    def test_new_github_releases_filter_draft_prerelease_and_unpublished_tags(self):
        self.github_recipe()
        self.github_tags('v1.2.3', 'v1.2.4', 'v1.2.7', 'v1.2.8', 'v1.2.9')
        url = 'https://api.github.com/repos/owner/repo/releases/tags/'
        self.fetcher.data[url + 'v1.2.9'] = {'tag_name': 'v1.2.9', 'draft': False, 'prerelease': True}
        self.fetcher.data[url + 'v1.2.8'] = {'tag_name': 'v1.2.8', 'draft': True, 'prerelease': False}
        self.fetcher.data[url + 'v1.2.7'] = U.FetchError('Not found', 404)
        self.fetcher.data[url + 'v1.2.4'] = {'tag_name': 'v1.2.4', 'draft': False, 'prerelease': False,
            'assets': [{'name': 'fixture-1.2.4.tar.gz', 'digest': 'sha256:' + DIGEST}]}
        updater = self.updater(False)
        self.execute(updater)
        self.assertEqual(updater.report['packages']['fixture']['new_version'], '1.2.4')
        self.assertNotIn(url + 'v1.2.3', self.fetcher.requests)

    def test_new_github_release_api_error_is_not_silently_ignored(self):
        self.github_recipe()
        self.github_tags('v1.2.3', 'v1.2.4')
        self.fetcher.data['https://api.github.com/repos/owner/repo/releases/tags/v1.2.4'] = U.FetchError('quota exhausted', 403)
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 2)
        self.assertIn('quota exhausted', updater.report['packages']['fixture']['error'])
        self.assertEqual(updater.report['status'], 'failed')

    def companion_fixture(self, web_digest=None, include_web=True):
        path = self.root / 'package/custom/dash/Makefile'
        path.parent.mkdir(parents=True)
        path.write_text('PKG_NAME:=dash\nPKG_VERSION:=1.2.3\nPKG_RELEASE:=4\n'
                        'PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-full-src.zip\n'
                        'PKG_SOURCE_URL:=https://github.com/owner/repo/releases/download/v$(PKG_VERSION)/\n'
                        'PKG_SOURCE_URL_FILE:=dash-full-src.zip\n'
                        'PKG_HASH:=' + 'a' * 64 + '\n'
                        'DASH_WEB_HASH:=' + 'c' * 64 + '\n')
        self.entries['dash'] = {'provider': 'github', 'catalog': 'releases', 'project': 'owner/repo',
                                'policy': 'stable', 'companion_assets': {'DASH_WEB_HASH': 'web.zip'}}
        self.github_tags('v1.2.3', 'v1.3.0')
        source, web = b'PK\x03\x04full source', b'PK\x03\x04web dist'
        base = 'https://github.com/owner/repo/releases/download/v1.3.0/'
        assets = [{'name': 'dash-full-src.zip', 'digest': 'sha256:' + hashlib.sha256(source).hexdigest(),
                   'browser_download_url': base + 'dash-full-src.zip'}]
        if include_web:
            assets.append({'name': 'web.zip', 'digest': 'sha256:' + (web_digest or hashlib.sha256(web).hexdigest()),
                           'browser_download_url': base + 'web.zip'})
        self.fetcher.data['https://api.github.com/repos/owner/repo/releases/tags/v1.3.0'] = {
            'tag_name': 'v1.3.0', 'draft': False, 'prerelease': False, 'assets': assets}
        self.fetcher.data[base + 'dash-full-src.zip'] = source
        self.fetcher.data[base + 'web.zip'] = web
        self.commit()
        return path, hashlib.sha256(source).hexdigest(), hashlib.sha256(web).hexdigest()

    def test_companion_release_asset_hash_follows_the_release(self):
        path, source, web = self.companion_fixture()
        updater = self.updater()
        self.execute(updater)
        text = path.read_text()
        self.assertIn('PKG_VERSION:=1.3.0\nPKG_RELEASE:=1\n', text)
        self.assertIn('PKG_HASH:=' + source + '\n', text)
        self.assertIn('DASH_WEB_HASH:=' + web + '\n', text)
        self.assertEqual(U.source_location(text),
                         ('dash-1.3.0-full-src.zip',
                          'https://github.com/owner/repo/releases/download/v1.3.0/dash-full-src.zip'))
        self.assertEqual(updater.report['packages']['dash']['companion_assets'],
                         {'DASH_WEB_HASH': {'asset': 'web.zip', 'sha256': web}})
        self.assertIn('https://github.com/owner/repo/releases/download/v1.3.0/web.zip', self.fetcher.downloads)

    def test_companion_asset_check_is_read_only(self):
        path, _, web = self.companion_fixture()
        original = path.read_text()
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 1)
        self.assertEqual(path.read_text(), original)
        self.assertEqual(self.fetcher.downloads, [])
        self.assertEqual(updater.report['packages']['dash']['companion_assets']['DASH_WEB_HASH']['sha256'], web)

    def test_companion_asset_digest_mismatch_preserves_recipe(self):
        path, _, _ = self.companion_fixture(web_digest='d' * 64)
        original = path.read_text()
        with self.assertRaisesRegex(U.UpdateError, 'Companion asset SHA256 mismatch'):
            self.execute(self.updater())
        self.assertEqual(path.read_text(), original)

    def test_missing_companion_asset_fails_closed(self):
        path, _, _ = self.companion_fixture(include_web=False)
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 2)
        self.assertIn('Companion asset without SHA256 digest', updater.report['packages']['dash']['error'])

    def test_git_tag_listing_is_non_mutating_and_cached(self):
        output = '1' * 40 + '\trefs/tags/v1.2.4\n'
        response = subprocess.CompletedProcess([], 0, stdout=output, stderr='')
        fetcher = U.Fetcher()
        with patch.object(U.subprocess, 'run', return_value=response) as run:
            self.assertEqual(fetcher.git_tags('owner/repo'), [{'name': 'v1.2.4', 'object': '1' * 40}])
            fetcher.git_tags('owner/repo')
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0],
                         ['git', 'ls-remote', '--tags', '--refs', 'https://github.com/owner/repo.git'])
        self.assertEqual(run.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'], '0')

    def test_rate_limit_diagnostic_and_token_not_in_argv(self):
        def quota_response(command, **kwargs):
            self.assertNotIn('fixture-private-token', repr(command))
            self.assertEqual(kwargs['input'], b'Authorization: Bearer fixture-private-token\n')
            Path(command[command.index('--dump-header') + 1]).write_text(
                'HTTP/2 403\nx-ratelimit-remaining: 0\nx-ratelimit-reset: 1792339723\n')
            Path(command[command.index('--output') + 1]).write_text('{"message":"quota"}')
            return subprocess.CompletedProcess(command, 22, stdout=b'403', stderr=b'curl: HTTP 403')
        with patch.dict(os.environ, GH_TOKEN='fixture-private-token'), patch.object(U.subprocess, 'run', quota_response):
            with self.assertRaisesRegex(U.FetchError, 'rate limit exhausted; retry after') as caught:
                U.Fetcher().get('https://api.github.com/repos/owner/repo/releases/tags/v1.2.4')
        self.assertEqual(caught.exception.status, 403)
        self.assertNotIn('fixture-private-token', str(caught.exception))

    def test_token_is_never_sent_to_archive_host(self):
        def archive_response(command, **kwargs):
            self.assertIsNone(kwargs['input'])
            self.assertNotIn('--header', command)
            Path(command[command.index('--output') + 1]).write_bytes(PAYLOAD)
            return subprocess.CompletedProcess(command, 0, stdout=b'200', stderr=b'')
        with patch.dict(os.environ, GH_TOKEN='fixture-private-token'), patch.object(U.subprocess, 'run', archive_response):
            self.assertEqual(U.Fetcher().get('https://upstream.test/source.tar.gz'), PAYLOAD)

    def test_node_stays_in_current_lts_major(self):
        path = self.recipe('node', '24.1.0')
        self.entries['node'] = {'provider': 'node', 'policy': 'major'}
        self.fetcher.data['https://nodejs.org/dist/index.json'] = [
            {'version': 'v26.1.0', 'lts': 'New', 'files': ['linux-x64']},
            {'version': 'v25.2.0', 'lts': False, 'files': ['linux-x64']},
            {'version': 'v24.2.0', 'lts': 'Old', 'files': ['linux-x64']}]
        self.fetcher.data['https://nodejs.org/dist/v24.2.0/SHASUMS256.txt'] = (DIGEST + '  node-24.2.0.tar.gz\n').encode()
        updater = self.updater(False)
        self.execute(updater)
        self.assertEqual(updater.report['packages']['node']['new_version'], '24.2.0')
        self.assertEqual(updater.report['packages']['node']['review_version'], '26.1.0')
        self.assertIn('PKG_VERSION:=24.1.0', path.read_text())

    def test_firefox_selects_packaged_esr_major(self):
        self.recipe('firefox', '153.4.0esr')
        self.entries['firefox'] = {'provider': 'firefox', 'policy': 'major'}
        self.fetcher.data['https://product-details.mozilla.org/1.0/firefox_versions.json'] = {
            'FIREFOX_ESR': '153.5.0esr', 'FIREFOX_ESR_NEXT': '154.0.0esr'}
        self.fetcher.data['https://archive.mozilla.org/pub/firefox/releases/153.5.0esr/SHA256SUMS'] = (
            DIGEST + '  linux-x86_64/zh-CN/firefox-153.5.0esr.tar.xz\n' +
            'b' * 64 + '  linux-x86_64/en-US/firefox-153.5.0esr.tar.xz\n').encode()
        updater = self.updater(False)
        self.execute(updater)
        self.assertEqual(updater.report['packages']['firefox']['new_version'], '153.5.0esr')

    CHROME_INDEX = 'https://dl.google.com/linux/chrome/deb/dists/stable/main/binary-amd64/Packages'

    def chrome_recipe(self):
        path = self.root / 'package/custom/chrome/Makefile'
        path.parent.mkdir(parents=True)
        path.write_text('PKG_NAME:=chrome\nPKG_VERSION:=157.0.8103.78\nPKG_RELEASE:=2\n'
                        'PKG_SOURCE:=google-chrome-stable_$(PKG_VERSION)-1_amd64.deb\n'
                        'PKG_SOURCE_URL:=https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/\n'
                        'PKG_HASH:=' + 'a' * 64 + '\n')
        self.entries['chrome'] = {'provider': 'chrome', 'policy': 'stable', 'channel': 'stable'}
        return path

    def chrome_index(self, version, digest, package='google-chrome-stable'):
        return (f'Package: {package}\nVersion: {version}-1\n'
                f'Filename: pool/main/g/{package}/{package}_{version}-1_amd64.deb\n'
                f'SHA256: {digest.upper()}\n')

    def test_chrome_tracks_newest_stable_major_and_verifies_index_digest(self):
        path = self.chrome_recipe()
        payload = b'!<arch>\nfixture chrome archive'
        digest = hashlib.sha256(payload).hexdigest()
        self.fetcher.data[self.CHROME_INDEX] = (
            self.chrome_index('159.0.8154.6', 'b' * 64, 'google-chrome-beta') + '\n' +
            self.chrome_index('158.0.8120.4', digest)).encode()
        self.fetcher.data['https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/'
                          'google-chrome-stable_158.0.8120.4-1_amd64.deb'] = payload
        self.commit()
        updater = self.updater()
        self.execute(updater)
        text = path.read_text()
        self.assertIn('PKG_VERSION:=158.0.8120.4\n', text)
        self.assertIn('PKG_RELEASE:=1\n', text)
        self.assertIn('PKG_HASH:=' + digest, text)
        self.assertIn('PKG_SOURCE:=google-chrome-stable_$(PKG_VERSION)-1_amd64.deb\n', text)
        self.assertEqual(updater.report['packages']['chrome']['verification'], 'upstream-sha256')

    def test_chrome_rejects_mismatched_archive_and_unexpected_revision(self):
        path = self.chrome_recipe()
        self.fetcher.data[self.CHROME_INDEX] = self.chrome_index('158.0.8120.4', 'c' * 64).encode()
        self.fetcher.data['https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/'
                          'google-chrome-stable_158.0.8120.4-1_amd64.deb'] = b'!<arch>\nother bytes'
        self.commit()
        with self.assertRaisesRegex(U.UpdateError, 'SHA256 mismatch'):
            self.execute(self.updater())
        self.assertIn('PKG_VERSION:=157.0.8103.78\n', path.read_text())
        self.fetcher.data[self.CHROME_INDEX] = self.chrome_index('158.0.8120.4', 'c' * 64).replace(
            '-1\n', '-2\n', 1).encode()
        with self.assertRaisesRegex(U.UpdateError, 'Unexpected Chrome package entry'):
            U.catalog(self.entries['chrome'], self.fetcher)

    def test_source_relocation_keeps_pinned_digest_and_release(self):
        path = self.recipe('fixture')
        path.write_text(path.read_text().replace('a' * 64, DIGEST))
        self.entries['fixture']['source_url'] = 'https://new-upstream.test/v{version}/'
        self.releases('fixture', version='1.2.3')
        self.fetcher.data['https://new-upstream.test/v1.2.3/fixture-1.2.3.tar.gz'] = PAYLOAD
        self.commit()
        updater = self.updater()
        self.execute(updater)
        self.assertIn('PKG_RELEASE:=7\n', path.read_text())
        self.assertIn('PKG_HASH:=' + DIGEST, path.read_text())
        self.assertIn('PKG_SOURCE_URL:=https://new-upstream.test/v1.2.3/', path.read_text())
        self.assertTrue(updater.report['packages']['fixture']['source_relocation'])

    def test_gitlab_release_tags_and_development_archive_filter(self):
        url = 'https://gitlab.com/api/v4/projects/owner%2Frepo/releases?per_page=100&page=1'
        self.fetcher.data[url] = [{'tag_name': 'v1.2.4'}, {'tag_name': 'v1.2.5rc1'}]
        self.assertEqual(set(U.catalog({'provider': 'gitlab', 'host': 'https://gitlab.com',
            'project': 'owner/repo', 'catalog': 'releases'}, self.fetcher)), {'1.2.4'})
        self.releases('fixture', version='1.2.4')
        self.releases('fixture', version='1.2.5')
        entry = {'provider': 'directory', 'index': 'https://upstream.test/releases/',
                 'filename_pattern': r'fixture-(?P<version>[0-9.]+)\.tar\.gz',
                 'stable_pattern': r'[0-9]+\.[0-9]+\.[0-9]*[02468]'}
        self.assertEqual(set(U.catalog(entry, self.fetcher)), {'1.2.4'})
        self.releases('fixture', version='1.2.99.1')
        entry['stable_pattern'] = r'(?!.*\.99(?:\.|$))[0-9]+(?:\.[0-9]+)*'
        self.assertEqual(set(U.catalog(entry, self.fetcher)), {'1.2.4', '1.2.5'})

    def snapshot_recipe(self):
        path = self.recipe('fixture', version='2026.09.25')
        path.write_text(path.read_text().replace(
            'PKG_SOURCE:=fixture-$(PKG_VERSION).tar.gz',
            'PKG_SOURCE_VERSION:=2026_09_25.df90211\n'
            'PKG_SOURCE:=fixture-$(PKG_SOURCE_VERSION).tar.gz'))
        self.entries['fixture'].update(policy='stable', filename_pattern=
            r'fixture-(?P<source_version>(?P<version>[0-9]{4}_[0-9]{2}_[0-9]{2})\.[0-9a-f]{7,40})\.tar\.gz')
        return path

    def snapshot_release(self, tag):
        filename = 'fixture-' + tag + '.tar.gz'
        url = 'https://upstream.test/releases/'
        self.fetcher.data[url] = self.fetcher.data.get(url, b'') + (
            f'<a href="{filename}">{filename}</a>').encode()
        self.fetcher.data[url + filename] = PAYLOAD

    def test_date_snapshot_updates_version_tag_source_and_hash_together(self):
        path = self.snapshot_recipe()
        self.snapshot_release('2026_09_25.df90211')
        self.snapshot_release('2026_09_25.abcdef0')
        self.snapshot_release('2026_10_02.cba3570')
        self.commit()
        updater = self.updater()
        self.execute(updater)
        metadata = U.fields(path.read_text())
        self.assertEqual(metadata['PKG_VERSION'], '2026.10.02')
        self.assertEqual(metadata['PKG_SOURCE_VERSION'], '2026_10_02.cba3570')
        self.assertEqual(metadata['PKG_RELEASE'], '1')
        self.assertEqual(metadata['PKG_HASH'], DIGEST)
        self.assertEqual(self.fetcher.downloads,
                         ['https://upstream.test/releases/fixture-2026_10_02.cba3570.tar.gz'])
        self.assertIn('MESON_ARGS += -Dfeature=enabled', path.read_text())

    def test_date_snapshot_rejects_ambiguous_and_replaced_tags(self):
        path = self.snapshot_recipe()
        before = path.read_bytes()
        self.snapshot_release('2026_09_25.df90211')
        self.snapshot_release('2026_09_25.abcdef0')
        with self.assertRaisesRegex(U.UpdateError, 'Ambiguous source snapshots'):
            self.execute(self.updater())
        self.fetcher.data['https://upstream.test/releases/'] = b''
        self.snapshot_release('2026_09_25.abcdef0')
        with self.assertRaisesRegex(U.UpdateError, 'Same-version source snapshot changed'):
            self.execute(self.updater())
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.fetcher.downloads)

    def test_date_snapshot_retains_local_recipe_changes(self):
        path = self.snapshot_recipe()
        self.commit()
        path.write_text(path.read_text() + '# local packaging edit\n')
        before = path.read_bytes()
        self.snapshot_release('2026_10_02.cba3570')
        with self.assertRaisesRegex(U.UpdateError, 'Local recipe changes block updating'):
            self.execute(self.updater())
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.fetcher.downloads)

    def test_versioned_directory_with_group_follow_updates_atomically(self):
        xz_payload = b'\xfd7zXZ\x00fixture xz archive'
        xz_digest = hashlib.sha256(xz_payload).hexdigest()
        ecm = self.root / 'package/custom/extra-cmake-modules/Makefile'
        ecm.parent.mkdir(parents=True)
        ecm.write_text(
            'PKG_NAME:=extra-cmake-modules\nPKG_VERSION:=6.20.0\nPKG_RELEASE:=1\n'
            'PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz\n'
            'PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.20/\n'
            'PKG_HASH:=' + 'a' * 64 + '\n')
        kf6 = self.root / 'package/custom/kf6-kcoreaddons/Makefile'
        kf6.parent.mkdir(parents=True)
        kf6.write_text(
            'PKG_NAME:=kf6-kcoreaddons\nPKG_VERSION:=6.20.0\nPKG_RELEASE:=2\n'
            'PKG_SOURCE:=kcoreaddons-$(PKG_VERSION).tar.xz\n'
            'PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.20/\n'
            'PKG_HASH:=' + 'a' * 64 + '\n')
        self.entries['extra-cmake-modules'] = {
            'provider': 'directory',
            'policy': 'major',
            'index': 'https://download.kde.org/stable/frameworks/',
            'version_dir_pattern': r'[0-9]+\.[0-9]+',
            'filename_pattern': r'extra\-cmake\-modules\-(?P<version>[0-9]+(?:\.[0-9]+)*)\.tar\.xz',
        }
        self.entries['kf6-kcoreaddons'] = {
            'provider': 'follow',
            'recipe': 'package/custom/extra-cmake-modules/Makefile',
        }
        self.fetcher.data['https://download.kde.org/stable/frameworks/'] = (
            b'<a href="6.20/">6.20/</a><a href="6.21/">6.21/</a><a href="7.0/">7.0/</a>')
        self.fetcher.data['https://download.kde.org/stable/frameworks/6.21/'] = (
            b'<a href="extra-cmake-modules-6.21.0.tar.xz">ecm</a>')
        self.fetcher.data['https://download.kde.org/stable/frameworks/6.21/extra-cmake-modules-6.21.0.tar.xz'] = xz_payload
        self.fetcher.data['https://download.kde.org/stable/frameworks/6.21/kcoreaddons-6.21.0.tar.xz'] = xz_payload
        self.commit()
        updater = self.updater()
        self.assertEqual(self.execute(updater), 0)
        self.assertIn('PKG_VERSION:=6.21.0\n', ecm.read_text())
        self.assertIn('PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.21/\n', ecm.read_text())
        self.assertIn('PKG_HASH:=' + xz_digest + '\n', ecm.read_text())
        self.assertIn('PKG_VERSION:=6.21.0\n', kf6.read_text())
        self.assertIn('PKG_SOURCE_URL:=https://download.kde.org/stable/frameworks/6.21/\n', kf6.read_text())
        self.assertIn('PKG_RELEASE:=1\n', kf6.read_text())
        self.assertEqual(updater.report['packages']['extra-cmake-modules']['review_version'], '7.0')
        # Only the highest in-branch directory should be fetched, not older 6.20/ or out-of-branch 7.0/.
        self.assertNotIn('https://download.kde.org/stable/frameworks/6.20/', self.fetcher.requests)
        self.assertNotIn('https://download.kde.org/stable/frameworks/7.0/', self.fetcher.requests)

    def test_versioned_directory_with_subdir_and_qt_follow_default_assignment(self):
        xz_payload = b'\xfd7zXZ\x00fixture xz archive'
        xz_digest = hashlib.sha256(xz_payload).hexdigest()
        konsole = self.root / 'package/custom/konsole/Makefile'
        konsole.parent.mkdir(parents=True)
        konsole.write_text(
            'PKG_NAME:=konsole\nPKG_VERSION:=26.08.3\nPKG_RELEASE:=2\n'
            'PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION).tar.xz\n'
            'PKG_SOURCE_URL:=https://download.kde.org/stable/release-service/26.08.3/src/\n'
            'PKG_HASH:=' + 'a' * 64 + '\n')
        self.entries['konsole'] = {
            'provider': 'directory',
            'policy': 'stable',
            'index': 'https://download.kde.org/stable/release-service/',
            'version_dir_pattern': r'[0-9]+\.[0-9]+\.[0-9]+',
            'subdir': 'src/',
            'filename_pattern': r'konsole\-(?P<version>[0-9]+(?:\.[0-9]+)*)\.tar\.xz',
        }
        self.fetcher.data['https://download.kde.org/stable/release-service/'] = (
            b'<a href="26.08.3/">26.08.3/</a><a href="26.12.0/">26.12.0/</a>')
        self.fetcher.data['https://download.kde.org/stable/release-service/26.12.0/src/'] = (
            b'<a href="konsole-26.12.0.tar.xz">konsole</a>')
        self.fetcher.data['https://download.kde.org/stable/release-service/26.12.0/src/konsole-26.12.0.tar.xz'] = xz_payload

        common = self.root / 'feeds/video/frameworks/qt6/common.mk'
        common.parent.mkdir(parents=True)
        common.write_text('PKG_VERSION?=6.10.1\nPKG_SOURCE_URL?=https://download.qt.io/archive/qt/6.10/6.10.1/submodules\n')
        qt = self.root / 'package/custom/qt6wayland/Makefile'
        qt.parent.mkdir(parents=True)
        qt.write_text(
            'PKG_NAME:=qt6wayland\nPKG_VERSION:=6.9.3\nPKG_RELEASE:=2\n'
            'PKG_SOURCE:=qtwayland-everywhere-src-$(PKG_VERSION).tar.xz\n'
            'PKG_SOURCE_URL:=https://download.qt.io/archive/qt/6.9/$(PKG_VERSION)/submodules/\n'
            'PKG_HASH:=' + 'a' * 64 + '\n')
        self.entries['qt6wayland'] = {
            'provider': 'follow',
            'recipe': 'feeds/video/frameworks/qt6/common.mk',
        }
        self.fetcher.data['https://download.qt.io/archive/qt/6.10/6.10.1/submodules/qtwayland-everywhere-src-6.10.1.tar.xz'] = xz_payload
        self.commit()
        updater = self.updater()
        self.assertEqual(self.execute(updater), 0)
        self.assertIn('PKG_VERSION:=26.12.0\n', konsole.read_text())
        self.assertIn('PKG_SOURCE_URL:=https://download.kde.org/stable/release-service/26.12.0/src/\n', konsole.read_text())
        self.assertIn('PKG_HASH:=' + xz_digest + '\n', konsole.read_text())
        self.assertIn('PKG_VERSION:=6.10.1\n', qt.read_text())
        self.assertIn('PKG_SOURCE_URL:=https://download.qt.io/archive/qt/6.10/$(PKG_VERSION)/submodules/\n', qt.read_text())
        self.assertIn('PKG_HASH:=' + xz_digest + '\n', qt.read_text())

        zst = self.root / 'sample.tar.zst'
        zst.write_bytes(b'\x28\xb5\x2f\xfdfixture zst')
        U.validate_payload(zst, 'sample.tar.zst')

    def test_live_registry_covers_all_recipe_directories(self):
        data = json.loads((TREE / 'configs/custom-package-updates.json').read_text())
        self.assertEqual(data['schema'], 1)
        self.assertEqual(set(data['packages']),
                         {p.parent.name for p in (TREE / 'package/custom').glob('*/Makefile')})
        U.Updater(TREE, data['packages'], feed_groups=data.get('feed_groups', {})).validate_registry()

    def test_monthly_releases_stop_at_the_next_major_version(self):
        packages = json.loads((TREE / 'configs/custom-package-updates.json').read_text())['packages']
        for name, current, monthly, major in (('libvirt', '12.9.0', '12.10.0', '13.0.0'),
                                              ('poppler', '26.11.0', '26.12.0', '27.01.0')):
            with self.subTest(name=name):
                policy = packages[name]['policy']
                self.assertTrue(U.in_branch(monthly, current, policy))
                self.assertFalse(U.in_branch(major, current, policy))

    def test_offline_registry_validation_reports_all_errors_before_network(self):
        self.recipe('bad-provider')
        self.recipe('cycle-a')
        self.recipe('cycle-b')
        self.entries['bad-provider'] = {'provider': 'github_release', 'repo': 'owner/repo'}
        self.entries['cycle-a'] = {'provider': 'follow', 'recipe': 'package/custom/cycle-b/Makefile'}
        self.entries['cycle-b'] = {'provider': 'follow', 'recipe': 'package/custom/cycle-a/Makefile'}
        with self.assertRaises(U.UpdateError) as caught:
            self.execute(self.updater(False))
        msg = str(caught.exception)
        self.assertIn("bad-provider: unsupported provider 'github_release'", msg)
        self.assertIn('Cyclic custom follow relationship', msg)
        self.assertFalse(self.fetcher.requests)

    def test_check_continues_after_group_failure_and_returns_error_code(self):
        self.recipe('alpha')
        self.recipe('beta')
        self.entries['alpha']['index'] = 'https://upstream.test/broken/'
        self.fetcher.data['https://upstream.test/broken/'] = U.FetchError('upstream 503', 503)
        self.releases('beta', version='1.2.4')
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 2)
        self.assertEqual(updater.report['status'], 'failed')
        self.assertEqual(updater.report['packages']['alpha']['status'], 'failed')
        self.assertEqual(updater.report['packages']['beta']['status'], 'available')
        self.assertEqual(updater.report['packages']['beta']['new_version'], '1.2.4')

    def test_gnome_integer_series_allows_maintenance_and_reviews_next_major(self):
        xz_payload = b'\xfd7zXZ\x00fixture xz archive'
        xz_digest = hashlib.sha256(xz_payload).hexdigest()
        gcc = self.root / 'package/custom/gnome-control-center/Makefile'
        gcc.parent.mkdir(parents=True)
        gcc.write_text(
            'PKG_NAME:=gnome-control-center\nPKG_VERSION:=51.1\nPKG_RELEASE:=1\n'
            'PKG_SOURCE:=gnome-control-center-51.1.tar.xz\n'
            'PKG_SOURCE_URL:=https://download.gnome.org/sources/gnome-control-center/51/\n'
            'PKG_HASH:=' + 'a' * 64 + '\n')
        self.entries['gnome-control-center'] = {
            'provider': 'directory',
            'policy': 'major',
            'index': 'https://download.gnome.org/sources/gnome-control-center/51/',
            'filename_pattern': r'gnome-control-center-(?P<version>[0-9]+(?:\.[0-9]+)*)\.tar\.xz',
            'series_index': 'https://download.gnome.org/sources/gnome-control-center/',
        }
        self.fetcher.data['https://download.gnome.org/sources/gnome-control-center/51/'] = (
            b'<a href="gnome-control-center-51.1.tar.xz">51.1</a>'
            b'<a href="gnome-control-center-51.2.tar.xz">51.2</a>'
            b'<a href="gnome-control-center-51.2.1.tar.xz">51.2.1</a>'
            b'<a href="gnome-control-center-51.2.1.sha256sum">sha</a>'
            b'<a href="gnome-control-center-51.rc.tar.xz">rc</a>')
        self.fetcher.data['https://download.gnome.org/sources/gnome-control-center/51/gnome-control-center-51.2.1.sha256sum'] = (
            xz_digest + '  gnome-control-center-51.2.1.tar.xz\n').encode()
        self.fetcher.data['https://download.gnome.org/sources/gnome-control-center/'] = (
            b'<a href="50/">50/</a><a href="51/">51/</a><a href="52/">52/</a><a href="53/">53/</a>')
        self.fetcher.data['https://download.gnome.org/sources/gnome-control-center/53/'] = (
            b'<a href="gnome-control-center-53.alpha.tar.xz">alpha</a>')
        self.fetcher.data['https://download.gnome.org/sources/gnome-control-center/52/'] = (
            b'<a href="gnome-control-center-52.1.tar.xz">52.1</a>')
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 1)
        row = updater.report['packages']['gnome-control-center']
        self.assertEqual(row['status'], 'available')
        self.assertEqual(row['new_version'], '51.2.1')
        self.assertEqual(row['review_version'], '52')

    def test_gnome_review_requires_stable_source_for_the_selected_project_and_branch(self):
        packages = json.loads((TREE / 'configs/custom-package-updates.json').read_text())['packages']
        entry = packages['evince']
        parent = entry['series_index']
        self.fetcher.data[parent] = b'<a href="49/">49</a>'
        self.fetcher.data[parent + '49/'] = (
            b'<a href="evince-49.alpha.tar.xz">alpha</a><a href="evince-49.0.sha256sum">sha</a>'
            b'<a href="evince-48.6.tar.xz">old</a><a href="other-49.1.tar.xz">other</a>')
        self.assertIsNone(U.review_series(entry, self.fetcher, '48.6'))

    def test_parallel_gnome_libraries_exclude_4_and_its_development_snapshots(self):
        packages = json.loads((TREE / 'configs/custom-package-updates.json').read_text())['packages']
        for name, current, project in (('gcr3', '3.41.2', 'gcr'), ('libgtk3', '3.24.52', 'gtk')):
            with self.subTest(name=name):
                entry = packages[name]
                parent = entry['series_index']
                self.fetcher.data[parent] = (
                    b'<a href="3.42/">3.42</a><a href="3.43/">3.43</a>'
                    b'<a href="3.98/">3.98</a><a href="4.4/">4.4</a>')
                self.fetcher.data[parent + '3.42/'] = f'<a href="{project}-3.42.1.tar.xz">src</a>'.encode()
                self.assertEqual(U.review_series(entry, self.fetcher, current), ('3.42', parent + '3.42/'))

    def test_mozjs140_parent_dir_esr_discovery_and_checksums(self):
        xz_payload = b'\xfd7zXZ\x00fixture mozjs archive'
        xz_digest = hashlib.sha256(xz_payload).hexdigest()
        moz = self.root / 'package/custom/mozjs140/Makefile'
        moz.parent.mkdir(parents=True)
        moz.write_text(
            'PKG_NAME:=mozjs140\nPKG_VERSION:=140.15.0\nPKG_RELEASE:=1\n'
            'PKG_SOURCE:=firefox-$(PKG_VERSION)esr.source.tar.xz\n'
            'PKG_SOURCE_URL:=https://archive.mozilla.org/pub/firefox/releases/$(PKG_VERSION)esr/source/\n'
            'PKG_HASH:=' + 'a' * 64 + '\n')
        self.entries['mozjs140'] = {
            'provider': 'directory',
            'policy': 'major',
            'index': 'https://archive.mozilla.org/pub/firefox/releases/',
            'version_dir_pattern': r'140\.[0-9]+(?:\.[0-9]+)*esr',
            'subdir': 'source/',
            'filename_pattern': r'firefox\-(?P<version>140(?:\.[0-9]+)+)esr\.source\.tar\.xz',
            'checksums': 'https://archive.mozilla.org/pub/firefox/releases/{version}esr/SHA256SUMS',
            'checksum_filename': 'source/firefox-{version}esr.source.tar.xz',
            'rebuild_dependents': ['gjs'],
        }
        self.fetcher.data['https://archive.mozilla.org/pub/firefox/releases/'] = (
            b'<a href="140.15.0esr/">140.15.0esr/</a>'
            b'<a href="140.17.0esr/">140.17.0esr/</a>'
            b'<a href="140.9.0esr/">140.9.0esr/</a>'
            b'<a href="153.0.0esr/">153.0.0esr/</a>')
        self.fetcher.data['https://archive.mozilla.org/pub/firefox/releases/140.17.0esr/source/'] = (
            b'<a href="firefox-140.17.0esr.source.tar.xz">src</a>')
        self.fetcher.data['https://archive.mozilla.org/pub/firefox/releases/140.17.0esr/SHA256SUMS'] = (
            xz_digest + '  source/firefox-140.17.0esr.source.tar.xz\n').encode()
        updater = self.updater(False)
        self.assertEqual(self.execute(updater), 1)
        row = updater.report['packages']['mozjs140']
        self.assertEqual(row['status'], 'available')
        self.assertEqual(row['new_version'], '140.17.0')
        self.assertEqual(row['rebuild_dependents'], ['gjs'])

    def test_linked_sources_updates_xdg_desktop_portal_with_flatpak(self):
        fp = self.recipe('flatpak', '1.18.4')
        portal = self.recipe('xdg-desktop-portal', '1.22.1')
        portal.write_text(portal.read_text() +
                          'FLATPAK_INTERFACES_VERSION:=1.18.4\n'
                          'FLATPAK_INTERFACES_HASH:=' + 'a' * 64 + '\n')
        self.entries['xdg-desktop-portal']['linked_sources'] = [{
            'recipe': 'package/custom/flatpak/Makefile',
            'version_var': 'FLATPAK_INTERFACES_VERSION',
            'hash_var': 'FLATPAK_INTERFACES_HASH',
        }]
        self.releases('flatpak', version='1.18.5')
        self.releases('xdg-desktop-portal', version='1.22.1', digest='a' * 64)
        self.commit()
        updater = self.updater()
        self.assertEqual(self.execute(updater, ['xdg-desktop-portal']), 0)
        self.assertIn('PKG_VERSION:=1.18.5\n', fp.read_text())
        self.assertIn('FLATPAK_INTERFACES_VERSION:=1.18.5\n', portal.read_text())
        self.assertIn('FLATPAK_INTERFACES_HASH:=' + DIGEST + '\n', portal.read_text())
        self.assertIn('PKG_RELEASE:=8\n', portal.read_text())

    def qt6_group_fixture(self, include_last_module=True):
        xz_payload = b'\xfd7zXZ\x00fixture qt6 module'
        xz_digest = hashlib.sha256(xz_payload).hexdigest()
        video = self.root / 'feeds/video'
        (video / 'frameworks/qt6').mkdir(parents=True)
        subprocess.run(['git', '-C', str(video), 'init', '-q'], check=True)
        subprocess.run(['git', '-C', str(video), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(video), 'config', 'user.email', 'test@localhost'], check=True)
        common = video / 'frameworks/qt6/common.mk'
        common.write_text('PKG_VERSION?=6.12.0\n')
        feed_mods = {
            'qt6base': 'qtbase', 'qt6quick': 'qtdeclarative', 'qt6shadertools': 'qtshadertools',
            'qt6svg': 'qtsvg', 'qt6tools': 'qttools', 'qt6translations': 'qttranslations',
        }
        for name, mod in feed_mods.items():
            p = video / 'frameworks/qt6' / name / 'Makefile'
            p.parent.mkdir(parents=True)
            p.write_text(f'PKG_NAME:={name}\nPKG_RELEASE:=2\nPKG_HASH:={"a"*64}\nQT_MODULE:={mod}\n')
        subprocess.run(['git', '-C', str(video), 'add', '.'], check=True)
        subprocess.run(['git', '-C', str(video), 'commit', '-qm', 'base'], check=True)
        base_rev = subprocess.check_output(['git', '-C', str(video), 'rev-parse', 'HEAD'], text=True).strip()
        common.write_text('PKG_VERSION?=6.12.1\n')
        subprocess.run(['git', '-C', str(video), 'commit', '-qam', 'qt6 6.12.1'], check=True)

        custom_mods = {
            'qt65compat': 'qt5compat', 'qt6charts': 'qtcharts',
            'qt6location': 'qtlocation', 'qt6multimedia': 'qtmultimedia',
            'qt6positioning': 'qtpositioning', 'qt6speech': 'qtspeech', 'qt6wayland': 'qtwayland',
        }
        for name, mod in custom_mods.items():
            p = self.root / 'package/custom' / name / 'Makefile'
            p.parent.mkdir(parents=True)
            p.write_text(
                f'PKG_NAME:={name}\nPKG_VERSION:=6.12.1\nPKG_RELEASE:=1\n'
                f'PKG_SOURCE:={mod}-everywhere-src-$(PKG_VERSION).tar.xz\n'
                f'PKG_SOURCE_URL:=https://download.qt.io/archive/qt/6.12/$(PKG_VERSION)/submodules/\n'
                f'PKG_HASH:={"a"*64}\n')
            self.entries[name] = {
                'provider': 'follow',
                'recipe': 'feeds/video/frameworks/qt6/common.mk',
                'feed_group': 'qt6',
            }

        patch_file = self.root / 'patches/feeds/0058-video-local-snapshot.patch'
        patch_file.parent.mkdir(parents=True)
        patch_file.write_text('old diff\n')
        old_tree = subprocess.check_output(
            ['git', '-C', str(self.root / 'feeds/video'), 'rev-parse', 'HEAD^{tree}'], text=True).strip()
        manifest_file = self.root / 'configs/feed-mirrors-snapshot.json'
        manifest_file.parent.mkdir(parents=True)
        manifest_file.write_text(json.dumps({
            'video': {
                'base': base_rev,
                'commit': 'deadbeef' * 5,
                'tree': old_tree,
                'patch': 'patches/feeds/0058-video-local-snapshot.patch',
            }
        }))
        (self.root / '.gitignore').write_text('/feeds/\n')
        self.commit()

        feed_groups = {
            'qt6': {
                'provider': 'directory',
                'policy': 'series',
                'index': 'https://download.qt.io/archive/qt/',
                'series_dir_pattern': r'[0-9]+\.[0-9]+',
                'version_dir_pattern': r'[0-9]+\.[0-9]+\.[0-9]+',
                'subdir': 'submodules/',
                'version_file': 'feeds/video/frameworks/qt6/common.mk',
                'feed_repo': 'feeds/video',
                'feed_manifest': 'configs/feed-mirrors-snapshot.json',
                'feed_name': 'video',
                'rebuild_dependents': ['kwin'],
                'feed_modules': {
                    n: {'recipe': f'feeds/video/frameworks/qt6/{n}/Makefile', 'module': m}
                    for n, m in feed_mods.items()
                },
            }
        }
        self.fetcher.data['https://download.qt.io/archive/qt/'] = b'<a href="6.12/">6.12/</a><a href="6.13/">6.13/</a>'
        self.fetcher.data['https://download.qt.io/archive/qt/6.12/'] = b'<a href="6.12.1/">6.12.1/</a><a href="6.12.2/">6.12.2/</a>'
        all_mods = list(feed_mods.values()) + list(custom_mods.values())
        if not include_last_module:
            all_mods = all_mods[:-1]
        sub_url = 'https://download.qt.io/archive/qt/6.12/6.12.2/submodules/'
        links = []
        for mod in all_mods:
            fname = f'{mod}-everywhere-src-6.12.2.tar.xz'
            links.append(f'<a href="{fname}">{fname}</a>')
            self.fetcher.data[sub_url + fname] = xz_payload
            self.fetcher.data[sub_url + fname + '.sha256'] = f'{xz_digest}  {fname}\n'.encode()
        self.fetcher.data[sub_url] = '\n'.join(links).encode()
        return feed_groups, common, patch_file, xz_digest

    def test_qt6_group_updates_all_13_modules_and_patch_mirror_atomically(self):
        feed_groups, common, patch_file, xz_digest = self.qt6_group_fixture(include_last_module=True)
        updater = self.updater(update=True, feed_groups=feed_groups)
        self.assertEqual(self.execute(updater, ['qt6wayland']), 0)
        self.assertIn('PKG_VERSION?=6.12.2\n', common.read_text())
        self.assertIn('PKG_HASH:=' + xz_digest + '\n', (self.root / 'feeds/video/frameworks/qt6/qt6base/Makefile').read_text())
        self.assertIn('PKG_VERSION:=6.12.2\n', (self.root / 'package/custom/qt6wayland/Makefile').read_text())
        self.assertIn('+PKG_VERSION?=6.12.2', patch_file.read_text())
        manifest = json.loads((self.root / 'configs/feed-mirrors-snapshot.json').read_text())
        self.assertNotIn('commit', manifest['video'])
        self.assertNotEqual(manifest['video']['tree'], '')
        feed_dir = self.root / 'feeds/video'
        subprocess.run(['git', '-C', str(feed_dir), 'add', '-A'], check=True, capture_output=True)
        actual_tree = subprocess.check_output(
            ['git', '-C', str(feed_dir), 'write-tree'], text=True).strip()
        self.assertEqual(manifest['video']['tree'], actual_tree)
        expected_patch = subprocess.check_output(
            ['git', '-C', str(feed_dir), 'diff', '--cached', '--binary', '--full-index', manifest['video']['base']])
        self.assertEqual(patch_file.read_bytes(), expected_patch)
        self.assertEqual(updater.report['packages']['qt6base']['review_version'], '6.13')
        self.assertEqual(len(updater.report['packages']), 13)
        for row in updater.report['packages'].values():
            self.assertEqual(row['status'], 'updated')
            self.assertEqual(row['verification'], 'upstream-sha256')
        self.assertIn('PKG_HASH:=' + xz_digest, (self.root / 'package/custom/qt6charts/Makefile').read_text())

    def test_qt6_unlisted_checksum_is_required_before_writing_either_checkout(self):
        feed_groups, common, patch_file, _ = self.qt6_group_fixture()
        url = ('https://download.qt.io/archive/qt/6.12/6.12.2/submodules/'
               'qtcharts-everywhere-src-6.12.2.tar.xz.sha256')
        for response, message in ((U.FetchError('missing checksum', 404), 'missing checksum'),
                                  (b'0' * 64, 'SHA256 mismatch.*qt6charts')):
            with self.subTest(message=message):
                self.fetcher.data[url] = response
                updater = self.updater(update=True, feed_groups=feed_groups)
                with self.assertRaisesRegex(U.UpdateError, message):
                    self.execute(updater, ['qt6charts'])
                self.assertEqual(self.git('status', '--porcelain'), b'')
                self.assertEqual(self.git('-C', 'feeds/video', 'status', '--porcelain'), b'')
                self.assertEqual(common.read_text(), 'PKG_VERSION?=6.12.1\n')
                self.assertEqual(patch_file.read_text(), 'old diff\n')

    def test_qt6_newer_custom_module_blocks_downgrading_the_group(self):
        feed_groups, common, patch_file, _ = self.qt6_group_fixture()
        charts = self.root / 'package/custom/qt6charts/Makefile'
        charts.write_text(charts.read_text().replace('6.12.1', '6.12.3'))
        self.commit()
        updater = self.updater(update=True, feed_groups=feed_groups)
        self.assertEqual(self.execute(updater, ['qt6base']), 0)
        self.assertEqual(updater.report['packages']['qt6charts']['status'], 'ahead')
        self.assertEqual(updater.report['packages']['qt6base']['status'], 'review')
        self.assertFalse(self.fetcher.downloads)
        self.assertEqual(common.read_text(), 'PKG_VERSION?=6.12.1\n')
        self.assertEqual(patch_file.read_text(), 'old diff\n')
        self.assertEqual(self.git('status', '--porcelain'), b'')

    def test_qt6_catchup_rejects_repacked_same_version_member(self):
        feed_groups, common, patch_file, _ = self.qt6_group_fixture()
        charts = self.root / 'package/custom/qt6charts/Makefile'
        charts.write_text(charts.read_text().replace('6.12.1', '6.12.2'))
        self.commit()
        updater = self.updater(update=True, feed_groups=feed_groups)
        with self.assertRaisesRegex(U.UpdateError, 'Same-version source digest changed.*qt6charts'):
            self.execute(updater, ['qt6quick'])
        self.assertEqual(common.read_text(), 'PKG_VERSION?=6.12.1\n')
        self.assertEqual(patch_file.read_text(), 'old diff\n')
        self.assertEqual(self.git('status', '--porcelain'), b'')

    def test_qt6_missing_last_module_preserves_all_recipes_and_mirror(self):
        feed_groups, common, patch_file, _ = self.qt6_group_fixture(include_last_module=False)
        common_before = common.read_bytes()
        patch_before = patch_file.read_bytes()
        base_before = (self.root / 'feeds/video/frameworks/qt6/qt6base/Makefile').read_bytes()
        wayland_before = (self.root / 'package/custom/qt6wayland/Makefile').read_bytes()
        updater = self.updater(update=True, feed_groups=feed_groups)
        with self.assertRaisesRegex(U.UpdateError, 'Missing qt6 module archive.*qt6wayland'):
            self.execute(updater, ['qt6base'])
        self.assertEqual(common.read_bytes(), common_before)
        self.assertEqual(patch_file.read_bytes(), patch_before)
        self.assertEqual((self.root / 'feeds/video/frameworks/qt6/qt6base/Makefile').read_bytes(), base_before)
        self.assertEqual((self.root / 'package/custom/qt6wayland/Makefile').read_bytes(), wayland_before)


class FeedsIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='custom-feeds-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for directory in ('scripts', 'bin', 'package/custom/fixture', 'local-other', 'feeds'):
            (self.root / directory).mkdir(parents=True)
        shutil.copy2(TREE / 'scripts/feeds', self.root / 'scripts/feeds')
        shutil.copy2(TREE / 'scripts/metadata.pm', self.root / 'scripts/metadata.pm')
        (self.root / 'feeds.conf.default').write_text(
            'src-link custom ../package/custom\nsrc-link other ../local-other\n')
        (self.root / 'package/custom/fixture/Makefile').write_text('PKG_VERSION:=1.2.3\n')
        (self.root / 'scripts/update-custom-packages.py').write_text('''import os
from pathlib import Path
p = Path('package/custom/fixture/Makefile')
with Path('calls').open('a') as stream: stream.write('custom-update\\n')
p.write_text('PKG_VERSION:=1.2.4\\n')
raise SystemExit(int(os.environ.get('CUSTOM_FIXTURE_FAIL', '0')))
''')
        make = '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
if '-v' in sys.argv:
    print('GNU Make 4.4')
    raise SystemExit(0)
with Path('calls').open('a') as stream: stream.write('make ' + ' '.join(sys.argv[1:]) + '\\n')
if os.environ.get('CUSTOM_INDEX_FAIL'):
    raise SystemExit(1)
values = dict(a.split('=', 1) for a in sys.argv[1:] if '=' in a)
if 'SCAN_DIR' in values:
    output = Path(values['TMP_DIR']) / ('.packageinfo' if values['SCAN_TARGET'] == 'packageinfo' else '.targetinfo')
    source = Path('package/custom/fixture/Makefile')
    output.write_text(source.read_text())
'''
        for binary in ('make', 'gmake'):
            path = self.root / 'bin' / binary
            path.write_text(make)
            path.chmod(0o755)
        self.env = dict(os.environ, TOPDIR=str(self.root),
                        PATH=str(self.root / 'bin') + os.pathsep + os.environ['PATH'])

    def run_feeds(self, *args, **env):
        return subprocess.run(['perl', str(self.root / 'scripts/feeds'), 'update', *args],
                              cwd=self.root, env=dict(self.env, **env), capture_output=True, text=True)

    def calls(self):
        return (self.root / 'calls').read_text() if (self.root / 'calls').exists() else ''

    def test_update_all_runs_custom_before_indexes_without_compiling(self):
        result = self.run_feeds('-a')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls().splitlines()
        self.assertEqual(calls[0], 'custom-update')
        self.assertEqual(calls.count('custom-update'), 1)
        self.assertTrue(all('compile' not in call for call in calls))
        self.assertIn('PKG_VERSION:=1.2.4', (self.root / 'feeds/custom.index').read_text())

    def test_named_custom_triggers_update_but_other_feed_does_not(self):
        self.assertEqual(self.run_feeds('other').returncode, 0)
        self.assertNotIn('custom-update', self.calls())
        self.assertEqual(self.run_feeds('custom').returncode, 0)
        self.assertEqual(self.calls().splitlines().count('custom-update'), 1)

    def test_index_only_never_calls_custom_updater(self):
        (self.root / 'feeds/custom').symlink_to('../package/custom')
        (self.root / 'feeds/other').symlink_to('../local-other')
        result = self.run_feeds('-i', '-a')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('custom-update', self.calls())
        self.assertIn('PKG_VERSION:=1.2.3', (self.root / 'feeds/custom.index').read_text())

    def test_external_src_link_named_custom_is_not_updated(self):
        (self.root / 'feeds.conf.default').write_text('src-link custom ../local-other\n')
        result = self.run_feeds('custom')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('custom-update', self.calls())

    def test_partial_custom_failure_reindexes_and_propagates_failure(self):
        result = self.run_feeds('-a', CUSTOM_FIXTURE_FAIL='2')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('PKG_VERSION:=1.2.4', (self.root / 'feeds/custom.index').read_text())

    def test_index_scan_failure_is_not_reported_as_success(self):
        result = self.run_feeds('-a', CUSTOM_INDEX_FAIL='1')
        self.assertNotEqual(result.returncode, 0)

    def test_failed_feed_skips_custom_upstream_changes(self):
        with (self.root / 'feeds.conf.default').open('a') as stream:
            stream.write('src-unknown broken ignored\n')
        result = self.run_feeds('-a')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('custom-update', self.calls())
        self.assertIn('PKG_VERSION:=1.2.3', (self.root / 'feeds/custom.index').read_text())

    def test_bounded_parallel_check_deduplicates_urls_and_preserves_order(self):
        import threading
        import time

        with tempfile.TemporaryDirectory(prefix='custom-parallel-test-') as td:
            root = Path(td)
            entries = {}
            for i in range(6):
                name = f'pkg{i}'
                path = root / 'package/custom' / name / 'Makefile'
                path.parent.mkdir(parents=True)
                path.write_text(
                    f'PKG_NAME:={name}\nPKG_VERSION:=1.0.0\nPKG_RELEASE:=1\n'
                    f'PKG_SOURCE:={name}-$(PKG_VERSION).tar.gz\n'
                    f'PKG_SOURCE_URL:=https://host{i % 3}.test/releases/\n'
                    f'PKG_HASH:={"a" * 64}\n'
                )
                entries[name] = {
                    'provider': 'directory', 'policy': 'series',
                    'index': f'https://host{i % 3}.test/releases/',
                    'filename_pattern': name + r'-(?P<version>[0-9]+(?:\.[0-9]+)+)\.tar\.gz',
                }

            class SlowFetcher(U.Fetcher):
                def __init__(self):
                    super().__init__()
                    self.calls = []
                    self._call_lock = threading.Lock()

                def request(self, url, output=None):
                    with self._call_lock:
                        self.calls.append(url)
                    time.sleep(0.08)
                    idx = int(url.split('host', 1)[1][0])
                    links = [f'<a href="pkg{j}-1.0.0.tar.gz">pkg{j}</a>' for j in range(6) if j % 3 == idx]
                    return '\n'.join(links).encode()

            fetcher = SlowFetcher()
            updater = U.Updater(root, entries, fetcher=fetcher, update=False, workers=4)
            buf = io.StringIO()
            t0 = time.perf_counter()
            with redirect_stdout(buf):
                rc = updater.execute()
            elapsed = time.perf_counter() - t0
            self.assertEqual(rc, 0)
            # Single-flight cache: 6 packages across 3 unique index URLs -> exactly 3 requests.
            self.assertEqual(len(fetcher.calls), 3)
            # Concurrent execution of 3x 80ms requests should finish well below serial 240ms.
            self.assertLess(elapsed, 0.20)
            lines = [line.split(':')[0] for line in buf.getvalue().splitlines()]
            self.assertEqual(lines, [f'pkg{i}' for i in range(6)])


if __name__ == '__main__':
    unittest.main()
