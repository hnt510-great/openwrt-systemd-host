#!/usr/bin/env python3
"""Check changed source files in a staged snapshot or a Jenkins checkout."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys

TOOLS = Path('/opt/jenkins/checks')


def check(path):
    if path.is_symlink() or not path.is_file():
        return True
    with path.open('rb') as stream:
        first = stream.readline(256).decode(errors='replace')
    suffix = path.suffix
    if first.startswith('#!'):
        match = re.search(r'\b(python3?|bash|ash|sh|ucode|lua|node)\b', first)
        if match:
            suffix = {'python': '.py', 'python3': '.py', 'bash': '.bash', 'ash': '.sh',
                      'sh': '.sh', 'ucode': '.uc', 'node': '.js', 'lua': '.lua'}[match[1]]

    def run(*cmd, **kwargs):
        return subprocess.run([*cmd, str(path.absolute())], **kwargs).returncode == 0

    if suffix == '.py':
        ast.parse(path.read_bytes(), filename=str(path))
        return run(TOOLS / 'ruff', 'check', '--quiet', '--isolated', '--no-cache', '--select', 'F821,F822,F823')
    if suffix in ('.sh', '.bash'):
        shell = 'bash' if suffix == '.bash' else 'sh'
        return run(shell, '-n') and run(TOOLS / 'shellcheck', '-s', shell, '-S', 'error')
    if suffix == '.js':
        return run('node', '--check')
    if suffix == '.json':
        json.loads(path.read_bytes())
    if suffix == '.lua':
        return run('luajit', '-e', 'assert(loadfile(arg[1] or arg[0]))', '--', '/dev/null')
    if suffix == '.uc':
        # Resolve target-only modules at runtime. Never execute the candidate script.
        text = path.read_text()
        modules = re.findall(r'''\b(?:from|import)\s*['"]([\w./+-]+)['"]''', text)
        flags = ['dynlink=' + name for name in modules]
        if re.search(r'^\s*export\b', text, re.M):
            flags.append('module')
        return run(TOOLS / 'ucode', '-c' + ','.join(flags), '-o', '/dev/null',
                   env=dict(os.environ, LD_LIBRARY_PATH=str(TOOLS)))
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', help='Compare the Jenkins checkout against this Git commit')
    parser.add_argument('--root', type=Path, default=Path.cwd())
    args = parser.parse_args()
    diff = [args.base, 'HEAD'] if args.base else ['--cached']
    names = subprocess.check_output(['git', 'diff', '--name-only', '-z', '--diff-filter=ACMR', *diff, '--'])
    failed = False
    for name in os.fsdecode(names).split('\0'):
        if not name:
            continue
        try:
            if not check(args.root / name):
                failed = True
        except (OSError, ValueError, SyntaxError) as error:
            print(f'{name}: {error}', file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
