"""Track package ownership across kernel, M2 and userspace."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from native_build.filesystem import write_text_atomic


PRODUCERS_LEDGER_NAME = '.repo-producers.json'
VALID_TRACKS = frozenset({'m2', 'kernel', 'userspace'})


class ProducerSourceConflict(RuntimeError):
    """The existing producer belongs to a different source or variant."""


def selected_variant_outputs(work: Path, source: str) -> dict[str, str]:
    """Resolve the uniquely owned APK outputs of an active variant."""
    from native_build.image.selection import format_abi_suffix, parse_kconfig, parse_packageinfo

    recipe, _, variant = source.partition(':')
    tmp = work / 'tmp'
    graph, config, metadata = tmp / '.packagedeps', tmp / '.effective.config', tmp / '.packageinfo'
    if (not recipe.startswith('package/') or '..' in Path(recipe).parts or variant in ('', '*')
            or not all(p.is_file() for p in (graph, config, metadata))):
        return {}
    if graph.stat().st_mtime_ns < max(p.stat().st_mtime_ns for p in (config, metadata)):
        return {}
    path = recipe.removeprefix('package/')
    lines = graph.read_text().splitlines()
    if not any(f'package-{mode} += {path}' in lines for mode in ('y', 'm')):
        return {}
    prefix = f'$(curdir)/{path}/'
    variants = [v for line in lines if line.startswith(prefix + 'variants += ')
                for v in line.split(' += ', 1)[1].split()]
    # Sibling variants can build together. Require one graph entry for this
    # variant and check ownership per final APK name below.
    if variants.count(variant) != 1:
        return {}
    # Development packages can be enabled only by the native dependency graph.
    extras = {name for line in lines if line.startswith(prefix + 'native-extra-pkgs += ')
              for name in line.split(' += ', 1)[1].split()}
    profile = parse_kconfig(config)
    packages, _ = parse_packageinfo(metadata)
    # Two different base names may resolve to the same name after ABI expansion.
    names = Counter()
    outputs = {}
    for name, records in packages.items():
        for record in records:
            abi = format_abi_suffix(name, record.get('abi_version', ''))
            names[name + abi] += 1
            if (record['source_makefile'] == recipe + '/Makefile' and not record['build_only']
                    and record['has_variant'] and record['variant'] == variant
                    and (name in extras or profile.get('CONFIG_PACKAGE_' + name) in ('y', 'm'))):
                outputs[name] = abi
    return {base: abi for base, abi in outputs.items() if names[base + abi] == 1}


def read_producers_ledger(package_dir: Path) -> dict[str, dict]:
    """Read package -> producer ownership map from .repo-producers.json."""
    ledger_path = package_dir / PRODUCERS_LEDGER_NAME
    if not ledger_path.is_file():
        return {}
    try:
        data = json.loads(ledger_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f'Corrupt producer ledger {ledger_path}: {exc}') from exc
    if not isinstance(data, dict):
        raise RuntimeError(f'Invalid producer ledger format in {ledger_path}')
    pkgs = data.get('packages')
    return dict(pkgs) if isinstance(pkgs, dict) else {}


def write_producers_ledger(package_dir: Path, producers: dict[str, dict]) -> None:
    payload = {
        'schema_version': 1,
        'packages': dict(sorted(producers.items())),
    }
    write_text_atomic(
        package_dir / PRODUCERS_LEDGER_NAME,
        json.dumps(payload, indent=2, sort_keys=True) + '\n',
        mode=0o644,
    )


def validate_producer_ownership(
    producers: dict[str, dict],
    pkg_name: str,
    track: str,
    source: str,
) -> None:
    if track not in VALID_TRACKS:
        raise ValueError(f'Invalid producer track {track!r}; expected one of {sorted(VALID_TRACKS)}')
    if track == 'm2':
        from native_build.m2.toolchain import M2_ROOT_APKS
        if pkg_name not in M2_ROOT_APKS:
            raise RuntimeError(f'M2 producer conflict: {pkg_name} is outside the frozen root')
    existing = producers.get(pkg_name)
    if not existing:
        return
    existing_track = str(existing.get('track', ''))
    existing_source = str(existing.get('source', ''))
    if existing_track and existing_track != track:
        raise RuntimeError(
            f"Cross-track producer conflict for package '{pkg_name}': "
            f"existing track={existing_track!r} ({existing_source!r}) vs incoming track={track!r} ({source!r})"
        )
    if (
        existing_source
        and source
        and existing_source != 'userspace-seed'
        and source != 'userspace-seed'
        and existing_source != source
    ):
        raise ProducerSourceConflict(
            f"Producer source conflict for package '{pkg_name}' on track '{track}': "
            f"existing source={existing_source!r} vs incoming source={source!r}"
        )
