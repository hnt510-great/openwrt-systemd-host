#!/usr/bin/env python3
"""Live replacement, ownership, queue and RPC checks in a disposable VM only."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import time


def run(*args, ok=(0,), timeout=90):
    p = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if p.returncode not in ok:
        raise AssertionError(f'{args}: {p.returncode}\n{p.stdout}\n{p.stderr}')
    return p


def wait(test, label, timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return
        time.sleep(.2)
    raise AssertionError('Timeout: ' + label)


def report():
    return json.loads(run('needrestart', '--json', ok=(0, 2)).stdout)


def subject(data, name):
    return next((s for s in data['services'] if s['name'] == name), None)


def replace(source, destination):
    tmp = destination.with_suffix('.new')
    shutil.copy2(source, tmp)
    tmp.replace(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable-vm', action='store_true', required=True)
    parser.add_argument('--fixtures', type=Path, required=True,
                        help='Directory containing cross-built dl-worker, libprobe-v1.so and libprobe-v2.so')
    args = parser.parse_args()
    assert os.geteuid() == 0 and Path('/run/systemd/system').is_dir()
    root = Path('/tmp/needrestart-live')
    root.mkdir(exist_ok=False)
    init = Path('/etc/init.d/needrestart-fixture')
    try:
        native = root / 'native'
        procd = root / 'procd'
        library = root / 'libprobe.so'
        for file in (native, procd):
            shutil.copy2(shutil.which('sleep'), file)
        with native.open('r+b') as file:
            file.truncate(300 * 1024 * 1024)
        shutil.copy2(args.fixtures / 'libprobe-v1.so', library)
        run('systemd-run', '--collect', '--unit=needrestart-native', '--', str(native), '600')
        run('systemd-run', '--collect', '--unit=needrestart-library',
            '--property=ProtectSystem=full', '--', str(args.fixtures / 'dl-worker'), str(library))
        init.write_text('''#!/bin/sh /etc/rc.common
USE_PROCD=1
start_service() {
    procd_open_instance main
    procd_set_param command /tmp/needrestart-live/procd 600
    procd_close_instance
}
''')
        init.chmod(0o755)
        run(str(init), 'start')
        time.sleep(1)
        initial = report()
        assert initial['scope'] == 'host'
        assert set(initial['checks']) == {'host', 'kernel'}
        library_pid = run('systemctl', 'show', '-p', 'MainPID', '--value',
                          'needrestart-library.service').stdout.strip()
        assert Path(f'/proc/{library_pid}/ns/pid').samefile('/proc/1/ns/pid')
        assert not Path(f'/proc/{library_pid}/ns/mnt').samefile('/proc/1/ns/mnt')
        assert not subject(initial, 'needrestart-native.service')
        assert not subject(initial, 'needrestart-library.service')
        assert not subject(initial, 'needrestart-fixture')
        replace(native, native)
        identical = report()
        assert not subject(identical, 'needrestart-native.service'), identical
        print('PASS: identical replacement of a 300 MiB executable is not outdated', flush=True)
        with native.open('r+b') as file:
            file.seek(290 * 1024 * 1024)
            file.write(b'changed-code-near-end')
        late_change = report()
        assert subject(late_change, 'needrestart-native.service'), late_change
        run('systemctl', 'restart', 'needrestart-native.service')
        print('PASS: a difference near the end of a 300 MiB executable is detected', flush=True)
        state_file = Path('/etc/openwrt-kernel/state.json')
        original_state = state_file.read_bytes()
        try:
            large_state = json.loads(original_state)
            large_state['needrestart_test_padding'] = 'x' * (5 * 1024 * 1024)
            state_file.write_text(json.dumps(large_state))
            large_report = report()
            assert large_report['kernel']['status'] == initial['kernel']['status']
            assert not any('Kernel' in w for w in large_report['warnings'])
            print('PASS: kernel inventory larger than 4 MiB remains assessed', flush=True)
        finally:
            state_file.write_bytes(original_state)
        replace(shutil.which('true'), native)
        replace(shutil.which('true'), procd)
        replace(args.fixtures / 'libprobe-v2.so', library)
        stale = report()
        for name in ('needrestart-native.service', 'needrestart-library.service', 'needrestart-fixture'):
            found = subject(stale, name)
            assert found, (name, stale)
            assert any(f['reason'] == 'replaced' for p in found['processes'] for f in p['files'])
        assert subject(stale, 'needrestart-fixture')['kind'] == 'procd'
        assert subject(stale, 'needrestart-native.service')['kind'] == 'systemd'
        print('PASS: live executable/library replacement and native/procd ownership', flush=True)
        run('systemctl', 'restart', 'needrestart-native.service', 'needrestart-library.service')
        run(str(init), 'restart')
        refreshed = report()
        for name in ('needrestart-native.service', 'needrestart-library.service', 'needrestart-fixture'):
            assert not subject(refreshed, name), (name, refreshed)
        print('PASS: findings clear after manual owner-controlled restarts', flush=True)
        run('systemctl', 'start', 'openwrt-needrestart.path')
        pending = Path('/run/openwrt-needrestart/pending')
        cached = Path('/run/openwrt-needrestart/report.json')
        stamp = cached.stat().st_mtime_ns
        with Path('/lib/apk/db/lock').open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run('/lib/apk/commit_hooks.d/90-needrestart', 'post-commit')
            assert pending.exists()
            time.sleep(1)
            assert cached.stat().st_mtime_ns == stamp, 'worker scanned before APK finished'
        wait(lambda: not pending.exists() and cached.stat().st_mtime_ns != stamp, 'post-APK scan')
        assert not Path('/run/openwrt-needrestart/running').exists()
        print('PASS: APK hook queues, waits for transaction lock release, publishes and acknowledges', flush=True)
        rpc = json.loads(run('ubus', 'call', 'luci.needrestart', 'status', '{}').stdout)
        assert rpc['report']['schema_version'] == 1 and rpc['report']['scope'] == 'host'
        assert not rpc.get('running') and not rpc.get('pending'), rpc
        assert json.loads(run('ubus', 'call', 'luci.needrestart', 'scan', '{}').stdout)['success']
        wait(lambda: not pending.exists(), 'RPC scan')
        print('PASS: LuCI RPC status and read-only scan queue', flush=True)
        print(json.dumps({'coverage': refreshed['scan_status'], 'warnings': refreshed['warnings'],
                          'kernel': refreshed['kernel']['status']}, indent=2), flush=True)
    finally:
        for unit in ('needrestart-native.service', 'needrestart-library.service'):
            run('systemctl', 'stop', unit, ok=(0, 5))
        if init.exists():
            run(str(init), 'stop', ok=(0, 1))
            init.unlink()
        shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    main()
