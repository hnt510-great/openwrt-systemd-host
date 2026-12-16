"""Small signed native repositories. No checkout keys or private build state."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.compat import load_script
from native_build.kernel.verification import asset_id
from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger

release = load_script('native-release')
apk = ROOT / 'build_dir/native-host/staging_dir/host/bin/apk'
if not apk.is_file():
    apk = ROOT / 'staging_dir/host/bin/apk'


class SignedRepo(unittest.TestCase):
    def setUp(self):
        if not apk.is_file():
            self.skipTest('native-host apk required')
        # Tests must never follow the developer's live profile/output overrides.
        clean = {k: v for k, v in os.environ.items() if not k.startswith('NATIVE_')}
        self.enterContext(patch.dict(os.environ, clean, clear=True))
        tmp = tempfile.TemporaryDirectory(prefix='native-signed-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tree = self.root / 'tree'
        self.server = self.root / 'server'
        self.public = self.server / 'public'
        self.active = self.public / 'active'
        self.data = dict(destination=self.server, base_url='https://example.invalid')
        self.config = self.tree / 'configs/lan-apk-feeds.json'
        self.config.parent.mkdir(parents=True)
        release.write_json(self.config, dict(self.data, destination=str(self.server)))
        self.ledger = self.config.with_name('native-apk-releases.mk')
        self.ledger.touch()
        self.paths = release.layout(self.tree)
        self.paths.apk.parent.mkdir(parents=True)
        self.paths.apk.symlink_to(apk)
        self.paths.keys.mkdir()
        self.key = self.paths.keys / 'private-key.pem'
        pub = self.paths.keys / 'public-key.pem'
        subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout',
                        '-out', self.key], check=True)
        subprocess.run(['openssl', 'pkey', '-in', self.key, '-pubout', '-out', pub], check=True)
        self.repo = self.paths.repo
        self.repo.mkdir(parents=True)
        (self.repo / '.repo-index.flock').touch()
        self.paths.kernel.parent.mkdir(parents=True)
        self.kernel = dict(schema_version=1, kernel_release='7.3.8-1-openwrt', sequence=1,
                           public_key_sha256=release.LAN.sha256(pub), kernel_inputs_sha256='a' * 64,
                           packages={})
        self.packageinfo = self.paths.work / 'tmp/.packageinfo'
        self.packageinfo.parent.mkdir()
        self.packageinfo.write_text('Source-Makefile: package/demo/Makefile\n'
                                    'Package: demo\nVersion: 1-r1\nPackage: demo-dev\nVersion: 1-r1\n')
        self.add('kernel', track='kernel')
        self.add('linux-image-7.3.8-1-openwrt', '7.3.8-r1', track='kernel')
        self.add('linux-image-openwrt', '7.3.8-r1', track='kernel',
                 depends=['linux-image-7.3.8-1-openwrt=7.3.8-r1'])
        self.demo = self.add('demo')
        self.index()

    def package(self, directory, name, version='1-r1', content='original', depends=(), files=None,
                *, provides=(), elf=False):
        directory.mkdir(parents=True, exist_ok=True)
        output = directory / f'{name}-{version}.apk'
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            payload = Path(tmp)
            (payload / name).write_text(content)
            for relative, source in (files or {}).items():
                dest = payload / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)
            extra = []
            if elf or (name == 'libc' and files):
                inventory = release.LAN.ELF.inspect(payload)
                inventory.update(package=name, version=version)
                path = payload / f'usr/lib/apk/packages/{name}.elf.json'
                path.parent.mkdir(parents=True)
                release.write_json(path, inventory)
                provides = [*provides, *release.LAN.ELF.public_provides(inventory)]
            if provides:
                extra = ['--info', 'provides:' + ' '.join(provides)]
            subprocess.run([apk, 'mkpkg', '--info', 'name:' + name, '--info', 'version:' + version,
                            '--info', 'arch:x86_64', '--info', 'depends:' + ' '.join(depends),
                            *extra, '--files', tmp, '--sign', self.key, '--output', output],
                           check=True, env={**os.environ, 'SOURCE_DATE_EPOCH': '1'})
        return output

    def add(self, name, version='1-r1', content='original', depends=(), track='userspace', files=None,
            *, provides=(), elf=False):
        producers = read_producers_ledger(self.repo)
        if name in producers:
            (self.repo / producers[name]['filename']).unlink()
        path = self.package(self.repo, name, version, content, depends, files, provides=provides, elf=elf)
        entry = dict(filename=path.name, version=version, sha256=release.LAN.sha256(path))
        source = 'package/demo'
        if track == 'kernel':
            self.kernel['packages'][name] = dict(entry, source_path='kernel/linux', arch='x86_64')
            source = 'kernel:kernel/linux'
        producers[name] = dict(entry, source=source, track=track)
        write_producers_ledger(self.repo, producers)
        return path

    def index(self):
        if self.kernel['schema_version'] in (2, 3):
            self.kernel['asset_dir'] = 'assets/' + asset_id(self.kernel)
        release.write_json(self.paths.kernel, self.kernel)
        release.LAN.index_repository(self.paths.apk, self.paths.keys, self.paths.keys, self.repo)

    def freeze(self, name='bundle', **kwargs):
        bundle = self.root / name
        release.freeze(self.paths, bundle, active=self.active, **kwargs)
        return bundle

    def coordinate(self, bundle, dry_run=False, progress=lambda *args: None):
        return release.coordinate(self.tree, self.data, self.paths, bundle, dry_run=dry_run, progress=progress)

    def cli(self, *args, script='publish-changed-feeds.sh', code=0, env=None, default=False):
        command = [ROOT / 'scripts' / script, '--source-root', self.tree]
        if script.endswith('.py'):
            command.insert(0, sys.executable)
        if not default:
            command.extend(['--config', self.config])
        result = subprocess.run([*command, *args], cwd=self.root, capture_output=True, text=True,
                                env=env)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return json.loads(result.stdout)
