"""Shared Kbuild arguments and source mappings used for execution and fingerprinting."""

import argparse
import os
from pathlib import Path
import sys

from native_flags import parse_dotconfig
from native_build.runner import environment, sandbox

LINUX = '/work/linux'
MODULE = '/work/module'
SYMBOL = '/work/symbol-{index}.symvers'
RELEASE = '{version}-{sequence}-amd64'
APK_VERSION = '{version}-r{sequence}'
BUILD_GOALS = ('bzImage', 'modules')
EXTERNAL_GOALS = ('modules',)
CONFIG_GOALS = ('olddefconfig',)
OVERRIDES = (
    'CC=gcc', 'HOSTCC=gcc', 'HOSTCXX=g++', 'CROSS_COMPILE=', 'HOSTCFLAGS=-O2',
    'KBUILD_HOSTLDFLAGS=', 'CONFIG_SHELL=/usr/bin/bash', 'LD=ld', 'AR=ar',
    'NM=nm', 'OBJCOPY=objcopy', 'OBJDUMP=objdump', 'STRIP=strip',
)


def amd64_args(config, release, linux, module=None):
    extra = parse_dotconfig(config).get('CONFIG_KERNEL_CFLAGS', '')
    kcflags = f'-ffile-prefix-map={LINUX}=linux -ffile-prefix-map={MODULE}=module -fno-caller-saves'
    return ['-C', str(linux), 'ARCH=x86', f'KERNELRELEASE={release}',
            'KBUILD_BUILD_TIMESTAMP=@0', 'KBUILD_BUILD_USER=native', 'KBUILD_BUILD_HOST=amd64',
            'KBUILD_BUILD_VERSION=0', 'KCFLAGS=' + (kcflags + ' ' + extra).rstrip(),
            f'KAFLAGS=-ffile-prefix-map={LINUX}=linux', *([f'M={module}'] if module else [])]


def map_arguments(linux, module, arguments):
    """Rewrite the actual Make invocation, longest names first, including symbol files."""
    bindings = {str(linux): LINUX}
    if module and module != linux and (str(module) in arguments or f'M={module}' in arguments):
        bindings[str(module)] = MODULE
    mounts = [item for src, guest in bindings.items() for item in ('--bind-rw', f'{src}:{guest}')]
    for arg in arguments:
        if arg.startswith('KBUILD_EXTRA_SYMBOLS='):
            for index, symbol in enumerate(arg.partition('=')[2].split()):
                guest = SYMBOL.format(index=index)
                mounts.extend(['--ro-bind-src', f'{symbol}:{guest}'])
                bindings[symbol] = guest
    overridden = {entry.partition('=')[0] for entry in OVERRIDES}
    result = []
    for arg in arguments:
        if arg.partition('=')[0] in overridden:
            continue
        for host, guest in sorted(bindings.items(), key=lambda entry: -len(entry[0])):
            arg = arg.replace(host, guest)
        result.append(arg)
    return mounts, [*result, *OVERRIDES]


def execution_inputs(config, modern):
    record = dict(environment=environment.build_sandbox_env(config),
                  sandbox_version=sandbox.SANDBOX_VERSION, linux=LINUX, module=MODULE,
                  symbol=SYMBOL, overrides=list(OVERRIDES), private_pid=True)
    if modern:
        record.update(arguments=amd64_args(config, RELEASE, LINUX),
                      external_arguments=amd64_args(config, RELEASE, LINUX, MODULE),
                      config_goals=list(CONFIG_GOALS), goals=list(BUILD_GOALS),
                      external_goals=list(EXTERNAL_GOALS))
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'linux', 'root', 'manifest', 'overlay', 'config'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--module', type=Path)
    parser.add_argument('--jobs', type=int, required=True)
    parser.add_argument('make_args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.make_args[:1] != ['--']:
        parser.error('Pass Make arguments after --')
    mounts, flags = map_arguments(args.linux, args.module, args.make_args[1:])
    cmd = [sys.executable, str(args.repo / 'scripts/native-run.py'), '--repo', str(args.repo),
           '--root-dir', str(args.root), '--root-manifest', str(args.manifest),
           '--overlay-upper', str(args.overlay), '--config', str(args.config), '--private-pid', *mounts]
    fifo = sandbox.parse_jobserver_fifo()
    if fifo:
        cmd.extend(['--jobserver-fifo', str(fifo)])
    cmd.extend(['--', 'make', *([] if fifo else [f'-j{args.jobs}']), *flags])
    os.execv(sys.executable, cmd)
