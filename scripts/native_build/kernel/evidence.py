"""Read-only checks against the selected toolchain, build root and signed overlay."""

import fcntl
import json
import os
import re
import stat
import subprocess

from native_build.apk import (
    adbdump_json, installed_apk_identities, parse_apk_installed_db, verify_signed_apk_files,
)
from native_build.bootstrap.pipeline import write_compiler_inputs
from native_build.hashing import sha256_file
from native_build.kernel.tools import kbuild_tool_record, kernel_host_inputs, requested_tools, tool_config_text
from native_build.m2 import toolchain
from native_build.root.overlay import verify_overlay_packages, write_overlay_tool_inputs
from native_build.root.repository.imports import lookup_packageinfo_sources
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME, read_producers_ledger
from native_build.root.verification import verify_native_root


def prerequisites(paths):
    work = paths.work / 'kernel-tools'
    return [
        paths.apk, paths.keys / 'public-key.pem', paths.keys.parent / 'native-host-manifest.json',
        paths.m2 / toolchain.M2_MANIFEST_NAME, paths.root_manifest,
        paths.root / 'usr/lib/apk/db/installed', paths.repo / PRODUCERS_LEDGER_NAME,
        paths.repo / 'packages.adb', paths.repo / '.repo-index.flock',
        work / 'kbuild-inputs.json', work / 'overlay/tool-sources.json',
        work / 'overlay/upper/usr/lib/apk/db/installed', work / 'tool-inputs.json',
        work / 'tmp/kernel-tools.config',
        work / 'tmp/.compiler-inputs', work / 'tmp/.compiler-inputs.generation',
    ]


def verify_roots(tree, paths, config, scratch, report):
    current = toolchain.effective_build_inputs(tree, config)
    decision = toolchain.decide(paths.m2 / toolchain.M2_MANIFEST_NAME, current,
                               lambda: toolchain.verify_m2_root(paths.m2, repo=tree, host_apk=paths.apk))
    report['m2'] = decision
    if decision['decision'] != 'reuse':
        raise RuntimeError('M2: ' + decision['reason'])
    errors = verify_native_root(paths.root, paths.root_manifest, m2_dir=paths.m2, repo=tree, host_apk=paths.apk)
    if errors:
        raise RuntimeError('native-root: ' + ', '.join(errors))
    root = json.loads(paths.root_manifest.read_text())
    m2 = json.loads((paths.m2 / toolchain.M2_MANIFEST_NAME).read_text())
    if not (root['public_key_sha256'] == m2['public_key_sha256'] == sha256_file(paths.keys / 'public-key.pem')):
        raise RuntimeError('Native root or M2 signing key differs from native-host')
    report['root_generation'] = root['generation_id']
    report['m2_generation'] = m2['generation_id']
    write_compiler_inputs(scratch, paths.m2, host_apk=paths.apk)
    compiler = paths.work / 'kernel-tools/tmp/.compiler-inputs'
    if (compiler.with_suffix('.generation').read_text() != m2['root_tree_sha256']
            or compiler.read_bytes() != (scratch / 'tmp/.compiler-inputs').read_bytes()):
        raise RuntimeError('Compiler inputs do not match the selected M2 root')


def replaced_files(db, replaced):
    """Files owned by upgraded packages in the verified lower root."""
    if not replaced:
        return set()
    files = set()
    for record in db.read_text().split('\n\n'):
        lines = record.splitlines()
        if not any(line.startswith('P:') and line[2:] in replaced for line in lines):
            continue
        directory = ''
        for line in lines:
            if line.startswith('F:'):
                directory = line[2:]
            elif line.startswith('R:'):
                files.add(os.path.join(directory, line[2:]))
    return files


def verify_payload(apk, keys, packages, upper, dest, *, lower_files=()):
    """A correct installed database alone does not prove the mounted files match it."""
    dest.mkdir()
    verify_signed_apk_files(apk, keys, packages)
    subprocess.run([apk, 'extract', '--keys-dir', keys, '--destination', dest, *packages],
                   check=True, stdout=subprocess.DEVNULL)
    metadata = {'etc/apk/arch', 'etc/apk/world', 'usr/lib/apk/db/installed', 'usr/lib/apk/db/lock',
                'usr/lib/apk/db/scripts.tar.gz', 'usr/lib/apk/db/triggers'}

    def inventory(directory, *, overlay=False):
        result = {}
        for path in directory.rglob('*'):
            name = path.relative_to(directory).as_posix()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                result[name] = ('link', os.readlink(path))
            elif stat.S_ISREG(info.st_mode):
                if name not in metadata:
                    result[name] = (info.st_mode, sha256_file(path))
            elif overlay and stat.S_ISCHR(info.st_mode) and info.st_rdev == 0:
                result[name] = ('whiteout',)
            elif not stat.S_ISDIR(info.st_mode):
                raise ValueError(f'Unexpected Kbuild overlay entry: {name}')
        return result

    expected, actual = inventory(dest), inventory(upper, overlay=True)
    # OverlayFS must hide exactly the old files absent from the new signed payload.
    for name in lower_files:
        expected.setdefault(name, ('whiteout',))
    changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
    if changed:
        raise RuntimeError('Kbuild overlay differs from signed APKs: ' + ', '.join(changed[:12]))


def verify_tool_config(tree, config, saved_config, tools, added, producers, packageinfo):
    """Reject a copied overlay built with different options for the selected recipes."""
    def options(text):
        return dict(line.split('=', 1) for line in text.splitlines()
                    if line.startswith('CONFIG_') and '=' in line)

    before = options(saved_config.read_text())
    after = options(tool_config_text(config, tools))
    sources = lookup_packageinfo_sources(packageinfo)
    changed = set()
    for name in added:
        entry = producers[name]
        if entry['track'] == 'm2':
            continue
        recipe = entry['source'].partition(':')[0]
        if (not recipe.startswith('package/') or '..' in recipe.split('/')
                or (name in tools and sources.get(name, '').partition(':')[0] != recipe)):
            raise RuntimeError(f'Kbuild tool source changed: {name}')
        text = (tree / recipe / 'Makefile').read_text()
        for option in re.findall(r'\bCONFIG_[A-Za-z0-9_+-]+', text):
            if before.get(option) != after.get(option):
                changed.add(f'{name}/{option}')
    if changed:
        raise RuntimeError('Kbuild tool configuration changed: ' + ', '.join(sorted(changed)))


def verify_overlay(tree, paths, config, scratch):
    work = paths.work / 'kernel-tools'
    tools = requested_tools(config)
    saved = json.loads((work / 'kbuild-inputs.json').read_text())
    sources = json.loads((work / 'overlay/tool-sources.json').read_text())
    root = json.loads(paths.root_manifest.read_text())
    if sources['mode'] != 'ro-overlay' or sources['root_generation_id'] != root['generation_id']:
        raise RuntimeError('Kbuild overlay belongs to a different native root')
    lock = paths.repo / '.repo-index.flock'
    selected = json.loads((work / 'tool-inputs.json').read_text())
    if set(selected) != set(tools):
        raise RuntimeError('Kbuild tool selection differs: ' + ', '.join(sorted(set(selected) ^ set(tools))))
    db = paths.root / 'usr/lib/apk/db/installed'
    installed = parse_apk_installed_db(db)
    identities = installed_apk_identities(db)
    with lock.open('rb') as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        output = scratch / 'selected.json'
        write_overlay_tool_inputs(tree, paths.root, paths.repo, lock, output, tools, host_apk=paths.apk)
        if selected != json.loads(output.read_text()):
            raise RuntimeError('Selected Kbuild tool versions, identities or sources changed')
        indexed = {(p['name'], p['version']): p for p in adbdump_json(paths.apk, paths.repo / 'packages.adb')['packages']}
        producers = read_producers_ledger(paths.repo)
        added, _ = verify_overlay_packages(
            work / 'overlay/upper', paths.repo, selected, installed, identities,
            {}, indexed, producers)
        verify_tool_config(tree, config, work / 'tmp/kernel-tools.config', tools, added, producers,
                           paths.work / 'tmp/.packageinfo')
        expected_root = {name: dict(source='native-root', version=installed[name],
                                    generation_id=root['generation_id'], apk=root['installed_apks'][name])
                         for name in set(tools) & installed.keys() - added.keys()}
        if added != sources['overlay_packages'] or sources['root_tools'] != expected_root:
            raise RuntimeError('Kbuild overlay package sources differ from signed providers')
        if added:
            verify_payload(paths.apk, paths.root / 'etc/apk/keys',
                           [paths.repo / entry['filename'] for entry in added.values()],
                           work / 'overlay/upper', scratch / 'payload',
                           lower_files=replaced_files(db, added.keys() & installed.keys()))
    actual = kbuild_tool_record(work, paths.root_manifest, tools)
    if actual['compiler_inputs_sha256'] != saved['compiler_inputs_sha256']:
        raise RuntimeError('Kbuild compiler input digest changed')
    changed = [name for name in actual['packages'].keys() | saved['packages'].keys()
               if actual['packages'].get(name) != saved['packages'].get(name)]
    if changed:
        raise RuntimeError('Kbuild dependency closure changed: ' + ', '.join(sorted(changed)))
    # Derive the expected compiler from verified M2 inputs. Read-only preflight
    # must not start a sandbox merely to trust the cached --version string.
    m2 = json.loads((paths.m2 / toolchain.M2_MANIFEST_NAME).read_text())['build_inputs']
    version = m2['packages']['package/feeds/packages/gcc']['version']
    if (saved.get('compiler') != f'gcc (OpenWrt GCC {version} native-m2) {version}'
            or saved.get('target') != m2['bootstrap']['target']):
        raise RuntimeError('Kbuild compiler or target differs from the selected M2 inputs')
    if set(saved) != {'compiler_inputs_sha256', 'packages', 'compiler', 'target', 'host'}:
        raise RuntimeError('Incomplete or unexpected Kbuild tool records')
    return dict(saved, host=kernel_host_inputs(paths.keys.parent))
