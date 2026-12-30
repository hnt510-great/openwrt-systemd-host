"""Compare declared build tools with the APKs used in the previous sandbox."""

import json
from pathlib import Path

from native_build.hashing import sha256_file
from native_build.root.repository.producers import read_producers_ledger


def changed_tools(overlay: Path, manifest: Path, repo: Path, tools: list[str]) -> list[str]:
    """Check the actual providers recorded after the overlay transaction."""
    previous = json.loads((overlay / 'tool-sources.json').read_text())
    owner = json.loads((overlay / 'owner.json').read_text())
    if (owner['status'] not in ('complete', 'kept')
            or owner['generation'] != previous['root_generation_id']):
        return tools
    # A transitive APK in the previous overlay did not acquire the command
    # alternatives of a direct tool. Reinstall when the selected names change.
    requested = set(tools)
    recorded = [line.removeprefix('TOOLS:').split() for line in (overlay / '.digest').read_text().splitlines()
                if line.startswith('TOOLS:')]
    if len(recorded) != 1 or set(recorded[0]) != requested:
        return sorted(requested)
    root = json.loads(manifest.read_text())
    installed = root['installed_apks']
    added = previous.get('overlay_packages', {})
    # apk add --upgrade can replace a root tool via another dependency.
    # A UAPI-only refresh preserves the solver's tool base. Full assemblies
    # can satisfy the dependency without installing the repository package.
    tool_base = root.get('tool_generation_id', root.get('generation_id'))
    previous_base = previous.get('tool_generation_id', previous['root_generation_id'])
    replaced = requested & installed.keys() & added.keys()
    from_repo = (requested - installed.keys()) | replaced
    producers = read_producers_ledger(repo) if from_repo else {}
    changed = []
    for name in sorted(requested):
        if name in replaced and (not tool_base or tool_base != previous_base or name in previous['root_tools']):
            changed.append(name)
            continue
        if name not in from_repo:
            current = installed[name]
            old = previous['root_tools'].get(name, {}).get('apk')
        else:
            current = producers.get(name)
            old = added.get(name)
        if (not current or not old or not current['sha256'] or current['sha256'] != old['sha256']
                or not current['filename'] or current['filename'] != old['filename']):
            changed.append(name)
        elif name in from_repo:
            # The producer ledger alone cannot demonstrate that a same-version
            # APK was not replaced. Verify the file used by the overlay.
            filename = current['filename']
            if Path(filename).name != filename or sha256_file(repo / filename) != current['sha256']:
                changed.append(name)
    return changed
