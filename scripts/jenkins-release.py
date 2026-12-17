#!/usr/bin/env python3
"""Local Jenkins stages. Only the installed coordinator writes the production feed."""
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import traceback

from native_build.compat import load_script
from native_build.release import candidate
from native_build.release.common import TREE, LAN, configuration, read_json, write_json

release = load_script('native-release')
CI = Path('/srv/openwrt-ci')
STATE = Path('/var/lib/openwrt-ci')
HOST = STATE / 'host'
SOURCE = Path.cwd() / 'source'
BUNDLE = Path.cwd() / 'bundle'
LOGS = Path.cwd() / 'logs'
FEEDS = configuration(TREE / 'configs/lan-apk-feeds.json')
ACTIVE = FEEDS['destination'] / 'public/active'


def redact(text):
    return re.sub(r'(?im)^.*(?:password|passwd|secret|token|authorization|cookie|private.key|://[^/ ]+@).*$',
                  '[redacted]', text)


def prepare(name, report):
    if not re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9_.-]*', name):
        raise ValueError('Select a candidate directory in incoming')
    source = CI / 'incoming' / name
    if not (source / 'manifest.json').is_file():
        raise ValueError('Candidate manifest.json missing')
    # Independent inodes even on filesystems supporting copy-on-write.
    subprocess.run(['cp', '-R', '--reflink=auto', source, BUNDLE], check=True)
    manifest = read_json(BUNDLE / 'manifest.json')
    revision = manifest['git_commit']
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid Git commit')
    report.update(commit=revision, manifest_sha256=LAN.sha256(BUNDLE / 'manifest.json'),
                  base=read_json(ACTIVE / 'manifest.json').get('git_commit'))
    mirror = CI / 'openwrt.git'
    subprocess.run(['git', '-c', f'safe.directory={mirror}', 'clone', '-q', '--no-local',
                    '--no-checkout', '--single-branch', '--no-tags', mirror, SOURCE], check=True)
    subprocess.run(['git', '-C', SOURCE, 'checkout', '-q', '--detach', revision], check=True)
    paths = release.layout(SOURCE, [f'NATIVE_HOST_ROOT={HOST}'])
    candidate.verify_bundle(paths, BUNDLE)
    candidate.check_index_contents(paths, BUNDLE / 'packages')


def tests(stage, report):
    # Test code sees read-only media, the public key, and a writable report directory.
    output = LOGS / stage
    output.mkdir()
    (SOURCE / 'logs').mkdir(exist_ok=True)
    scratch = Path.cwd() / 'scratch'
    scratch.mkdir(exist_ok=True)
    cmd = ['bwrap', '--unshare-pid', '--die-with-parent', '--clearenv',
           '--setenv', 'PATH', '/tools/bin:/usr/bin:/usr/sbin', '--setenv', 'HOME', '/tmp',
           '--setenv', 'LANG', 'C.UTF-8', '--ro-bind', '/usr', '/usr', '--ro-bind', '/etc', '/etc',
           '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/sbin', '/sbin',
           '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
           '--proc', '/proc', '--dev', '/dev', '--ro-bind', '/sys', '/sys',
           '--tmpfs', '/tmp', '--bind', scratch, '/var/tmp',
           '--ro-bind', SOURCE, '/work', '--bind', output, '/work/logs',
           '--ro-bind', BUNDLE, '/bundle', '--chdir', '/work',
           '--ro-bind', HOST / 'staging_dir', '/host/staging_dir',
           '--ro-bind', HOST / 'keys/public-key.pem', '/host/keys/public-key.pem',
           '--setenv', 'NATIVE_HOST_ROOT', '/host']
    if stage == 'vm':
        cmd += ['--ro-bind', '/opt/jenkins/vm-tools', '/tools', '--setenv', 'LD_LIBRARY_PATH', '/tools/lib64',
                '--dev-bind', '/dev/kvm', '/dev/kvm', '--ro-bind', ACTIVE.resolve(), '/feed',
                '--setenv', 'VM_FEED_ROOT', '/feed']
    args = ['python3', '-B', 'scripts/tests/run-host-tests.py', '--gate', stage, '--frozen', '/bundle']
    if stage == 'artifact':
        args += ['-j4', '--junit', 'logs/junit.xml']
    elif report['base']:
        args += ['--base', report['base']]
    report[stage + '_argv'] = args
    with (output / 'runner.log').open('w') as log, subprocess.Popen(
            cmd + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace') as proc:
        for line in proc.stdout:
            line = redact(line.rstrip())
            print(line, flush=True)
            print(line, file=log, flush=True)
        if proc.wait():
            raise RuntimeError(f'{stage} exited {proc.returncode}, see {stage}/runner.log')
    if stage == 'vm':
        vm = read_json(output / 'vm-tests/summary.json')
        if vm['status'] != 'PASS':
            raise RuntimeError('VM checks did not pass')


def publish(report):
    if report.get('vm') != 'PASS' or report.get('artifact') != 'PASS':
        raise ValueError('Missing test results')
    if LAN.sha256(BUNDLE / 'manifest.json') != report['manifest_sha256']:
        raise ValueError('Tested candidate changed')
    paths = release.layout(SOURCE, [f'NATIVE_HOST_ROOT={HOST}'])
    report['publication'] = release.coordinate(
        SOURCE, FEEDS, paths, BUNDLE, frozen=True, dry_run=False, progress=lambda _, message: print(message))


def main(stage):
    LOGS.mkdir(exist_ok=True)
    summary = LOGS / 'summary.json'
    report = read_json(summary) if stage != 'artifact' else dict(candidate=os.environ['CANDIDATE'])
    if stage == 'artifact':
        write_json(LOGS / 'environment.json', dict(kernel=platform.release(), python=platform.python_version(),
                   qemu=subprocess.check_output(['qemu-system-x86_64', '--version'], text=True).splitlines()[0]))
    try:
        if stage == 'artifact':
            prepare(report['candidate'], report)
        if stage == 'publish':
            publish(report)
        else:
            tests(stage, report)
        report[stage] = 'PASS'
    except Exception as exc:
        report[stage] = 'FAIL'
        report['error'] = redact(f'{type(exc).__name__}: {exc}')
        report['trace'] = [f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in traceback.extract_tb(exc.__traceback__)]
        if not list((LOGS / stage).rglob('*.xml')):
            load_script('tests/run-host-tests').write_junit(
                LOGS / stage / 'junit.xml',
                [dict(suite='release', name=stage, duration=0, status='FAIL',
                      returncode=1, output=report['error'])], 0)
        sys.exit(report['error'])
    finally:
        write_json(summary, report)
        shutil.copytree(LOGS, STATE / 'logs' / os.environ['BUILD_NUMBER'], dirs_exist_ok=True, symlinks=True)


if __name__ == '__main__':
    main(sys.argv[1])
