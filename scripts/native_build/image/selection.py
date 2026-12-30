"""Resolve exact APK install requests from normalized package metadata."""

from __future__ import annotations

import re
from pathlib import Path

from native_build.kernel.verification import REPO_ROOT, validate_amd64_packages


def parse_kconfig(config_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in config_path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, val = line.split('=', 1)
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            val = val[1:-1]
        values[key] = val
    return values


def format_abi_suffix(pkg_name: str, abi: str) -> str:
    if not abi or pkg_name.startswith('kmod-'):
        return ''
    if pkg_name and pkg_name[-1].isdigit():
        return f'-{abi}'
    return abi


def resolve_apk_name(pkg_name: str, pkginfo_dir: Path) -> str:
    if pkg_name.startswith('kmod-'):
        return pkg_name
    ver_file = pkginfo_dir / f'{pkg_name}.version'
    if not ver_file.is_file():
        return pkg_name
    abi = ver_file.read_text(encoding='utf-8').strip()
    return f'{pkg_name}{format_abi_suffix(pkg_name, abi)}'


def parse_packageinfo(packageinfo_path: Path) -> tuple[dict[str, list[dict]], list[str]]:
    packages: dict[str, list[dict]] = {}
    package_config: list[str] = []
    cur_makefile: str | None = None
    cur_recipe: str | None = None
    cur_pkg: dict | None = None
    in_config = False

    for line in packageinfo_path.read_text(encoding='utf-8', errors='replace').splitlines():
        if in_config:
            if line == '@@':
                in_config = False
            else:
                package_config.append(line)
            continue
        if line.startswith('Config:'):
            package_config.append(line.removeprefix('Config:'))
            in_config = True
            continue
        if line.startswith('Source-Makefile:'):
            cur_makefile = line.split(':', 1)[1].strip()
            cur_recipe = Path(cur_makefile).parent.name
            cur_pkg = None
        elif line.startswith('Package:'):
            name = line.split(':', 1)[1].strip()
            cur_pkg = {
                'name': name,
                'source_makefile': cur_makefile or '',
                'recipe': cur_recipe or '',
                'variant': 'default',
                'has_variant': False,
                'build_only': False,
                'provides': [],
            }
            packages.setdefault(name, []).append(cur_pkg)
        elif cur_pkg is not None:
            if line.startswith('Build-Variant:'):
                variant = line.split(':', 1)[1].strip()
                if variant:
                    cur_pkg['variant'] = variant
                    cur_pkg['has_variant'] = True
            elif line.startswith('ABI-Version:'):
                cur_pkg['abi_version'] = line.split(':', 1)[1].strip()
            elif line.startswith('Build-Only:'):
                val = line.split(':', 1)[1].strip()
                cur_pkg['build_only'] = val not in ('', '0', 'n', 'no')
            elif line.startswith('Provides:'):
                cur_pkg['provides'].extend(line.split(':', 1)[1].strip().split())
    return packages, package_config


def package_feature_symbols(repo_root: Path, config_lines: list[str]) -> set[str]:
    symbols: set[str] = set()
    visited: set[Path] = set()
    pending = [config_lines]
    while pending:
        for line in pending.pop():
            declaration = re.match(r'^\s*(?:menu)?config\s+PACKAGE_([\w.+-]+)\s*(?:#.*)?$', line)
            if declaration:
                symbols.add(declaration[1])
                continue
            source = re.match(r'^\s*source\s+"([^"]+)"', line)
            if source:
                path = (repo_root / source[1]).resolve()
                if path not in visited and path.is_file():
                    visited.add(path)
                    pending.append(path.read_text(encoding='utf-8').splitlines())
    return symbols


def resolve_configured_package_names(
    *,
    config: dict[str, str],
    packageinfo_path: Path,
    pkginfo_dir: Path,
    repo_manifest: dict,
    selection: str,
    toolchain_sources: dict[str, str] | None = None,
    repo_root: Path = REPO_ROOT,
) -> list[str]:
    """Resolve package selections to their actual APK names."""
    pkgs_meta, package_config = parse_packageinfo(packageinfo_path)

    pkg_by_name: dict[str, list[dict]] = {}
    abi_base_to_names: dict[str, set[str]] = {}
    for entry in repo_manifest['packages']:
        pkg_by_name.setdefault(entry['name'], []).append(entry)
        abi_ver = entry.get('abi_version', '')
        if abi_ver:
            for pr in entry.get('provides') or []:
                base = pr.split('=', 1)[0]
                if base and base != entry['name']:
                    abi_base_to_names.setdefault(base, set()).add(entry['name'])

    install_manifests: dict[tuple[str, str], list[str]] = {}
    recipes_with_manifests: set[str] = set()
    # The per-recipe .install files list packages selected for the rootfs.
    if selection == 'y' and pkginfo_dir.is_dir():
        for inst in sorted(pkginfo_dir.glob('*.install')):
            stem = inst.name.removesuffix('.install')
            if '.' in stem:
                recipe, variant = stem.rsplit('.', 1)
            else:
                recipe, variant = stem, 'default'
            names = [line.strip() for line in inst.read_text(encoding='utf-8').splitlines() if line.strip()]
            install_manifests[(recipe, variant)] = names
            recipes_with_manifests.add(recipe)

    selected = sorted(
        key[len('CONFIG_PACKAGE_'):]
        for key, val in config.items()
        if key.startswith('CONFIG_PACKAGE_') and val == selection
    )
    package_options = package_feature_symbols(repo_root, package_config)

    requested_names: list[str] = []
    seen_names: set[str] = set()
    missing_pkgs: list[str] = []
    manifest_mismatches: list[str] = []

    for sym in selected:
        metas = pkgs_meta.get(sym)
        if not metas:
            if sym not in package_options:
                raise RuntimeError(
                    f'Selected CONFIG_PACKAGE_{sym}={selection} is missing from {packageinfo_path} '
                    '(refresh the package scan with "make defconfig" or "make -j16")'
                )
            continue
        if all(m['build_only'] for m in metas):
            continue

        apk_name = resolve_apk_name(sym, pkginfo_dir)
        candidates = pkg_by_name.get(apk_name)
        if not candidates and apk_name == sym:
            abi_cands = sorted(abi_base_to_names.get(sym, set()))
            if len(abi_cands) == 1:
                apk_name = abi_cands[0]
                candidates = pkg_by_name.get(apk_name)
        if not candidates:
            missing_pkgs.append(f'{sym} -> {apk_name}')
            continue
        if len(candidates) > 1:
            raise RuntimeError(
                f'Ambiguous package {apk_name} in unified repo: {[c["filename"] for c in candidates]}'
            )

        entry = candidates[0]
        # A single recipe can have two producers. For example, zstd's daily
        # Make target lists only the CLI, while the toolchain ships libzstd-dev.
        if toolchain_sources and apk_name in toolchain_sources:
            source = toolchain_sources[apk_name]
            if not any(m['source_makefile'] == f'{source}/Makefile' for m in metas):
                raise RuntimeError(f'{sym}: toolchain producer {source} does not match package metadata')
        elif entry['track'] in ('userspace', 'm4'):
            recipe_names = {m['recipe'] for m in metas if m.get('recipe')}
            has_any_manifest = any(r in recipes_with_manifests for r in recipe_names)
            if has_any_manifest:
                matched_manifest = False
                for m in metas:
                    if m.get('has_variant') and m['variant'] != '*':
                        key = (m['recipe'], m['variant'])
                        if key in install_manifests and sym in install_manifests[key]:
                            matched_manifest = True
                            break
                    else:
                        for (rec, _var), names in install_manifests.items():
                            if rec == m['recipe'] and sym in names:
                                matched_manifest = True
                                break
                        if matched_manifest:
                            break
                if not matched_manifest:
                    manifest_mismatches.append(
                        f'{sym} ({apk_name}): expected in .install manifest for '
                        f'{[(m["recipe"], m["variant"]) for m in metas]}'
                    )

        if apk_name not in seen_names:
            seen_names.add(apk_name)
            requested_names.append(apk_name)

    if missing_pkgs:
        raise RuntimeError(
            f'Selected CONFIG_PACKAGE_*={selection} packages missing from unified repo:\n  '
            + '\n  '.join(missing_pkgs)
        )
    if manifest_mismatches:
        raise RuntimeError(
            'Userspace package .install manifest mismatch against effective config:\n  '
            + '\n  '.join(manifest_mismatches)
        )

    return requested_names


def resolve_install_requests(
    *,
    config: dict[str, str],
    packageinfo_path: Path,
    pkginfo_dir: Path,
    repo_manifest: dict | None = None,
    merge_manifest: dict | None = None,
    kernel_manifest: dict,
    toolchain_sources: dict[str, str] | None = None,
    repo_root: Path = REPO_ROOT,
) -> tuple[list[str], dict[str, str]]:
    """Resolve normalized CONFIG_PACKAGE_*=y into APK install request specs with version pins."""
    effective_repo = repo_manifest if repo_manifest is not None else merge_manifest
    if effective_repo is None:
        raise ValueError('resolve_install_requests requires repo_manifest')

    requested_names = resolve_configured_package_names(
        config=config, packageinfo_path=packageinfo_path, pkginfo_dir=pkginfo_dir,
        repo_manifest=effective_repo, selection='y', repo_root=repo_root,
        toolchain_sources=toolchain_sources,
    )
    pins: dict[str, str] = {}
    modern = kernel_manifest.get('schema_version') == 3
    tracker = 'linux-image-amd64' if modern else 'linux-image-openwrt'
    if modern or config.get('CONFIG_OPENWRT_KERNEL_UPGRADE') == 'y':
        kmeta = kernel_manifest['packages'].get(tracker)
        if not kmeta:
            raise RuntimeError(f'Kernel manifest missing {tracker}')
        pins[tracker] = kmeta['version']

    if modern:
        validate_amd64_packages(kernel_manifest, requested_names)
        if config.get('CONFIG_NATIVE_AMD64_HEADERS') == 'y':
            pins['linux-headers-amd64'] = kernel_manifest['packages']['linux-headers-amd64']['version']
    else:
        kernel_meta = kernel_manifest['packages'].get('kernel')
        if not kernel_meta:
            raise RuntimeError('Kernel manifest missing kernel package')
        pins['kernel'] = kernel_meta['version']

    for base_pkg in ('base-files', 'libc'):
        cands = [entry for entry in effective_repo['packages'] if entry['name'] == base_pkg]
        if len(cands) != 1:
            raise RuntimeError(f'Unified repo must contain exactly one {base_pkg} APK')
        pins[base_pkg] = cands[0]['version']

    specs: list[str] = []
    emitted: set[str] = set()
    if tracker in pins:
        specs.append(f'{tracker}={pins[tracker]}')
        emitted.add(tracker)

    for name in requested_names:
        if name in emitted:
            continue
        if name in pins:
            specs.append(f'{name}={pins[name]}')
        else:
            specs.append(name)
        emitted.add(name)

    for base_pkg in pins:
        if base_pkg not in emitted:
            specs.append(f'{base_pkg}={pins[base_pkg]}')
            emitted.add(base_pkg)

    return specs, pins


def parse_installed_db(rootfs: Path) -> dict[str, dict]:
    for rel in ('usr/lib/apk/db/installed', 'lib/apk/db/installed'):
        db = rootfs / rel
        if db.is_file():
            pkgs: dict[str, dict] = {}
            cur: dict = {}
            for line in db.read_text(encoding='utf-8', errors='replace').splitlines():
                if not line:
                    if cur.get('name'):
                        pkgs[cur['name']] = cur
                    cur = {}
                    continue
                if line.startswith('P:'):
                    cur['name'] = line[2:]
                elif line.startswith('V:'):
                    cur['version'] = line[2:]
                elif line.startswith('A:'):
                    cur['arch'] = line[2:]
                elif line.startswith('D:'):
                    cur['depends'] = line[2:].split()
            if cur.get('name'):
                pkgs[cur['name']] = cur
            return pkgs
    raise FileNotFoundError(f'APK installed database not found under {rootfs}')
