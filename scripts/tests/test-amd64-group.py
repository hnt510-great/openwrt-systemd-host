#!/usr/bin/env python3
"""Verify an isolated signed amd64 group against a native kernel baseline."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))


from native_build import hashing
from native_build.compat import load_script
from native_build.image.audit import audit_track1_payloads
from native_build.kernel import amd64, packaging, verification


def verify(group, baseline, host, repo):
    apk = host / 'staging_dir/host/bin/apk'
    keys = host / 'keys'

    def dump(path):
        return json.loads(subprocess.check_output([apk, 'adbdump', '--format', 'json', path]))

    manifest = verification.load_and_verify_kernel_manifest(group / 'kernel-manifest.json',
                                                    keys / 'public-key.pem', installer_enabled=True,
                                                    host_apk=apk)
    release = manifest['kernel_release']
    if manifest.get('schema_version') != 3:
        raise ValueError('Expected an amd64 package group')
    group = Path(manifest['packages_dir'])
    index = group / 'packages.adb'
    files = sorted(group.glob('*.apk'))
    subprocess.run([apk, 'verify', '--keys-dir', keys, index, *files, repo / 'packages.adb'], check=True)
    if hashing.sha256_file(index) != manifest['index_sha256']:
        raise ValueError('Index digest mismatch')
    entries = dump(index)['packages']
    with tempfile.TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / 'packages.adb'
        subprocess.run([apk, 'mkndx', '--keys-dir', keys, '--output', rebuilt, *files], check=True)
        if dump(rebuilt)['packages'] != entries:
            raise ValueError('Index differs from signed package payloads')
    versions = packaging.graph(release, manifest['kernel_version'])
    if len(entries) != 7 or {item['name'] for item in entries} != versions.keys():
        raise ValueError('Unexpected package identities')
    for item in entries:
        name = item['name']
        path = group / f"{name}-{item['version']}.apk"
        if (hashing.sha256_file(path) != manifest['packages'][name]['sha256']
                or item['version'] != manifest['kernel_version']
                or not set(versions[name]) <= set(item.get('depends', []))
                or dump(path)['info']['name'] != name):
            raise ValueError('Package group mismatch: ' + name)
    if len(files) != 7:
        raise ValueError('Extra or missing APKs')
    providers = dump(repo / 'packages.adb')['packages']
    for entry in providers:
        entry['path'] = repo / f"{entry['name']}-{entry['version']}.apk"
    headers = group / manifest['packages']['linux-headers-' + release]['filename']
    libc, = [entry['path'] for entry in providers if entry['name'] == 'libc']
    counts = audit_track1_payloads(apk, keys, [p for p in files if p != headers],
                                         release, headers, libc, providers)
    prior = verification.verify_assets(ROOT, baseline, keys / 'public-key.pem', apk)
    old = prior['packages']['linux-image-' + prior['kernel_release']]
    old_paths = dump(Path(prior['packages_dir']) / old['filename'])['paths']
    before = {file['name'] for path in old_paths for file in path.get('files', [])
              if file['name'].endswith('.ko')}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([apk, 'extract', '--keys-dir', keys, '--destination', root, *files],
                       stdout=subprocess.DEVNULL, check=True)
        tree = root / 'usr/lib/modules' / release
        recipes = json.loads((amd64.CONFIG / 'external-modules.json').read_text())
        required = {name for name, item in recipes.items() if isinstance(item, str)}
        external = manifest.get('external_modules', sorted(required))
        if not required.issubset(external):
            raise ValueError('Missing required external modules')
        modules = packaging.check_modules(tree, release, external)
        expected_headers = root / 'usr/src' / ('linux-headers-' + release)
        if modules != manifest['modules'] or (tree / 'build').resolve(strict=True) != expected_headers:
            raise ValueError('Invalid module or header layout')
        builtins = {Path(line).name for line in (tree / 'modules.builtin').read_text().splitlines()}
        missing = before - {Path(line).name for line in modules}
        # compat.ko exists solely to run the retired wireless backports.
        if missing - builtins - {'compat.ko'}:
            raise ValueError('Missing drivers: ' + str(missing - builtins - {'compat.ko'}))
        config = root / 'usr/lib/linux' / release / 'config'
        amd64.check_config(config, amd64.compose(sorted((amd64.CONFIG / 'fragments').glob('*.config'))))
        if hashing.sha256_file(config) != manifest['config_sha256']:
            raise ValueError('Packaged config differs')
        if hashing.sha256_file(config.with_name('vmlinuz')) != manifest['bzimage_sha256']:
            raise ValueError('Packaged vmlinuz differs')
        with tempfile.TemporaryDirectory() as dest, tempfile.TemporaryDirectory() as source:
            # Coordinated builds also carry boot and firmware support in a
            # separate directory. Exercise the seven kernel APKs in isolation.
            for path in files:
                shutil.copyfile(path, Path(source) / path.name)
            result = load_script('publish-kernel-upgrade-feed').publish(
                Path(source), Path(dest), apk, keys / 'private-key.pem', keys, dry_run=True)
            if (result['packages'], result['images']) != (7, 1):
                raise ValueError('Incomplete signed kernel channel')
        print(release, counts, 'formerly modular:', sorted(missing & builtins))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group', type=Path)
    parser.add_argument('--baseline', type=Path, default=ROOT / 'build_dir/native/kernel/kernel-manifest.json')
    parser.add_argument('--host', type=Path, default=ROOT / 'build_dir/native-host')
    parser.add_argument('--repo', type=Path, default=ROOT / 'bin/systemd/packages/x86_64')
    args = parser.parse_args()
    verify(args.group.resolve(), args.baseline, args.host, args.repo)
