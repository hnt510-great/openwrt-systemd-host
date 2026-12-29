"""Resolve optional amd64 drivers and prepare their pinned, patched sources."""

from __future__ import annotations

from graphlib import TopologicalSorter
import json
from pathlib import Path
import re


def _relative(value: str) -> str:
    if not re.fullmatch(r'[\w./+-]+', value) or '..' in Path(value).parts or Path(value).is_absolute():
        raise ValueError(f'Invalid external module path: {value!r}')
    return value


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate external module key: {key}')
        result[key] = value
    return result


def select(mapping: Path, config: Path) -> dict:
    """Resolve against the projected config. Driver APK names are absent there."""
    choices = {line.split('=', 1)[0] for line in config.read_text().splitlines()
               if line.startswith('CONFIG_') and line.endswith(('=y', '=m'))}
    selected = {}
    for name, spec in json.loads(mapping.read_text(), object_pairs_hook=_unique).items():
        if not re.fullmatch(r'[\w+-]+', name):
            raise ValueError(f'Invalid external module name: {name!r}')
        if isinstance(spec, str):
            selected[name] = _relative(spec)
            continue
        if 'local' in spec:
            if choices.intersection(spec['when_any']):
                selected[name] = _relative(spec['local'])
            continue
        _relative(spec['recipe'])
        for path in spec.get('inputs', []):
            _relative(path)
        if 'extensions' in spec:
            # xtables-addons defaults to building every extension. Explicitly
            # pass all mconfig switches, including the prerequisites of CHAOS.
            switches = spec['extensions']
            modules = {key for key, output in switches.items()
                       if isinstance(output, str) and (
                           'CONFIG_PACKAGE_iptables-mod-' + key.lower() in choices
                           or 'CONFIG_NATIVE_AMD64_IPT_' + key.upper() in choices)}
            if 'CONFIG_NATIVE_AMD64_RTSP' in choices:
                modules.add('rtsp')
                spec['requires'].extend(('CONFIG_NF_CONNTRACK', 'CONFIG_NF_NAT'))
            if not modules:
                continue
            if 'CHAOS' in modules:
                modules.update(('DELUDE', 'TARPIT'))
            if 'ipp2p' in modules:
                spec['requires'].append('CONFIG_TEXTSEARCH_BM')
            if 'DNETMAP' in modules:
                spec['requires'].append('CONFIG_NF_NAT')
            flags = ['XA_ABSTOPSRCDIR=/work/module']
            flags += [f'build_{key}=' + ('m' if key in modules else 'n') for key in switches]
            outputs = []
            for key in sorted(modules):
                output = switches[key]
                outputs.extend(output if isinstance(output, list) else [output])
            spec = {**spec, 'parts': [{'dir': 'extensions', 'modules': outputs, 'flags': flags}]}
        elif not choices.intersection(spec['when_any']):
            continue
        if 'fragment' in spec:
            _relative(spec['fragment'])
        if 'prepare_target' in spec and not re.fullmatch(r'[\w][\w.-]*(?:/[\w][\w.-]*)*', spec['prepare_target']):
            raise ValueError(f'Invalid preparation target for {name}')
        for part in spec['parts']:
            _relative(part['dir'])
            if not part['modules']:
                raise ValueError(f'No module names for {name}')
            outputs = [*part['modules'], *part.get('test_modules', [])]
            for condition, names in part.get('modules_if', {}).items():
                if not re.fullmatch(r'CONFIG_\w+( CONFIG_\w+)*', condition):
                    raise ValueError(f'Invalid module condition: {condition!r}')
                outputs.extend(names)
            for filename in outputs:
                _relative(filename)
                if not re.fullmatch(r'[\w+-]+', Path(filename).name):
                    raise ValueError(f'Invalid module name: {filename!r}')
            for flag in part.get('flags', []):
                setting = r'(?:build_\w+|XA_ABSTOPSRCDIR|CFLAGS_MODULE|WIREGUARD_VERSION|RTPENGINE_VERSION|CONFIG_LTTNG|DAHDI_INCLUDE|CONFIG_DAHDI(?:_DUMMY|_HFCS)?)'
                version_flag = r'CFLAGS_MODULE=-D[A-Z_][A-Z0-9_]*_VERSION=\\"@upstream@\\"'
                if not (re.fullmatch(setting + r'=[\w./@=+ -]+', flag) or re.fullmatch(version_flag, flag)):
                    raise ValueError(f'Invalid module setting: {flag}')
        selected[name] = spec
    # Kbuild must see the real Module.symvers of every prerequisite. Keep
    # order independent of JSON key ordering, and fail on missing providers.
    order = TopologicalSorter()
    for name, spec in selected.items():
        required = spec.get('symbol_dependencies', []) if isinstance(spec, dict) else []
        if missing := set(required) - selected.keys():
            raise ValueError(f'{name} missing module providers: {sorted(missing)}')
        order.add(name, *required)
    return {name: selected[name] for name in order.static_order()}


def source_inputs(repo, selected):
    """Record only selected source recipes and the rules used to prepare them."""
    recipes = [spec for spec in selected.values() if isinstance(spec, dict)]
    paths = [repo / value for value in selected.values() if isinstance(value, str)]
    if recipes:
        paths.extend(repo / p for p in (
            'scripts/native_build/kernel/external.py', 'scripts/native_build/kernel/kbuild.py',
            'include/native-kernel-source.mk', 'rules.mk', 'include/package.mk', 'include/package-defaults.mk',
            'include/download.mk', 'include/unpack.mk', 'scripts/download.pl', 'scripts/cached-download.py'))
    for spec in recipes:
        paths.append(repo / spec['recipe'])
        paths.extend(repo / p for p in spec.get('inputs', []))
    return paths


def prepare(repo, stage, selection, run, options):
    """Prepare just the source tree of each selected recipe in a fresh workspace."""
    for name, spec in selection.items():
        if isinstance(spec, str):
            continue
        root = stage / name
        root.mkdir()
        recipe = repo / spec['recipe']
        if not recipe.resolve(strict=True).is_relative_to(repo.resolve()):
            raise ValueError(f'External recipe escapes checkout: {recipe}')
        run(f'04-module-{name}.log', '-C', str(recipe), '-f', 'Makefile',
            '-f', str(repo / 'include/native-kernel-source.mk'), 'native-kernel-source',
            flags=[*options, f'BUILD_DIR={root}', f'KERNEL_BUILD_DIR={root}', f'NATIVE_SOURCE_DIR={root}'])


def source(stage, name, spec, enabled):
    root = stage / name
    directory, version, upstream = (root / 'source.info').read_text().splitlines()
    directory = Path(directory)
    if (not directory.is_dir() or not directory.resolve().is_relative_to(root.resolve())
            or directory.resolve() == root.resolve()):
        raise ValueError(f'Invalid external source root for {name}')
    for path in directory.rglob('*'):
        if path.is_symlink() and (path.readlink().is_absolute() or not path.resolve().is_relative_to(directory.resolve())):
            raise ValueError(f'External source symlink escapes {name}: {path}')
    if not re.fullmatch(r'[\w.+~-]+', version) or not re.fullmatch(r'[\w.+-]*', upstream):
        raise ValueError(f'Invalid external module version for {name}')
    parts = []
    for part in spec['parts']:
        if not upstream and any('@upstream@' in flag for flag in part.get('flags', [])):
            raise ValueError(f'Missing upstream version for {name}')
        flags = [v.replace('@version@', version).replace('@upstream@', upstream)
                 for v in part.get('flags', [])]
        outputs = list(part['modules'])
        for condition, names in part.get('modules_if', {}).items():
            if set(condition.split()) <= enabled:
                outputs.extend(names)
        parts.append((part['dir'], outputs, flags, part.get('test_modules', [])))
    return directory, parts
