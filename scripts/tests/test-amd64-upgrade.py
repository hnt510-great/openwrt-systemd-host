#!/usr/bin/env python3
"""Exercise the patched APK solver and commit with a signed group in unshare -Ur."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def exercise(apk, group, root):
    keys = ROOT / 'build_dir/native-host/keys'
    repo = root / 'repo'
    repo.mkdir()
    target = root / 'target'
    target.mkdir()
    env = dict(os.environ, LD_LIBRARY_PATH=str(apk.parent))

    def run(*args, fail=False):
        p = subprocess.run([apk, *args], text=True, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
        if bool(p.returncode) != fail:
            raise RuntimeError(p.stdout)
        return p.stdout

    def package(name, deps='', provides=''):
        run('mkpkg', '--info', 'name:' + name, '--info', 'version:1-r1', '--info', 'arch:x86_64',
            '--info', 'depends:' + deps, '--info', 'provides:' + provides,
            '--sign', keys / 'private-key.pem', '--output', repo / (name + '-1-r1.apk'))

    old = 'linux-image-7.3.8-99-openwrt'
    package(old)
    package('linux-image-openwrt', old + '=1-r1')
    package('kernel')
    package('kmod')
    package('kmodloader-compat')
    package('r8169-firmware')
    package('kmod-r8169', 'linux-image-openwrt>=1 r8169-firmware')
    package('openwrt-kernel-upgrade', provides='openwrt-kernel-components=1 openwrt-kernel-groups=1')
    package('old-consumer', 'kmod-r8169')
    index = repo / 'packages.adb'
    run('mkndx', '--keys-dir', keys, '--sign', keys / 'private-key.pem',
        '--output', index, *sorted(repo.glob('*.apk')))
    base = ['--root', target, '--keys-dir', keys, '--no-network', '--no-cache',
            '--repositories-file', '/dev/null', '--repository', index]
    run(*base, '--initdb', 'add', 'linux-image-openwrt', 'kernel', 'kmod', 'kmod-r8169=1-r1',
        'openwrt-kernel-upgrade', 'old-consumer', 'kmodloader-compat')
    policy = target / 'etc/openwrt-kernel'
    policy.mkdir()
    (target / 'run').mkdir(exist_ok=True)
    # Stub only the GRUB policy process. The actual hook is tested by test-kernel-upgrade.
    hook = target / 'usr/sbin/kernelctl'
    hook.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy('/usr/bin/true', hook)
    for program in ('true', 'sh', 'awk', 'mktemp', 'mkdir', 'cp', 'touch', 'mv', 'rm'):
        executable = '/usr/bin/' + program
        (target / 'bin').mkdir(exist_ok=True)
        shutil.copy(executable, target / 'bin' / program)
        libraries = subprocess.check_output(['ldd', executable], text=True)
        for path in re.findall(r'/[^\s()]+', libraries):
            dest = target / path.lstrip('/')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, dest)
    hooks = target / 'lib/apk/commit_hooks.d'
    hooks.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / 'package/system/ubox/files/compat/kernel-fallback.hook', hooks / '14-kernel-fallback')
    (hooks / '14-kernel-fallback').chmod(0o755)
    tree = target / 'usr/lib/modules/7.3.8-99-openwrt'
    tree.mkdir(parents=True)
    rules = target / 'etc/modules.d'
    rules.mkdir()
    (rules / '30-test').write_text('r8169\n')
    full = [*base, '--repository', group / 'packages.adb']
    world = target / 'etc/apk/world'
    before = world.read_bytes()
    assert 'Missing protected kernel' in run(*full, 'upgrade', fail=True)
    (policy / 'protected').touch()
    assert 'requires commit hooks' in run(*full, '--no-scripts', 'upgrade', fail=True)
    (policy / 'protected').write_text(old + '=1-r1\n')
    assert 'mixed-kernel-trackers' in run(*full, 'upgrade', fail=True)
    assert world.read_bytes() == before
    run(*base, 'del', 'old-consumer')
    (policy / 'protected').write_text('')
    assert 'unprotected-fallback-kernel' in run(*full, 'upgrade', fail=True)
    (policy / 'protected').write_text(old + '=1-r1\n')
    before = world.read_bytes()
    assert 'linux-image-amd64' not in run(*full, 'upgrade', '--userspace-only')
    assert 'linux-image-amd64' in run(*full, '--simulate', 'upgrade')
    assert world.read_bytes() == before
    assert not (tree / 'openwrt').exists()
    run(*full, 'upgrade')
    assert (tree / 'openwrt/modules.d/30-test').read_text() == 'r8169\n'
    assert set(world.read_text().splitlines()) == {
        'linux-image-amd64', 'kmod', 'kmodloader-compat', 'openwrt-kernel-upgrade', 'r8169-firmware'}
    installed = set(run(*full, 'info').splitlines())
    assert {old, 'linux-image-amd64', 'kmodloader-compat'} <= installed
    assert not {'linux-image-openwrt', 'kmod-r8169', 'kernel'} & installed
    assert len(list((target / 'usr/lib/modules').glob('*-amd64/kernel/**/*.ko'))) > 0
    after = world.read_bytes()
    run(*full, 'upgrade')
    assert world.read_bytes() == after
    print('OK: protected fallback, mixed dependency refusal, simulation, upgrade and repeat')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('apk', type=Path)
    parser.add_argument('group', type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0 or Path('/proc/self/uid_map').read_text().split()[2] != '1':
        parser.error('run in a disposable unshare -Ur user namespace')
    with tempfile.TemporaryDirectory() as temp:
        exercise(args.apk.resolve(), args.group.resolve(), Path(temp))
