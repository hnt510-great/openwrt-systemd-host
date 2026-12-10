#!/usr/bin/env python3
"""Run Kbuild against its signed tool overlay with stable source and output paths."""
import argparse
import importlib.util
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser()
    for name in ('repo', 'linux', 'root', 'manifest', 'overlay', 'config'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--module', type=Path)
    parser.add_argument('--jobs', type=int, required=True)
    parser.add_argument('make_args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    scripts = args.repo / 'scripts'
    spec = importlib.util.spec_from_file_location('native_pkg', scripts / 'native-pkg.py')
    pkg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pkg)
    cmd = [sys.executable, str(scripts / 'native-run.py'), '--repo', str(args.repo),
           '--root-dir', str(args.root), '--root-manifest', str(args.manifest),
           '--overlay-upper', str(args.overlay), '--config', str(args.config), '--private-pid']
    bindings = {str(args.linux): '/work/linux'}
    make_args = args.make_args[1:]
    if args.module and args.module != args.linux and (str(args.module) in make_args or f'M={args.module}' in make_args):
        bindings[str(args.module)] = '/work/module'
    for host, guest in bindings.items():
        cmd.extend(['--bind-rw', f'{host}:{guest}'])
    for arg in make_args:
        if arg.startswith('KBUILD_EXTRA_SYMBOLS='):
            for index, symbol in enumerate(arg.split('=', 1)[1].split()):
                guest = f'/work/symbol-{index}.symvers'
                cmd.extend(['--ro-bind-src', f'{symbol}:{guest}'])
                bindings[symbol] = guest
    fifo = pkg.parse_jobserver_fifo()
    if fifo:
        cmd.extend(['--jobserver-fifo', str(fifo)])
    cmd.extend(['--', 'make'])
    if not fifo:
        cmd.append(f'-j{args.jobs}')
    for arg in make_args:
        if arg.partition('=')[0] in ('CC', 'HOSTCC', 'HOSTCXX', 'CROSS_COMPILE', 'HOSTCFLAGS',
                                     'KBUILD_HOSTLDFLAGS', 'CONFIG_SHELL'):
            continue
        for host, guest in sorted(bindings.items(), key=lambda entry: -len(entry[0])):
            arg = arg.replace(host, guest)
        cmd.append(arg)
    cmd.extend(['CC=gcc', 'HOSTCC=gcc', 'HOSTCXX=g++', 'CROSS_COMPILE=', 'HOSTCFLAGS=-O2',
                'KBUILD_HOSTLDFLAGS=', 'CONFIG_SHELL=/usr/bin/bash', 'LD=ld', 'AR=ar',
                'NM=nm', 'OBJCOPY=objcopy', 'OBJDUMP=objdump', 'STRIP=strip'])
    os.execv(sys.executable, cmd)


if __name__ == '__main__':
    main()
