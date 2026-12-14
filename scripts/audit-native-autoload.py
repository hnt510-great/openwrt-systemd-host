#!/usr/bin/env python3
"""Compare a retained OpenWrt autoload tree with the running amd64 module inventory."""
import argparse
from collections import Counter, defaultdict
import fnmatch
import json
import os
from pathlib import Path


def module(name):
    return Path(name).name.split('.ko')[0].replace('-', '_')


def entries(path):
    for line in path.read_text().splitlines():
        fields = line.split('#', 1)[0].split()
        if fields:
            yield fields


def audit(old, current, sysfs):
    sources = defaultdict(list)
    options = set()
    for folder in ('modules.d', 'modules-boot.d'):
        for path in sorted((old / folder).glob('*')):
            if path.is_file():
                for name, *args in entries(path):
                    sources[module(name)].append(str(path.relative_to(old)))
                    if args:
                        options.add(module(name))
    if not sources:
        raise ValueError('No retained autoload entries found')
    loaded = {p.name for p in (sysfs / 'module').iterdir()}
    builtins = {module(f[0]) for f in entries(current / 'modules.builtin')}
    deps = {}
    for line in (current / 'modules.dep').read_text().splitlines():
        name, requires = line.split(':', 1)
        deps[module(name)] = {module(r) for r in requires.split()}
    modaliases = set()
    for p in (sysfs / 'bus').glob('*/devices/*/modalias'):
        try:
            modaliases.add(p.read_text().strip())
        except FileNotFoundError:
            continue  # A hotplug device disappeared.
    aliases = defaultdict(set)
    matched = set()
    for _, pattern, name in entries(current / 'modules.alias'):
        name = module(name)
        if name in deps:
            aliases[name].add(pattern)
            if fnmatch.filter(modaliases, pattern):
                matched.add(name)
    # A dependency can be pulled in with its consumer even without its own alias.
    reachable = set(aliases)
    todo = list(reachable)
    while todo:
        for dep in deps.get(todo.pop(), set()) - reachable:
            reachable.add(dep)
            todo.append(dep)
    records = {}
    for name in sorted(sources):
        if name in builtins:
            status = 'builtin'
        elif name in loaded:
            status = 'loaded'
        elif name not in deps:
            status = 'missing'
        elif name in matched:
            status = 'device-match-unloaded'
        elif name in aliases:
            status = 'alias'
        elif name in reachable:
            status = 'dependency'
        else:
            status = 'review'
        records[name] = dict(status=status, sources=sources[name], parameters=name in options,
                             aliases=sorted(aliases[name]))
    return dict(previous=old.parent.name, current=current.name,
                counts=dict(Counter(r['status'] for r in records.values())), modules=records)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous', help='retained release, e.g. 7.3.8-99-openwrt')
    args = parser.parse_args()
    root = Path('/usr/lib/modules')
    if Path(args.previous).name != args.previous or args.previous in ('', '.', '..'):
        parser.error('expected a release name')
    print(json.dumps(audit(root / args.previous / 'openwrt', root / os.uname().release,
                           Path('/sys')), indent=2))
