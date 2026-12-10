#!/usr/bin/env python3
"""Verify systemd cgroup BPF policies inside a disposable M6.4 guest."""

import argparse
from contextlib import ExitStack
import errno
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time


PEER = '198.18.64.2'
SERVER_PORT = 18464
POLICY_PORT = 18080
CONTROL_PORT = 18081
NAMESPACE = 'm64-peer'


def run(*args, check=True):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=40)
    print('$', *args, f'[status={result.returncode}]', flush=True)
    if result.stdout:
        print(result.stdout, end='', flush=True)
    if check:
        result.check_returncode()
    return result


def wait_for(predicate, description):
    for _ in range(200):
        if predicate():
            return
        time.sleep(0.1)
    raise RuntimeError(f'Timed out waiting for {description}')


def serve(address, ready):
    with socket.socket() as listener:
        listener.bind((address, SERVER_PORT))
        listener.listen()
        Path(ready).touch()
        while True:
            connection, _ = listener.accept()
            connection.close()


def probe(mode, ready, release):
    for address in ('127.0.0.1', PEER):
        allowed = address == '127.0.0.1' or mode not in ('address', 'interface')
        try:
            with socket.create_connection((address, SERVER_PORT), timeout=2):
                pass
        except (TimeoutError, PermissionError) as error:
            assert not allowed, (address, error)
            print(f'connect {address}:{SERVER_PORT} denied ({error})', flush=True)
        else:
            assert allowed, address
            print(f'connect {address}:{SERVER_PORT} allowed', flush=True)

    for port in (POLICY_PORT, CONTROL_PORT):
        allowed = mode != 'port' or port != POLICY_PORT
        with socket.socket() as endpoint:
            try:
                endpoint.bind(('127.0.0.1', port))
            except OSError as error:
                assert not allowed and error.errno in (errno.EPERM, errno.EACCES), error
                print(f'bind TCP {port} denied ({error})', flush=True)
            else:
                assert allowed, port
                print(f'bind TCP {port} allowed', flush=True)

    Path(ready).touch()
    wait_for(Path(release).exists, 'cgroup inspection')


def check_policy(directory, mode, properties, attach_types, full):
    unit = f'm64-bpf-{mode}.service'
    ready = directory / f'{mode}.ready'
    release = directory / f'{mode}.release'
    with ExitStack() as cleanup:
        cleanup.callback(run, 'systemctl', 'stop', unit, check=False)
        cleanup.callback(run, 'journalctl', '-b', '-u', unit, '--no-pager')
        run('systemd-run', f'--unit={unit}', '-p', 'Type=exec', '-p', 'RemainAfterExit=yes', *properties,
            sys.executable, str(Path(__file__).resolve()), '--probe', mode,
            str(ready), str(release))
        wait_for(ready.exists, unit)
        run('systemctl', 'show', unit, '-p', 'ControlGroup', '-p', 'IPAddressAllow',
            '-p', 'IPAddressDeny', '-p', 'RestrictNetworkInterfaces', '-p', 'SocketBindDeny')
        group = run('systemctl', 'show', unit, '-p', 'ControlGroup',
                    '--value').stdout.strip()
        assert group.endswith('/' + unit), group
        path = '/sys/fs/cgroup' + group
        run('bpftool', 'cgroup', 'tree', path)
        output = run('bpftool', '-j', 'cgroup', 'show', path).stdout.strip()
        programs = json.loads(output) if output else []
        assert {entry['attach_type'] for entry in programs} == attach_types, programs
        if full and mode == 'port':
            program = str(programs[0]['id'])
            result = run('bpftool', 'prog', 'dump', 'jited', 'id', program)
            assert '0:' in result.stdout and 'disassembly' not in result.stdout.lower()
        release.touch()
        wait_for(lambda: run('systemctl', 'show', unit, '-p', 'SubState',
                             '--value').stdout.strip() == 'exited', f'{unit} exit')
        assert run('systemctl', 'show', unit, '-p', 'ExecMainStatus',
                   '--value').stdout.strip() == '0'


def check_desktop_components(directory):
    run('systemctl', 'is-active', 'dbus.service')
    run('hostnamectl', 'status')
    run('machinectl', 'list')
    run('pkaction', '--action-id', 'org.freedesktop.hostname1.set-hostname', '--verbose')
    services = run('ubus', 'call', 'service', 'list', '{"name":"dnsmasq"}')
    assert 'dnsmasq' in json.loads(services.stdout)
    core = run('coredumpctl', '--no-pager', 'list', check=False)
    assert core.returncode == 0 or (core.returncode == 1 and 'No coredumps found' in core.stdout)
    run('oomctl', '--version')
    root = directory / 'container'
    (root / 'etc').mkdir(parents=True)
    (root / 'bin').mkdir()
    (root / 'etc/os-release').write_text('ID=openwrt-test\n')
    shutil.copy2('/bin/true', root / 'bin/true')
    libraries = run('ldd', '/bin/true').stdout
    assert 'not found' not in libraries, libraries
    for path in {word for word in libraries.split() if word.startswith('/')}:
        target = root / path.lstrip('/')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    run('systemd-nspawn', '--private-network', '--register=no', '--directory=' + str(root),
        '/bin/true')


def check_guest(variant_repo):
    assert Path('/proc/1/comm').read_text().strip() == 'systemd'
    run('uname', '-r')
    run('systemctl', 'is-active', 'multi-user.target')
    assert not run('systemctl', '--failed', '--no-legend', '--plain').stdout.strip()
    assert '+BPF_FRAMEWORK' in run('systemctl', '--version').stdout
    assert run('stat', '-f', '-c', '%T', '/sys/fs/cgroup').stdout.strip() == 'cgroup2fs'
    assert Path('/sys/kernel/btf/vmlinux').stat().st_size > 0
    assert os.readlink('/usr/sbin/bpftool') == '/usr/libexec/bpftool-minimal'
    run('bpftool', 'version')
    run('bpftool', 'prog', 'show')

    with tempfile.TemporaryDirectory(prefix='m64-bpf-', dir='/run') as name, ExitStack() as cleanup:
        directory = Path(name)
        run('ip', 'netns', 'add', NAMESPACE)
        cleanup.callback(run, 'ip', 'netns', 'del', NAMESPACE)
        run('ip', 'link', 'add', 'm64-local', 'type', 'veth',
            'peer', 'name', 'm64-remote', 'netns', NAMESPACE)
        cleanup.callback(run, 'ip', 'link', 'del', 'm64-local')
        run('ip', 'addr', 'add', '198.18.64.1/24', 'dev', 'm64-local')
        run('ip', 'link', 'set', 'm64-local', 'up')
        run('ip', '-n', NAMESPACE, 'addr', 'add', f'{PEER}/24', 'dev', 'm64-remote')
        run('ip', '-n', NAMESPACE, 'link', 'set', 'm64-remote', 'up')
        for address, prefix in (('127.0.0.1', []), (PEER, ['ip', 'netns', 'exec', NAMESPACE])):
            ready = directory / address
            server = subprocess.Popen([*prefix, sys.executable, str(Path(__file__).resolve()),
                                       '--serve', address, str(ready)])
            cleanup.callback(server.wait, 5)
            cleanup.callback(server.terminate)
            wait_for(ready.exists, address)

        check_policy(directory, 'baseline', [], set(), False)
        check_policy(directory, 'address', ['-p', 'IPAddressDeny=any', '-p',
                     'IPAddressAllow=127.0.0.1'],
                     {'cgroup_inet_ingress', 'cgroup_inet_egress'}, False)
        check_policy(directory, 'interface', ['-p', 'RestrictNetworkInterfaces=lo'],
                     {'cgroup_inet_ingress', 'cgroup_inet_egress'}, False)
        if variant_repo:
            run('apk', 'verify', variant_repo)
            apk = ['apk', '--no-network', '--repositories-file', '/dev/null',
                   '--repository', Path(variant_repo).resolve().as_uri()]
            run(*apk, 'del', 'bpftool-minimal')
            run(*apk, 'add', 'bpftool-full')
            assert os.readlink('/usr/sbin/bpftool') == '/usr/libexec/bpftool-full'
            run('bpftool', 'version')
        check_policy(directory, 'port', ['-p', f'SocketBindDeny=tcp:{POLICY_PORT}'],
                     {'cgroup_inet4_bind', 'cgroup_inet6_bind'}, bool(variant_repo))
        if variant_repo:
            run(*apk, 'del', 'bpftool-full')
            run(*apk, 'add', 'bpftool-minimal')
            assert os.readlink('/usr/sbin/bpftool') == '/usr/libexec/bpftool-minimal'
        check_desktop_components(directory)

    assert not run('systemctl', '--failed', '--no-legend', '--plain').stdout.strip()
    print('M6.4 guest policies and desktop systemd packages passed', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--serve', nargs=2)
    modes.add_argument('--probe', nargs=3)
    modes.add_argument('--variant-repo', metavar='PACKAGES_ADB')
    args = parser.parse_args()
    if args.serve:
        serve(*args.serve)
    elif args.probe:
        probe(*args.probe)
    else:
        check_guest(args.variant_repo)


if __name__ == '__main__':
    main()
