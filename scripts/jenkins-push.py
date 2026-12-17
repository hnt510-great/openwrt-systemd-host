#!/usr/bin/env python3
"""Test the Gitea CI branch and fast-forward only the tested commit."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

CACHE = Path.home() / 'gated.git'
TARGET = 'openwrt_native_build'
LOGS = Path.cwd() / 'logs'


def git(*args):
    return subprocess.check_output(['git', '-C', CACHE, *args], text=True).strip()


def dependency(name, revision, destination):
    """Use Gitea snapshots from the exact feed and submodule revisions."""
    if not re.fullmatch('[a-z0-9_-]+', name) or not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid dependency revision')
    repo = Path.home() / 'ci-deps' / name.replace('_', '-')
    archive = Path.home() / 'snapshots' / (revision + '.tar')
    if not archive.exists():
        if subprocess.call(['git', '-C', repo, 'cat-file', '-e', revision]):
            subprocess.run(['git', '-C', repo, 'fetch', '-q', '--depth=1', '--no-tags', 'origin', revision], check=True)
        subprocess.run(['git', '-C', repo, 'archive', '-o', archive, revision], check=True)
    destination.mkdir(parents=True, exist_ok=True)
    subprocess.run(['tar', '-xf', archive, '-C', destination], check=True)


def check(sha, base, directory):
    source = directory / 'tree'
    subprocess.run(['git', 'clone', '-qn', CACHE, source], check=True)
    subprocess.run(['git', '-C', source, 'checkout', '-q', '--detach', sha], check=True)
    subprocess.run(['git', '-C', source, 'diff', '--check', base, 'HEAD'], check=True)
    subprocess.run(['python3', '-B', Path(__file__).parent / 'tests/static_checks.py',
                    '--base', base], cwd=source, check=True)
    for name, spec in json.loads((source / 'configs/feed-mirrors-snapshot.json').read_text()).items():
        dependency(name, spec['commit'], source / 'feeds' / name)
    theme = 'package/custom/luci-theme-argon'
    dependency('luci-theme-argon', git('rev-parse', sha + ':' + theme), source / theme)

    # Only the reporter directory is writable by the unprivileged host tests.
    output = source / 'logs'
    output.mkdir(exist_ok=True)
    subprocess.run(['setfacl', '-m', 'u:owrt-check:rwx', output], check=True)
    lock = source / '.git/openwrt-checkout.lock'
    lock.touch()
    subprocess.run(['setfacl', '-m', 'u:owrt-check:rw', lock], check=True)
    directory.chmod(0o755)
    command = ['sudo', '-n', '-u', 'owrt-check', '/usr/bin/python3', '-B', 'scripts/tests/run-host-tests.py',
               '--gate', 'commit', '-j4', '--junit', 'logs/host.xml']
    with (LOGS / 'checks.log').open('w') as log, subprocess.Popen(
            command, cwd=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace') as proc:
        for line in proc.stdout:
            print(line, end='', flush=True)
            log.write(line)
        if (output / 'host.xml').is_file():
            shutil.copyfile(output / 'host.xml', LOGS / 'host.xml')
        if proc.wait():
            sys.exit('Host checks failed')


def main():
    if os.environ['CI_REF'] != 'refs/heads/ci/' + TARGET:
        sys.exit('Unknown CI target')
    git('fetch', '-q', '--no-tags', 'origin', f'+refs/heads/{TARGET}:refs/heads/{TARGET}',
        f'+refs/heads/ci/{TARGET}:refs/heads/ci/{TARGET}')
    sha, base = git('rev-parse', 'refs/heads/ci/' + TARGET), git('rev-parse', 'refs/heads/' + TARGET)
    if sha != os.environ['CI_SHA']:
        sys.exit('Push superseded')
    git('merge-base', '--is-ancestor', base, sha)
    print(f'{TARGET}: {base} -> {sha}', flush=True)
    LOGS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir='/var/lib/openwrt-check') as tmp:
        check(sha, base, Path(tmp))
    git('push', 'origin', f'{sha}:refs/heads/{TARGET}')


if __name__ == '__main__':
    main()
