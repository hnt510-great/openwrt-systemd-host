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

from native_build import vm_plan
from native_build.compat import load_script
from native_build.release.history import active_target
from native_build.release.common import TREE, LAN, check_tree, configuration, read_json, write_json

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
    check_tree(BUNDLE)
    manifest = read_json(BUNDLE / 'manifest.json')
    media = read_json(BUNDLE / 'image-manifest.json')
    if (LAN.sha256(BUNDLE / 'image-manifest.json') != manifest['files']['image-manifest.json']
            or media['repo_index_sha256'] != manifest['index_sha256']
            or media['kernel_manifest_sha256'] != manifest['files']['kernel-manifest.json']
            or media['public_key_sha256'] != manifest['public_key_sha256']):
        raise ValueError('VM image and frozen packages are from different builds')
    revision = manifest['git_commit']
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid Git commit')
    report.update(commit=revision, source_branch='main', manifest_sha256=LAN.sha256(BUNDLE / 'manifest.json'))
    mirror = CI / 'openwrt.git'
    subprocess.run(['git', '-c', f'safe.directory={mirror}', 'clone', '-q', '--no-local',
                    '--no-checkout', '--single-branch', '--branch', 'main', '--no-tags', mirror, SOURCE], check=True)
    ancestry = subprocess.run(['git', '-C', SOURCE, 'merge-base', '--is-ancestor', revision,
                               'refs/remotes/origin/main'], stderr=subprocess.PIPE)
    if ancestry.returncode:
        raise ValueError('Candidate commit is not in the mirrored main history')
    subprocess.run(['git', '-C', SOURCE, 'checkout', '-q', '--detach', revision], check=True)


def vm_selection(report, baseline):
    sidecar = CI / 'incoming' / (report['candidate'] + '.vm-test-plan.json')
    try:
        plan = vm_plan.read_plan(sidecar, archive=LOGS / 'vm-test-plan.json')
    except FileNotFoundError:
        plan = None
    cases, reason = vm_plan.decide(plan, report['manifest_sha256'], baseline)
    report.update(baseline=baseline, plan_decision=reason, vm_mode='selected' if cases else 'all')
    print(f"VM selection: {reason}" + (" -> all" if cases is None else ""), flush=True)
    media = read_json(BUNDLE / 'image-manifest.json')
    packages = {item['name'] for item in media['installed_packages']}
    has_iso = bool(media.get('installer_iso'))
    if cases is None:
        selection = vm_plan.select(['all'], packages, has_iso)
    else:
        selection = vm_plan.required_cases(cases, packages, has_iso)
    report['required_results'] = sorted(vm_plan.required_results(selection, packages))
    return cases


def check_vm_results(vm, required):
    if vm['status'] != 'PASS':
        raise RuntimeError('VM checks did not pass')
    seen = set()
    passed = {}
    for row in vm['results']:
        name = row['name']
        if name in seen or row['status'] not in ('PASS', 'SKIP') or (
                name in required and row['status'] != 'PASS'):
            raise RuntimeError('Unexpected or failed VM result')
        if row['status'] == 'PASS':
            vm_plan.check_network_links(name, row.get('network_links'))
            passed[name] = row['network_links']
            if name == vm_plan.PASTA:
                vm_plan.check_pasta(row.get('transfers'), row['network_links'])
        seen.add(name)
    if not set(required) <= seen:
        raise RuntimeError('Missing required VM results: ' + ', '.join(sorted(set(required) - seen)))
    for name, links in passed.items():
        vm_plan.check_shared_peer(name, links, passed.get('network-smoke'))


def run_vm(report):
    # QEMU socket links and graphical control stay on private loopback. The
    # checkout cannot join the host LAN or reach services on host loopback.
    baseline = active_target(ACTIVE.parent)
    if not baseline:
        raise ValueError('Missing active release for the VM fixture')
    cases = vm_selection(report, baseline)
    output = LOGS / 'vm'
    output.mkdir()
    (SOURCE / 'logs').mkdir(exist_ok=True)
    scratch = Path.cwd() / 'scratch'
    scratch.mkdir(exist_ok=True)
    cmd = ['bwrap', '--unshare-pid', '--unshare-net', '--die-with-parent', '--clearenv',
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
           '--setenv', 'NATIVE_HOST_ROOT', '/host',
           '--ro-bind', '/opt/jenkins/vm-tools', '/tools', '--setenv', 'LD_LIBRARY_PATH', '/tools/lib64',
           '--dev-bind', '/dev/kvm', '/dev/kvm', '--ro-bind', ACTIVE.parent / baseline, '/feed',
           '--setenv', 'VM_FEED_ROOT', '/feed', '--setenv', 'VM_ACTIVE_TARGET', baseline]
    args = ['python3', '-B', 'scripts/tests/run-host-tests.py', '--gate', 'vm', '--frozen', '/bundle', '-j', '3']
    if cases is None:
        args += ['--suite', 'all']
    else:
        cmd += ['--ro-bind', LOGS / 'vm-test-plan.json', '/plan/vm-test-plan.json']
        args += ['--plan', '/plan/vm-test-plan.json']
    report['vm_argv'] = args
    with (output / 'runner.log').open('w') as log, subprocess.Popen(
            cmd + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace') as proc:
        for line in proc.stdout:
            line = redact(line.rstrip())
            print(line, flush=True)
            print(line, file=log, flush=True)
        if proc.wait():
            raise RuntimeError(f'VM exited {proc.returncode}, see vm/runner.log')
    vm = read_json(output / 'vm-tests/summary.json')
    check_vm_results(vm, report['required_results'])


def publish(report):
    if report.get('vm') != 'PASS':
        raise ValueError('Missing passing VM result')
    if LAN.sha256(BUNDLE / 'manifest.json') != report['manifest_sha256']:
        raise ValueError('Tested candidate changed')
    paths = release.layout(SOURCE, [f'NATIVE_HOST_ROOT={HOST}'])
    report['publication'] = release.coordinate(
        SOURCE, FEEDS, paths, BUNDLE, frozen=True, dry_run=False, progress=lambda _, message: print(message),
        expected_active=report['baseline'] if report.get('vm_mode') == 'selected' else None)


def main(stage):
    LOGS.mkdir(exist_ok=True)
    summary = LOGS / 'summary.json'
    if stage not in ('vm', 'publish'):
        raise ValueError(f'Unknown release stage: {stage}')
    report = dict(candidate=os.environ['CANDIDATE']) if stage == 'vm' else read_json(summary)
    try:
        if stage == 'vm':
            write_json(LOGS / 'environment.json', dict(
                kernel=platform.release(), python=platform.python_version(),
                qemu=subprocess.check_output(['qemu-system-x86_64', '--version'], text=True).splitlines()[0]))
            prepare(report['candidate'], report)
            run_vm(report)
        else:
            publish(report)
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
