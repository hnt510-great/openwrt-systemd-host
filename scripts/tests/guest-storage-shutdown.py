#!/usr/bin/env python3
"""Read-only check of the last host shutdown with a VM-backed container mount."""
import argparse
import json
import pwd
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('user')
    parser.add_argument('mount')
    parser.add_argument('domain')
    parser.add_argument('--boot', default='-1')
    args = parser.parse_args()
    uid = str(pwd.getpwnam(args.user).pw_uid)
    mount = subprocess.check_output(
        ['systemd-escape', '--path', '--suffix=mount', args.mount], text=True).strip()
    domain = subprocess.check_output(['systemd-escape', '--', args.domain], text=True).strip()
    guard = f'podman-rootless-stop@{uid}.service'
    manager = f'user@{uid}.service'
    helper = 'libvirt-openwrt-guests.service'
    stopping = 'de5b426a63be47a7b6ac3eaac82e2f6f'
    stopped = '9d1aaa27d60140bd96365438aad20286'
    events = {}
    failures = []
    raw = subprocess.check_output(
        ['journalctl', '--boot', args.boot, '--no-pager', '-o', 'json',
         '--output-fields=MESSAGE_ID,MESSAGE,UNIT,USER_UNIT,_UID', 'SYSLOG_IDENTIFIER=systemd'],
        text=True)
    for line in raw.splitlines():
        row = json.loads(line)
        unit = row.get('UNIT')
        if unit and unit.startswith('machine-qemu') and unit.endswith(r'\x2d' + domain + '.scope'):
            unit = 'guest scope'
        elif row.get('_UID') == uid and row.get('USER_UNIT') == 'dbus.service':
            unit = 'user bus'
        elif unit not in (guard, manager, mount, helper):
            continue
        timestamp = int(row['__MONOTONIC_TIMESTAMP'])
        events[unit, row.get('MESSAGE_ID')] = timestamp
        message = row.get('MESSAGE', '')
        if 'SIGKILL' in message or 'Failed with result' in message:
            failures.append((timestamp, message))

    def instant(unit, event):
        if (unit, event) not in events:
            raise SystemExit(f'Missing shutdown event for {unit} in boot {args.boot}')
        return events[unit, event]

    chain = [(guard, stopping), (guard, stopped), (mount, stopped), (helper, stopping),
             ('guest scope', stopped), (helper, stopped)]
    times = [instant(unit, event) for unit, event in chain]
    if times != sorted(times):
        raise SystemExit(f'Unexpected shutdown order: {list(zip(chain, times))}')
    for unit in ('user bus', manager):
        if instant(unit, stopped) < instant(guard, stopped):
            raise SystemExit(f'{unit} stopped before container cleanup finished')
    for timestamp, message in failures:
        if timestamp >= times[0]:
            raise SystemExit(message)
    print('Container cleanup, user bus, unmount and guest shutdown order verified.')


if __name__ == '__main__':
    main()
