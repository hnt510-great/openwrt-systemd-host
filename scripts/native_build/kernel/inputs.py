"""Versioned native kernel inputs. Asset layout and input format evolve independently."""

from copy import deepcopy
import json
from pathlib import Path
import re

from native_build.compat import load_script
from native_build.inputs import digest
from native_build.kernel import amd64, external as drivers, kbuild, packaging, target as target_rules
from native_build.kernel.legacy import TRACK1_BUILD_INPUTS, extract_kernel_config_signature

kernel_inputs = load_script('kernel-build-inputs')
AMD64_VERSION = 1
LEGACY_VERSION = 1
# Bump for material Make orchestration, source composition or mapping changes
# that cannot be expressed in the resolved commands and recipe records.
PHASE_VERSION = 1
SUPPORT_VERSION = 1
COMPOSE_VERSION = 2
SUPPORT_ONLY = frozenset({
    'grub-mkimage', 'iucode_tool', 'gcc', 'g++', 'ld', 'objcopy', 'strip', 'as', 'ar',
    'bison', 'flex', 'm4', 'pkg-config', 'pkg-config.real',
})
PACKAGING_ONLY = frozenset({'apk', 'fakeroot'})


def files(repo, roots):
    return {path.relative_to(repo).as_posix(): kernel_inputs.file_record(path)
            for root in roots for path in kernel_inputs.files_under(root)}


def tool_groups(tools):
    """Group only after full verification. Unknown host utilities count on both sides."""
    tools = tools or {}
    host = tools.get('host', {})
    linux = {name: value for name, value in host.items()
             if name not in SUPPORT_ONLY and not name.startswith('share/bison/')}
    compilation = {**tools, 'host': {k: v for k, v in linux.items() if k not in PACKAGING_ONLY}}
    return compilation, {k: v for k, v in linux.items() if k in PACKAGING_ONLY}, host


def original_inputs(inputs, original, tools, package_input, previous=None):
    """Compare against an earlier v1 batch in its original APK representation."""
    if (inputs['schema'] != 3 or original.get('schema_version') != 3
            or original.get('kernel_inputs_version') != AMD64_VERSION):
        return inputs
    current = tools['packages']
    old = original.get('kbuild_tools', {}).get('packages', {})
    linux = inputs['linux']
    compiler = linux['tools']
    # Recognize raw identities only in a matching cache or by reproducing
    # the original Linux digest. All other inputs still go through same_inputs.
    if not old:
        return inputs
    if not previous or previous['linux']['tools']['packages'] != old:
        prior = dict(linux, tools=dict(compiler, packages=old))
        if digest(prior) != original.get('linux_inputs_sha256'):
            return inputs
    packages = current.copy()
    for name in current.keys() & old.keys():
        if current[name] != old[name] and package_input(name, old[name]) == compiler['packages'][name]:
            packages[name] = old[name]
    return dict(inputs, linux=dict(linux, tools=dict(compiler, packages=packages)))


def recipe_roots(repo, selection):
    roots = {repo / 'package' / entry['source_path'] for entry in selection.values()}
    if repo / 'package/firmware/intel-microcode' in roots:
        roots.add(repo / 'package/system/iucode-tool')
    if repo / 'package/firmware/linux-firmware' in roots:
        roots.update((repo / 'scripts/whence-licenses.sh', repo / 'include/package-license.mk'))
    return roots


def support_inputs(repo, selection, tools):
    roots = recipe_roots(repo, selection)
    roots.update(repo / p for p in ('include/package.mk', 'include/package-pack.mk', 'include/package-defaults.mk',
                                     'include/kernel.mk', 'rules.mk', 'scripts/native_build/kernel/support.py'))
    return dict(selection=deepcopy(selection), files=files(repo, roots), host=tool_groups(tools)[2].copy(),
                phase_version=SUPPORT_VERSION)


def support_digest(record, version=AMD64_VERSION):
    return digest(dict(kernel_inputs_version=version, support=record))


def firmware_only_change(previous, current):
    """Permit boot asset reuse only with the exact previous input record."""
    if not previous or previous.get('schema') != 3 or current.get('schema') != 3:
        return False
    before = previous['support']['files']
    after = current['support']['files']
    # Keep the selection, shared rules, host tools and every other field exact.
    if {**previous, 'support': {**previous['support'], 'files': after}} != current:
        return False
    changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    return bool(changed) and all(p.startswith('package/firmware/') or p in (
        'scripts/whence-licenses.sh', 'include/package-license.mk') for p in changed)


def kernel_build_inputs(repo: Path, config_path: Path, selection=None, tools=None, *, previous=None,
                        package_input=None):
    """Return local details, without a checkout prefix, job count, FIFO or allocated release."""
    repo = repo.resolve()
    tools = deepcopy(tools)
    config = dict(line.split('=', 1) for line in config_path.read_text().splitlines()
                  if line.startswith('CONFIG_') and '=' in line)
    board = config['CONFIG_TARGET_BOARD'].strip('"')
    subtarget = config['CONFIG_TARGET_SUBTARGET'].strip('"')
    patchver = kernel_inputs.kernel_patchver(repo, config)
    generic = repo / 'target/linux/generic'
    target = repo / 'target/linux' / board
    if config.get('CONFIG_NATIVE_AMD64_KERNEL') == 'y':
        directory = repo / 'configs/kernel'
        mapping = directory / 'external-modules.json'
        external = drivers.select(mapping, config_path)
        configs = amd64.config_paths(directory, external, config_path)
        roots = kernel_inputs.kernel_patch_roots(repo, board, subtarget, patchver)
        roots += [generic / f'kernel-{patchver}', target / 'Makefile', target / subtarget / 'target.mk',
                  *configs, mapping]
        roots += drivers.source_inputs(repo, external)
        roots += [repo / path for path in (
            'scripts/patch-kernel.sh', 'include/quilt.mk', 'include/kernel-version.mk',
            'include/kernel-build.mk', 'include/kernel-defaults.mk', 'include/kernel.mk', target_rules.TARGET_MK,
        )]
        compiler, package_tools, _ = tool_groups(tools)
        linux = dict(series=patchver, board=board, subtarget=subtarget,
                     phase_version=PHASE_VERSION, compose_version=COMPOSE_VERSION,
                     config_order=[p.relative_to(repo).as_posix() for p in configs],
                     tools=compiler, execution=kbuild.execution_inputs(config_path, True),
                     files=files(repo, roots))
        recipes = {key: item for key, item in external.items() if isinstance(item, dict)}
        if recipes:
            linux['external_recipes'] = recipes
        rules = [repo / name for name in ('scripts/native_build/kernel/packaging.py',
                                          'scripts/kernel-bundle.py', 'scripts/kbuild_helpers.py',
                                          'scripts/apk-index.py')]
        packages = dict(graph=packaging.graph(kbuild.RELEASE, kbuild.APK_VERSION),
                        files=files(repo, rules), tools=package_tools)
        prior = previous.get('linux') if previous and previous.get('packaging') == packages else None
        if package_input is not None:
            compiler['packages'] = {name: package_input(name, entry) for name, entry in tools['packages'].items()}
            # target.mk compares all other Linux inputs. Align an exact raw
            # closure with the representation used on the next recheck.
            if prior and prior['tools']['packages'] == tools['packages']:
                prior = dict(prior, tools=dict(prior['tools'], packages=compiler['packages']))
        target_rules.project_target(repo, config, linux, prior)
        return dict(schema=3, kernel_inputs_version=AMD64_VERSION, linux=linux, packaging=packages,
                    support=support_inputs(repo, selection or {}, tools))

    roots = [repo / path for path in TRACK1_BUILD_INPUTS]
    if tools and 'host' in tools:
        roots += [repo / name for name in ('Makefile', 'rules.mk', 'package/Makefile', 'include/native-layout.mk',
                                          'include/package.mk')]
    roots.extend(recipe_roots(repo, selection or {}))
    roots += kernel_inputs.kernel_patch_roots(repo, board, subtarget, patchver)
    roots += [generic / f'kernel-{patchver}',
              generic / f'config-{patchver}', target / 'Makefile', target / subtarget / 'target.mk']
    for directory in (target, target / subtarget):
        roots += [directory / name for name in (f'config-{patchver}', 'config-default', 'modules.mk', 'modules')]
    paths = {path for root in roots for path in kernel_inputs.files_under(root)}
    options = extract_kernel_config_signature(config_path)
    options.pop('CONFIG_OPENWRT_KERNEL_SEQUENCE', None)
    return {
        'schema': 2, 'kernel_inputs_version': LEGACY_VERSION,
        'execution': kbuild.execution_inputs(config_path, False),
        'phase_version': PHASE_VERSION,
        'files': {path.relative_to(repo).as_posix(): kernel_inputs.file_record(path) for path in paths},
        'config': options,
        'packages': deepcopy(selection) if selection else {},
        'tools': tools,
    }


def manifest_inputs(inputs):
    """Only Linux compilation and the seven-package layout allocate an amd64 identity."""
    if inputs['schema'] == 2:
        return dict(kernel_inputs_version=inputs['kernel_inputs_version'], kernel_inputs_sha256=digest(inputs))
    parts = dict(kernel_inputs_version=inputs['kernel_inputs_version'],
                 linux_inputs_sha256=digest(inputs['linux']),
                 packaging_inputs_sha256=digest(inputs['packaging']))
    return dict(parts, kernel_inputs_sha256=digest(parts),
                support_inputs_sha256=support_digest(inputs['support'], inputs['kernel_inputs_version']))


def _matching_inputs(path, manifest):
    """Never explain a different published batch with the local cache."""
    if path.is_symlink() or not path.is_file():
        return None
    try:
        cached = json.loads(path.read_text())
        if not isinstance(cached, dict):
            return None
        if 'kernel_inputs_version' not in manifest:
            if 'kernel_inputs_version' not in cached and digest(cached) == manifest.get('kernel_inputs_sha256'):
                return cached
        elif (cached['schema'] == manifest['schema_version']
              and all(manifest.get(k) == v for k, v in manifest_inputs(cached).items())):
            return cached
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def cached_inputs(path, manifest):
    """Find the exact input record even if a support refresh was interrupted."""
    current = _matching_inputs(path, manifest)
    if current is not None or manifest.get('schema_version') != 3:
        return current
    # build_unified rotates the cache before building GRUB and firmware.
    # The manifest is committed later. Only read input records, never objects.
    for backup in path.parent.parent.glob('.previous-*'):
        if not re.fullmatch(r'\.previous-[0-9a-f]{16}', backup.name) or backup.is_symlink():
            continue
        prior = _matching_inputs(backup / 'inputs.json', manifest)
        if prior is not None:
            return prior
    return None


def validate_input_record(manifest):
    if 'kernel_inputs_version' not in manifest:
        if 'linux_inputs_sha256' in manifest or 'packaging_inputs_sha256' in manifest:
            raise ValueError('Missing kernel input format')
        return
    version = manifest['kernel_inputs_version']
    if type(version) is not int or version != {2: LEGACY_VERSION, 3: AMD64_VERSION}.get(manifest['schema_version']):
        raise ValueError('Unknown kernel input format')
    keys = ['kernel_inputs_sha256']
    if manifest['schema_version'] == 3:
        keys.extend(['linux_inputs_sha256', 'packaging_inputs_sha256', 'support_inputs_sha256'])
    for key in keys:
        if not isinstance(manifest.get(key), str) or not re.fullmatch('[0-9a-f]{64}', manifest[key]):
            raise ValueError(f'Invalid kernel input record: {key}')
    if manifest['schema_version'] == 3:
        parts = {k: manifest[k] for k in ('kernel_inputs_version', 'linux_inputs_sha256', 'packaging_inputs_sha256')}
        if digest(parts) != manifest['kernel_inputs_sha256']:
            raise ValueError('Inconsistent kernel input digests')


def linux_object_inputs(inputs: dict) -> str:
    """Key the Linux tree separately from the APK batch that consumes it.

    Keep the full selection (including Kconfig providers), compiler closure,
    active patches and Kbuild rules. The phase driver and packaging recipes
    still invalidate the batch. Make checks the actual Kbuild command as well.
    """
    packaging = {'include/package.mk', 'include/package-pack.mk', 'include/package-defaults.mk',
                 'scripts/apk-index.py', 'scripts/whence-licenses.sh', 'include/package-license.mk'}
    files = {name: value for name, value in inputs['files'].items()
             if name not in packaging and not name.startswith((
                 'package/firmware/', 'package/system/iucode-tool/', 'package/boot/grub2/'))}
    return digest({**inputs, 'files': files})
