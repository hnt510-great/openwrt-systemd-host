#!/usr/bin/env python3
"""Build tiny target ELF fixtures for needrestart-guest.py outside the tree."""
import argparse
from pathlib import Path
import subprocess

from native_test import in_native


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    in_native(output=args.output)
    compiler = 'cc'
    args.output.mkdir(parents=True, exist_ok=True)
    worker = args.output / 'worker.c'
    library = args.output / 'library.c'
    worker.write_text('''#include <dlfcn.h>
#include <unistd.h>
int main(int argc, char **argv) {
    if (argc != 2 || !dlopen(argv[1], RTLD_NOW)) return 1;
    for (;;) pause();
}
''')
    library.write_text('int needrestart_probe(void) { return VERSION; }\n')
    subprocess.run([str(compiler), '-O2', '-Wall', '-Wextra', '-Werror', str(worker),
                    '-ldl', '-o', str(args.output / 'dl-worker')], check=True)
    for version in (1, 2):
        subprocess.run([str(compiler), '-shared', '-fPIC', '-O2', f'-DVERSION={version}',
                        str(library), '-o', str(args.output / f'libprobe-v{version}.so')],
                       check=True)


if __name__ == '__main__':
    main()
