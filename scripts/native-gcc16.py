#!/usr/bin/env python3
"""Inspect or prepare locked Fedora GCC sources without invoking a build."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen

from native_build.bootstrap import gcc16

REPO = Path(__file__).resolve().parents[1]


def check_updates(pinned):
    for channel in ('releases/45/Everything/source/tree', 'updates/45/Everything/source/tree'):
        url = f'https://dl.fedoraproject.org/pub/fedora/linux/{channel}/Packages/g/'
        with urlopen(url, timeout=30) as response:
            names = sorted(set(re.findall(r'href="(gcc-[0-9][\w.+~-]*-[\w.]+\.src\.rpm)"',
                                          response.read().decode())))
        if not names:
            raise RuntimeError(f'No GCC source packages found at {url}')
        print(json.dumps(dict(url=url, pinned=pinned, available=names, different=names != [pinned])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('source')
    commands.add_parser('check-updates')
    replay = commands.add_parser('replay')
    replay.add_argument('--config', required=True, type=Path)
    replay.add_argument('--out', required=True, type=Path)
    verify = commands.add_parser('verify')
    prepare = commands.add_parser('prepare')
    for cmd in (verify, prepare):
        cmd.add_argument('--dl', type=Path, default=REPO / 'dl')
        cmd.add_argument('--key', type=Path, default=gcc16.KEY)
    prepare.add_argument('--stage', choices=('m1', 'm2'), required=True)
    prepare.add_argument('--dest', type=Path, required=True)
    prepare.add_argument('--receipt', type=Path, required=True)
    prepare.add_argument('--source', nargs=2)
    prepare.add_argument('--math', nargs=3)
    prepare.add_argument('--m1-receipt', type=Path)
    args = parser.parse_args()
    try:
        lock = json.loads((REPO / gcc16.LOCK).read_text())
        if args.action == 'source':
            print(lock['gcc']['file'], lock['gcc']['sha256'])
        elif args.action == 'check-updates':
            check_updates(lock['srpm']['file'])
        elif args.action == 'replay':
            from native_build.bootstrap.gcc16_replay import replay
            replay(REPO, args.config.resolve(), args.out.resolve())
        elif args.action == 'verify':
            with gcc16.verified_sources(REPO, args.dl, args.key) as (_, _, sources, signature):
                print(json.dumps(dict(signature=signature, verified=[p.name for p in sources.values()])))
        else:
            if args.source or args.math:
                gcc16.check_selection(lock, *(args.source or ('', '')), args.math)
            receipt = gcc16.prepare(REPO, args.dl, args.dest, args.stage, args.key, args.m1_receipt)
            args.receipt.write_text(json.dumps(receipt, indent=2) + '\n')
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'native-gcc16: {exc}\n')


if __name__ == '__main__':
    main()
